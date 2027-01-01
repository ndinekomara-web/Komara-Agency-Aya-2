"""Apprendre depuis l'admin : /apprends, JSON, CSV, PDF, Q/R, Q/A.

Une seule règle de maison : ce qu'Aya apprend est écrit **deux fois**.
1. dans `knowledge_entries` (base locale), que le RAG relit aussitôt ;
2. dans Supabase (`supabase_log.enregistrer_connaissance`), pour la trace.

Aucune invention : on ne garde que ce que l'admin fournit explicitement.
Les couples vides, trop courts ou en double sont écartés et comptés.
"""
from __future__ import annotations

import csv
import io
import json
import unicodedata
import logging
import re
import zlib
from typing import Any

import supabase_log

logger = logging.getLogger("komara.apprentissage")

MAX_FICHES = 500          # un envoi ne peut pas noyer la base
LONG_TITRE = 120
LONG_CONTENU = 4000
LONG_QUESTION = 300
LONG_REPONSE = 4000

# « Q: », « Question = », « Demande: » ... et « R: », « Réponse », « A: », « Answer: »
# Quantificateurs bornés : l'entrée vient de l'admin mais CodeQL a raison,
# une ligne de 200 000 caractères ne doit pas pouvoir figer le serveur.
_MOTIF_QUESTION = re.compile(
    r"^(?:q(?:uestion)?|demande|intitul[ée]|titre|question\s{0,2}/\s{0,2}r[ée]ponse)\s{0,3}[:=\-]\s{0,3}(.{1,300})$",
    re.I,
)
_MOTIF_REPONSE = re.compile(
    r"^(?:r(?:[ée]ponse)?|a(?:nswer)?|contenu|r\s{0,2}/\s{0,2}a|r\s{0,2}/\s{0,2}r)\s{0,3}[:=\-]\s{0,3}(.{1,4000})$",
    re.I,
)
# « question -> réponse », « question => réponse », « question = réponse »
_MOTIF_QR_MEME_LIGNE = re.compile(
    r"^(?:q(?:uestion)?|demande|intitul[ée]|titre)\s{0,3}[:=\-]\s{0,3}(.{1,300}?)\s{1,4}"
    r"(?:r(?:[ée]ponse)?|a(?:nswer)?|contenu)\s{0,3}[:=\-]\s{0,3}(.{1,4000})$",
    re.I,
)
_MOTIF_FLECHE = re.compile(r"^(.{3,300}?)\s{0,4}(?:->|=>|\|)\s{0,4}(.{3,4000})$")
_MOTIF_EGAL = re.compile(r"^(.{3,300}?)\s{1,2}=\s{1,2}(.{3,4000})$")


def _propre(valeur: Any) -> str:
    return re.sub(r"\s+", " ", str(valeur or "")).strip()


def _fiche(question: str, reponse: str) -> dict[str, str] | None:
    """Une fiche valide, ou None si elle n'apprend rien."""
    q = _propre(question)[:LONG_QUESTION]
    r = _propre(reponse)[:LONG_REPONSE]
    if len(q) < 3 or len(r) < 5:
        return None
    return {"question": q, "reponse": r}


def _dedoublonner(fiches: list[dict[str, str]]) -> list[dict[str, str]]:
    vues, sortie = set(), []
    for f in fiches:
        cle = (f["question"].lower(), f["reponse"].lower())
        if cle in vues:
            continue
        vues.add(cle)
        sortie.append(f)
    return sortie


