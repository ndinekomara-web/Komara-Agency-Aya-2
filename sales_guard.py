"""Ventes OUVERTES, paiement en ligne SUSPENDU.

SALES_MODE=direct (défaut) : Aya vend normalement, le parcours de commande existe.
SALES_MODE=devis : aucune vente, toute commande part vers Ndine.
Dans les deux cas, aucun paiement en ligne n'est encaissé : PAYMENT_ENABLED=0.
"""
from __future__ import annotations

import os
import re
from typing import Any

import chat_store

_ACHAT = re.compile(
    r"\b(je\s+(veux\s+)?commande[rn]?|commander|j['’]achète|j['’]achete|acheter|"
    r"je\s+prends|je\s+valide|panier|ajoute[rz]?\s+au\s+panier|"
    r"je\s+paie|payer|paiement|acompte|r[ée]gler\s+maintenant|"
    r"c['’]est\s+bon\s+je\s+prends|on\s+y\s+va\s+je\s+paie)\b",
    re.IGNORECASE,
)


def mode() -> str:
    return (os.getenv("SALES_MODE", "direct") or "direct").strip().lower()


def ventes_directes() -> bool:
    return mode() == "direct"


_PAIEMENT = re.compile(
    r"\b(payer|paiement|paie|acompte|carte\s+bancaire|stripe|paypal|r[ée]gler\s+maintenant|"
    r"je\s+paie\s+maintenant|paiement\s+en\s+ligne|virement\s+maintenant)\b",
    re.IGNORECASE,
)


def paiement_en_ligne() -> bool:
    """Suspendu par défaut. Une seule variable suffira le jour où il revient."""
    return (os.getenv("PAYMENT_ENABLED", "0") or "0").strip() == "1"


def is_payment(text: str) -> bool:
    return bool(_PAIEMENT.search(text or ""))


def payment_reply(profile: dict[str, Any], lang: str = "fr") -> str:
    """Réponse quand le client veut payer : on encaisse plus tard, avec Ndine."""
    prenom = profile.get("name", "")
    who = f" {prenom}" if prenom else ""
    return (
        f"C'est noté{who} 🙌 Le paiement en ligne est suspendu pour le moment, "
        "donc on ne règle rien ici et rien n'est engagé. Ndine t'écrit sur WhatsApp "
        "pour convenir du règlement avec toi."
    )


def is_purchase(text: str) -> bool:
    return bool(_ACHAT.search(text or ""))


def redirect_reply(profile: dict[str, Any], lang: str = "fr") -> str:
    """Réponse unique : on ne vend pas, on passe la main à Ndine."""
    prenom = profile.get("name", "")
    service = profile.get("service", "")
    who = f" {prenom}" if prenom else ""
    quoi = f" pour ton projet {service}" if service else ""
    try:
        chat_store.add_alert(
            "vente",
            f"Commande à valider{quoi or ' (service non précisé)'}",
            f"{prenom or 'Client'} · {profile.get('phone') or 'numéro non donné'} · {service or '—'}",
        )
    except Exception:
        pass
    return (
        f"C'est noté{who} 🙌 Pour l'instant, c'est Ndine qui valide chaque commande lui-même, "
        "je ne prends aucun paiement ici. "
        "Laisse-moi ton numéro WhatsApp et il te confirme le devis, le délai et le moyen de paiement."
    )
