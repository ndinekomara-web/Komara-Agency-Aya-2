"""
Réponses du seed d'Aya (aya_seed.py) : correspondance sur les questions.

Le seed est une liste de fiches ([questions...], réponse). On cherche la
fiche dont une question ressemble le plus au message du client :

1. correspondance exacte (après normalisation) : score 1.0 ;
2. la question de la fiche est contenue dans le message, ou l'inverse ;
3. recouvrement de mots significatifs.

Aucun modèle, aucune API : la réponse est exactement celle écrite dans le seed.
"""
from __future__ import annotations

import knowledge_source
import re

import text_norm
from typing import Any

import aya_seed

# Mots sans valeur pour distinguer deux questions.
_STOP = {
    "le", "la", "les", "un", "une", "des", "de", "du", "et", "ou", "a", "au", "aux",
    "en", "pour", "par", "avec", "sur", "dans", "que", "qui", "quoi", "est", "sont",
    "ce", "cette", "ces", "je", "tu", "il", "elle", "nous", "vous", "ils", "mon",
    "ma", "mes", "ton", "ta", "tes", "votre", "vos", "me", "te", "se", "moi", "toi",
    "the", "and", "for", "with", "you", "your", "is", "are", "do", "to", "of", "it",
    "svp", "stp", "merci", "s", "l", "d", "j", "c", "qu", "n", "m", "t",
}

MIN_SCORE = 0.62

# Synonymes : plusieurs façons de dire la même chose renvoient à la même fiche.
# Appliqués au message avant comparaison, sans toucher au seed lui-même.
_SYNONYMS = {
    "realisations": "portfolio", "realisation": "portfolio", "exemples": "portfolio",
    "projets": "portfolio", "travaux": "portfolio", "galerie": "portfolio",
    "tarifs": "prix", "tarif": "prix", "cout": "prix", "couts": "prix",
    "combien": "prix", "coute": "prix", "coutent": "prix",
    "delais": "delai", "livraison": "delai", "duree": "delai",
    "offres": "services", "prestations": "services", "propose": "services",
    "payer": "paiement", "reglement": "paiement",
}

_index: dict[str, list[dict[str, Any]]] | None = None


def _norm(text: str) -> str:
    return text_norm.complete(text)


# Intentions : formulations libres qui pointent vers une fiche existante du seed
# (on cite la question de la fiche cible, jamais une réponse écrite ici).
_INTENTS: list[tuple[re.Pattern, str]] = [
    # « Service », « votre service », « vos services », « que faites vous »,
    # « que faite vous », « ce que vous faites »... -> la présentation des services.
    (re.compile(
        r"^(c est quoi |quels? sont |quel est |montre moi |donne moi |dis moi |parle moi de )?"
        r"(vos |votre |les |tes |ton |nos |notre )?services?( que vous proposez| proposes?)?$"),
     "services"),
    # Pas de groupe repete : CodeQL signale sinon un retour arriere exponentiel.
    (re.compile(
        r"^(?:(?:je dis|je disais|je parle de|je veux dire|non|plutot)\s+)?"
        r"(?:(?:un|une|le|la|les|des)\s+)?chat\s?bots?$"),
     "prix d'un chatbot"),
    (re.compile(
        r"^(que|qu est ce que|quest ce que|ce que|et que|alors que|dis moi ce que|dites moi ce que)"
        r" (tu |vous |t |v )?(fai(?:s|t|tes|te)|propos(?:es|e|ez)|offr(?:es|e|ez|ent)|vend(?:s|ez)?)( vous| tu)?( comme (service|travail|boulot))?$"),
     "services"),
    (re.compile(r"^(vous |tu )(fai(?:s|t|tes|te)|propos(?:es|e|ez)) quoi$"), "services"),
    (re.compile(r"^(c est quoi |qu est ce que c est )?(votre|ton|ta) (activite|activité|metier|métier|travail|boulot)$"), "services"),
    # Question générale sur les prix (sans produit précis) -> la liste des tarifs.
    (re.compile(r"^(quels? (sont|est) )?(vos |votre |les |le )?(tarifs?|prix|couts?)( de vos services| de vos prestations)?$"),
     "prix"),
    (re.compile(r"^(c est |c'est )?combien (ca|ça) (coute|coûte)$"), "combien ça coûte"),
    (re.compile(r"\b(je veux|j ai besoin d|il me faut|fais moi|cree moi|crée moi|fabrique moi)\b.*\blogo\b"),
     "crée moi un logo"),
    (re.compile(r"\b(je veux|j ai besoin d|il me faut|fais moi|cree moi|crée moi)\b.*\b(affiche|visuel|flyer)\b"),
     "prix d'une affiche"),
    (re.compile(r"\b(je veux|j ai besoin d|il me faut|fais moi|cree moi|crée moi)\b.*\b(site|site web)\b"),
     "je veux créer un site web"),
]


