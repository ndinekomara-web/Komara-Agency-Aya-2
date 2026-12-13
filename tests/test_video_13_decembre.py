"""Défauts vus dans la vidéo du 13 décembre : « Hi » à moitié traduit, « /google » et
« générer une image » incompris, « A vendre » lu comme de l'anglais, phrase recopiée."""
import pytest
from fastapi.testclient import TestClient

import app as aya
import conversation
import opening_hours
import utils
from language_detector import detect_language


@pytest.fixture()
def say(monkeypatch):
    monkeypatch.setattr(aya, "APP_ACCESS_TOKEN", "")
    monkeypatch.setattr(aya, "RESPONSE_DELAY_MIN", 0.0)
    monkeypatch.setattr(aya, "RESPONSE_DELAY_MAX", 0.0)
    monkeypatch.setattr(opening_hours, "is_open", lambda moment=None: True)
    client = TestClient(aya.app)
    return lambda text, session: client.post("/api/chat", json={"message": text, "session_id": session}).json()["reply"]


# ------------------------------------------------------------------ langue
@pytest.mark.parametrize("texte", ["A vendre", "a Conakry", "A louer", "Tu peux me générer une image", "/google"])
def test_le_a_francais_n_est_pas_de_l_anglais(texte):
    assert utils.detect_language_simple(texte) == "fr", texte


@pytest.mark.parametrize("texte", ["Hi", "hi", "Hello", "Hey", "I need a logo", "I want a website"])
def test_l_anglais_reste_de_l_anglais(texte):
    assert utils.detect_language_simple(texte) == "en", texte


def test_un_hi_n_enferme_pas_le_client_en_anglais():
    assert detect_language("Hi", "lang-1") == "en"
    assert detect_language("Je veux un site pour ma boutique", "lang-1") == "fr"
    assert detect_language("A vendre", "lang-1") == "fr"


def test_hi_donne_une_reponse_sans_melange(say):
    rep = say("Hi", "v13-hi")
    assert "Aya" in rep
    assert "Dis-moi ce que tu veux améliorer" not in rep, rep


# ------------------------------------------------------------ commandes « / »
@pytest.mark.parametrize("texte", ["/google", "/start", "/menu", "/aide", "/xyz@bot"])
def test_commande_slash_reconnue(texte):
    assert conversation.is_slash_command(texte), texte


@pytest.mark.parametrize("texte", ["Bonjour", "50/50", "oui/non", "un site / une boutique", "/"])
def test_ce_qui_n_est_pas_une_commande(texte):
    assert not conversation.is_slash_command(texte), texte


def test_google_recoit_une_vraie_reponse(say):
    rep = say("/google", "v13-slash")
    assert "j'ai pas bien saisi" not in rep.lower(), rep
    assert "commande" in rep.lower(), rep


def test_start_montre_ce_qu_aya_fait(say):
    rep = say("/start", "v13-start")
    assert "bot" in rep.lower() and "logo" in rep.lower(), rep


# --------------------------------------------------- « tu peux générer une image »
@pytest.mark.parametrize("texte", [
    "Tu peux me générer une image", "tu peux me faire un visuel ?", "Peux-tu créer une photo",
    "Vous pouvez dessiner une illustration pour moi",
])
def test_question_de_capacite_image(texte):
    assert conversation.is_image_capacity_question(texte), texte


@pytest.mark.parametrize("texte", [
    "Combien coûte un logo", "Je veux un site", "Tu peux me faire un logo", "Génère un logo pour mon salon", "Bonjour",
])
def test_ce_n_est_pas_une_question_de_capacite(texte):
    assert not conversation.is_image_capacity_question(texte), texte


def test_generer_une_image_recoit_un_oui_et_une_question(say):
    rep = say("Tu peux me générer une image", "v13-img")
    assert "j'ai pas bien saisi" not in rep.lower(), rep
    assert rep.lower().startswith("oui"), rep
    assert "logo" in rep.lower() and "affiche" in rep.lower(), rep


# ----------------------------------------------------- séquence exacte de la vidéo
def test_a_vendre_apres_chatbot_donne_le_bot_vendeur(say):
    r = [say(m, "v13-seq") for m in ("Bonjour", "Je veux un chatbot", "A vendre")]
    assert "sites web" not in r[2].lower(), r[2]
    assert "sorry" not in r[2].lower() and "j'ai pas bien saisi" not in r[2].lower(), r[2]
    assert "commandes" in r[2].lower(), r[2]


def test_je_dis_un_chatbot_n_est_pas_recopie_comme_une_activite(say):
    r = [say(m, "v13-dis") for m in ("Bonjour", "Je veux un chatbot", "A vendre", "Je dis un chatbot")]
    assert "je dis un chatbot, c'est noté" not in r[3].lower(), r[3]
    assert "chatbot" in r[3].lower() or "bot" in r[3].lower(), r[3]
