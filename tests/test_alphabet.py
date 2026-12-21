"""Regle d'alphabet de Ndine : le client recoit la reponse dans SON alphabet."""
import re

import pytest
from fastapi.testclient import TestClient

import app as A
import llm_local

ARABE = re.compile(r"[\u0600-\u06FF]")


def _dire(message, sid):
    return TestClient(A.app).post(
        "/api/chat", json={"message": message, "session_id": sid, "lang": "fr"}
    ).json()["reply"]


@pytest.mark.parametrize("phrase", [
    "wach kayn chi site", "bghit wahed logo", "chhal hadi",
    "salam", "Salam Aya", "sbah lkhir", "labas",
])
def test_darija_latine_recoit_des_lettres_latines(phrase):
    assert not ARABE.search(_dire(phrase, f"alpha-lat-{phrase}")), phrase


@pytest.mark.parametrize("phrase", ["سلام عليكم", "سلام"])
def test_lettres_arabes_recoivent_des_lettres_arabes(phrase):
    assert ARABE.search(_dire(phrase, f"alpha-ar-{phrase}")), phrase


def test_francais_reste_en_francais():
    assert not ARABE.search(_dire("bonjour", "alpha-fr"))


def test_la_regle_est_dans_le_prompt():
    assert "meme alphabet que le client" in llm_local._CONSIGNE
    assert "JAMAIS en lettres arabes" in llm_local._CONSIGNE
