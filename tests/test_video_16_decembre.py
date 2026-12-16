"""Vidéo du 16 décembre : choix de créneau de rendez-vous."""
import pytest
from fastapi.testclient import TestClient

import app as aya
import appointments
import opening_hours


@pytest.fixture()
def say(monkeypatch):
    monkeypatch.setattr(aya, "APP_ACCESS_TOKEN", "")
    monkeypatch.setattr(aya, "RESPONSE_DELAY_MIN", 0.0)
    monkeypatch.setattr(aya, "RESPONSE_DELAY_MAX", 0.0)
    monkeypatch.setattr(opening_hours, "is_open", lambda moment=None: True)
    client = TestClient(aya.app)
    return lambda text, session: client.post("/api/chat", json={"message": text, "session_id": session}).json()["reply"]


def _profil():
    return {"rdv_slots": ["2026-12-17T08:00:00+00:00", "2026-12-17T13:00:00+00:00", "2026-12-17T18:00:00+00:00"]}


@pytest.mark.parametrize("texte, rang", [
    ("1", 0), ("2", 1), ("3", 2), ("le 2", 1), ("option 3", 2), ("deuxième", 1),
    ("Je prends le 1", 0), ("troisieme", 2), (" 2. ", 1),
])
def test_un_vrai_choix_est_compris(texte, rang):
    p = _profil()
    assert appointments.choisir(p, texte) == p["rdv_slots"][rang]


@pytest.mark.parametrize("texte", ["0", "4", "12", "2024", "3 sites", "30 euros", "bonjour", "", "22h"])
def test_ce_qui_n_est_pas_un_choix_ne_reserve_rien(texte):
    assert appointments.choisir(_profil(), texte) is None


def test_zero_ne_prend_pas_le_dernier_creneau():
    assert appointments.choisir(_profil(), "0") is None


def test_sans_creneaux_proposes_un_chiffre_ne_reserve_rien():
    assert appointments.choisir({}, "2") is None


@pytest.mark.parametrize("texte", ["un autre moment", "autre jour", "plus tard", "je ne suis pas dispo", "d'autres horaires"])
def test_autre_moment_est_compris(texte):
    assert appointments.autre_moment(texte)


@pytest.mark.parametrize("texte", ["2", "ok", "bonjour", "combien coûte un logo"])
def test_ce_n_est_pas_un_autre_moment(texte):
    assert not appointments.autre_moment(texte)


def test_autre_moment_propose_des_creneaux_differents(say):
    r = [say(m, "v16-autre") for m in ("Bonjour", "Un bot", "Prendre des rendez-vous", "autre moment")]
    premiers = [l for l in r[2].splitlines() if l[:2] in ("1.", "2.", "3.")]
    suivants = [l for l in r[3].splitlines() if l[:2] in ("1.", "2.", "3.")]
    assert premiers and suivants and premiers != suivants, (premiers, suivants)


def test_choisir_le_creneau_2_le_reserve(say):
    r = [say(m, "v16-2") for m in ("Bonjour", "Un bot", "Prendre des rendez-vous", "2")]
    assert "c'est noté" in r[3].lower() and "rendez-vous" in r[3].lower(), r[3]
    assert "pas bien saisi" not in r[3].lower()


def test_apres_la_reservation_aya_ne_redemande_pas_vendre_ou_rdv(say):
    r = [say(m, "v16-3") for m in ("Bonjour", "Un bot", "Prendre des rendez-vous", "2", "3")]
    assert "prendre des rendez-vous ?" not in r[4].lower(), r[4]
    assert "rendez-vous est bien noté" in r[4].lower(), r[4]


def test_un_chiffre_hors_liste_apres_reservation_ne_change_pas_le_creneau(say):
    r = [say(m, "v16-4") for m in ("Bonjour", "Un bot", "Prendre des rendez-vous", "2", "0")]
    assert "pas bien saisi" not in r[4].lower(), r[4]
    assert "rendez-vous est bien noté" in r[4].lower(), r[4]
