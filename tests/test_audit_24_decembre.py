"""Preuves des corrections de l'audit du 24 décembre 2026.

Chaque test vise un point précis de l'audit et échouerait sur l'ancien code.
"""
import time

import pytest
from fastapi.testclient import TestClient

import app as aya
import appointments
import catalogue


@pytest.fixture()
def client(monkeypatch):
    monkeypatch.setattr(aya, "APP_ACCESS_TOKEN", "motdepasse-test")
    monkeypatch.setattr(aya, "ADMIN_PIN", "8642")
    monkeypatch.setattr(aya, "ADMIN_ID", "10.0.0.1")
    monkeypatch.setattr(aya, "RESPONSE_DELAY_MIN", 0.0)
    monkeypatch.setattr(aya, "RESPONSE_DELAY_MAX", 0.0)
    monkeypatch.setattr(aya, "_bruteforce", {})
    monkeypatch.setattr(aya, "_bruteforce_bloque", {})
    c = TestClient(aya.app)
    c.post("/api/login", json={"token": "motdepasse-test"})
    return c


def _admin(c: TestClient) -> None:
    assert c.post("/api/admin/pin", json={"pin": "8642"}).status_code == 200


# ---------------------------------------------------------------- 1. IP jamais un droit
def test_ip_usurpee_ne_donne_aucun_acces_admin(client):
    entetes = {"X-Forwarded-For": "10.0.0.1"}
    assert client.get("/admin", headers=entetes).status_code == 403
    assert client.get("/api/admin/status", headers=entetes).status_code == 403
    assert client.get("/api/admin/orders", headers=entetes).status_code == 403
    assert client.get("/api/admin/clients", headers=entetes).status_code == 403


def test_admin_ne_revele_aucune_ip(client):
    _admin(client)
    etat = client.get("/api/admin/status").json()
    assert "ip" not in etat and "allowed_ips" not in etat
    assert client.get("/admin").status_code == 200


def test_pin_ne_renvoie_pas_le_jeton(client):
    reponse = client.post("/api/admin/pin", json={"pin": "8642"})
    assert reponse.status_code == 200
    assert "token" not in reponse.json()
    cookie = reponse.headers.get("set-cookie", "")
    assert "aya_admin=" in cookie and "HttpOnly" in cookie and "Path=/" in cookie


def test_jetons_admin_imprevisibles(monkeypatch):
    monkeypatch.setattr(aya, "ADMIN_PIN", "8642")
    premier, second = aya.make_admin_token(), aya.make_admin_token()
    assert premier != second, "deux jetons du même instant ne doivent jamais être identiques"
    assert len(premier.split(".")) == 3
    assert aya.valid_admin_token(premier) and aya.valid_admin_token(second)


# ---------------------------------------------------------------- 5. cookie sans le secret
def test_cookie_dacces_ne_contient_pas_le_mot_de_passe(client):
    cookie = client.cookies.get("aya_access")
    assert cookie and cookie != "motdepasse-test"
    assert len(cookie) >= 20


# ---------------------------------------------------------------- 2. propriété des sessions
def test_langue_dune_autre_session_est_refusee(client):
    client.post("/api/chat", json={"message": "bonjour", "session_id": "client-B"})
    autre = TestClient(aya.app)
    autre.post("/api/login", json={"token": "motdepasse-test"})
    refus = autre.post("/api/language", json={"session_id": "client-B", "lang": "en"})
    assert refus.status_code == 403


def test_rendez_vous_dune_autre_session_est_refuse(client):
    client.post("/api/chat", json={"message": "bonjour", "session_id": "client-B"})
    autre = TestClient(aya.app)
    autre.post("/api/login", json={"token": "motdepasse-test"})
    creneau = appointments.slots()[0]
    refus = autre.post("/api/appointments", json={"session_id": "client-B", "slot": creneau})
    assert refus.status_code == 403


def test_suivi_exige_reference_et_telephone(client):
    assert client.get("/api/track", params={"reference": "12"}).status_code == 400
    assert client.get("/api/track", params={"phone": "620123456"}).status_code == 400
    ok = client.get("/api/track", params={"reference": "12", "phone": "620123456"})
    assert ok.status_code == 200 and "reply" in ok.json()


