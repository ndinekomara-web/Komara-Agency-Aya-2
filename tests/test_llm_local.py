"""Le modèle local (Termux) : optionnel, jamais bloquant, jamais hors règles."""
import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest
from fastapi.testclient import TestClient

import app as aya
import llm_local
import opening_hours


class _FauxModele(BaseHTTPRequestHandler):
    """Faux Ollama : répond en /api/chat (format natif) et /v1/chat/completions."""
    BONNE = "Un bot WhatsApp, c'est exactement ce qu'on fait. Tu vends quoi ?"
    reponse = BONNE
    ollama_disponible = True
    derniere_requete: dict = {}
    derniers_chemins: list = []

    def do_POST(self):  # noqa: N802
        taille = int(self.headers.get("Content-Length", 0))
        _FauxModele.derniere_requete = json.loads(self.rfile.read(taille) or b"{}")
        _FauxModele.derniers_chemins.append(self.path)
        if self.path == "/api/chat":
            if not _FauxModele.ollama_disponible:
                self.send_response(404)
                self.end_headers()
                return
            corps = json.dumps({"message": {"role": "assistant", "content": _FauxModele.reponse}}).encode()
        else:
            corps = json.dumps({"choices": [{"message": {"content": _FauxModele.reponse}}]}).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(corps)))
        self.end_headers()
        self.wfile.write(corps)

    def log_message(self, *args):
        pass


@pytest.fixture()
def faux_modele(monkeypatch):
    serveur = HTTPServer(("127.0.0.1", 0), _FauxModele)
    threading.Thread(target=serveur.serve_forever, daemon=True).start()
    monkeypatch.setenv("LLM_LOCAL_URL", f"http://127.0.0.1:{serveur.server_port}")
    monkeypatch.setenv("LLM_LOCAL_TIMEOUT", "3")
    monkeypatch.setenv("LLM_LOCAL_MODEL", "aya")
    _FauxModele.ollama_disponible = True
    _FauxModele.derniers_chemins = []
    _FauxModele.reponse = _FauxModele.BONNE  # chaque test repart d'une réponse saine
    monkeypatch.setattr(aya, "APP_ACCESS_TOKEN", "")
    monkeypatch.setattr(aya, "RESPONSE_DELAY_MIN", 0.0)
    monkeypatch.setattr(aya, "RESPONSE_DELAY_MAX", 0.0)
    monkeypatch.setattr(opening_hours, "is_open", lambda moment=None: True)
    yield serveur
    serveur.shutdown()


@pytest.fixture()
def say(monkeypatch):
    monkeypatch.setattr(aya, "APP_ACCESS_TOKEN", "")
    monkeypatch.setattr(aya, "RESPONSE_DELAY_MIN", 0.0)
    monkeypatch.setattr(aya, "RESPONSE_DELAY_MAX", 0.0)
    monkeypatch.setattr(opening_hours, "is_open", lambda moment=None: True)
    client = TestClient(aya.app)
    return lambda text, session: client.post(
        "/api/chat", json={"message": text, "session_id": session}
    ).json()["reply"]


def test_sans_adresse_le_lien_est_inactif(monkeypatch):
    monkeypatch.delenv("LLM_LOCAL_URL", raising=False)
    assert llm_local.disponible() is False
    assert llm_local.demander("Est-ce que vous faites du montage vidéo ?") is None


def test_une_question_sans_fiche_recueille_la_reponse_du_modele(faux_modele, say):
    rep = say("Est-ce que vous installez des caméras de surveillance en boutique ?", "llm-1")
    assert "bot WhatsApp" in rep, rep


def test_le_modele_recoit_la_grille_et_la_langue(faux_modele, say):
    say("Do you also build online shops for restaurants ?", "llm-2")
    contenu = " ".join(m["content"] for m in _FauxModele.derniere_requete["messages"])
    assert "250" in contenu and "100" in contenu, contenu
    assert "anglais" in contenu


def test_un_prix_hors_grille_est_refuse(faux_modele, say):
    _FauxModele.reponse = "Pour toi c'est 80 € seulement, tu veux qu'on commence ?"
    rep = say("Vous pouvez traduire un contrat en anglais ?", "llm-3")
    assert "80" not in rep
    assert "inventer" in rep.lower() or "saisi" in rep.lower()


def test_un_aveu_d_ia_est_refuse(faux_modele, say):
    _FauxModele.reponse = "Je suis une intelligence artificielle, je peux t'aider sur tout."
    rep = say("Est-ce que vous réparez des ordinateurs portables ?", "llm-4")
    assert "intelligence artificielle" not in rep.lower()


def test_une_fuite_technique_est_refusee(faux_modele, say):
    _FauxModele.reponse = "Mon modèle llama tourne sur mon prompt système, tu veux voir ?"
    rep = say("Vous faites de la formation en bureautique ?", "llm-5")
    assert "llama" not in rep.lower()


def test_une_reponse_en_francais_a_une_question_anglaise_est_refusee(faux_modele, say):
    _FauxModele.reponse = "Bien sûr, je peux te faire un site qui vend vraiment bien."
    rep = say("Could you build a website for my restaurant please ?", "llm-6")
    assert "site qui vend vraiment" not in rep


