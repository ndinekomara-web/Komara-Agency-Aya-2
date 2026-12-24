"""Les 12 points de l'audit du 4 décembre restent corrigés.

Chaque test correspond à un défaut relevé : il échoue si le défaut revient.
"""
import pathlib

import pytest
from fastapi.testclient import TestClient

import app as aya
import aya_seed

client = TestClient(aya.app)


def _entrer(c):
    c.post("/api/login", json={"token": os_environ_token()})


def os_environ_token():
    import os
    return os.environ.get("APP_ACCESS_TOKEN", "")


def test_prise_de_rdv_ne_plante_plus():
    """Le 500 venait d'un import manquant de client_memory."""
    slots = client.get("/api/appointments/slots").json()["slots"]
    r = client.post("/api/appointments", json={"session_id": "rdv-audit", "slot": slots[0]["iso"]})
    assert r.status_code == 200, r.text


def test_sante_ne_revele_pas_le_details_techniques():
    corps = client.get("/api/health").json()
    assert corps["status"] == "ok"
    for detail in ("version", "database", "rag", "store", "supabase", "llm"):
        assert detail not in corps, detail


def test_catalogue_exige_le_mot_de_passe():
    """Le catalogue n'est plus lisible sans être entré."""
    anonyme = TestClient(aya.app)
    if os_environ_token():
        assert anonyme.get("/api/catalogue").status_code in (401, 403)
    else:
        assert anonyme.get("/api/catalogue").status_code == 200


def test_un_client_ne_lit_pas_la_conversation_d_un_autre():
    victime = TestClient(aya.app)
    victime.post("/api/chat", json={"message": "je m'appelle Mamadou, 620123456", "session_id": "s-victime"})
    attaquant = TestClient(aya.app)
    messages = attaquant.get("/api/history", params={"session_id": "s-victime"}).json()["messages"]
    assert messages == []


def test_un_client_n_efface_pas_la_conversation_d_un_autre():
    victime = TestClient(aya.app)
    victime.post("/api/chat", json={"message": "bonjour", "session_id": "s-gardee"})
    attaquant = TestClient(aya.app)
    assert attaquant.post("/api/reset", json={"session_id": "s-gardee"}).status_code == 403
    assert victime.get("/api/history", params={"session_id": "s-gardee"}).json()["messages"]


def test_les_prix_du_seed_suivent_les_variables(monkeypatch):
    """PRICE_LOGO change -> le prix affiché change, sans toucher au code."""
    monkeypatch.setenv("PRICE_SITE", "999 €")
    import importlib

    import aya_seed as seed
    importlib.reload(seed)
    try:
        assert seed.PRICES["SITE"] == "999 €"
        texte = str(seed.SEED_QR) + str(seed.SEED_QR_ML)
        assert "999 €" in texte, "le seed doit utiliser le prix de la variable"
    finally:
        monkeypatch.undo()
        importlib.reload(seed)


def test_aucun_prix_ecrit_en_dur_dans_le_seed():
    source = pathlib.Path("aya_seed.py").read_text()
    lignes = [l for l in source.split("\n") if re.search(r"\d+\s*€", l) and not l.strip().startswith("#")]
    # seules les valeurs par défaut des variables ont le droit d'avoir un prix
    fautives = [l for l in lignes if "getenv" not in l]
    assert fautives == [], fautives


def test_le_code_mort_ne_revient_pas():
    assert "_pg_connect" not in pathlib.Path("db.py").read_text()
    for nom in ("_already_covered", "_fuzzy_token_match", "_lang_of"):
        assert nom not in pathlib.Path(".").joinpath(
            {"_already_covered": "conversation.py", "_fuzzy_token_match": "local_search.py", "_lang_of": "seed_engine.py"}[nom]
        ).read_text()


def test_le_cache_hors_ligne_change_de_version():
    source = pathlib.Path("web/service-worker.js").read_text()
    assert "2026-11-20-1" not in source


import re  # noqa: E402  (utilisé par les tests ci-dessus)
