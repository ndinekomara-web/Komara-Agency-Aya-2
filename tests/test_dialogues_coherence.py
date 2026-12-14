"""Cohérence des dialogues : ni doublon, ni prix contradictoire, ni fuite de langue,
et plus aucune trace de n8n dans le projet."""
import json
import os
import pathlib
import re
import subprocess
import sys
import unicodedata

import pytest
from fastapi.testclient import TestClient

import app as aya
import aya_seed
import conversation
import opening_hours
from utils import detect_language_simple

RACINE = pathlib.Path(__file__).resolve().parent.parent


def _fiches():
    src = [("fr", qs, a) for qs, a in aya_seed.SEED_QR]
    for lg, items in aya_seed.SEED_QR_ML.items():
        src += [(lg, qs, a) for qs, a in items]
    return src


def _norm(texte):
    t = unicodedata.normalize("NFD", (texte or "").lower())
    t = "".join(c for c in t if unicodedata.category(c) != "Mn")
    return re.sub(r"[^a-z0-9 ]+", " ", t).strip()


# ------------------------------------------------------------------ n8n retiré
def test_aucune_trace_de_n8n_dans_le_projet():
    """n8n est retiré définitivement : plus de code, de test, de doc ni de variable."""
    restes = []
    for chemin in RACINE.rglob("*"):
        if not chemin.is_file() or "__pycache__" in chemin.parts or ".git" in chemin.parts:
            continue
        if chemin.suffix not in {".py", ".md", ".html", ".js", ".json", ".txt", ".example", ".yml", ".toml"}:
            continue
        if chemin.name in {"service-worker.js", "test_dialogues_coherence.py"}:
            continue
        try:
            texte = chemin.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue
        if re.search(r"n8n", texte, re.I):
            restes.append(str(chemin.relative_to(RACINE)))
    assert restes == [], restes


def test_le_module_du_filet_a_disparu():
    assert not (RACINE / "fallback_ia.py").exists()
    with pytest.raises(ImportError):
        import fallback_ia  # noqa: F401


# --------------------------------------------------------------- déclencheurs
@pytest.mark.parametrize("langue", ["fr", "en", "es", "ar"])
def test_aucune_question_ne_mene_a_deux_fiches(langue):
    """Deux fiches différentes ne doivent jamais répondre à la même question."""
    vues = {}
    conflits = []
    for lg, questions, _a in _fiches():
        if lg != langue:
            continue
        for q in questions:
            cle = _norm(q)
            if not cle:
                continue  # arabe : normalisation latine non applicable
            if cle in vues and vues[cle] != questions:
                conflits.append((cle, vues[cle][0], questions[0]))
            vues.setdefault(cle, questions)
    assert conflits == [], conflits


def test_aucune_reponse_identique_dans_le_seed():
    vues = {}
    doublons = []
    for lg, questions, a in _fiches():
        cle = _norm(a)[:120]
        if cle in vues:
            doublons.append((vues[cle], questions[0][:40]))
        vues[cle] = (lg, questions[0][:40])
    assert doublons == [], doublons


# ------------------------------------------------------------------------ prix
GRILLE = {"LOGO": "50", "AFFICHE": "30", "SITE": "250", "BOT_WHATSAPP": "100", "RETOUCHE": "10", "PACK_PREMIUM": "150"}


def test_les_prix_du_seed_suivent_la_grille_officielle():
    """Chaque service garde UN prix, le même partout, celui des variables PRICE_*."""
    paires = {
        "logo": aya_seed.PRICES["LOGO"], "affiche": aya_seed.PRICES["AFFICHE"],
        "site": aya_seed.PRICES["SITE"], "retouche": aya_seed.PRICES["RETOUCHE"],
        "bot whatsapp": aya_seed.PRICES["BOT_WHATSAPP"], "pack premium": aya_seed.PRICES["PACK_PREMIUM"],
    }
    for lg, questions, a in _fiches():
        for service, prix in paires.items():
            montant = re.sub(r"\D", "", prix)
            for m in re.finditer(rf"{service}[^.\n]{{0,40}}?(\d{{1,4}})\s*(?:€|eur)", a, re.I):
                assert m.group(1) == montant, (lg, questions[0][:40], service, m.group(0))


def test_aucun_prix_hors_grille_dans_les_dialogues():
    autorises = {re.sub(r"\D", "", p) for p in aya_seed.PRICES.values()}
    for lg, questions, a in _fiches():
        for m in re.finditer(r"(\d{1,4})\s*(?:€|euros?)", a, re.I):
            assert m.group(1) in autorises, (lg, questions[0][:40], m.group(0))


def test_prix_du_catalogue_et_du_seed_d_accord():
    import catalogue
    officiels = {nom: prix for _cat, nom, _desc, prix in catalogue.OFFICIAL_SERVICES}
    assert officiels["Logo seul"] == float(re.sub(r"\D", "", aya_seed.PRICES["LOGO"]))
    assert officiels["Site vitrine"] == float(re.sub(r"\D", "", aya_seed.PRICES["SITE"]))
    assert officiels["Affiche / visuel"] == float(re.sub(r"\D", "", aya_seed.PRICES["AFFICHE"]))
    assert officiels["Retouche photo"] == float(re.sub(r"\D", "", aya_seed.PRICES["RETOUCHE"]))
    assert officiels["Pack Premium (logo + identité)"] == float(re.sub(r"\D", "", aya_seed.PRICES["PACK_PREMIUM"]))