def _words(text: str) -> set[str]:
    return {w for w in _norm(text).split() if w not in _STOP and len(w) > 1}


def _canon(text: str) -> str:
    """Message normalisé avec synonymes unifiés (pour le repli de recherche)."""
    return " ".join(_SYNONYMS.get(w, w) for w in _norm(text).split())


def _build() -> dict[str, list[dict[str, Any]]]:
    index: dict[str, list[dict[str, Any]]] = {"fr": [], "en": [], "es": [], "ar": []}

    def add(lang: str, questions: list[str], answer: str) -> None:
        for question in questions:
            norm = _norm(question)
            if not norm:
                continue
            index.setdefault(lang, []).append(
                {
                    "norm": norm,
                    "words": _words(question),
                    "question": question,
                    "answer": answer,
                }
            )

    for questions, answer in aya_seed.SEED_QR:
        add("fr", questions, answer)
    for lang, entries in getattr(aya_seed, "SEED_QR_ML", {}).items():
        for questions, answer in entries:
            add(lang, questions, answer)
    return index


def _get_index() -> dict[str, list[dict[str, Any]]]:
    global _index
    if _index is None:
        _index = _build()
    return _index


def reload() -> None:
    global _index
    _index = None


def stats() -> dict[str, int]:
    idx = _get_index()
    return {lang: len(items) for lang, items in idx.items() if items}


# Un service cite dans la question du client ne doit jamais etre repondu par la
# fiche d'un autre service : « combien coute un chatbot » ne peut pas tomber sur
# l'affiche juste parce que « combien coute » se ressemble.
_SERVICES: dict[str, set[str]] = {
    "logo": {"logo", "logos", "logotype"},
    "affiche": {"affiche", "affiches", "visuel", "visuels", "poster", "flyer"},
    "site": {"site", "sites", "vitrine", "boutique", "web"},
    "bot": {"bot", "bots", "chatbot", "chatbots", "agent", "telegram", "whatsapp"},
    "retouche": {"retouche", "retouches", "photo", "photos"},
    "pack": {"pack", "packs", "premium"},
}


def _services_in(words: set[str]) -> set[str]:
    return {nom for nom, mots in _SERVICES.items() if words & mots}


def _score(message_norm: str, message_words: set[str], entry: dict[str, Any]) -> float:
    question = entry["norm"]
    if message_norm == question:
        return 1.0

    q_words = entry["words"]
    # Question courte (« prix », « délai », « merci ») : seulement en exact ou
    # si le message est lui-même court, sinon elle volerait toutes les phrases.
    if len(q_words) <= 1:
        if message_words == q_words and q_words:
            return 0.98
        if question and re.search(rf"(^| ){re.escape(question)}( |$)", message_norm) and len(message_words) <= 3:
            return 0.9
        return 0.0

    # Question complète présente dans le message (« dis moi c'est quoi un bot svp »).
    if re.search(rf"(^| ){re.escape(question)}( |$)", message_norm):
        return 0.95

    if not message_words or not q_words:
        return 0.0

    common = message_words & q_words
    if not common:
        return 0.0
    demande, propose = _services_in(message_words), _services_in(q_words)
    if demande and propose and not (demande & propose):
        return 0.0  # sujet different : on ne repond pas a cote
    recall = len(common) / len(q_words)        # la fiche est-elle couverte ?
    precision = len(common) / len(message_words)  # le message est-il expliqué ?
    if recall < 0.6:
        return 0.0
    return min(0.94, 0.55 * recall + 0.45 * precision)


