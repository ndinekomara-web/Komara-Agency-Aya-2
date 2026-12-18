"""Localisation officielle : Casablanca, travail en ligne et a distance.

Ndine a tranche le 18 decembre 2026. Aucune reponse ne doit plus situer l'agence
en Guinee, a Conakry ou a Safi.
"""
import pathlib

import aya_seed

INTERDITS = ("Conakry", "agence digitale guinéenne", "Basés en Guinée", "basé à Conakry")
FICHIERS = ("aya_seed.py", "llm_local.py", "conversation.py", "checkout.py", "message_router.py")


def test_aucune_ancienne_localite_dans_les_reponses():
    for fichier in FICHIERS:
        texte = pathlib.Path(fichier).read_text(encoding="utf-8")
        for mot in INTERDITS:
            assert mot not in texte, f"{fichier} situe encore l'agence : {mot}"


def test_identite_de_l_agence_dit_casablanca():
    reponse = next(a for qs, a in aya_seed.SEED_QR if "qui est Komara Agency" in qs)
    assert "Casablanca" in reponse
    assert "en ligne" in reponse or "distance" in reponse


def test_presentation_de_ndine_dit_casablanca():
    reponse = next(a for qs, a in aya_seed.SEED_QR if "qui est Ndine Komara" in qs)
    assert "Casablanca" in reponse


def test_fuseau_horaire_marocain():
    import opening_hours

    assert opening_hours.TZ == "Africa/Casablanca"
