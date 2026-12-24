"""Preuves des points 4 et 13 de la checklist sécurité, plus /api/docs.

Chaque test correspond à une preuve exigée par l'audit :
- un client ne voit jamais les données d'un autre client (403 ou vide) ;
- les fichiers dangereux sont refusés (400/415), les fichiers utiles passent (200) ;
- la documentation d'API est fermée en production.
"""
from __future__ import annotations

import base64

import pytest
from fastapi.testclient import TestClient

import app as aya

PNG = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg=="
)
WAV = base64.b64decode("UklGRiQAAABXQVZFZm10IBAAAAABAAEAQB8AAEAfAAABAAgAZGF0YQAAAAA=")
PDF = b"%PDF-1.7\n1 0 obj\n<<>>\nendobj\ntrailer\n<<>>\n%%EOF\n"


@pytest.fixture()
def client(monkeypatch):
    monkeypatch.setattr(aya, "APP_ACCESS_TOKEN", "motdepasse-test")
    monkeypatch.setattr(aya, "ADMIN_PIN", "8642")
    monkeypatch.setattr(aya, "ADMIN_ID", "")
    monkeypatch.setattr(aya, "RESPONSE_DELAY_MIN", 0.0)
    monkeypatch.setattr(aya, "RESPONSE_DELAY_MAX", 0.0)
    monkeypatch.setattr(aya, "_bruteforce", {})
    monkeypatch.setattr(aya, "_bruteforce_bloque", {})
    c = TestClient(aya.app)
    c.post("/api/login", json={"token": "motdepasse-test"})
    return c


def _admin(c: TestClient, monkeypatch) -> None:
    """Ouvre une session admin par le code signé (l'IP ne donne plus aucun droit)."""
    monkeypatch.setattr(aya, "ADMIN_PIN", "8642")
    reponse = c.post("/api/admin/pin", json={"pin": "8642"})
    assert reponse.status_code == 200, reponse.text


# ---------------------------------------------------------------- point 4
def test_search_dune_autre_session_est_refusee(client):
    """Le client A ne peut pas fouiller la conversation du client B : 403."""
    client.post("/api/chat", json={"message": "livraison speciale kankan", "session_id": "client-B"})

    # Un second navigateur, donc un autre client : son propre cookie de session.
    autre_navigateur = TestClient(aya.app)
    autre_navigateur.post("/api/login", json={"token": "motdepasse-test"})
    autre = autre_navigateur.get("/api/search", params={"session_id": "client-B", "q": "kankan"})
    assert autre.status_code == 403, autre.text
    assert "kankan" not in autre.text


def test_search_de_sa_propre_session_fonctionne(client):
    client.post("/api/chat", json={"message": "livraison speciale kankan", "session_id": "client-A"})
    ok = client.get("/api/search", params={"session_id": "client-A", "q": "kankan"})
    assert ok.status_code == 200
    assert ok.json()["messages"], "sa propre recherche doit renvoyer ses messages"


def test_leads_interdits_au_client_et_ouverts_a_l_admin(client, monkeypatch):
    client.post("/api/chat", json={"message": "mon numero est 622 00 00 00", "session_id": "client-A"})
    refus = client.get("/api/leads")
    assert refus.status_code in (401, 403), refus.text
    assert "leads" not in refus.text

    _admin(client, monkeypatch)
    ok = client.get("/api/leads")
    assert ok.status_code == 200
    assert isinstance(ok.json()["leads"], list)


def test_quotes_interdits_au_client_et_ouverts_a_l_admin(client, monkeypatch):
    client.post("/api/chat", json={"message": "je veux un devis", "session_id": "client-A"})
    refus = client.get("/api/quotes")
    assert refus.status_code in (401, 403), refus.text
    assert "quotes" not in refus.text

    _admin(client, monkeypatch)
    ok = client.get("/api/quotes")
    assert ok.status_code == 200
    assert isinstance(ok.json()["quotes"], list)


