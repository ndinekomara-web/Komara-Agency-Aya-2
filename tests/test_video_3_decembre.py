"""Défauts vus dans la vidéo du 3 décembre : salutations SMS, « oui » sans projet,
abandon, envoi de fichier, et filet n8n protégé par un jeton."""
import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest
from fastapi.testclient import TestClient

import app as aya
import conversation
import fallback_ia
import files_kind
import opening_hours


@pytest.fixture()
def say(monkeypatch):
    monkeypatch.setattr(aya, "APP_ACCESS_TOKEN", "")
    monkeypatch.setattr(aya, "RESPONSE_DELAY_MIN", 0.0)
    monkeypatch.setattr(aya, "RESPONSE_DELAY_MAX", 0.0)
    monkeypatch.setattr(opening_hours, "is_open", lambda moment=None: True)
    client = TestClient(aya.app)
    return lambda text, session: client.post("/api/chat", json={"message": text, "session_id": session}).json()["reply"]


# ------------------------------------------------------------ salutations SMS
@pytest.mark.parametrize("texte", ["Cc", "cc", "Coucou", "Coucouuu", "slt", "bjr", "Salut aya", "Hey", "Salam aleykoum", "Bonsoir à tous"])
def test_salutations_sms_reconnues(texte):
    assert conversation.is_greeting_only(texte), texte


@pytest.mark.parametrize("texte", ["Je veux un logo", "ok", "Oui", "combien coûte un site", "non"])
def test_ce_qui_n_est_pas_une_salutation(texte):
    assert not conversation.is_greeting_only(texte), texte


def test_cc_en_premier_message_recoit_un_accueil(say):
    rep = say("Cc", "v-1")
    assert "j'ai pas bien saisi" not in rep.lower(), rep
    assert "komara" in rep.lower(), rep


def test_deux_saluts_de_suite_ne_donnent_pas_la_meme_phrase(say):
    r = [say(m, "v-2") for m in ("Coucou", "Bonjour", "Salut")]
    assert len(set(r)) == 3, r


# ------------------------------------------------------- « oui » sans projet
def test_oui_a_tu_veux_lancer_quoi_aide_au_lieu_de_redemander(say):
    r = [say(m, "v-3") for m in ("Coucou", "Bonjour", "Oui")]
    assert "dis-moi ce que tu veux lancer" not in r[2].lower(), r[2]
    assert "1." in r[2] and "2." in r[2], r[2]


@pytest.mark.parametrize("numero, attendu", [("1", "bot"), ("2", "site"), ("3", "logo"), ("4", "affiche")])
def test_le_numero_choisi_est_compris(say, numero, attendu):
    r = [say(m, f"v-4-{numero}") for m in ("Coucou", "Bonjour", "Oui", numero)]
    assert "j'ai pas bien saisi" not in r[3].lower(), r[3]
    assert attendu in r[3].lower(), r[3]


# ----------------------------------------------------------------- abandon
@pytest.mark.parametrize("texte", ["Oublie", "laisse tomber", "annule", "tant pis", "non merci"])
def test_abandon_reconnu(texte):
    assert conversation.is_abandon(texte)


def test_oublie_ne_repond_pas_famille_komara(say):
    rep = say("Oublie", "v-5")
    assert "famille" not in rep.lower() and "jamais" not in rep.lower(), rep


def test_tu_m_as_oublie_garde_sa_fiche_pour_un_client_connu(say):
    """Un client qui a déjà parlé et dit « tu m'as oublié » reçoit la réponse chaleureuse.

    (Un inconnu, lui, reçoit le prix : Aya ne fait pas semblant de le connaître.)
    """
    for m in ("Salut", "Je veux un logo", "Je vends des habits", "Merci", "Super", "Je reviens plus tard", "Ok à bientôt"):
        say(m, "v-6")
    assert "famille" in say("Tu m'as oublié", "v-6").lower()


def test_oublie_seul_n_est_jamais_pris_pour_tu_m_as_oublie(say):
    assert "famille" not in say("Oublie", "v-6b").lower()


# ------------------------------------------------------------------ fichiers
def test_la_video_est_un_type_a_part():
    assert files_kind.classify("capture.mp4", "video/mp4") == "video"
    assert "vidéo" in files_kind.ack("video", "capture.mp4").lower()


