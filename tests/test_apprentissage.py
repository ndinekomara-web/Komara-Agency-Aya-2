"""Apprendre depuis l'admin : /apprends, Q/R, Q/A, JSON, CSV, PDF.

Deux exigences vérifiées ici :
- tout ce qui est appris est écrit en base locale ET dans Supabase ;
- rien n'est appris sans le code admin, et rien n'est inventé.
"""
import json
import zlib

import pytest
from fastapi.testclient import TestClient

import app as aya
import apprentissage
import chat_store
import supabase_log


# ------------------------------------------------------------------ lecture Q/R
def test_qr_sur_deux_lignes():
    fiches = apprentissage.fiches_depuis_commande(
        "/apprends\nQ: Quel est le délai pour un logo ?\nR: Un logo est livré en 24 heures."
    )
    assert fiches == [{"question": "Quel est le délai pour un logo ?",
                       "reponse": "Un logo est livré en 24 heures."}]


def test_commande_apprends_avec_texte_libre():
    fiches = apprentissage.fiches_depuis_commande(
        "/apprends Q: Acceptez-vous Orange Money ? R: Oui, Orange Money et MTN sont acceptés."
    )
    assert len(fiches) == 1
    assert "Orange Money" in fiches[0]["question"]
    assert fiches[0]["reponse"].startswith("Oui")


def test_q_slash_a_et_fleches():
    texte = "Q/A: Livrez-vous à Kankan ? => Oui, livraison à Kankan en 48 heures.\n" \
            "Quels horaires ? -> De 9h à 18h, du lundi au samedi."
    fiches = apprentissage.fiches_depuis_texte(texte)
    assert len(fiches) == 2
    assert "Kankan" in fiches[0]["question"]


def test_fiche_trop_courte_ignoree_et_doublon_ecarte():
    texte = "Q: ok\nR: oui\n\nQ: Comment payer ?\nR: Mobile Money, virement ou PayPal.\n" \
            "Q: Comment payer ?\nR: Mobile Money, virement ou PayPal."
    fiches = apprentissage.fiches_depuis_texte(texte)
    assert len(fiches) == 1
    assert fiches[0]["question"] == "Comment payer ?"


# ------------------------------------------------------------------ JSON
def test_json_liste_et_synonymes_de_cles():
    donnees = [
        {"question": "Faites-vous des sites ?", "answer": "Oui, sites vitrines et boutiques."},
        {"q": "Quel acompte ?", "r": "Un acompte de la moitié au départ."},
        {"titre": "Retouche photo", "contenu": "Retouche pro livrée en 24 heures."},
    ]
    fiches = apprentissage.fiches_depuis_json(donnees)
    assert len(fiches) == 3
    assert fiches[2]["question"] == "Retouche photo"


def test_json_enveloppe_et_objet_unique():
    assert apprentissage.fiches_depuis_json(
        {"fiches": [{"question": "Travaillez-vous le dimanche ?", "reponse": "Non, fermé le dimanche."}]}
    )[0]["reponse"].startswith("Non")
    assert apprentissage.fiches_depuis_json(
        {"question": "Quelle langue ?", "reponse": "Français, anglais et arabe."}
    )[0]["question"] == "Quelle langue ?"
    assert apprentissage.fiches_depuis_json({"autre": 1}) == []


# ------------------------------------------------------------------ CSV
def test_csv_avec_entete():
    donnees = "question,reponse\nLivraison à Labé ?,Oui en 72 heures.\nPaiement ?,Mobile Money.\n".encode()
    fiches = apprentissage.fiches_depuis_csv(donnees)
    assert [f["question"] for f in fiches] == ["Livraison à Labé ?", "Paiement ?"]


def test_csv_sans_entete_et_accents():
    donnees = "Question,Réponse\nGarantie ?,Deux révisions gratuites.\n".encode("utf-8")
    fiches = apprentissage.fiches_depuis_csv(donnees)
    assert fiches[0]["reponse"] == "Deux révisions gratuites."


# ------------------------------------------------------------------ PDF
def _pdf_avec_texte(texte: str) -> bytes:
    """Un PDF minimal, non compressé, avec un seul flux de texte."""
    flux = f"BT /F1 12 Tf 40 700 Td ({texte}) Tj ET".encode("latin-1")
    return (b"%PDF-1.4\n1 0 obj<</Type/Catalog>>endobj\n"
            b"2 0 obj<</Length " + str(len(flux)).encode() + b">>stream\n" + flux + b"\nendstream endobj\n"
            b"trailer<</Root 1 0 R>>\n%%EOF")


def test_pdf_texte_simple():
    pdf = _pdf_avec_texte("Q: Livrez-vous a Boffa ? R: Oui, en 48 heures.")
    assert "Boffa" in apprentissage.texte_depuis_pdf(pdf)
    fiches = apprentissage.fiches_depuis_pdf(pdf)
    assert fiches and "Boffa" in fiches[0]["question"]


def test_pdf_compresse_est_lu():
    flux = zlib.compress(b"BT (Q: Existe-t-il un pack ? R: Oui, le pack premium.) Tj ET")
    pdf = (b"%PDF-1.4\n2 0 obj<</Filter/FlateDecode>>stream\n" + flux + b"\nendstream endobj\n%%EOF")
    fiches = apprentissage.fiches_depuis_pdf(pdf)
    assert fiches and "pack" in fiches[0]["question"].lower()


def test_pdf_sans_texte_rend_vide():
    assert apprentissage.fiches_depuis_pdf(b"%PDF-1.4\n1 0 obj<</Type/Catalog>>endobj\n%%EOF") == []
    assert apprentissage.fiches_depuis_fichier("scan.pdf", b"%PDF-1.4\n%%EOF") == []


