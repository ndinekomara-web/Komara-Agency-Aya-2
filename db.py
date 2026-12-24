"""
Accès base de données : PostgreSQL en production, SQLite en local.

Sur Railway, ajoutez le plugin PostgreSQL : la variable ``DATABASE_URL`` est
fournie automatiquement et l'application bascule dessus sans autre réglage.
En local, si ``DATABASE_URL`` est absent, on utilise un fichier SQLite dans
``MEMORY_DIR`` — aucune installation de serveur n'est nécessaire.
"""
from __future__ import annotations

import logging
import os
import sqlite3
import threading
import time
from config import env_float, env_int

from typing import Any, Iterable, Sequence

from config import MEMORY_DIR, SQLITE_DB_PATH

logger = logging.getLogger("aya.db")

DATABASE_URL = (os.getenv("DATABASE_URL") or "").strip()
_lock = threading.Lock()
_forced_sqlite = False
_fallback_reason: str | None = None


def backend() -> str:
    """Retourne ``postgres`` si une base distante est configurée, sinon ``sqlite``."""
    if _forced_sqlite:
        return "sqlite"
    return "postgres" if DATABASE_URL else "sqlite"


def fallback_to_sqlite(reason: str) -> None:
    """Bascule sur SQLite quand PostgreSQL est injoignable.

    L'application doit rester en ligne même si la base distante est mal
    configurée : mieux vaut perdre la persistance que refuser le service.
    """
    global _forced_sqlite, _fallback_reason
    _forced_sqlite = True
    _fallback_reason = reason
    logger.error("PostgreSQL injoignable (%s) : bascule sur SQLite", reason)


def describe() -> dict[str, Any]:
    """Informations affichées par /api/health."""
    if backend() == "postgres":
        host = DATABASE_URL.split("@")[-1].split("/")[0] if "@" in DATABASE_URL else "distante"
        return {"backend": "postgres", "host": host, "configured": True}
    return {
        "backend": "sqlite",
        "path": SQLITE_DB_PATH,
        "configured": False,
        "hint": (
            f"PostgreSQL configuré mais injoignable ({_fallback_reason})"
            if _fallback_reason
            else "DATABASE_URL absent : ajoutez une référence au service PostgreSQL"
        ),
    }


def _host() -> str:
    """Hôte de la base, sans identifiants (pour adapter le réglage SSL)."""
    tail = DATABASE_URL.split("@")[-1]
    return tail.split("/")[0].split(":")[0].lower()


def _is_private_host() -> bool:
    """Réseau interne Railway (ou local) : le SSL n'y est pas disponible."""
    host = _host()
    return (
        host.endswith(".railway.internal")
        or host in {"localhost", "127.0.0.1", "postgres", "db"}
        or host.startswith("10.")
        or host.startswith("192.168.")
    )


def _dsn() -> str:
    """Railway fournit parfois ``postgres://`` : on normalise le schéma.

    Le SSL est forcé pour une base distante (Supabase, Neon, Railway public),
    mais PAS pour le réseau interne Railway : celui-ci refuse les connexions
    SSL, et ``sslmode=require`` y provoquerait « server does not support SSL ».
    """
    dsn = DATABASE_URL
    if dsn.startswith("postgres://"):
        dsn = "postgresql://" + dsn[len("postgres://"):]
    if "sslmode=" not in dsn and not _is_private_host():
        dsn += ("&" if "?" in dsn else "?") + "sslmode=require"
    return dsn


# ---------------------------------------------------------------------------
# SQLite
# ---------------------------------------------------------------------------
def _sqlite_connect() -> sqlite3.Connection:
    os.makedirs(MEMORY_DIR, exist_ok=True)
    # Plusieurs clients à la fois : on attend le verrou au lieu de renvoyer une erreur.
    connection = sqlite3.connect(SQLITE_DB_PATH, timeout=15, check_same_thread=False)
    connection.row_factory = sqlite3.Row
    try:
        connection.execute("PRAGMA busy_timeout=15000")
        connection.execute("PRAGMA journal_mode=WAL")
        connection.execute("PRAGMA synchronous=NORMAL")
    except Exception:  # pragma: no cover - réglage d'optimisation seulement
        pass
    return connection


# ---------------------------------------------------------------------------
# PostgreSQL
# ---------------------------------------------------------------------------
# ---------------------------------------------------------------------------
# Pool de connexions : indispensable au grand nombre de clients simultanés
# ---------------------------------------------------------------------------
_pool = None
_pool_lock = threading.Lock()
_sqlite_write_lock = threading.Lock()
_local = threading.local()
DB_POOL_MIN = env_int("DB_POOL_MIN", 1)
DB_POOL_MAX = env_int("DB_POOL_MAX", 20)
DB_WAIT_MAX = env_float("DB_WAIT_MAX", 10.0)


