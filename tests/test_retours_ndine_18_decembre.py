"""Retours de Ndine du 18 decembre : identite, langues, repetitions, memoire."""
import pathlib

import aya_seed
from utils import detect_language_simple


def test_fiche_ndine_komara():
    rep = next(a for qs, a in aya_seed.SEED_QR if "qui est Ndine Komara" in qs)
    assert "créateur digital guinéen" in rep and "basé au Maroc" in rep


def test_fiche_aya_assistante():
    rep = next(a for qs, a in aya_seed.SEED_QR if "qui es-tu" in qs)
    assert "assistante préférée" in rep


def test_localisation_a_distance():
    rep = next(a for qs, a in aya_seed.SEED_QR if "vous êtes basés où" in qs)
    assert rep.startswith("Nous travaillons à distance")


def test_arabe_detecte():
    for texte in ("سلام", "سلام عليكم", "بشحال الثمن", "واش عندكم موقع"):
        assert detect_language_simple(texte) == "ar", texte


def test_darija_a_une_reponse():
    rep = next(a for qs, a in aya_seed.SEED_QR_ML["ar"] if "بشحال" in qs)
    assert "50" in rep and "250" in rep


def test_reformulation_a_la_repetition():
    """La meme question reposee ne renvoie pas le texte mot pour mot."""
    import message_router

    profil = {}
    premiere = message_router._reformuler_si_repetition("Un logo, c'est 50 €, livré en 24h. Tu veux ?", profil)
    assert premiere == "Un logo, c'est 50 €, livré en 24h. Tu veux ?"
    seconde = message_router._reformuler_si_repetition(premiere, profil)
    assert seconde != premiere
    assert "50 €" in seconde and "24h" in seconde