# --------------------------------------------------------------------------- texte
def fiches_depuis_texte(texte: str) -> list[dict[str, str]]:
    """Couples Q/R d'un texte libre.

    Accepte « Q: ... » puis « R: ... » sur deux lignes, la même paire sur une
    ligne (« Q: ... R: ... »), et les formes « question -> réponse ».
    Sans marqueur, un bloc de deux lignes ou plus devient une fiche
    (première ligne = question, le reste = réponse).
    """
    brut = str(texte or "")
    # « /apprends » est une commande : on l'enlève avant de lire les paires.
    brut = re.sub(r"^\s*/apprends\b[\s:]*", "", brut, flags=re.I)
    lignes = [l.strip() for l in brut.splitlines()]
    fiches: list[dict[str, str]] = []
    question = ""
    bloc: list[str] = []

    def vider_bloc() -> None:
        nonlocal bloc
        if len(bloc) >= 2:
            f = _fiche(bloc[0], " ".join(bloc[1:]))
            if f:
                fiches.append(f)
        bloc = []

    for ligne in lignes:
        if not ligne:
            vider_bloc()
            continue
        m_deux = _MOTIF_QR_MEME_LIGNE.match(ligne)   # « Q: ... R: ... » sur une seule ligne
        if m_deux:
            vider_bloc()
            f = _fiche(m_deux.group(1), m_deux.group(2))
            if f:
                fiches.append(f)
            question = ""
            continue
        m_q = _MOTIF_QUESTION.match(ligne)
        m_r = _MOTIF_REPONSE.match(ligne)
        if m_q:
            vider_bloc()
            question = m_q.group(1).strip()
            continue
        if m_r:
            if question:
                f = _fiche(question, m_r.group(1))
                if f:
                    fiches.append(f)
                question = ""
            continue
        m_fleche = _MOTIF_FLECHE.match(ligne) or _MOTIF_EGAL.match(ligne)
        if m_fleche:
            vider_bloc()
            f = _fiche(m_fleche.group(1), m_fleche.group(2))
            if f:
                fiches.append(f)
            continue
        if question:                          # réponse écrite à la ligne suivante
            f = _fiche(question, ligne)
            if f:
                fiches.append(f)
            question = ""
            continue
        bloc.append(ligne)
    vider_bloc()
    if question:                              # question restée seule : on l'ignore
        pass
    return _dedoublonner(fiches)[:MAX_FICHES]


def fiches_depuis_commande(texte: str) -> list[dict[str, str]]:
    """La commande /apprends, avec ou sans question/réponse étiquetées."""
    corps = re.sub(r"^\s*/apprends?\b", "", str(texte or ""), flags=re.I).strip()
    return fiches_depuis_texte(corps)


# --------------------------------------------------------------------------- JSON
def _fiche_depuis_objet(objet: Any) -> dict[str, str] | None:
    if not isinstance(objet, dict):
        return None
    question = ""
    reponse = ""
    for cle, valeur in objet.items():
        nom = str(cle).strip().lower()
        if not question and nom in ("question", "q", "demande", "intitule", "intitulé", "titre", "title", "prompt"):
            question = valeur
        elif not reponse and nom in ("reponse", "réponse", "answer", "a", "r", "contenu", "content", "text", "texte"):
            reponse = valeur
    if question and reponse:
        return _fiche(question, reponse)
    return None


def fiches_depuis_json(donnees: Any) -> list[dict[str, str]]:
    """Liste d'objets, objet unique, ou objet qui contient la liste."""
    if isinstance(donnees, (bytes, bytearray)):
        donnees = json.loads(bytes(donnees).decode("utf-8-sig", "ignore") or "null")
    elif isinstance(donnees, str):
        donnees = json.loads(donnees)
    if isinstance(donnees, list):
        fiches = [f for f in (_fiche_depuis_objet(o) for o in donnees) if f]
        return _dedoublonner(fiches)[:MAX_FICHES]
    if isinstance(donnees, dict):
        for cle in ("fiches", "entries", "connaissances", "items", "data", "questions", "kb"):
            if cle in donnees:
                trouvees = fiches_depuis_json(donnees[cle])
                if trouvees:
                    return trouvees
        seule = _fiche_depuis_objet(donnees)
        return [seule] if seule else []
    return []


# --------------------------------------------------------------------------- CSV
def _texte_lisible(donnees: bytes) -> str:
    for encodage in ("utf-8-sig", "utf-8", "latin-1"):
        try:
            return donnees.decode(encodage)
        except UnicodeDecodeError:
            continue
    return donnees.decode("utf-8", "ignore")


def _colonne(entete: list[str], noms: tuple[str, ...]) -> int | None:
    for i, cellule in enumerate(entete):
        if cellule in noms:
            return i
    return None


def fiches_depuis_csv(donnees: bytes) -> list[dict[str, str]]:
    """CSV à deux colonnes : question/réponse, ou la première et la deuxième."""
    lignes = [l for l in csv.reader(io.StringIO(_texte_lisible(donnees))) if any((c or "").strip() for c in l)]
    if not lignes:
        return []
    entete = [_propre(c).lower() for c in lignes[0]]
    idx_q = _colonne(entete, ("question", "q", "demande", "titre", "title", "intitule", "intitulé"))
    idx_r = _colonne(entete, ("reponse", "réponse", "answer", "a", "r", "contenu", "content", "texte"))
    if idx_q is not None and idx_r is not None and idx_q != idx_r:
        corps = lignes[1:]
    else:
        idx_q, idx_r, corps = 0, 1, lignes
    fiches = []
    for ligne in corps:
        if max(idx_q, idx_r) >= len(ligne):
            continue
        f = _fiche(ligne[idx_q], ligne[idx_r])
        if f:
            fiches.append(f)
    return _dedoublonner(fiches)[:MAX_FICHES]