# ------------------------------------------------------------------ écriture double
def test_enregistrer_ecrit_en_local_et_dans_supabase(monkeypatch):
    local, distant = [], []

    def faux_add(lang, titre, contenu):
        local.append((lang, titre, contenu))
        return len(local)

    monkeypatch.setattr(chat_store, "add_knowledge", faux_add)
    monkeypatch.setattr(supabase_log, "enregistrer_connaissance",
                        lambda q, r, source="aya": distant.append((q, r, source)) or True)

    rapport = apprentissage.enregistrer(
        [{"question": "Livrez-vous à Siguiri ?", "reponse": "Oui, en 72 heures."}], "fr", "admin"
    )
    assert rapport["ajoutees"] == 1 and rapport["supabase"] == 1
    assert local[0][0] == "fr" and distant[0][2] == "admin"


def test_supabase_indisponible_ne_perd_pas_la_fiche(monkeypatch):
    monkeypatch.setattr(chat_store, "add_knowledge", lambda *a: 1)
    monkeypatch.setattr(supabase_log, "enregistrer_connaissance", lambda *a, **k: False)
    rapport = apprentissage.enregistrer([{"question": "Test question ?", "reponse": "Réponse valable."}])
    assert rapport["ajoutees"] == 1
    assert rapport["supabase"] == 0
    assert rapport["erreurs"] == ["supabase_indisponible_fiche_gardee_en_local"]


def test_erreur_locale_comptee(monkeypatch):
    def casse(*a):
        raise RuntimeError("base en lecture seule")

    monkeypatch.setattr(chat_store, "add_knowledge", casse)
    rapport = apprentissage.enregistrer([{"question": "Test question ?", "reponse": "Réponse valable."}])
    assert rapport["ajoutees"] == 0
    assert rapport["erreurs"] == ["base_locale_indisponible"]


# ------------------------------------------------------------------ endpoints
@pytest.fixture()
def client_admin(monkeypatch):
    monkeypatch.setattr(aya, "ADMIN_PIN", "4821")
    monkeypatch.setattr(aya, "APP_ACCESS_TOKEN", "")
    client = TestClient(aya.app)
    assert client.post("/api/admin/pin", json={"pin": "4821"}).status_code == 200
    return client


@pytest.fixture()
def sans_ecriture(monkeypatch):
    monkeypatch.setattr(chat_store, "add_knowledge", lambda *a: 1)
    monkeypatch.setattr(supabase_log, "enregistrer_connaissance", lambda *a, **k: True)
    monkeypatch.setattr(aya.rag_engine, "reload_knowledge_base", lambda: None)


def test_endpoint_refuse_sans_code_admin(monkeypatch):
    monkeypatch.setattr(aya, "ADMIN_PIN", "4821")
    monkeypatch.setattr(aya, "APP_ACCESS_TOKEN", "")
    assert TestClient(aya.app).post(
        "/api/admin/apprendre", json={"texte": "Q: Test ? R: Réponse valable."}
    ).status_code == 403


def test_endpoint_apprend_par_chat(client_admin, sans_ecriture):
    r = client_admin.post("/api/admin/apprendre", json={
        "texte": "/apprends\nQ: Livrez-vous à Mamou ?\nR: Oui, en 48 heures.",
    })
    assert r.status_code == 200, r.text
    corps = r.json()
    assert corps["ajoutees"] == 1 and corps["supabase"] == 1


def test_endpoint_sans_couple_renvoie_400(client_admin, sans_ecriture):
    r = client_admin.post("/api/admin/apprendre", json={"texte": "bonjour"})
    assert r.status_code == 400
    assert "Q:" in r.json()["detail"]


def test_endpoint_langue_refusee(client_admin, sans_ecriture):
    assert client_admin.post(
        "/api/admin/apprendre", json={"texte": "Q: Test ? R: Réponse.", "lang": "zz"}
    ).status_code == 400


def test_endpoint_fichier_json(client_admin, sans_ecriture):
    contenu = json.dumps([{"question": "Faites-vous des reels ?", "reponse": "Oui, montage inclus."}]).encode()
    r = client_admin.post("/api/admin/apprendre/fichier",
                          files={"file": ("savoir.json", contenu, "application/json")})
    assert r.status_code == 200, r.text
    assert r.json()["ajoutees"] == 1


def test_endpoint_fichier_csv(client_admin, sans_ecriture):
    contenu = "question,reponse\nLivraison ?,Oui partout en Guinée.\n".encode()
    r = client_admin.post("/api/admin/apprendre/fichier",
                          files={"file": ("savoir.csv", contenu, "text/csv")})
    assert r.status_code == 200, r.text
    assert r.json()["ajoutees"] == 1


def test_endpoint_fichier_pdf(client_admin, sans_ecriture):
    pdf = _pdf_avec_texte("Q: Livrez-vous a Kindia ? R: Oui, en 48 heures environ.")
    r = client_admin.post("/api/admin/apprendre/fichier",
                          files={"file": ("savoir.pdf", pdf, "application/pdf")})
    assert r.status_code == 200, r.text
    assert r.json()["ajoutees"] == 1


def test_endpoint_refuse_executable(client_admin, sans_ecriture):
    r = client_admin.post("/api/admin/apprendre/fichier",
                          files={"file": ("virus.exe", b"MZ....", "application/octet-stream")})
    assert r.status_code == 400


def test_endpoint_refuse_image(client_admin, sans_ecriture):
    r = client_admin.post("/api/admin/apprendre/fichier",
                          files={"file": ("photo.png", b"\x89PNG\r\n\x1a\n", "image/png")})
    assert r.status_code == 400
    assert "JSON" in r.json()["detail"]
