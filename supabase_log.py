# -*- coding: utf-8 -*-
"""Journal des conversations et des connaissances dans Supabase.

Remplace Google Sheets. Aucune dépendance supplémentaire : l'API REST de
Supabase (PostgREST) est appelée en HTTPS avec la bibliothèque standard.

Règles de sécurité et de robustesse :
- la clé reste côté serveur (variable Railway SUPABASE_KEY), jamais dans le dépôt ;
- l'écriture part dans un fil d'arrière-plan : le client n'attend jamais Supabase ;
- toute panne (réseau, clé, table absente) est avalée et notée dans etat() :
  Aya continue de répondre, avec sa mémoire principale PostgreSQL de Railway.

Variables Railway :
  SUPABASE_URL    https://xxxx.supabase.co
  SUPABASE_KEY    clé « service_role » (jamais la clé publique « anon »)
  SUPABASE_TABLE  messages (défaut)
"""
from __future__ import annotations

import json
import logging
import os
import queue
import threading
import urllib.error
import urllib.request
from typing import Any

logger = logging.getLogger("komara.supabase")

_TIMEOUT_S = 6.0
_FILE_MAX = 500  # au-delà, on abandonne les plus anciens plutôt que de saturer la RAM

_file: "queue.Queue[tuple[str, dict[str, Any]]]" = queue.Queue(maxsize=_FILE_MAX)
_ouvrier: threading.Thread | None = None
_verrou = threading.Lock()
_derniere_erreur = ""
_envoyes = 0


def _url() -> str:
    return os.getenv("SUPABASE_URL", "").strip().rstrip("/")


def _cle() -> str:
    return os.getenv("SUPABASE_KEY", "").strip()


def _col(nom: str, defaut: str) -> str:
    """Nom de colonne, surchargeable si la table change de vocabulaire."""
    return os.getenv(f"SUPABASE_COL_{nom.upper()}", defaut).strip() or defaut


def _table_messages() -> str:
    return os.getenv("SUPABASE_TABLE", "messages").strip() or "messages"


def _table_connaissances() -> str:
    return os.getenv("SUPABASE_TABLE_CONNAISSANCES", "connaissances").strip() or "connaissances"


def disponible() -> bool:
    """Actif seulement si l'adresse et la clé sont renseignées."""
    return bool(_url() and _cle())


def etat() -> dict[str, Any]:
    """État lisible sans secret : ni l'adresse complète ni la clé ne sortent."""
    return {
        "configure": disponible(),
        "table": _table_messages(),
        "envoyes": _envoyes,
        "en_attente": _file.qsize(),
        "derniere_erreur": _derniere_erreur,
    }


def _envoyer(table: str, ligne: dict[str, Any]) -> None:
    """Un INSERT via l'API REST de Supabase. Lève en cas d'échec."""
    requete = urllib.request.Request(
        f"{_url()}/rest/v1/{table}",
        data=json.dumps(ligne, ensure_ascii=False).encode("utf-8"),
        method="POST",
        headers={
            "apikey": _cle(),
            "Authorization": f"Bearer {_cle()}",
            "Content-Type": "application/json",
            "Prefer": "return=minimal",
        },
    )
    with urllib.request.urlopen(requete, timeout=_TIMEOUT_S):
        pass


def _colonne_manquante(corps: str) -> str:
    """Extrait le nom de colonne d'une erreur PGRST204 de Supabase."""
    marqueur = "Could not find the '"
    i = corps.find(marqueur)
    if i < 0:
        return ""
    debut = i + len(marqueur)
    fin = corps.find("'", debut)
    return corps[debut:fin] if fin > debut else ""


def _boucle() -> None:
    global _derniere_erreur, _envoyes
    while True:
        table, ligne = _file.get()
        try:
            _envoyer(table, ligne)
            _envoyes += 1
            _derniere_erreur = ""
        except urllib.error.HTTPError as exc:
            corps = ""
            try:
                corps = exc.read().decode("utf-8", "ignore")[:160]
            except Exception:  # pragma: no cover
                pass
            _derniere_erreur = f"HTTP {exc.code} {corps}".strip()
            logger.warning("Supabase refuse l'écriture : %s", _derniere_erreur)
            # PGRST204 : une colonne n'existe pas dans la table. On la retire et on
            # reessaie, pour ne pas perdre la ligne a cause d'un seul nom.
            manquante = _colonne_manquante(corps)
            if exc.code == 400 and manquante and manquante in ligne:
                allege = {k: v for k, v in ligne.items() if k != manquante}
                if allege:
                    try:
                        _envoyer(table, allege)
                        _envoyes += 1
                        logger.warning("Ecriture passee sans la colonne %s", manquante)
                    except Exception:
                        pass
        except Exception as exc:  # réseau coupé, DNS, délai dépassé
            _derniere_erreur = f"{type(exc).__name__}: {str(exc)[:120]}"
            logger.warning("Supabase injoignable : %s", _derniere_erreur)
        finally:
            _file.task_done()


def _demarrer() -> None:
    global _ouvrier
    with _verrou:
        if _ouvrier is None or not _ouvrier.is_alive():
            _ouvrier = threading.Thread(target=_boucle, name="supabase-log", daemon=True)
            _ouvrier.start()