def _local_search(message: str) -> str | None:
    """Second moteur : celui du bot Telegram (fautes, SMS, paraphrases)."""
    try:
        import local_search
    except Exception:
        return None
    kb = [
        {"questions": list(qs), "answer": ans}
        for qs, ans in (list(aya_seed.SEED_QR) + [e for items in getattr(aya_seed, "SEED_QR_ML", {}).values() for e in items])
    ]
    try:
        answer = local_search.trouver_meilleure_reponse(message, kb, [])
    except Exception:
        return None
    if not answer:
        return None
    # Recoupement lexical obligatoire : « blablabla xyz » ne doit pas tomber
    # sur une fiche au hasard.
    source = None
    for questions, ans in (list(aya_seed.SEED_QR) + [e for items in getattr(aya_seed, "SEED_QR_ML", {}).values() for e in items]):
        if ans == answer:
            source = questions
            break
    if source:
        msg_words = {w for w in _words(message) if len(w) >= 3}
        # On compare au MEILLEUR libelle de la fiche, pas a l'union de tous : sinon
        # « tu connais l'Afrique » se rattache a « tu me connais » par le seul mot « connais ».
        meilleur = 0.0
        for q in source:
            q_words = {w for w in _words(q) if len(w) >= 3}
            if not q_words:
                continue
            commun = msg_words & q_words
            if not commun:
                continue
            couverture = len(commun) / len(q_words)      # la fiche est-elle couverte ?
            precision = len(commun) / max(1, len(msg_words))  # le message est-il explique ?
            meilleur = max(meilleur, min(couverture, precision))
        # Une fiche de UN seul mot utile (« connais ») ne doit pas absorber une phrase
        # qui parle d'autre chose (« tu connais l'Afrique ») : on exige alors que le
        # message soit presque entierement explique par la fiche.
        seuil = 0.75 if len(msg_words) >= 2 and all(
            len({w for w in _words(q) if len(w) >= 3}) <= 1 for q in source
        ) else 0.5
        if meilleur < seuil:
            return None

    # Le service doit exister chez Komara Agency (règle du bot Telegram).
    try:
        import service_guard
        if not service_guard.is_compatible(message, message, answer):
            return None
    except Exception:
        pass
    return answer


def find_answer(message: str, lang: str | None = None) -> dict[str, Any] | None:
    """Meilleure fiche pour ce message, ou None."""
    message_norm = _norm(message)
    if not message_norm:
        return None
    idx = _get_index()

    languages = [lang] if lang in idx and idx[lang] else []
    languages += [code for code in ("fr", "en", "es", "ar") if code not in languages]

    # Intention explicite : on redirige vers la question de la fiche cible.
    norm_full = _norm(message)
    for pattern, target in _INTENTS:
        if pattern.search(norm_full):
            hit = _exact(idx, target)
            if hit:
                return hit

    # Message brut d'abord ; si rien ne correspond, on retente avec les synonymes.
    tentatives = [message, _canon(message)]
    # Derniere chance orthographique : « c combsen » -> « c combien ».
    try:
        import normalize_text
        corrige = normalize_text.normalize(message)
        if corrige and corrige not in tentatives:
            tentatives.append(corrige)
    except Exception:
        pass
    for attempt in tentatives:
        message_norm = _norm(attempt)
        message_words = _words(attempt)
        best, best_score = _search(idx, languages, lang, message_norm, message_words)
        if best and best_score >= MIN_SCORE:
            return best

    # 2e chance : moteur tolérant (celui du bot Telegram)
    answer = _local_search(message)
    if answer:
        # On retrouve la vraie fiche : son titre sert de clé de mémoire, et
        # la question du client ne doit jamais être recopiée comme titre.
        source = _entry_for_answer(idx, answer)
        return {
            "question": source["question"] if source else "",
            "answer": answer,
            "lang": (source or {}).get("lang") or lang or "fr",
            "score": 0.5,
            "engine": "local_search",
        }
    return None


def _entry_for_answer(idx, answer: str) -> dict[str, Any] | None:
    for code, items in idx.items():
        for entry in items:
            if entry["answer"] == answer:
                return {**entry, "lang": code}
    return None


def _exact(idx, question: str) -> dict[str, Any] | None:
    target = _norm(question)
    for code, items in idx.items():
        for entry in items:
            if entry["norm"] == target:
                return {**entry, "lang": code, "score": 1.0}
    return None


def _search(idx, languages, lang, message_norm, message_words):
    best = None
    best_score = 0.0
    for code in languages:
        for entry in idx.get(code, []):
            score = _score(message_norm, message_words, entry)
            # Priorité à la langue détectée en cas d'égalité.
            if code == lang:
                score += 0.01
            if score > best_score:
                best_score = score
                best = {**entry, "lang": code, "score": round(score, 3)}
    return best, best_score


def find_admin_answer(message: str, lang: str | None = None) -> str | None:
    """Réponse issue d'une connaissance ajoutée par l'équipe via /admin.

    Elle prime sur le seed : si Komara Agency a écrit une information, c'est
    elle qui fait foi (livraison, horaires, conditions...).
    """
    try:
        import local_search
    except Exception:
        return None
    rows = knowledge_source.entries(lang) if lang else knowledge_source.entries()
    if not rows:
        return None
    kb = [{"questions": [row["title"]], "answer": row["content"]} for row in rows]
    try:
        return local_search.trouver_meilleure_reponse(message, kb, [])
    except Exception:
        return None
