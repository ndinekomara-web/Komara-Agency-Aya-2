"""Identité de marque : drapeau guinéen, origine guinéenne, présence au Maroc.

Ndine a tranché le 18 décembre 2026 :
- le drapeau 🇬🇳 est son origine, il reste partout ;
- Komara Agency est une agence digitale spécialisée dans la création digitale
  sous toutes ses formes ;
- Ndine Komara est guinéen et se trouve actuellement au Maroc ;
- Aya est l'assistante qui travaille pour Komara Agency ;
- le travail se fait en ligne et à distance, donc l'agence n'est pas « basée à
  Casablanca » : c'est Ndine qui y est actuellement.
"""
import pathlib

import aya_seed


def _fiche(*libelles):
    for questions, reponse in aya_seed.SEED_QR:
        if any(libelle in questions for libelle in libelles):
            return reponse
    raise AssertionError(f"fiche introuvable : {libelles}")


def test_drapeau_guineen_dans_les_fiches_d_identite():
    assert "🇬🇳" in _fiche("qui est Komara Agency")
    assert "🇬🇳" in _fiche("qui est Ndine Komara")
    assert "🇬🇳" in _fiche("qui es-tu")


def test_agence_specialisee_creation_digitale():
    reponse = _fiche("qui est Komara Agency")
    assert "création digitale sous toutes ses formes" in reponse


def test_ndine_guineen_actuellement_au_maroc():
    reponse = _fiche("qui est Ndine Komara")
    assert "Guinéen" in reponse
    assert "actuellement au Maroc" in reponse


def test_aya_est_l_assistante_de_l_agence():
    reponse = _fiche("qui es-tu")
    assert "assistante qui travaille pour Komara Agency" in reponse


def test_l_agence_n_est_pas_situee_a_casablanca():
    """Ndine y est actuellement, mais l'agence n'y est pas etablie."""
    for fichier in ("aya_seed.py", "llm_local.py", "conversation.py", "checkout.py"):
        texte = pathlib.Path(fichier).read_text(encoding="utf-8")
        assert "basée à Casablanca" not in texte, fichier
        assert "basés à Casablanca" not in texte, fichier


def test_fuseau_horaire_du_maroc():
    """Les rendez-vous suivent l'heure de Ndine, actuellement au Maroc."""
    import opening_hours

    assert opening_hours.TZ == "Africa/Casablanca"
