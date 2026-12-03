"""Une variable mal saisie ne doit jamais empêcher Aya de démarrer.

Cas réel (3 décembre) : RAG_MIN_SCORE saisi « 0,65 » (virgule française) a fait
planter le déploiement Railway au démarrage, ValueError dans config.py.
"""
import pytest

import config


@pytest.mark.parametrize("saisie, attendu", [
    ("0,65", 0.65),        # virgule française : le cas de la panne
    ("0.65", 0.65),
    (" 0,65 ", 0.65),      # espaces autour
    ('"0.65"', 0.65),      # guillemets collés dans Railway
    ("'0,7'", 0.7),
    ("abc", 0.65),         # illisible : valeur par défaut
    ("", 0.65),
])
def test_env_float_tolerant(monkeypatch, saisie, attendu):
    monkeypatch.setenv("X_TEST_FLOAT", saisie)
    assert config.env_float("X_TEST_FLOAT", 0.65) == attendu


@pytest.mark.parametrize("saisie, attendu", [
    ("15", 15), ("15,0", 15), ("15.0", 15), (" 15 ", 15), ('"15"', 15),
    ("quinze", 8), ("", 8), ("8000,", 8000),
])
def test_env_int_tolerant(monkeypatch, saisie, attendu):
    monkeypatch.setenv("X_TEST_INT", saisie)
    assert config.env_int("X_TEST_INT", 8) == attendu


def test_variable_absente_donne_le_defaut(monkeypatch):
    monkeypatch.delenv("X_TEST_ABSENTE", raising=False)
    assert config.env_float("X_TEST_ABSENTE", 1.5) == 1.5
    assert config.env_int("X_TEST_ABSENTE", 4) == 4


def test_aucune_lecture_numerique_fragile_dans_le_code():
    """Plus aucun float(os.getenv(...)) ou int(os.getenv(...)) sans protection."""
    import pathlib, re
    racine = pathlib.Path(__file__).resolve().parent.parent
    fautifs = []
    for fichier in racine.glob("*.py"):
        if fichier.name == "config.py":
            continue
        texte = fichier.read_text()
        for numero, ligne in enumerate(texte.splitlines(), 1):
            if re.search(r"\b(float|int)\(os\.getenv", ligne):
                # toléré seulement s'il est dans un try/except juste au-dessus
                contexte = "\n".join(texte.splitlines()[max(0, numero - 3):numero])
                if "try:" not in contexte:
                    fautifs.append(f"{fichier.name}:{numero}")
    assert not fautifs, f"lectures numériques fragiles : {fautifs}"