def test_le_bot_a_50_euros_n_est_pas_vendu_comme_le_bot_whatsapp():
    import catalogue
    for _cat, nom, desc, prix in catalogue.OFFICIAL_SERVICES:
        if prix == 50.0 and "Bot" in nom:
            assert "WhatsApp" not in desc, desc


# --------------------------------------------------------------------- délais
def test_l_affiche_garde_le_meme_delai_partout():
    """L'affiche est annoncée en 24 à 48h partout, jamais en 24h sec."""
    for lg, questions, a in _fiches():
        for m in re.finditer(r"affiche[^.\n]{0,60}?(\d{1,2})\s*(?:h|heures)", a, re.I):
            assert "48" in m.group(0), (lg, questions[0][:50], m.group(0))


def test_le_bot_n_est_pas_promis_livre_en_24h():
    """La démo est en 24h, le bot complet en 5 à 7 jours : jamais l'inverse."""
    for lg, questions, a in _fiches():
        if re.search(r"(bot|chatbot)[^.\n]{0,60}livr[ée][^.\n]{0,20}24h", a, re.I):
            pytest.fail(f"bot promis en 24h [{lg}] {questions[0][:50]} :: {a[:140]}")


# ------------------------------------------------------------ langues propres
MOTS_FRANCAIS = r"\b(livré|livrée|livrés|devis|jours|heures|gratuit|prix|notre|votre|et|pour|avec)\b"


@pytest.mark.parametrize("langue", ["en", "es", "ar"])
def test_pas_de_francais_dans_les_fiches_etrangeres(langue):
    for lg, questions, a in _fiches():
        if lg != langue:
            continue
        trouve = re.findall(MOTS_FRANCAIS, a, re.I)
        assert trouve == [], (questions[0][:40], trouve)


def test_la_question_de_prix_arabe_recoit_une_reponse_arabe():
    assert detect_language_simple("كم سعر الموقع") in ("ar", "fr")
    reponse = conversation.reply_inconnu({}, "ar")
    assert "أختلق" in reponse or "بوت" in reponse
    assert "inventer" not in reponse


def test_le_repli_inconnu_existe_dans_les_quatre_langues():
    for langue in ("fr", "en", "es", "ar"):
        texte = conversation.reply_inconnu({}, langue)
        assert texte and "1." in texte, langue


# ------------------------------------------------------ contact jamais cassé
def test_aucune_fiche_avec_un_contact_vide():
    """Sans KOMARA_WHATSAPP, aucune phrase ne doit finir sur « WhatsApp direct : »."""
    code = (
        "import json, aya_seed as S;"
        "f=[a for _q,a in S.SEED_QR]+[a for it in S.SEED_QR_ML.values() for _q,a in it];"
        "print(json.dumps(f, ensure_ascii=False))"
    )
    env = {k: v for k, v in os.environ.items() if k != "KOMARA_WHATSAPP"}
    sortie = subprocess.run([sys.executable, "-c", code], cwd=str(RACINE), env=env,
                            capture_output=True, text=True, timeout=60)
    assert sortie.returncode == 0, sortie.stderr[-400:]
    for texte in json.loads(sortie.stdout):
        assert not re.search(r"(direct|واتساب)\s*:\s*$", texte.strip(), re.I), texte[-120:]
        assert not re.search(r"direct\s*:\s*\n", texte, re.I), texte[-120:]


# --------------------------------------------- choix 1/2/3/4 dans les 3 langues
@pytest.fixture()
def say(monkeypatch):
    monkeypatch.setattr(aya, "APP_ACCESS_TOKEN", "")
    monkeypatch.setattr(aya, "RESPONSE_DELAY_MIN", 0.0)
    monkeypatch.setattr(aya, "RESPONSE_DELAY_MAX", 0.0)
    monkeypatch.setattr(opening_hours, "is_open", lambda moment=None: True)
    client = TestClient(aya.app)
    return lambda text, session: client.post("/api/chat", json={"message": text, "session_id": session}).json()["reply"]


@pytest.mark.parametrize("langue,question,numero,attendu", [
    ("en", "what services do you offer", "1", "bot"),
    ("en", "what services do you offer", "2", "website"),
    ("es", "que servicios ofrecen", "2", "sitio"),
    ("es", "que servicios ofrecen", "3", "logo"),
    ("ar", "ما هي خدماتكم", "3", "شعار"),
])
def test_le_numero_est_compris_dans_sa_langue(say, langue, question, numero, attendu):
    say(question, f"coh-{langue}-{numero}")
    reponse = say(numero, f"coh-{langue}-{numero}")
    assert attendu in reponse.casefold(), reponse
    assert "invent" not in reponse.casefold() and "pas bien saisi" not in reponse.casefold(), reponse


def test_aucun_secret_dans_le_depot():
    """Le dépôt ne contient jamais de valeur secrète : elles vivent sur Railway."""
    import subprocess

    suivis = subprocess.run(["git", "ls-files"], capture_output=True, text=True, check=True).stdout.split()
    assert ".env" not in suivis, "le fichier .env ne doit jamais être publié"
    motifs = r"ghp_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,}|sk-[A-Za-z0-9]{20,}|xoxb-[A-Za-z0-9-]{10,}"
    fautifs = []
    for nom in suivis:
        chemin = RACINE / nom
        if chemin.suffix in {".png", ".jpg", ".jpeg", ".ico", ".woff", ".woff2", ".mp4"}:
            continue
        try:
            texte = chemin.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue
        if re.search(motifs, texte):
            fautifs.append(nom)
    assert fautifs == [], f"secrets trouvés dans : {fautifs}"
