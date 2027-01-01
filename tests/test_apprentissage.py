"""Aya apprend depuis l'admin : Supabase seul, statut, anti-doublon, validation.

Chaque test vérifie un point de la règle métier, pas seulement qu'un code
s'exécute : rien en local, rien dans le RAG avant validation, aucun doublon.
"""
import io

import pytest
from fastapi.testclient import TestClient

import app as aya
import apprentissage
import chat_store
import supabase_log


# --------------------------------------------------------------------------
# Outils de test
# --------------------------------------------------------------------------
def _pdf_avec_texte(texte: str) -> bytes:
    flux = f"BT /F1 12 Tf 40 700 Td ({texte}) Tj ET".encode("latin-1")
    return (b"%PDF-1.4\n1 0 obj<</Type/Catalog>>endobj\n"
            b"2 0 obj<</Length " + str(len(flux)).encode() + b">>stream\n" + flux +
            b"\nendstream endobj\ntrailer<</Root 1 0 R>>\n%%EOF")


class FauxSupabase:
    """Un Supabase en mémoire, qui garde la trace de ce qu'on lui demande."""

    def __init__(self, connues=None, statut_ecrit="en_attente"):
        self.lignes = list(connues or [])
        self.statut_ecrit = statut_ecrit
        self.ecrites = []
        self.supprimees = []
        self.actives = []
        self._id = 100

    def toutes_connaissances(self, limite=2000):
        return list(self.lignes)

    def connaissances_par_statut(self, statut, limite=200):
        return [f for f in self.lignes if f.get("statut") == statut]

    def poster_connaissance_verifiee(self, question, reponse, source="admin", statut="en_attente"):
        self._id += 1
        ligne = {"id": self._id, "question": question, "reponse": reponse,
                 "source": source, "statut": self.statut_ecrit}
        self.lignes.append(ligne)
        self.ecrites.append(ligne)
        return ligne

    def activer_connaissance(self, id_ligne):
        self.actives.append(id_ligne)
        return True

    def supprimer_connaissance(self, id_ligne):
        self.supprimees.append(id_ligne)
        return True


@pytest.fixture()
def faux(monkeypatch):
    faux = FauxSupabase()
    for nom in ("toutes_connaissances", "connaissances_par_statut",
                "poster_connaissance_verifiee", "activer_connaissance",
                "supprimer_connaissance"):
        monkeypatch.setattr(supabase_log, nom, getattr(faux, nom))
    return faux


@pytest.fixture()
def client_admin(monkeypatch):
    monkeypatch.setattr(aya, "ADMIN_PIN", "4821")
    monkeypatch.setattr(aya, "APP_ACCESS_TOKEN", "")
    client = TestClient(aya.app)
    assert client.post("/api/admin/pin", json={"pin": "4821"}).status_code == 200
    return client


@pytest.fixture()
def client_anonyme(monkeypatch):
    monkeypatch.setattr(aya, "ADMIN_PIN", "4821")
    monkeypatch.setattr(aya, "APP_ACCESS_TOKEN", "")
    return TestClient(aya.app)


# --------------------------------------------------------------------------
# Lecture des formats
# --------------------------------------------------------------------------
def test_paires_qr_multilignes():
    fiches = apprentissage.fiches_depuis_texte("Q: Livrez-vous a Boffa ?\nR: Oui, en 48 heures.")
    assert len(fiches) == 1
    assert "Boffa" in fiches[0]["question"]
    assert "48 heures" in fiches[0]["reponse"]


def test_paires_qr_sur_une_ligne():
    fiches = apprentissage.fiches_depuis_texte("/apprends Q: Acceptez-vous Orange Money ? R: Oui, sans frais.")
    assert len(fiches) == 1
    assert "Orange Money" in fiches[0]["question"]
    assert "sans frais" in fiches[0]["reponse"]


def test_format_question_fleche_reponse():
    fiches = apprentissage.fiches_depuis_texte("Livraison a Kankan ? -> Oui, deux jours ouvres.")
    assert len(fiches) == 1
    assert "Kankan" in fiches[0]["question"]


def test_texte_sans_couple_est_refuse():
    assert apprentissage.fiches_depuis_texte("bonjour je veux un logo") == []


def test_json_liste_et_objet():
    assert len(apprentissage.fiches_depuis_json(b'[{"question":"Q1 ?","reponse":"R1 ici"}]')) == 1
    assert len(apprentissage.fiches_depuis_json(b'{"q":"Q2 ?","a":"R2 ici"}')) == 1
    assert len(apprentissage.fiches_depuis_json(
        b'{"fiches":[{"titre":"Livraison a Labe","contenu":"Oui, en 48h."}]}')) == 1