# ---------------------------------------------------------------- 3. rendez-vous atomiques
def test_deux_clients_ne_prennent_pas_le_meme_creneau(client):
    creneau = appointments.slots()[1]
    client.post("/api/chat", json={"message": "bonjour", "session_id": "rdv-A"})
    premier = client.post("/api/appointments", json={"session_id": "rdv-A", "slot": creneau})
    assert premier.status_code == 200, premier.text

    second_client = TestClient(aya.app)
    second_client.post("/api/login", json={"token": "motdepasse-test"})
    second_client.post("/api/chat", json={"message": "bonjour", "session_id": "rdv-B"})
    second = second_client.post("/api/appointments", json={"session_id": "rdv-B", "slot": creneau})
    assert second.status_code in (400, 409), second.text
    # et la base refuse le doublon même en forçant la réservation
    doublon = appointments.reserver("rdv-C", creneau, {})
    assert doublon.get("pris") is True, doublon


# ---------------------------------------------------------------- 6. santé minimale
def test_sante_publique_minimale(client):
    corps = client.get("/api/health").json()
    assert corps["status"] in ("ok", "degraded")
    for detail in ("version", "database", "rag", "store", "supabase", "llm"):
        assert detail not in corps


# ---------------------------------------------------------------- 8 et 15. compteurs bornés
def test_compteurs_anti_abus_purges(monkeypatch):
    vus = {f"cle-{i}": [time.monotonic() - 120] for i in range(50)}
    monkeypatch.setattr(aya, "_rate_seen", dict(vus))
    monkeypatch.setattr(aya, "_bruteforce", {"vieux": [time.monotonic() - 7200]})
    monkeypatch.setattr(aya, "_bruteforce_bloque", {"fini": time.monotonic() - 10})
    aya._purger_compteurs()
    assert aya._rate_seen == {}
    assert aya._bruteforce == {}
    assert aya._bruteforce_bloque == {}


# ---------------------------------------------------------------- 14. injection CSV
def test_export_csv_neutralise_les_formules(client, monkeypatch):
    _admin(client)
    monkeypatch.setattr(
        aya.chat_store,
        "quotes",
        lambda limite=500: [
            {"id": 1, "service": "=cmd|'/c calc'!A1", "budget": "+150", "lang": "fr", "created_at": 0}
        ],
    )
    csv = client.get("/api/admin/export/quotes.csv").text
    ligne = [l for l in csv.splitlines() if "cmd" in l][0]
    assert "'=cmd" in ligne, ligne
    assert "'+150" in ligne, ligne


# ---------------------------------------------------------------- 16 et 17. prix et statuts
@pytest.mark.parametrize("prix", [-1, 1_000_000, "nan", "inf", "-inf", 12.345])
def test_prix_invalides_refuses(client, prix):
    _admin(client)
    refus = client.post("/api/admin/products", json={"name": "Test", "price": prix})
    assert refus.status_code == 400, (prix, refus.text)


def test_prix_valide_accepte(client):
    _admin(client)
    ok = client.post("/api/admin/products", json={"name": "Affiche test", "price": 300})
    assert ok.status_code == 200


def test_statut_de_commande_controle(client):
    _admin(client)
    refus = client.post("/api/admin/orders/1/status", json={"status": "<script>alert(1)</script>"})
    assert refus.status_code == 400


# ---------------------------------------------------------------- bugs admin visibles
def test_endpoint_clients_existe(client):
    _admin(client)
    client.post("/api/chat", json={"message": "je veux un logo", "session_id": "cli-1"})
    reponse = client.get("/api/admin/clients")
    assert reponse.status_code == 200 and "clients" in reponse.json()


def test_facture_de_commande_existe(client, monkeypatch):
    _admin(client)
    monkeypatch.setattr(
        aya.catalogue,
        "orders",
        lambda limite=50: [
            {
                "id": 7,
                "summary": "Affiche A3",
                "total": "300 EUR",
                "customer": "Client",
                "address": "Conakry",
                "status": "confirme",
                "created_at": 1_760_000_000,
            }
        ],
    )
    facture = client.get("/api/admin/orders/7/invoice.pdf")
    assert facture.status_code == 200
    assert facture.content.startswith(b"%PDF")


# ---------------------------------------------------------------- 10. noms de fichiers
def test_nom_de_fichier_dangereux_ne_casse_pas_len_tete(client):
    _admin(client)
    from files_kind import verifier  # noqa: F401  (garde l'import explicite)

    nom = 'evil";\r\nX-Injected: 1\r\n".png'
    assert aya._disposition(nom) == aya._disposition(nom)
    entete = aya._disposition(nom)
    assert "\r" not in entete and "\n" not in entete
    assert entete.count('"') == 2, entete