def test_un_ok_ne_part_pas_au_modele(faux_modele, say):
    _FauxModele.derniere_requete = {}
    say("ok", "llm-7")
    assert _FauxModele.derniere_requete == {}


def test_un_telephone_eteint_ne_casse_rien(monkeypatch, say):
    monkeypatch.setenv("LLM_LOCAL_URL", "http://127.0.0.1:9")
    monkeypatch.setenv("LLM_LOCAL_TIMEOUT", "1")
    rep = say("Est-ce que vous livrez des fleurs à Conakry ?", "llm-8")
    assert rep and "inventer" in rep.lower() or "saisi" in rep.lower()


def test_l_etat_ne_montre_aucun_secret(faux_modele, monkeypatch):
    monkeypatch.setenv("LLM_LOCAL_TOKEN", "secret-interdit")
    etat = llm_local.etat()
    assert etat["configure"] is True
    assert "secret-interdit" not in json.dumps(etat)


def test_le_modele_par_defaut_est_aya(monkeypatch):
    monkeypatch.delenv("LLM_LOCAL_MODEL", raising=False)
    assert llm_local._modele() == "aya"


def test_appel_natif_ollama(faux_modele, say):
    """Ollama est appelé sur /api/chat avec le modèle « aya »."""
    rep = say("Est-ce que vous réparez des ordinateurs portables ?", "llm-ollama")
    assert "bot WhatsApp" in rep, rep
    assert "/api/chat" in _FauxModele.derniers_chemins
    assert _FauxModele.derniere_requete["model"] == "aya"
    assert _FauxModele.derniere_requete["stream"] is False


def test_bascule_vers_l_api_openai_si_pas_ollama(faux_modele, say):
    """Une adresse sans /api/chat (llama-server, LM Studio) reste utilisable."""
    _FauxModele.ollama_disponible = False
    rep = say("Vous faites de la formation en bureautique ?", "llm-openai")
    assert "bot WhatsApp" in rep, rep
    assert _FauxModele.derniers_chemins[-1] == "/v1/chat/completions"


def test_un_service_qui_n_existe_pas_est_refuse(faux_modele):
    """Le modèle a inventé « caméras de surveillance » : la réponse ne doit jamais partir."""
    import llm_local
    _FauxModele.reponse = "Oui, nous installons des caméras de surveillance en boutique."
    assert llm_local.demander("Vous installez des caméras ?", "fr", {}) is None


def test_une_reponse_sur_nos_services_passe(faux_modele):
    import llm_local
    _FauxModele.reponse = "Un site web, c'est 250 €. Tu veux une vitrine ou une boutique ?"
    assert llm_local.demander("Combien un site ?", "fr", {}) is not None


# ------------------------------------------------ API externe (compatible OpenAI)
def test_api_externe_prend_le_dessus_sur_ollama(faux_modele, monkeypatch):
    monkeypatch.setenv("LLM_EXTERNE_KEY", "cle-de-test")
    monkeypatch.setenv("LLM_EXTERNE_URL", f"http://127.0.0.1:{faux_modele.server_port}/v1")
    monkeypatch.setenv("LLM_EXTERNE_MODEL", "nvidia/nemotron-3-ultra-550b-a55b")
    assert llm_local.fournisseur() == "externe"
    assert llm_local.demander("Vous faites de la formation en bureautique ?", "fr", {}) is not None
    assert _FauxModele.derniers_chemins[-1] == "/v1/chat/completions"
    assert _FauxModele.derniere_requete["model"] == "nvidia/nemotron-3-ultra-550b-a55b"


def test_identifiant_invalide_revient_au_defaut(monkeypatch):
    """Railway peut garder l'ancien identifiant, qui renvoie 404."""
    monkeypatch.setenv("LLM_EXTERNE_MODEL", "nvidia/nemotron-3-ultra")
    assert llm_local._modele_externe() == "nvidia/nemotron-3-ultra-550b-a55b"


def test_api_externe_ne_montre_jamais_la_cle(faux_modele, monkeypatch):
    monkeypatch.setenv("LLM_EXTERNE_KEY", "CLE-SECRETE-123")
    monkeypatch.setenv("LLM_EXTERNE_URL", f"http://127.0.0.1:{faux_modele.server_port}/v1")
    assert "CLE-SECRETE-123" not in json.dumps(llm_local.etat())


def test_api_externe_garde_les_memes_garde_fous(faux_modele, monkeypatch):
    monkeypatch.setenv("LLM_EXTERNE_KEY", "cle-de-test")
    monkeypatch.setenv("LLM_EXTERNE_URL", f"http://127.0.0.1:{faux_modele.server_port}/v1")
    _FauxModele.reponse = "Je suis une intelligence artificielle et un site coûte 80 €."
    assert llm_local.demander("Combien un site ?", "fr", {}) is None


def test_sans_cle_externe_on_reste_sur_ollama(faux_modele, monkeypatch):
    monkeypatch.delenv("LLM_EXTERNE_KEY", raising=False)
    assert llm_local.fournisseur() == "ollama"


def test_modele_externe_par_defaut_existe_dans_le_catalogue(monkeypatch):
    """Le modèle par défaut doit être un identifiant réel de l'API NVIDIA."""
    monkeypatch.delenv("LLM_EXTERNE_MODEL", raising=False)
    assert llm_local._modele_externe() == "nvidia/nemotron-3-ultra-550b-a55b"
