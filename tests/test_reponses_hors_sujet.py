"""Deux reponses hors sujet vues dans la video du 19 decembre."""
import rag_engine
from conversation import wellbeing_reply


def test_comment_va_ne_dit_pas_tu_repasses():
    """Le client qui arrive n'a pas « repasse » : la formule etait fausse."""
    for profil in ({}, {"service": "chatbot"}, {"name": "Karim"}):
        rep = wellbeing_reply("comment tu vas", profil, "fr")
        assert rep and "repasses" not in rep, rep


def test_comment_gerer_mon_business_ne_sort_pas_la_fiche_paiement():
    """« comment » captait la section « Comment payer » des tarifs."""
    resultats = rag_engine.search("Comment gérer mon business", "fr")
    textes = " ".join(str(h.get("text", "")) for h in resultats).casefold()
    assert "règlement se convient" not in textes, textes[:200]


def test_une_vraie_question_de_prix_donne_toujours_le_bon_tarif():
    """Le RAG n'est pas le chemin des prix : c'est la fiche. On teste le resultat."""
    from fastapi.testclient import TestClient
    import app as A

    rep = TestClient(A.app).post(
        "/api/chat", json={"message": "Combien coûte un logo ?", "session_id": "prix-t", "lang": "fr"}
    ).json()["reply"]
    assert "50" in rep, rep
