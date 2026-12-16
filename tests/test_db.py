"""Tests de la couche base de données (SQLite en local, PostgreSQL en prod)."""
import db
import chat_store


def test_local_backend_is_sqlite():
    assert db.backend() == "sqlite"
    assert db.describe()["backend"] == "sqlite"
    assert chat_store.stats()["backend"] == "sqlite"


def test_placeholder_translation(monkeypatch):
    monkeypatch.setattr(db, "DATABASE_URL", "postgres://user:pass@host:5432/db")
    assert db.backend() == "postgres"
    assert db._sql("SELECT 1 FROM sessions WHERE session_id = ?") == (
        "SELECT 1 FROM sessions WHERE session_id = %s"
    )
    assert db._dsn().startswith("postgresql://")
    assert "sslmode=require" in db._dsn()
    assert "sslmode=require" not in db._dsn() or db._dsn().count("sslmode=") == 1


def test_internal_railway_host_skips_ssl(monkeypatch):
    """Le réseau interne Railway refuse le SSL : on ne doit pas le forcer."""
    monkeypatch.setattr(db, "DATABASE_URL", "postgresql://u:p@postgres.railway.internal:5432/railway")
    assert "sslmode" not in db._dsn()
    monkeypatch.setattr(db, "DATABASE_URL", "postgresql://u:p@localhost:5432/db")
    assert "sslmode" not in db._dsn()


def test_external_host_forces_ssl(monkeypatch):
    monkeypatch.setattr(db, "DATABASE_URL", "postgresql://u:p@db.abc.supabase.co:5432/postgres")
    assert db._dsn().endswith("sslmode=require")


def test_dsn_keeps_existing_ssl(monkeypatch):
    monkeypatch.setattr(db, "DATABASE_URL", "postgresql://u:p@h/db?sslmode=disable")
    assert db._dsn().count("sslmode=") == 1


def test_postgres_schema_is_valid(monkeypatch):
    monkeypatch.setattr(db, "DATABASE_URL", "postgresql://u:p@h/db")
    statements = chat_store._schema()
    joined = " ".join(statements)
    assert "BIGSERIAL" in joined
    assert "DOUBLE PRECISION" in joined
    assert "AUTOINCREMENT" not in joined

    monkeypatch.setattr(db, "DATABASE_URL", "")
    sqlite_schema = " ".join(chat_store._schema())
    assert "AUTOINCREMENT" in sqlite_schema


def test_psycopg2_driver_installed():
    import psycopg2  # noqa: F401

    assert psycopg2.__version__


def test_session_upsert_keeps_language():
    """L'upsert doit conserver la langue quand on ne la repasse pas."""
    chat_store.init_db()
    chat_store.touch_session("sess-lang", "ar")
    chat_store.touch_session("sess-lang")
    rows = db.run("SELECT lang FROM sessions WHERE session_id = ?", ("sess-lang",))
    assert rows[0]["lang"] == "ar"


def test_fallback_to_sqlite_keeps_app_alive(monkeypatch):
    """Une base distante injoignable ne doit pas empêcher l'application de tourner."""
    import db as db_module
    import chat_store as store

    monkeypatch.setattr(db_module, "DATABASE_URL", "postgresql://u:p@postgres.railway.internal:5432/railway")
    assert db_module.backend() == "postgres"

    try:
        store.init_db()  # échoue réellement (hôte inexistant) puis bascule
    except Exception:
        pass
    assert db_module.backend() == "sqlite"
    assert db_module.describe()["backend"] == "sqlite"
    store.touch_session("fallback-session")
    assert store.stats()["sessions"] >= 1


# ---------------------------------------------------------------------------
# PostgreSQL : la transaction doit être validée, sinon les écritures sont perdues
# ---------------------------------------------------------------------------
import pytest


class _FauxCurseur:
    def __init__(self, echec=None):
        self.description = None
        self.echec = echec
        self.requetes = []

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def execute(self, requete, params=()):
        self.requetes.append((requete, params))
        if self.echec:
            raise self.echec

    def fetchall(self):
        return []


class _FausseConnexion:
    def __init__(self, echec=None):
        self.commit_count = 0
        self.rollback_count = 0
        self.curseur = _FauxCurseur(echec)

    def cursor(self, **kwargs):
        return self.curseur

    def commit(self):
        self.commit_count += 1

    def rollback(self):
        self.rollback_count += 1


class _FauxPool:
    def __init__(self, connexion):
        self.connexion = connexion

    def getconn(self):
        return self.connexion

    def putconn(self, connexion):
        return None


def _en_postgres(monkeypatch, connexion):
    monkeypatch.setattr(db, "DATABASE_URL", "postgresql://u:p@h/db")
    monkeypatch.setattr(db, "_forced_sqlite", False)
    monkeypatch.setattr(db, "_pool", _FauxPool(connexion))


def test_postgres_run_valide_la_transaction(monkeypatch):
    connexion = _FausseConnexion()
    _en_postgres(monkeypatch, connexion)

    db.run("INSERT INTO sessions (session_id) VALUES (?)", ("abc",))

    assert connexion.commit_count == 1, "sans commit, l'écriture est perdue"
    assert connexion.rollback_count == 0
    assert connexion.curseur.requetes[0][0].endswith("VALUES (%s)")


def test_postgres_run_annule_en_cas_d_erreur(monkeypatch):
    connexion = _FausseConnexion(echec=RuntimeError('relation "session_owners" does not exist'))
    _en_postgres(monkeypatch, connexion)

    with pytest.raises(RuntimeError):
        db.run("SELECT owner FROM session_owners WHERE session_id = ?", ("abc",))

    assert connexion.rollback_count == 1, "une transaction avortée doit être annulée"
    assert connexion.commit_count == 0


def test_postgres_run_many_valide_le_schema(monkeypatch):
    connexion = _FausseConnexion()
    _en_postgres(monkeypatch, connexion)

    db.run_many(["CREATE TABLE a (x TEXT)", "CREATE TABLE b (y TEXT)"])

    assert connexion.commit_count == 1, "le DDL non validé laisse les tables invisibles"
    assert len(connexion.curseur.requetes) == 2


def test_init_db_ne_recree_le_schema_qu_une_fois(monkeypatch):
    appels = []
    monkeypatch.setattr(chat_store, "_schema_ready", None)
    monkeypatch.setattr(db, "run_many", lambda statements: appels.append(1))

    chat_store.init_db()
    chat_store.init_db()
    chat_store.init_db()

    assert len(appels) == 1