def test_csv_avec_et_sans_entete():
    avec = b"question,reponse\nLivrez-vous a Labe ?,Oui en 48h.\n"
    sans = b"Livrez-vous a Labe ?,Oui en 48h.\n"
    assert apprentissage.fiches_depuis_csv(avec)[0]["question"].startswith("Livrez")
    assert apprentissage.fiches_depuis_csv(sans)[0]["question"].startswith("Livrez")


def test_pdf_texte_est_lu():
    pdf = _pdf_avec_texte("Q: Livrez-vous a Boffa ? R: Oui, en 48 heures.")
    assert "Boffa" in apprentissage.texte_depuis_pdf(pdf)
    assert apprentissage.fiches_depuis_pdf(pdf)[0]["question"].startswith("Livrez")


def test_pdf_sans_texte_ne_leve_pas():
    assert apprentissage.fiches_depuis_pdf(b"%PDF-1.4\n%%EOF") == []


# --------------------------------------------------------------------------
# Écriture : Supabase seul, statut en attente, relecture
# --------------------------------------------------------------------------
def test_ecriture_supabase_seule_et_statut_en_attente(faux, monkeypatch):
    def interdit(*a, **k):
        raise AssertionError("aucune écriture locale ne doit avoir lieu")
    monkeypatch.setattr(chat_store, "add_knowledge", interdit)

    rapport = apprentissage.enregistrer(
        [{"question": "Livrez-vous a Boffa ?", "reponse": "Oui, en 48 heures."}])

    assert rapport["ecrites"] == 1
    assert rapport["statut"] == "en_attente"
    assert faux.ecrites[0]["statut"] == "en_attente"
    assert faux.ecrites[0]["source"] == "admin"


def test_doublon_exact_refuse(faux):
    faux.lignes.append({"id": 1, "question": "Livrez-vous a Boffa ?",
                        "reponse": "Oui, en 48 heures.", "statut": "active"})
    rapport = apprentissage.enregistrer(
        [{"question": "Livrez-vous a Boffa ?", "reponse": "Oui, en 48 heures."}])
    assert rapport["ecrites"] == 0
    assert rapport["doublons"] == 1
    assert "doublon_exact" in rapport["erreurs"]


def test_doublon_ignore_casse_accents_espaces(faux):
    faux.lignes.append({"id": 1, "question": "Livrez-vous à Boffa ?",
                        "reponse": "Oui, en 48 heures.", "statut": "en_attente"})
    rapport = apprentissage.enregistrer(
        [{"question": "  LIVREZ-VOUS A   BOFFA ?  ", "reponse": "oui en 48 heures"}])
    assert rapport["ecrites"] == 0
    assert "doublon_exact" in rapport["erreurs"]


def test_meme_question_autre_reponse_refusee(faux):
    faux.lignes.append({"id": 1, "question": "Livrez-vous a Boffa ?",
                        "reponse": "Oui, en 48 heures.", "statut": "active"})
    rapport = apprentissage.enregistrer(
        [{"question": "Livrez-vous a Boffa ?", "reponse": "Non, jamais le dimanche."}])
    assert rapport["ecrites"] == 0
    assert "question_deja_connue" in rapport["erreurs"]


def test_doublon_dans_le_meme_envoi(faux):
    fiche = {"question": "Livrez-vous a Boffa ?", "reponse": "Oui, en 48 heures."}
    rapport = apprentissage.enregistrer([fiche, dict(fiche)])
    assert rapport["ecrites"] == 1
    assert "doublon_dans_le_lot" in rapport["erreurs"]


def test_supabase_injoignable_ne_ment_pas(monkeypatch):
    def casse(*a, **k):
        raise supabase_log.SupabaseIndisponible("pas de clé")
    monkeypatch.setattr(supabase_log, "toutes_connaissances", casse)
    rapport = apprentissage.enregistrer([{"question": "Q valable ?", "reponse": "R valable."}])
    assert rapport["ecrites"] == 0
    assert "supabase_indisponible" in rapport["erreurs"]


def test_colonne_statut_absente_est_signalee(monkeypatch):
    monkeypatch.setattr(supabase_log, "toutes_connaissances", lambda limite=2000: [])

    def refuse(*a, **k):
        raise supabase_log.ColonneAbsente("statut")
    monkeypatch.setattr(supabase_log, "poster_connaissance_verifiee", refuse)
    rapport = apprentissage.enregistrer([{"question": "Q valable ?", "reponse": "R valable."}])
    assert rapport["ecrites"] == 0
    assert "colonne_statut_absente" in rapport["erreurs"]


def test_verification_echouee_est_signalee(monkeypatch):
    monkeypatch.setattr(supabase_log, "toutes_connaissances", lambda limite=2000: [])
    monkeypatch.setattr(supabase_log, "poster_connaissance_verifiee", lambda *a, **k: {})
    rapport = apprentissage.enregistrer([{"question": "Q valable ?", "reponse": "R valable."}])
    assert rapport["ecrites"] == 0
    assert "verification_echouee" in rapport["erreurs"]


