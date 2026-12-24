"""Retours de Ndine du 19 decembre : abandon du sujet et visibilite de l'API externe."""
import conversation


def test_abandon_avec_sujet():
    """« Oublie le bot » n'etait pas reconnu : le bot repondait encore du bot."""
    for phrase in ("Oublie le bot", "oublie ça", "laisse tomber le site", "Oublie"):
        assert conversation.is_abandon(phrase), phrase


def test_abandon_ne_capture_pas_une_question():
    assert not conversation.is_abandon("oublie pas de me dire le prix du logo")
    assert not conversation.is_abandon("combien coûte un logo")


def test_abandon_efface_le_sujet():
    profil = {"service": "chatbot", "usage": "vendre", "last_topic": "bot"}
    conversation.reply_abandon(profil)
    assert "service" not in profil and "usage" not in profil


def test_health_dit_si_l_api_externe_est_configuree():
    from fastapi.testclient import TestClient
    import app as A

    # le détail LLM n'est plus public : il faut le code admin
    public = TestClient(A.app).get("/api/health").json()
    assert "llm" not in public
    client = TestClient(A.app)
    A.ADMIN_PIN = "8642"
    client.post("/api/admin/pin", json={"pin": "8642"})
    etat = client.get("/api/health").json()
    assert "llm" in etat and isinstance(etat["llm"]["configure"], bool)