def _poster(table: str, ligne: dict[str, Any]) -> bool:
    if not disponible():
        return False
    _demarrer()
    try:
        _file.put_nowait((table, ligne))
        return True
    except queue.Full:
        global _derniere_erreur
        _derniere_erreur = "file pleine : écriture abandonnée"
        return False


def enregistrer_echange(numero: str, message: str, reponse: str) -> bool:
    """Une ligne par échange : numéro / identifiant de session, question, réponse d'Aya.

    Les noms de colonnes suivent la table créée dans Supabase : « numero »,
    « messages » et « reponse_aya » (sans accent, comme les autres colonnes).
    """
    return _poster(_table_messages(), {
        _col("numero", "numero"): str(numero)[:64],
        _col("message", "message"): str(message)[:4000],
        _col("reponse", "reponse_aya"): str(reponse)[:4000],
    })


def enregistrer_connaissance(question: str, reponse: str, source: str = "aya") -> bool:
    """Une connaissance apprise par le bot : question, réponse, d'où elle vient."""
    return _poster(_table_connaissances(), {
        "question": str(question)[:1000],
        "reponse": str(reponse)[:4000],
        "source": str(source)[:40],
    })


# ---------------------------------------------------------------------------
# Connaissances apprises depuis l'admin : écriture vérifiée et statut
# ---------------------------------------------------------------------------
class SupabaseIndisponible(RuntimeError):
    """Supabase n'est pas configuré : on refuse d'écrire plutôt que de mentir."""


class ColonneAbsente(RuntimeError):
    """La table connaissances n'a pas encore la colonne demandée (statut)."""

    def __init__(self, colonne: str) -> None:
        super().__init__(colonne)
        self.colonne = colonne


def _appel(table: str, methode: str = "POST", corps: Any = None, params: str = "",
           representation: bool = False) -> Any:
    """Un appel REST synchrone, avec la réponse complète quand on la demande."""
    if not disponible():
        raise SupabaseIndisponible("SUPABASE_URL ou SUPABASE_KEY absente")
    entetes = {
        "apikey": _cle(),
        "Authorization": f"Bearer {_cle()}",
        "Content-Type": "application/json",
    }
    if representation:
        entetes["Prefer"] = "return=representation"
    donnees = json.dumps(corps, ensure_ascii=False).encode("utf-8") if corps is not None else None
    url = f"{_url()}/rest/v1/{table}"
    if params:
        url = f"{url}?{params}"
    requete = urllib.request.Request(url, data=donnees, method=methode, headers=entetes)
    try:
        with urllib.request.urlopen(requete, timeout=_TIMEOUT_S) as reponse:
            brut = reponse.read().decode("utf-8", "ignore")
    except urllib.error.HTTPError as erreur:
        corps_erreur = erreur.read().decode("utf-8", "ignore")
        manquante = _colonne_manquante(corps_erreur)
        if manquante:
            raise ColonneAbsente(manquante) from erreur
        raise
    return json.loads(brut) if brut.strip() else None


def poster_connaissance_verifiee(question: str, reponse: str, source: str = "admin",
                                 statut: str = "en_attente") -> dict[str, Any]:
    """Insère une fiche et relit la ligne renvoyée par Supabase.

    Lève SupabaseIndisponible ou ColonneAbsente : l'appelant décide du message.
    """
    ligne = {
        "question": str(question)[:1000],
        "reponse": str(reponse)[:4000],
        "source": str(source)[:40],
        "statut": statut,
    }
    retour = _appel(_table_connaissances(), "POST", ligne, representation=True)
    if not isinstance(retour, list) or not retour:
        return {}
    return retour[0]


def toutes_connaissances(limite: int = 2000) -> list[dict[str, Any]]:
    """Toutes les fiches, en attente comme actives : sert au contrôle de doublon."""
    retour = _appel(_table_connaissances(), "GET",
                    params=f"select=id,question,reponse,statut&order=id.desc&limit={int(limite)}")
    return retour if isinstance(retour, list) else []


def connaissances_par_statut(statut: str, limite: int = 200) -> list[dict[str, Any]]:
    retour = _appel(_table_connaissances(), "GET",
                    params=f"select=id,question,reponse,statut,source&statut=eq.{statut}"
                           f"&order=id.desc&limit={int(limite)}")
    return retour if isinstance(retour, list) else []


def connaissances_actives(lang: str | None = None) -> list[dict[str, Any]]:
    """Les fiches validées, au format attendu par le RAG (title, content, lang)."""
    actives = connaissances_par_statut("active", limite=2000)
    return [
        {"id": f.get("id"), "title": f.get("question") or "", "content": f.get("reponse") or "",
         "lang": lang or "fr", "created_at": f.get("id")}
        for f in actives
        if (f.get("question") or "").strip() and (f.get("reponse") or "").strip()
    ]


def activer_connaissance(id_ligne: Any) -> bool:
    """Passe la fiche à active et vérifie que Supabase l'a bien enregistré."""
    retour = _appel(_table_connaissances(), "PATCH", {"statut": "active"},
                    params=f"id=eq.{int(id_ligne)}", representation=True)
    return isinstance(retour, list) and bool(retour) and retour[0].get("statut") == "active"


def supprimer_connaissance(id_ligne: Any) -> bool:
    _appel(_table_connaissances(), "DELETE", params=f"id=eq.{int(id_ligne)}")
    return True
