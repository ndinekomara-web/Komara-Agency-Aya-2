"""Prise de rendez-vous réelle : créneaux réels, confirmation, rappel.

Fuseau par défaut : Africa/Casablanca (heure marocaine, UTC+1 hors Ramadan).
Surchargeable par APP_TZ, ou par RDV_TZ_OFFSET si un decalage fixe est voulu.
"""
from __future__ import annotations

import datetime as dt
import os
import re
from typing import Any
from zoneinfo import ZoneInfo

import chat_store
import extras

DUREE = 30  # minutes
HEURES = (8, 13, 18, 22)  # 4 créneaux, 08h à 23h
JOURS = 10


def _offset() -> int | None:
    """Decalage fixe, seulement si RDV_TZ_OFFSET est defini."""
    valeur = os.getenv("RDV_TZ_OFFSET", "").strip()
    if not valeur:
        return None
    try:
        return int(valeur)
    except ValueError:
        return None


def _tz():
    """Heure marocaine par defaut : elle suit le Ramadan, un decalage fixe non."""
    decalage = _offset()
    if decalage is not None:
        return dt.timezone(dt.timedelta(hours=decalage))
    return ZoneInfo(os.getenv("APP_TZ", "Africa/Casablanca"))


def _pris() -> set[str]:
    extras.init()
    return {
        str(r["slot_iso"])
        for r in extras.rows("SELECT slot_iso FROM appointments WHERE status != 'annule'")
    }


def slots(jours: int = JOURS) -> list[str]:
    """Les prochains créneaux libres, du plus proche au plus loin."""
    extras.init()
    pris = _pris()
    maintenant = dt.datetime.now(_tz())
    libres: list[str] = []
    jour = maintenant.date()
    for _ in range(jours * 2):
        if len(libres) >= jours * 3:
            break
        if True:  # ouvert 7j/7, 4 créneaux par jour
            for heure in HEURES:
                debut = dt.datetime(jour.year, jour.month, jour.day, heure, 0, tzinfo=_tz())
                if debut <= maintenant + dt.timedelta(hours=2):
                    continue
                cle = debut.isoformat()
                if cle not in pris:
                    libres.append(cle)
        jour += dt.timedelta(days=1)
    return libres[:12]


def proposer(profile: dict[str, Any], suivants: bool = False) -> str:
    """Trois créneaux proposés au client, numérotés. « suivants » passe aux trois d'après."""
    libres = slots()
    debut = 3 if suivants and len(libres) > 3 else 0
    if suivants and profile.get("rdv_offset"):
        debut = (int(profile["rdv_offset"]) + 3) % max(3, len(libres))
    dispo = libres[debut:debut + 3] or libres[:3]
    if not dispo:
        return "Je n'ai plus de créneau libre cette semaine. Laisse-moi ton numéro et Ndine t'appelle."
    profile["rdv_slots"] = dispo
    profile["rdv_offset"] = debut
    lignes = "\n".join(f"{i + 1}. {lisible(s)}" for i, s in enumerate(dispo))
    return f"Je te propose ces créneaux 👇\n\n{lignes}\n\nRéponds 1, 2 ou 3, ou dis-moi « autre moment » pour d'autres horaires."


def lisible(iso: str) -> str:
    try:
        d = dt.datetime.fromisoformat(iso)
    except ValueError:
        return iso
    jours = ["lundi", "mardi", "mercredi", "jeudi", "vendredi", "samedi", "dimanche"]
    mois = ["janvier", "février", "mars", "avril", "mai", "juin", "juillet", "août",
            "septembre", "octobre", "novembre", "décembre"]
    return f"{jours[d.weekday()]} {d.day} {mois[d.month - 1]} à {d.hour:02d}h{d.minute:02d}"


def reserver(session_id: str, slot_iso: str, profile: dict[str, Any]) -> dict[str, Any]:
    """Enregistre le rendez-vous de façon atomique et prévient Ndine.

    L'index unique sur slot_iso tranche en base : deux clients qui cliquent en même
    temps ne peuvent pas obtenir le même créneau, le second reçoit {"pris": True}.
    """
    extras.init()
    nom = profile.get("name", "")
    tel = profile.get("phone", "")
    service = profile.get("service", "")
    deja = extras.db.run(
        "SELECT id FROM appointments WHERE slot_iso = ? AND status <> ?",
        (slot_iso, "annule"),
    )
    if deja:
        return {"pris": True, "slot": slot_iso}
    try:
        extras.db.run(
            "INSERT INTO appointments (session_id, name, phone, service, slot_iso, status, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?)",
            (session_id, nom, tel, service, slot_iso, "confirme", extras.now()),
        )
    except Exception:
        # Course perdue : l'index unique a refusé le doublon.
        return {"pris": True, "slot": slot_iso}
    rdv_id = extras.last_id("appointments")
    chat_store.add_alert(
        "rdv",
        f"Rendez-vous confirmé : {lisible(slot_iso)}",
        f"{nom or 'Client'} · {tel or 'sans numéro'} · {service or '—'}",
    )
    profile.pop("rdv_slots", None)
    profile.pop("rdv_offset", None)
    profile["rdv_confirme"] = lisible(slot_iso)
    return {"id": rdv_id, "slot": slot_iso, "human": lisible(slot_iso)}


_MOT_CHIFFRE = {"un": 1, "une": 1, "premier": 1, "premiere": 1, "première": 1, "1er": 1,
                "deux": 2, "deuxieme": 2, "deuxième": 2, "second": 2, "seconde": 2, "2eme": 2, "2ème": 2,
                "trois": 3, "troisieme": 3, "troisième": 3, "3eme": 3, "3ème": 3}


def choisir(profile: dict[str, Any], texte: str) -> str | None:
    """« 2 », « le 2 », « option 3 », « deuxième » -> le créneau correspondant.

    Le message doit être un vrai choix : « 2024 », « 3 sites » ou « 12 » ne réservent
    jamais un créneau, et « 0 » ne retombe pas sur le dernier de la liste.
    """
    dispo = profile.get("rdv_slots") or []
    if not dispo:
        return None
    t = (texte or "").strip().casefold().strip(" .!?)(")
    t = re.sub(r"^(le|la|l'|option|choix|numero|numéro|n°|creneau|créneau|je prends( le| la)?|je choisis( le| la)?)\s*", "", t).strip(" .!?")
    if re.fullmatch(r"[1-9]", t):
        rang = int(t)
    else:
        rang = _MOT_CHIFFRE.get(t, 0)
    if 1 <= rang <= len(dispo):
        return dispo[rang - 1]
    return None


def autre_moment(texte: str) -> bool:
    """Le client refuse les créneaux proposés et en veut d'autres."""
    t = (texte or "").casefold()
    return bool(re.search(
        r"\b(autre (moment|jour|heure|creneau|créneau)|pas (dispo|libre)|"
        r"plus (tard|tot|tôt)|un autre|d'autres? (creneaux|créneaux|horaires))\b", t))


def liste(limit: int = 50) -> list[dict[str, Any]]:
    extras.init()
    return extras.rows(
        "SELECT id, session_id, name, phone, service, slot_iso, status, created_at "
        "FROM appointments ORDER BY slot_iso ASC LIMIT ?",
        (limit,),
    )


def changer_statut(rdv_id: int, statut: str) -> bool:
    extras.init()
    try:
        extras.db.run("UPDATE appointments SET status = ? WHERE id = ?", (statut, rdv_id))
        return True
    except Exception:
        return False
