"""Chaque exécution des tests part d'une base neuve et sans attente."""
import os
import tempfile

os.environ.setdefault("RESPONSE_DELAY_MIN", "0")
os.environ.setdefault("RESPONSE_DELAY_MAX", "0")
os.environ["MEMORY_DIR"] = tempfile.mkdtemp(prefix="aya-tests-")
os.environ["ADMIN_ID"] = ""

# --- Grille tarifaire de test -----------------------------------------------------
# Le depot ne contient AUCUN prix : ils vivent dans Railway. Les tests posent donc
# leur propre grille, volontairement fausse, pour verifier que le code la respecte.
GRILLE_TEST = {
    "LOGO": "41 €", "AFFICHE": "42 €", "AFFICHE_COURT": "42 €",
    "SITE": "43 €", "SITE_COURT": "43 €", "RETOUCHE": "44 €",
    "PACK_PREMIUM": "45 €", "BOT_WHATSAPP": "46 €", "TELEGRAM": "47 €",
    "MAINTENANCE": "48 €",
}
for _cle, _valeur in GRILLE_TEST.items():
    os.environ.setdefault(f"PRICE_{_cle}", _valeur)
os.environ.setdefault("PUBLIC_BASE_URL", "https://aya.test")


# --- Isolation des sessions entre tests -------------------------------------------
# Aya scelle la session d'un client dans un cookie : un même navigateur ne peut plus
# lire celle d'un autre. Les fichiers de tests partagent souvent un seul TestClient,
# donc sans ce nettoyage le cookie d'un test fuirait dans le suivant.
import sys
import pytest
from fastapi.testclient import TestClient


@pytest.fixture(autouse=True)
def _sans_cookie_entre_tests():
    for module in list(sys.modules.values()):
        for valeur in list(vars(module).values()) if module else []:
            if isinstance(valeur, TestClient):
                valeur.cookies.clear()
    yield
