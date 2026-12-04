"""Chaque exécution des tests part d'une base neuve et sans attente."""
import os
import tempfile

os.environ.setdefault("RESPONSE_DELAY_MIN", "0")
os.environ.setdefault("RESPONSE_DELAY_MAX", "0")
os.environ["MEMORY_DIR"] = tempfile.mkdtemp(prefix="aya-tests-")
os.environ["ADMIN_ID"] = ""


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