def _make_pool():
    """Un seul pool partagé par tout le processus, créé à la première requête."""
    global _pool
    if _pool is not None:
        return _pool
    with _pool_lock:
        if _pool is not None:
            return _pool
        from psycopg2 import pool as pgpool

        try:
            _pool = pgpool.ThreadedConnectionPool(DB_POOL_MIN, DB_POOL_MAX, dsn=_dsn())
        except Exception as ssl_error:
            if "SSL" in str(ssl_error) and "sslmode=" in _dsn():
                _pool = pgpool.ThreadedConnectionPool(
                    DB_POOL_MIN, DB_POOL_MAX, dsn=_dsn().replace("sslmode=require", "sslmode=disable")
                )
            else:
                raise
        logger.info("Pool PostgreSQL prêt (min %s, max %s)", DB_POOL_MIN, DB_POOL_MAX)
        return _pool


def _borrow():
    """Emprunte une connexion, en patientant si le pool est plein."""
    limite = time.time() + DB_WAIT_MAX
    while True:
        try:
            return _make_pool().getconn()
        except Exception as exc:
            if time.time() > limite:
                raise RuntimeError(f"Base saturée : {exc}") from exc
            time.sleep(0.05)


def _sqlite_local() -> sqlite3.Connection:
    """Une connexion SQLite par thread, en mode WAL : lecture et écriture concurrentes."""
    connection = getattr(_local, "sqlite", None)
    if connection is None:
        connection = _sqlite_connect()
        connection.execute("PRAGMA journal_mode=WAL")
        connection.execute("PRAGMA synchronous=NORMAL")
        connection.execute("PRAGMA busy_timeout=8000")
        _local.sqlite = connection
    return connection


def ok() -> bool:
    """La base repond-elle ? Utilise par /api/health sans rien reveler."""
    try:
        run("SELECT 1 AS ok")
        return True
    except Exception:
        return False


def stats() -> dict:
    """État du pool, visible dans /api/health."""
    if backend() != "postgres":
        return {"backend": "sqlite", "pool": "thread-local"}
    try:
        p = _make_pool()
        return {"backend": "postgres", "pool_min": DB_POOL_MIN, "pool_max": DB_POOL_MAX,
                "libres": getattr(p, "_pool", None) and len(p._pool)}
    except Exception as exc:
        return {"backend": "postgres", "pool": f"indisponible : {exc}"}


# ---------------------------------------------------------------------------
# API commune
# ---------------------------------------------------------------------------
def _sql(query: str) -> str:
    """Traduit les marqueurs ``?`` (SQLite) vers ``%s`` (PostgreSQL)."""
    return query.replace("?", "%s") if backend() == "postgres" else query


def run(query: str, params: Sequence[Any] = ()) -> list[dict[str, Any]]:
    """Exécute une requête et renvoie les lignes sous forme de dictionnaires.

    PostgreSQL : connexion empruntée au pool puis rendue (jamais fermée).
    SQLite : une connexion par thread en mode WAL.
    Aucun verrou global : 1000 clients ne se bloquent plus entre eux.
    """
    if backend() == "postgres":
        import psycopg2.extras

        connection = _borrow()
        try:
            with connection.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cursor:
                cursor.execute(_sql(query), tuple(params))
                rows = [dict(row) for row in cursor.fetchall()] if cursor.description else []
            # Sans commit, psycopg2 laisse la transaction ouverte : la donnee n'est
            # visible que par cette connexion et disparait au redemarrage.
            connection.commit()
            return rows
        except Exception:
            try:
                connection.rollback()
            except Exception:  # connexion deja morte : rien a annuler
                pass
            raise
        finally:
            _pool.putconn(connection)

    connection = _sqlite_local()
    with _sqlite_write_lock:
        cursor = connection.execute(query, tuple(params))
        rows = [dict(row) for row in cursor.fetchall()] if cursor.description else []
        connection.commit()
    return rows


def run_many(statements: Iterable[str]) -> None:
    """Exécute plusieurs instructions DDL."""
    if True:
        if backend() == "postgres":
            connection = _borrow()
            try:
                with connection.cursor() as cursor:
                    for statement in statements:
                        cursor.execute(statement)
                # Le DDL doit etre valide : sinon les tables n'existent que dans
                # la transaction en cours, et les autres connexions du pool
                # repondent « relation does not exist ».
                connection.commit()
            except Exception:
                try:
                    connection.rollback()
                except Exception:
                    pass
                raise
            finally:
                _pool.putconn(connection)
            return
        connection = _sqlite_connect()
        try:
            for statement in statements:
                connection.execute(statement)
            connection.commit()
        finally:
            connection.close()