def test_fichier_trop_lourd_dit_la_vraie_raison(monkeypatch):
    monkeypatch.setattr(aya, "APP_ACCESS_TOKEN", "")
    monkeypatch.setattr(aya, "LIMITE_FICHIER", 1024)
    client = TestClient(aya.app)
    r = client.post("/api/upload", files={"file": ("gros.mp4", b"x" * 4096, "video/mp4")}, data={"session_id": "up"})
    assert r.status_code == 413
    assert "Mo" in r.json()["detail"] and "Maximum" in r.json()["detail"]


def test_la_limite_est_exposee_a_la_page(monkeypatch):
    monkeypatch.setattr(aya, "APP_ACCESS_TOKEN", "")
    assert TestClient(aya.app).get("/api/config").json()["upload_max_mo"] >= 25


# --------------------------------------------------------------- jeton n8n
class _FauxN8N(BaseHTTPRequestHandler):
    attendu = ("authorization", "Bearer SECRET123")

    def log_message(self, *a):
        pass

    def do_POST(self):
        self.rfile.read(int(self.headers.get("Content-Length", 0)))
        if self.headers.get(self.attendu[0], "") != self.attendu[1]:
            self.send_response(401); self.end_headers(); return
        corps = json.dumps({"answer": "Un logo, c'est 50 €, livré en 24h. C'est pour quelle activité ?"}).encode()
        self.send_response(200); self.send_header("Content-Type", "application/json"); self.end_headers()
        self.wfile.write(corps)


@pytest.fixture()
def n8n(monkeypatch):
    serveur = HTTPServer(("127.0.0.1", 0), _FauxN8N)
    threading.Thread(target=serveur.serve_forever, daemon=True).start()
    monkeypatch.setenv("N8N_FALLBACK_URL", f"http://127.0.0.1:{serveur.server_port}/webhook/aya")
    for cle in ("N8N_FALLBACK_TOKEN", "N8N_FALLBACK_HEADER"):
        monkeypatch.delenv(cle, raising=False)
    yield monkeypatch
    serveur.shutdown()


QUESTION = "Combien coûte un logo pour mon restaurant ?"


def test_n8n_accepte_le_bon_jeton(n8n):
    n8n.setenv("N8N_FALLBACK_TOKEN", "SECRET123")
    assert fallback_ia.demander(QUESTION, "fr", {}) is not None
    assert fallback_ia.etat()["dernier_statut"] == 200


@pytest.mark.parametrize("saisie", ["Bearer SECRET123", '"SECRET123"', " SECRET123 "])
def test_n8n_tolere_les_saisies_du_jeton(n8n, saisie):
    n8n.setenv("N8N_FALLBACK_TOKEN", saisie)
    assert fallback_ia.demander(QUESTION, "fr", {}) is not None


def test_n8n_en_tete_personnalise(n8n):
    _FauxN8N.attendu = ("x-api-key", "SECRET123")
    try:
        n8n.setenv("N8N_FALLBACK_TOKEN", "SECRET123")
        n8n.setenv("N8N_FALLBACK_HEADER", "X-API-Key")
        assert fallback_ia.demander(QUESTION, "fr", {}) is not None
    finally:
        _FauxN8N.attendu = ("authorization", "Bearer SECRET123")


def test_n8n_jeton_faux_est_detecte_pas_silencieux(n8n):
    n8n.setenv("N8N_FALLBACK_TOKEN", "mauvais")
    assert fallback_ia.demander(QUESTION, "fr", {}) is None
    assert fallback_ia.etat()["dernier_statut"] == 401


def test_etat_n8n_ne_montre_jamais_le_jeton(n8n):
    n8n.setenv("N8N_FALLBACK_TOKEN", "SECRET123")
    assert "SECRET123" not in json.dumps(fallback_ia.etat())


def test_admin_n8n_refuse_sans_pin(monkeypatch):
    monkeypatch.setattr(aya, "APP_ACCESS_TOKEN", "")
    monkeypatch.setattr(aya, "ADMIN_PIN", "8642")
    assert TestClient(aya.app).get("/api/admin/n8n").status_code == 403