# --------------------------------------------------------------------------- PDF
def _echapper_pdf(brut: str) -> str:
    sortie, i = [], 0
    while i < len(brut):
        c = brut[i]
        if c == "\\" and i + 1 < len(brut):
            suivant = brut[i+1]
            if suivant in "()\\":
                sortie.append(suivant); i += 2; continue
            if suivant == "n":
                sortie.append("\n"); i += 2; continue
            if suivant == "r":
                sortie.append(" "); i += 2; continue
            if suivant == "t":
                sortie.append(" "); i += 2; continue
            octal = re.match(r"[0-7]{1,3}", brut[i+1:])
            if octal:
                sortie.append(chr(int(octal.group(0), 8))); i += 1 + len(octal.group(0)); continue
            i += 2; continue
        sortie.append(c); i += 1
    return "".join(sortie)


def _texte_du_flux(contenu: bytes) -> str:
    texte = contenu.decode("latin-1", "ignore")
    sortie: list[str] = []
    for m in re.finditer(r"\((?:[^()\\]|\\.)*\)|<[0-9A-Fa-f\s]{4,}>|T\*|Td|TD|ET", texte):
        jeton = m.group(0)
        if jeton.startswith("("):
            sortie.append(_echapper_pdf(jeton[1:-1]))
        elif jeton.startswith("<"):
            hexa = re.sub(r"\s", "", jeton[1:-1])
            if len(hexa) % 2:
                hexa += "0"
            try:
                sortie.append(bytes.fromhex(hexa).decode("latin-1", "ignore"))
            except ValueError:
                # Chaîne hexadécimale invalide dans le PDF : on l'ignore, le reste
                # du flux est quand même lu.
                logger.debug("Chaîne hexadécimale PDF ignorée")
        else:
            sortie.append("\n")
    return re.sub(r"\n{2,}", "\n", "".join(sortie)).strip()


def texte_depuis_pdf(donnees: bytes) -> str:
    """Texte d'un PDF simple, sans dépendance externe.

    Limite connue : un PDF scanné (image) ne contient pas de texte, il ressort
    vide. C'est dit à l'admin au lieu de faire semblant.
    """
    if not donnees.startswith(b"%PDF"):
        return ""
    morceaux: list[str] = []
    for flux in re.finditer(rb"stream\r?\n?(.*?)endstream", donnees, re.S):
        brut = flux.group(1).strip(b"\r\n")
        contenu = brut
        if brut[:1] == b"\x78":              # flux compressé zlib
            try:
                contenu = zlib.decompress(brut)
            except zlib.error:
                continue
        if b"Tj" not in contenu and b"TJ" not in contenu:
            continue
        extrait = _texte_du_flux(contenu)
        if extrait:
            morceaux.append(extrait)
    return "\n".join(morceaux).strip()


def fiches_depuis_pdf(donnees: bytes) -> list[dict[str, str]]:
    """Couples Q/R s'il y en a, sinon un paragraphe = une fiche."""
    texte = texte_depuis_pdf(donnees)
    if not texte:
        return []
    fiches = fiches_depuis_texte(texte)
    if fiches:
        return fiches
    fiches = []
    for bloc in re.split(r"\n\s*\n", texte):
        lignes = [l for l in (x.strip() for x in bloc.splitlines()) if l]
        if len(lignes) < 2:
            continue
        f = _fiche(lignes[0], " ".join(lignes[1:]))
        if f:
            fiches.append(f)
    return _dedoublonner(fiches)[:MAX_FICHES]


# --------------------------------------------------------------------------- aiguillage
def fiches_depuis_fichier(nom: str, donnees: bytes) -> list[dict[str, str]]:
    """Choisit le lecteur d'après le contenu réel, pas seulement le nom."""
    nom = (nom or "").lower()
    if donnees.startswith(b"%PDF") or nom.endswith(".pdf"):
        return fiches_depuis_pdf(donnees)
    if nom.endswith(".json") or donnees.lstrip()[:1] in (b"[", b"{"):
        try:
            return fiches_depuis_json(json.loads(_texte_lisible(donnees)))
        except json.JSONDecodeError:
            return []
    if nom.endswith(".csv") or b"," in donnees[:200]:
        return fiches_depuis_csv(donnees)
    return fiches_depuis_texte(_texte_lisible(donnees))


