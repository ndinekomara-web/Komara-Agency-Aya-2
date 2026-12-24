"""Accès admin par PIN (trois appuis), plus par IP."""
import time

import pytest
from fastapi.testclient import TestClient

import app as aya


@pytest.fixture()
def client(monkeypatch):
    monkeypatch.setattr(aya, "ADMIN_PIN", "4821")
    monkeypatch.setattr(aya, "APP_ACCESS_TOKEN", "")
    return TestClient(aya.app)


def test_mauvais_code_refuse(client):
    r = client.post("/api/admin/pin", json={"pin": "0000"})
    assert r.status_code == 403
    assert "aya_admin" not in r.cookies


def test_bon_code_ouvre_l_admin(client):
    r = client.post("/api/admin/pin", json={"pin": "4821"})
    assert r.status_code == 200
    assert r.json()["ok"] is True
    # le cookie suffit ensuite : plus besoin d'IP
    assert client.get("/api/admin/backups").status_code == 200


def test_sans_code_l_admin_reste_ferme(client):
    assert client.get("/api/admin/backups").status_code == 403


def test_jeton_expire_est_refuse(monkeypatch):
    monkeypatch.setattr(aya, "ADMIN_PIN", "4821")
    vieux = str(int(time.time()) - 13 * 60 * 60)
    assert aya.valid_admin_token(f"{vieux}.{aya._admin_sign(vieux, 'nonce')}") is False


def test_jeton_falsifie_est_refuse(monkeypatch):
    monkeypatch.setattr(aya, "ADMIN_PIN", "4821")
    ts = str(int(time.time()))
    assert aya.valid_admin_token(f"{ts}.{aya._admin_sign(ts, 'nonce')}") is False
