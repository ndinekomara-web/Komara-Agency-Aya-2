"""Non-regression : audit en direct du 17 decembre (teste comme un client).

Defauts constates en ligne et corriges ici :
- « Ta commande est enregistree » alors qu'aucune commande n'existe
- « Ok merci beaucoup » repondait par un prix et une demande de numero
- « Vous etes bases ou ? » et « votre site web » : aucune reponse utile
- « Il faut combien de temps ? » repondait le prix au lieu du delai
- « bonjr » n'etait pas reconnu comme une salutation
- « c combsen » n'etait pas compris
- « 50 % au demarrage » annonce alors que le paiement en ligne est suspendu
"""
import pytest
from fastapi.testclient import TestClient

import app as aya
import client_memory
import conversation
import sales_guard

client = TestClient(aya.app)


def _repond(message, session):
    r = client.post("/api/chat", json={"message": message, "session_id": session, "lang": "fr"})
    assert r.status_code == 200, r.text
    return r.json()["reply"]


def test_aucune_commande_fantome():
    """Le client n'a rien commande : on ne lui dit pas que sa commande est enregistree."""
    texte = sales_guard.payment_reply({})
    assert "commande" not in texte.lower()
    assert "rien n'est engagé" in texte.lower()


def test_remerciement_ferme_la_conversation():
    for phrase in ("Ok merci beaucoup", "merci bcp", "ok merci", "merci beaucoup"):
        rep = _repond(phrase, f"merci-{phrase}")
        assert "Avec plaisir" in rep, (phrase, rep)
        assert "€" not in rep, "un prix ne doit pas suivre un remerciement"


def test_remerciement_avec_une_vraie_question_n_est_pas_un_adieu():
    rep = _repond("merci, et pour un logo c'est combien ?", "merci-question")
    assert "50" in rep


def test_adresse_de_l_agence():
    for phrase in ("Vous êtes basés où ?", "C'est quoi votre adresse ?"):
        rep = _repond(phrase, f"adresse-{phrase}")
        assert "guinéenne" in rep and "Maroc" in rep, (phrase, rep)
        assert "inventer" not in rep.lower()


def test_site_officiel_donne():
    rep = _repond("Quel est votre site web ?", "site-officiel")
    assert "komaraagency.github.io" in rep


def test_parler_du_site_de_l_agence_ne_cree_pas_un_projet():
    profil = client_memory.learn("x-sitepro", "Quel est votre site web ?", {})
    assert profil.get("service", "") != "site"
    profil2 = client_memory.learn("x-sitepro2", "je veux un site web", {})
    assert profil2.get("service") == "site"


def test_delai_repond_le_delai_pas_le_prix():
    rep = _repond("Il faut combien de temps ?", "delai-1")
    assert "24h" in rep and "7 jours" in rep, rep
    assert "100 €" not in rep, "une question de delai ne doit pas etre repondue par le prix"


def test_salutation_mal_ecrite_est_une_salutation():
    for phrase in ("bonjr", "bjr", "slt"):
        assert conversation.is_greeting_only(phrase), phrase
    rep = _repond("bonjr", "salut-faute")
    assert "inventer" not in rep.lower(), rep


def test_faute_sms_sur_combien_comprise():
    rep = _repond("c combsen ?", "sms-combien")
    assert "50" in rep and "250" in rep, rep


def test_jamais_de_paiement_annonce_si_suspendu(monkeypatch):
    monkeypatch.setenv("PAYMENT_ENABLED", "0")
    assert conversation._paiement_ouvert() is False
    rep = _repond("Je veux un bot WhatsApp pour ma boutique", "paiement-1")
    assert "50 %" not in rep and "50%" not in rep, rep


def test_lien_de_devis_absolu():
    """Un chemin relatif est inutilisable dans WhatsApp : le lien doit etre complet."""
    import message_router

    lien = message_router._base_publique()
    assert lien.startswith("https://"), lien


def test_objection_non_recopiee():
    rep = _repond("C'est trop cher", "objection-1")
    assert not rep.lower().startswith("très bien 👌 c'est trop cher"), rep


def test_question_sur_l_agence_pendant_un_projet():
    """« Vous etes bases ou ? » ne doit pas etre avale par le tunnel en cours."""
    sid = "agence-en-cours"
    _repond("Je veux un bot WhatsApp pour ma boutique", sid)
    rep = _repond("Vous êtes basés où ?", sid)
    assert "guinéenne" in rep and "Maroc" in rep, rep
    rep2 = _repond("Quel est votre site web ?", sid)
    assert "komaraagency.github.io" in rep2, rep2


def test_menu_devis_aligné_sur_le_catalogue():
    import logical_steps

    texte = logical_steps.start_devis_flow(999001, "fr")
    assert "Site web" in texte and "Accompagnement digital" not in texte


def test_devis_pdf_coherent():
    """Le devis doit afficher un libelle lisible, le budget reel, et pas de 50/50 si suspendu."""
    import invoices

    pdf = invoices.build_quote_pdf("AYA-00009", "chatbot", "30000")
    assert b"Bot WhatsApp" in pdf
    assert b"30000" in pdf
    assert b"50 %" not in pdf
    assert b"Reglement direct" in pdf