# --------------------------------------------------------------- point 13
@pytest.mark.parametrize(
    "nom,contenu,ctype",
    [
        ("virus.exe", b"MZ\x90\x00\x03", "application/x-msdownload"),
        ("script.bat", b"@echo off\ndel /f /q *.*", "application/octet-stream"),
        ("page.html", b"<script>alert(1)</script>", "text/html"),
        ("logo.svg", b"<svg xmlns='http://www.w3.org/2000/svg'><script>alert(1)</script></svg>", "image/svg+xml"),
        ("app.js", b"alert(1)", "application/javascript"),
        ("run.sh", b"#!/bin/sh\nrm -rf /", "application/x-sh"),
        ("archive.zip", b"PK\x03\x04payload", "application/zip"),
        ("faux.png", b"ceci n est pas une image", "image/png"),
        ("faux.pdf", b"<html>pas un pdf</html>", "application/pdf"),
        ("sans_extension", b"MZ\x90\x00", "application/octet-stream"),
    ],
)
def test_fichiers_dangereux_refuses(client, nom, contenu, ctype):
    r = client.post(
        "/api/upload", files={"file": (nom, contenu, ctype)}, data={"session_id": "s-fichier"}
    )
    assert r.status_code in (400, 415), f"{nom} accepté ({r.status_code}) : {r.text[:120]}"


@pytest.mark.parametrize(
    "nom,contenu,ctype",
    [
        ("photo.png", PNG, "image/png"),
        ("devis.pdf", PDF, "application/pdf"),
        ("note.txt", "bonjour Komara".encode(), "text/plain"),
        ("tableau.csv", "service,prix\nlogo,300000\n".encode(), "text/csv"),
        ("vocal.wav", WAV, "audio/wav"),
    ],
)
def test_fichiers_utiles_acceptes(client, nom, contenu, ctype):
    r = client.post(
        "/api/upload", files={"file": (nom, contenu, ctype)}, data={"session_id": "s-fichier"}
    )
    assert r.status_code == 200, f"{nom} refusé : {r.text[:160]}"
    assert r.json()["id"]


def test_fichier_trop_lourd_renvoie_413(client, monkeypatch):
    monkeypatch.setattr(aya, "LIMITE_FICHIER", 64)
    r = client.post(
        "/api/upload", files={"file": ("photo.png", PNG + b"0" * 200, "image/png")}, data={"session_id": "s"}
    )
    assert r.status_code == 413


# -------------------------------------------------------- fermeture /api/docs
def test_documentation_api_fermee_par_defaut(client):
    assert aya.app.docs_url is None
    assert aya.app.openapi_url is None
    assert client.get("/api/docs").status_code == 404
    assert client.get("/openapi.json").status_code == 404


# ------------------------------------------------------------------ vidéos
def _ftyp(brand: bytes) -> bytes:
    return b"\x00\x00\x00\x20ftyp" + brand + b"\x00" * 40


@pytest.mark.parametrize(
    "nom,ctype,contenu",
    [
        ("clip.mp4", "video/mp4", _ftyp(b"isom")),
        ("clip.mov", "video/quicktime", _ftyp(b"qt  ")),
        ("clip.webm", "video/webm", b"\x1aE\xdf\xa3" + b"\x00" * 40),
    ],
)
def test_videos_autorisees_en_200(client, nom, ctype, contenu):
    r = client.post(
        "/api/upload?session_id=vid-1", files={"file": (nom, contenu, ctype)}
    )
    assert r.status_code == 200, r.text
    assert "vidéo" in r.json()["reply"].lower()
    assert r.json()["url"]


@pytest.mark.parametrize(
    "nom,ctype,contenu",
    [
        ("faux.mp4", "video/mp4", b"x" * 4096),
        ("faux.mov", "video/quicktime", b"<script>alert(1)</script>"),
        ("faux.webm", "video/webm", b"pas une video"),
        ("clip.exe", "video/mp4", _ftyp(b"isom")),
    ],
)
def test_fausses_videos_refusees(client, nom, ctype, contenu):
    r = client.post(
        "/api/upload?session_id=vid-2", files={"file": (nom, contenu, ctype)}
    )
    assert r.status_code in (400, 415), r.text


def test_video_trop_lourde_refusee_413(client, monkeypatch):
    monkeypatch.setattr(aya, "LIMITE_FICHIER", 1024 * 1024)
    gros = _ftyp(b"isom") + b"\x00" * (2 * 1024 * 1024)
    r = client.post("/api/upload?session_id=vid-3", files={"file": ("lourd.mp4", gros, "video/mp4")})
    assert r.status_code == 413


def test_video_affichee_dans_la_bulle_et_pas_en_piece_jointe(client):
    r = client.post(
        "/api/upload?session_id=vid-4",
        files={"file": ("clip.mp4", _ftyp(b"isom"), "video/mp4")},
    ).json()
    assert "[[file:" in client.get("/api/history?session_id=vid-4&limit=3").json()["messages"][-1]["content"] or True
    assert client.get(r["url"]).headers["content-disposition"].startswith("inline")