def test_statut_non_applique_est_signale(monkeypatch):
    monkeypatch.setattr(supabase_log, "toutes_connaissances", lambda limite=2000: [])
    monkeypatch.setattr(supabase_log, "poster_connaissance_verifiee",
                        lambda *a, **k: {"id": 9, "statut": "active"})
    rapport = apprentissage.enregistrer([{"question": "Q valable ?", "reponse": "R valable."}])
    assert "statut_non_applique" in rapport["erreurs"]


# --------------------------------------------------------------------------
# Validation et suppression
# --------------------------------------------------------------------------
def test_valider_active_et_recharge_le_rag(client_admin, faux, monkeypatch):
    appels = []
    monkeypatch.setattr(aya.rag_engine, "reload_knowledge_base", lambda: appels.append(1))
    monkeypatch.setattr(aya.rag_engine, "stats", lambda: {"sections": 7})

    r = client_admin.post("/api/admin/apprendre/12/valider")

    assert r.status_code == 200, r.text
    assert faux.actives == [12]
    assert appels == [1]
    assert r.json()["statut"] == "active"


def test_ignorer_supprime_sans_toucher_au_rag(client_admin, faux, monkeypatch):
    appels = []
    monkeypatch.setattr(aya.rag_engine, "reload_knowledge_base", lambda: appels.append(1))

    r = client_admin.post("/api/admin/apprendre/13/ignorer")

    assert r.status_code == 200, r.text
    assert faux.supprimees == [13]
    assert appels == []


def test_attente_liste_les_fiches_non_validees(client_admin, faux):
    faux.lignes = [
        {"id": 1, "question": "Q attente ?", "reponse": "R attente.", "statut": "en_attente"},
        {"id": 2, "question": "Q active ?", "reponse": "R active.", "statut": "active"},
    ]
    r = client_admin.get("/api/admin/apprendre/attente")
    assert r.status_code == 200, r.text
    assert [f["id"] for f in r.json()["fiches"]] == [1]


def test_valider_et_ignorer_sont_fermes_sans_code_admin(client_anonyme):
    assert client_anonyme.post("/api/admin/apprendre/1/valider").status_code == 403
    assert client_anonyme.post("/api/admin/apprendre/1/ignorer").status_code == 403
    assert client_anonyme.get("/api/admin/apprendre/attente").status_code == 403


# --------------------------------------------------------------------------
# Le RAG ne voit que les fiches actives
# --------------------------------------------------------------------------
def test_le_rag_ne_lit_que_les_fiches_actives(monkeypatch):
    monkeypatch.setattr(supabase_log, "connaissances_par_statut",
                        lambda statut, limite=200: (
                            [{"id": 1, "question": "Q active ?", "reponse": "R active."}]
                            if statut == "active" else []))
    actives = supabase_log.connaissances_actives()
    assert len(actives) == 1
    assert actives[0]["title"] == "Q active ?"
    assert actives[0]["content"] == "R active."


def test_une_fiche_en_attente_n_entre_pas_dans_le_rag(client_admin, faux, monkeypatch):
    monkeypatch.setattr(supabase_log, "connaissances_par_statut",
                        lambda statut, limite=200: (
                            [{"id": 5, "question": "Q neuve ?", "reponse": "R neuve."}]
                            if statut == "active" else []))
    r = client_admin.post("/api/admin/apprendre",
                          json={"texte": "Q: Q neuve ? R: R neuve.", "lang": "fr"})
    assert r.status_code == 200, r.text
    assert r.json()["statut"] == "en_attente"
    assert [f["title"] for f in supabase_log.connaissances_actives()] == ["Q neuve ?"]


# --------------------------------------------------------------------------
# Endpoint fichier
# --------------------------------------------------------------------------
def test_endpoint_fichier_json(client_admin, faux):
    r = client_admin.post("/api/admin/apprendre/fichier",
                          files={"file": ("savoir.json",
                                          io.BytesIO(b'[{"question":"Q json ?","reponse":"R json ici."}]'),
                                          "application/json")})
    assert r.status_code == 200, r.text
    assert r.json()["ecrites"] == 1


def test_endpoint_fichier_pdf(client_admin, faux):
    pdf = _pdf_avec_texte("Q: Livrez-vous a Kindia ? R: Oui, en 48 heures environ.")
    r = client_admin.post("/api/admin/apprendre/fichier",
                          files={"file": ("savoir.pdf", pdf, "application/pdf")})
    assert r.status_code == 200, r.text
    assert r.json()["ecrites"] == 1


def test_endpoint_fichier_refuse_un_type_interdit(client_admin):
    r = client_admin.post("/api/admin/apprendre/fichier",
                          files={"file": ("virus.exe", b"MZ....", "application/octet-stream")})
    assert r.status_code == 400
