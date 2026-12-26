"""Prix et propriété des conversations : les deux bugs vus sur la capture du 26/12.

Capture : « Combien coûte un chatbot » recevait le prix de l'affiche, puis
« Je dis un chatbot » tombait sur une réponse générique. Ces tests verrouillent
le sujet (un service ne répond pas pour un autre) et le jeton de conversation.
"""
import seed_engine
from fastapi.testclient import TestClient

import app as A
import aya_seed


def _dire(client: TestClient, message: str, session: str) -> str:
    return client.post("/api/chat", json={"message": message, "session_id": session, "lang": "fr"}).json()["reply"]


def test_chatbot_donne_le_prix_du_bot_pas_celui_de_l_affiche():
    client = TestClient(A.app)
    reponse = _dire(client, "Combien coûte un chatbot", "chatbot-1")
    assert aya_seed.PRICES["BOT_WHATSAPP"] in reponse, reponse
    assert "affiche" not in reponse.lower(), "un chatbot n'est pas une affiche"


def test_je_dis_un_chatbot_est_compris():
    client = TestClient(A.app)
    reponse = _dire(client, "Je dis un chatbot", "chatbot-2")
    assert aya_seed.PRICES["BOT_WHATSAPP"] in reponse, reponse
    assert "affiche" not in reponse.lower()


def test_chaque_service_garde_son_prix():
    client = TestClient(A.app)
    cas = {
        "combien coûte une affiche": ("AFFICHE", "affiche"),
        "combien coûte un logo": ("LOGO", "logo"),
    }
    for message, (cle, mot) in cas.items():
        reponse = _dire(client, message, f"prix-{cle}").lower()
        assert aya_seed.PRICES[cle].lower() in reponse, (message, reponse)
        assert mot in reponse, (message, reponse)


def test_un_service_ne_repond_jamais_pour_un_autre():
    """Le cœur du bug : la fiche affiche ne doit plus scorer sur « chatbot »."""
    index = seed_engine._get_index()["fr"]
    fiche_affiche = next(e for e in index if e["norm"] == "combien coute une affiche")
    score = seed_engine._score(
        seed_engine._norm("combien coute un chatbot"),
        seed_engine._words("combien coute un chatbot"),
        fiche_affiche,
    )
    assert score == 0.0, score


def test_les_jetons_de_conversation_sont_propres_a_chaque_navigateur():
    """Deux navigateurs = deux jetons différents, et aucune lecture croisée."""
    alice, bob = TestClient(A.app), TestClient(A.app)
    _dire(alice, "bonjour", "session-alice")
    _dire(bob, "bonjour", "session-bob")

    jeton_alice = alice.cookies.get("aya_owner")
    jeton_bob = bob.cookies.get("aya_owner")
    assert jeton_alice and jeton_bob, "chaque navigateur reçoit son jeton"
    assert len(jeton_alice) >= 20, "le jeton doit être long et imprévisible"
    assert jeton_alice != jeton_bob, "deux navigateurs ne partagent pas un jeton"

    # Alice lit bien sa conversation (le jeton a servi à la lier).
    historique_alice = alice.get("/api/history", params={"session_id": "session-alice"}).json()
    assert historique_alice.get("messages"), "Alice doit retrouver ses messages"

    # Bob ne voit rien de cette conversation, et ne peut pas l'effacer.
    # /api/history répond 200 vide (l'interface reste tolérante pour un nouveau
    # navigateur) mais aucun message ne fuit : c'est la donnée qui est protégée.
    fuite = bob.get("/api/history", params={"session_id": "session-alice"}).json()
    assert not fuite.get("messages"), f"aucune fuite attendue, reçu {fuite}"
    assert bob.post("/api/reset", json={"session_id": "session-alice"}).status_code == 403