# --------------------------------------------------------------------------- écriture
def normaliser(texte: str) -> str:
    """Forme comparable : casse, accents, ponctuation et espaces ignorés."""
    brut = unicodedata.normalize("NFKD", str(texte or ""))
    sans_accent = "".join(c for c in brut if not unicodedata.combining(c))
    minuscule = sans_accent.lower()
    lettres = re.sub(r"[^a-z0-9 ]+", " ", minuscule)
    return " ".join(lettres.split())


def _doublon(question: str, reponse: str, connues: set[tuple[str, str]],
             questions: set[str]) -> str:
    """Rend le motif du refus, ou une chaîne vide si la fiche est nouvelle."""
    q, r = normaliser(question), normaliser(reponse)
    if (q, r) in connues:
        return "doublon_exact"
    if q in questions:
        return "question_deja_connue"
    return ""


def enregistrer(fiches: list[dict[str, str]], lang: str = "fr", source: str = "admin") -> dict[str, Any]:
    """Écrit chaque fiche dans Supabase au statut « en_attente », et rien en local.

    Aucune fiche n'entre dans le RAG ici : il faut une validation explicite.
    Chaque écriture est relue pour confirmer, et aucun doublon n'est accepté.
    """
    rapport: dict[str, Any] = {
        "recues": len(fiches),
        "ecrites": 0,
        "doublons": 0,
        "ignorees": 0,
        "erreurs": [],
        "statut": "en_attente",
        "source": source,
    }
    try:
        connues = supabase_log.toutes_connaissances()
    except Exception:
        logger.warning("Supabase injoignable avant apprentissage", exc_info=True)
        rapport["erreurs"].append("supabase_indisponible")
        return rapport

    deja = {(normaliser(f.get("question", "")), normaliser(f.get("reponse", ""))) for f in connues}
    questions = {normaliser(f.get("question", "")) for f in connues}
    lot: set[str] = set()

    for f in fiches[:MAX_FICHES]:
        question = _propre(f.get("question"))[:LONG_TITRE]
        reponse = _propre(f.get("reponse"))[:LONG_CONTENU]
        if len(question) < 3 or len(reponse) < 5:
            rapport["ignorees"] += 1
            continue
        if normaliser(question) in lot:
            rapport["doublons"] += 1
            if "doublon_dans_le_lot" not in rapport["erreurs"]:
                rapport["erreurs"].append("doublon_dans_le_lot")
            continue
        motif = _doublon(question, reponse, deja, questions)
        if motif:
            rapport["doublons"] += 1
            if motif not in rapport["erreurs"]:
                rapport["erreurs"].append(motif)
            continue
        try:
            ligne = supabase_log.poster_connaissance_verifiee(question, reponse, source, "en_attente")
        except supabase_log.ColonneAbsente as manquante:
            logger.warning("Colonne %s absente de la table connaissances", manquante.colonne)
            if "colonne_statut_absente" not in rapport["erreurs"]:
                rapport["erreurs"].append("colonne_statut_absente")
            break
        except Exception:
            logger.warning("Écriture Supabase refusée", exc_info=True)
            if "supabase_indisponible" not in rapport["erreurs"]:
                rapport["erreurs"].append("supabase_indisponible")
            break
        if not ligne or not ligne.get("id"):
            rapport["ignorees"] += 1
            if "verification_echouee" not in rapport["erreurs"]:
                rapport["erreurs"].append("verification_echouee")
            continue
        if ligne.get("statut") != "en_attente":
            if "statut_non_applique" not in rapport["erreurs"]:
                rapport["erreurs"].append("statut_non_applique")
        rapport["ecrites"] += 1
        lot.add(normaliser(question))
        deja.add((normaliser(question), normaliser(reponse)))
        questions.add(normaliser(question))
    return rapport


def valider(id_ligne: Any) -> bool:
    """Active la fiche dans Supabase ; le RAG est rechargé par l'appelant."""
    return supabase_log.activer_connaissance(id_ligne)


def ignorer(id_ligne: Any) -> bool:
    """Supprime la fiche : elle ne sera jamais apprise."""
    return supabase_log.supprimer_connaissance(id_ligne)


def en_attente(limite: int = 200) -> list[dict[str, Any]]:
    """Les fiches proposées, pas encore validées."""
    return supabase_log.connaissances_par_statut("en_attente", limite=limite)


