"""Filet de sécurité IA — pour les questions qu'aucune fiche ne couvre.

Principe : Aya reste la même. Quand AUCUNE fiche ne répond, on demande à un
modèle (via n8n, qui garde la clé API hors du dépôt) une réponse courte et
conforme, on la contrôle, puis on la sert au client. La question est
enregistrée par n8n dans une feuille « à ajouter au seed » pour que Ndine
l'ajoute ensuite via /admin.

Rien n'est inventé : prix hors grille, promesse de lien, aveu d'IA ou réponse
trop longue = on jette et on garde le message générique d'avant.
"""
from __future__ import annotations

import json
import os
import re
import urllib.error
import urllib.request
from typing import Any

# Prix officiels : toute autre somme est refusée.
PRIX_AUTORISES = {10, 30, 50, 100, 150, 250}
MAX_LONGUEUR = 600

_INTERDITS = re.compile(
    r"(je suis (?:une? )?(?:ia|robot|intelligence artificielle|programme|machine|chatbot)|"
    r"en tant qu'?(?:ia|assistant virtuel)|je\s+t['’]envoie le lien|"
    r"offre (?:spéciale|limitée)|dernière chance|100\s*%\s*garanti|résultat garanti)",
    re.IGNORECASE,
)
_PRIX_RX = re.compile(r"(\d{1,4})\s*(?:€|euros?)", re.IGNORECASE)


def disponible() -> bool:
    """Le filet n'est actif que si l'URL n8n est configurée."""
    return bool(os.getenv("N8N_FALLBACK_URL", "").strip())


def _url() -> str:
    return os.getenv("N8N_FALLBACK_URL", "").strip()


def _delai() -> float:
    from config import env_float
    return env_float("N8N_FALLBACK_TIMEOUT", 8.0)


# Dernier code HTTP renvoyé par n8n (200 = tout va bien), exposé à l'admin sans jamais montrer de secret.
_dernier_statut: dict[str, int] = {"code": -1}


def _entetes() -> dict[str, str]:
    """En-têtes de l'appel, avec le jeton n8n s'il est configuré.

    - N8N_FALLBACK_TOKEN : envoyé en « Authorization: Bearer ... » (Header Auth classique).
    - N8N_FALLBACK_HEADER : nom d'en-tête personnalisé si ton webhook n'attend pas « Authorization »
      (par exemple « X-API-Key »). Par défaut : Authorization.
    Le jeton n'est jamais écrit dans les journaux ni renvoyé au client.
    """
    entetes = {"Content-Type": "application/json", "User-Agent": "Aya/1.0"}
    jeton = os.getenv("N8N_FALLBACK_TOKEN", "").strip().strip("\"'")
    if jeton:
        nom = os.getenv("N8N_FALLBACK_HEADER", "Authorization").strip() or "Authorization"
        if nom.lower() == "authorization" and not jeton.lower().startswith(("bearer ", "basic ")):
            jeton = "Bearer " + jeton
        entetes[nom] = jeton
    return entetes


def etat() -> dict[str, Any]:
    """Pour l'admin : le filet est-il configuré, et le dernier appel a-t-il réussi ? Aucun secret."""
    code = _dernier_statut["code"]
    return {
        "configure": disponible(),
        "jeton_defini": bool(os.getenv("N8N_FALLBACK_TOKEN", "").strip()),
        "dernier_statut": None if code == -1 else code,
        "ok": code == 200,
    }


def est_une_vraie_question(texte: str) -> bool:
    """On ne sollicite pas le modèle pour « ok », un numéro ou un salut."""
    t = (texte or "").strip()
    if len(t.split()) < 3:
        return False
    if re.fullmatch(r"[\d\s+.\-()]{6,}", t):
        return False
    return "?" in t or bool(
        re.match(
            r"^(comment|pourquoi|quand|quel|quelle|quels|quelles|est ce que|est-ce que|"
            r"peut on|peut-on|puis je|puis-je|combien|où|ou |qui |que |quoi )",
            t.casefold(),
        )
    )


def _contexte(profile: dict[str, Any]) -> dict[str, Any]:
    """Ce qu'Aya sait déjà, pour une réponse cohérente (jamais de données brutes)."""
    return {
        "prenom": profile.get("name", ""),
        "service": profile.get("service", ""),
        "secteur": profile.get("sector", ""),
        "etape": profile.get("stage", ""),
    }


def demander(question: str, lang: str, profile: dict[str, Any]) -> str | None:
    """Appelle n8n et renvoie une réponse sûre, ou None."""
    if not disponible():
        return None

    charge = json.dumps(
        {
            "question": question[:500],
            "langue": lang,
            "client": _contexte(profile),
            "source": "aya-web",
        }
    ).encode("utf-8")

    requete = urllib.request.Request(
        _url(),
        data=charge,
        headers=_entetes(),
        method="POST",
    )
    try:
        with urllib.request.urlopen(requete, timeout=_delai()) as reponse:
            data = json.loads(reponse.read().decode("utf-8", "replace"))
    except urllib.error.HTTPError as erreur:
        # 401/403 = jeton absent ou faux : on le note (sans jamais l'afficher) pour que Ndine le voie.
        _dernier_statut["code"] = erreur.code
        return None
    except (urllib.error.URLError, TimeoutError, ValueError, OSError):
        _dernier_statut["code"] = 0
        return None
    _dernier_statut["code"] = 200

    texte = (data.get("answer") or data.get("reponse") or "").strip()
    return _verifier(texte)


def _verifier(texte: str) -> str | None:
    """Contrôle de conformité : on préfère aucune réponse à une réponse risquée."""
    if not texte or len(texte) > MAX_LONGUEUR:
        return None
    if _INTERDITS.search(texte):
        return None
    for montant in _PRIX_RX.findall(texte):
        if int(montant) not in PRIX_AUTORISES:
            return None
    if texte.count("?") > 1:
        # Une seule question maximum, comme partout ailleurs chez Aya.
        phrases = re.split(r"(?<=[.!?])\s+", texte)
        garde = [p for p in phrases if "?" not in p] + [next((p for p in phrases if "?" in p), "")]
        texte = " ".join(p for p in garde if p).strip()
    return texte or None
