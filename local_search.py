import logging
"""Moteur de recherche locale avec compréhension sémantique (100% local, zéro API externe).

Améliorations:
1. Score BIDIRECTIONNEL: couverture du keyword ET couverture du message
   → "je souhaite créer un bot" (5 mots) ne matche plus "bot" (1 mot) à 100%
2. Pondération IDF: "devis" (rare, porteur de sens) > "bot" (fréquent, générique)
3. Détection d'intention: prix, création, info, objection, setup, comparaison...
4. Stop words filtrés: "je", "le", "la", "pour", "que"... ne participent pas au score
5. FUZZY MATCHING: tolérance aux fautes d'orthographe, abréviations SMS,
   français approximatif — crucial pour les utilisateurs africains
   → "bonjor" matche "bonjour", "whatsap" matche "whatsapp"
   → "je veu un bot" matche "je veux un bot"
"""

from typing import Any, List, Tuple
import random
import hashlib
import json
import re
import math
from collections import Counter
from normalize_text import normalize_text, fuzzy_match


# BUG BOSS 06/10 (screenshot : « que fait Aya » / « que faites-vous »
# jamais trouvés alors que « tu fais quoi » existe dans la base) :
# le stemming par suffixe seul traite CHAQUE conjugaison du verbe
# « faire » comme un mot différent — fais→fai, fait→fait, faites→faite,
# faisons→faison, font→font — zéro overlap entre « tu fais quoi » et
# « que fait Komara Agency ». Normalisation EXPLICITE des conjugaisons
# les plus fréquentes du verbe « faire » (identité/services : la
# question la plus posée) vers un stem commun, AVANT le suffixe
# générique — pour que toute formulation (tu/vous/il/elle/nous/ils)
# retombe sur la même fiche.
_IRREGULAR_VERB_STEMS: dict[str, str] = {
    "fais": "fai", "fait": "fai", "faite": "fai", "faites": "fai",
    "faisons": "fai", "faisez": "fai", "font": "fai", "faisait": "fai",
    "faisaient": "fai", "ferai": "fai", "feras": "fai", "fera": "fai",
    "ferons": "fai", "ferez": "fai", "feront": "fai", "ferait": "fai",
    "feraient": "fai",
    # BUG BOSS 07/10 (screenshot : « Qui est tu » jamais trouvé alors que
    # « qui es tu » existe) : même défaut que « faire » mais sur ÊTRE —
    # « es »/« est »/« êtes »/« suis »/« sommes »/« sont » sont des mots
    # de 2-4 lettres, trop courts pour le suffixe générique, donc jamais
    # convergés. « est » pour « es » est une faute très fréquente chez
    # les clients (clavier téléphone, dialecte local).
    "es": "etr", "est": "etr", "etes": "etr", "suis": "etr",
    "sommes": "etr", "sont": "etr",
}


def _stem(word: str) -> str:
    """Stemming léger pour le français : conjugaisons irrégulières
    connues (verbe « faire »), puis pluriels courants."""
    if word in _IRREGULAR_VERB_STEMS:
        return _IRREGULAR_VERB_STEMS[word]
    if len(word) <= 3:
        return word
    for suffix in ('aux', 'eaux'):
        if word.endswith(suffix):
            return word[:-len(suffix)] + 'al'
    if word.endswith('s') and not word.endswith('ss'):
        return word[:-1]
    return word


def _tokenize(text: str) -> set[str]:
    r"""Extrait et normalise les mots d'un texte (accents + pluriels + fautes).

    Utilise \w+ avec Unicode: supporte l'arabe, l'espagnol et toutes les langues.
    (l'ancien [a-z0-9]+ detruisait totalement les mots arabes)
    """
    text = normalize_text(text)
    raw = set(re.findall(r'\w+', text.lower()))
    # retire les underscores isoles, garde les mots de 2+ caracteres
    cleaned = {w for w in raw if len(w.strip('_')) >= 2}
    return {_stem(w.strip('_')) for w in cleaned}


def significant_token_count(text: str) -> int:
    """Compte les tokens significatifs (hors stop words) d'un message.

    Utilise pour decider si un message est trop court/ambigu pour etre
    recombine avec l'historique de conversation (voir BUG contextuel :
    un message court comme "pour l'info" combine avec un historique
    contenant "bonjour" re-matchait a tort le message d'accueil).
    """
    tokens = _tokenize(text)
    return len(tokens - STOP_WORDS)


def _fuzzy_intersection(msg_tokens: set[str], kw_tokens: set[str]) -> set[str]:
    """Intersection avec tolérance aux fautes (fuzzy matching).

    Retourne les tokens du message qui correspondent (exact ou fuzzy) aux tokens du keyword.
    """
    matched = set()
    for mt in msg_tokens:
        if mt in kw_tokens:
            matched.add(mt)
        elif len(mt) >= 4:
            # Essayer fuzzy match pour les mots de 4+ lettres
            for kt in kw_tokens:
                if len(kt) >= 4 and fuzzy_match(mt, kt, 0.75):
                    matched.add(mt)
                    break
    return matched


# Stop words: très fréquents, ne portent pas de sens — exclus du scoring
# Mots-outils bruts (formes pleines). La liste STEMMEE ci-dessous est celle
# utilisee pour la comparaison : _tokenize() renvoie des stems ("vous"->"vou",
# "suis"->"sui"), donc comparer a des formes pleines ne marchait jamais.
_STOP_WORDS_RAW = {
    # Français
    'le', 'la', 'les', 'un', 'une', 'des', 'de', 'du', 'et', 'est',
    'sont', 'je', 'tu', 'il', 'nous', 'vous', 'ils', 'mon', 'ton',
    'son', 'notre', 'votre', 'leur', 'ce', 'cette', 'ces', 'que',
    'qui', 'quoi', 'dont', 'pour', 'par', 'mais', 'avec', 'sans',
    'sur', 'sous', 'dans', 'au', 'aux', 'en', 'ne', 'pas', 'plus',
    'ou', 'donc', 'car', 'si', 'comme', 'aussi', 'tres', 'tout',
    'tous', 'toute', 'toutes', 'mes', 'tes', 'ses', 'etre',
    'c', 'est', 'ca', 'sa', 'va', 'faut',
    # Français : verbes/pronoms-outils (le bug "pouvez" faisait matcher
    # "pouvez-vous créer mon site" sur un message de livraison)
    'suis', 'es', 'sommes', 'etes', 'pouvez', 'peux', 'peut',
    'pouvent', 'puis', 'pourrais', 'pourrait', 'pourriez', 'pouvoir',
    'me', 'te', 'se', 'moi', 'toi', 'lui', 'chez', 'ai', 'as',
    'avons', 'avez', 'ont', 'vais', 'vas', 'veux', 'vouloir',
    # Anglais
    'the', 'a', 'an', 'is', 'are', 'am', 'be', 'been', 'was', 'were',
    'i', 'you', 'he', 'she', 'it', 'we', 'they', 'my', 'your', 'his',
    'her', 'our', 'their', 'this', 'that', 'these', 'those',
    'do', 'does', 'did', 'can', 'could', 'would', 'should',
    'to', 'of', 'in', 'on', 'at', 'by', 'for', 'from',
    'and', 'or', 'but', 'not', 'no', 'yes', 'so', 'if', 'as',
    # Espagnol
    'el', 'los', 'las', 'una', 'unas', 'y', 'es', 'mi', 'tu',
    'su', 'que', 'con', 'sin', 'para', 'por', 'pero',
}
STOP_WORDS = _STOP_WORDS_RAW | {_stem(w) for w in _STOP_WORDS_RAW}

# Patterns d'intention: (nom, mots-clés qui signalent cette intention)
_INTENT_PATTERNS_RAW: dict[str, set[str]] = {
    "pricing": {
        "devis", "prix", "tarif", "cout", "combien", "couter", "payer",
        "abonnement", "mensuel", "fcfa", "dollar", "euro", "cher",
        "cost", "price", "pricing", "much", "plan", "month",
        "precio", "costo", "cuanto", "argent", "budget", "fg", "mad",
    },
    "creation": {
        "creer", "creez", "developper", "construire", "souhaite", "voudrais",
        "aimerais", "besoin", "nouveau", "faire", "avoir",
        "create", "build", "make", "want", "need", "new",
        "crear", "construir", "hacer", "veu", "veux", "vouloir",
    },
    "info": {
        "presentation", "agence", "agency", "presentation",
        "about", "what", "qu", "c",
    },
    "objection": {
        "risque", "robot", "remplacer", "securite", "mal", "peur", "erreur",
        "wrong", "replace", "risk", "safe", "error", "problem",
        "riesgo", "seguro", "error", "trop", "cher", "complique",
    },
    "setup": {
        "demarrer", "commencer", "etapes", "installer", "installation",
        "lancer", "setup", "start", "begin", "launch",
        "iniciar", "comenzar",
    },
    "comparison": {
        "difference", "comparaison", "mieux", "vs", "entre",
        "between", "better",
        "diferencia",
    },
    "availability": {
        "nuit", "weekend", "24", "disponibilite", "ferie", "jour",
        "night", "hours", "available",
        "noche",
    },
}

# Stemmer les patterns d'intention une fois au chargement
INTENT_PATTERNS: dict[str, set[str]] = {}
for _intent, _keywords in _INTENT_PATTERNS_RAW.items():
    _stemmed = set()
    for _kw in _keywords:
        _stemmed.update(_tokenize(_kw))
    INTENT_PATTERNS[_intent] = _stemmed
del _INTENT_PATTERNS_RAW


def _detect_intent(tokens: set[str]) -> str | None:
    """Détecte l'intention à partir des tokens du message."""
    best_intent = None
    best_score = 0
    for intent, keywords in INTENT_PATTERNS.items():
        # Intersection avec fuzzy matching
        matched = _fuzzy_intersection(tokens, keywords)
        score = len(matched)
        if score > best_score:
            best_score = score
            best_intent = intent
    return best_intent if best_score > 0 else None


def _get_questions(item: dict) -> List[str]:
    """Extrait les questions d'un item KB — gère 'questions' (liste) ou 'question' (string)."""
    if 'questions' in item:
        qs = item['questions']
        if isinstance(qs, list):
            return [str(q) for q in qs if q]
        return [str(qs)]
    if 'question' in item:
        return [str(item['question'])]
    return []


def _compute_idf(all_questions: list[list[str]]) -> dict[str, float]:
    """Calcule l'IDF de chaque token à partir de toutes les questions.

    IDF élevé = token rare (porteur de sens, ex: "devis", "gdpr")
    IDF faible = token fréquent (générique, ex: "bot", "komara")
    """
    doc_freq: Counter = Counter()

    for questions in all_questions:
        tokens = set()
        for q in questions:
            tokens |= _tokenize(q)
        for t in tokens:
            doc_freq[t] += 1

    total_docs = len(all_questions) or 1
    idf: dict[str, float] = {}
    for token, df in doc_freq.items():
        # IDF lissé: log((N+1)/(df+1)) + 1
        idf[token] = math.log((total_docs + 1) / (df + 1)) + 1.0

    return idf


def _score_bidirectional(
    msg_tokens: set[str],
    keyword: str,
    idf: dict[str, float],
    msg_intent: str | None,
    kw_intent: str | None,
    kw_tokens: set[str] | None = None,
) -> float:
    """Score sémantique bidirectionnel avec IDF + boost d'intention + fuzzy matching.

    Améliorations:
    - Score bidirectionnel (harmonic mean de keyword_coverage et message_coverage)
    - Pondération IDF (mots rares > mots fréquents)
    - Boost/pénalité d'intention
    - FUZZY MATCHING: tolérance aux fautes d'orthographe
      → "bonjor" matche "bonjour", "whatsap" matche "whatsapp"
    """
    if kw_tokens is None:
        kw_tokens = _tokenize(keyword)
    if not kw_tokens or not msg_tokens:
        return 0.0

    # Intersection avec fuzzy matching (tolérance fautes)
    intersection = _fuzzy_intersection(msg_tokens, kw_tokens)
    if not intersection:
        return 0.0

    # Bonus pour les matchs EXACTS vs fuzzy uniquement:
    # un mot present exactement dans le keyword vaut 1.0,
    # un mot matche seulement en fuzzy vaut 0.9.
    # -> a score egal, l'entree avec le mot exact gagne.
    exact_set = msg_tokens & kw_tokens
    fuzzy_only = intersection - exact_set

    # 1. Couverture du keyword (IDF-pondérée)
    kw_total = sum(idf.get(t, 1.0) for t in kw_tokens)
    kw_matched = sum(idf.get(t, 1.0) for t in exact_set) + 0.9 * sum(
        idf.get(t, 1.0) for t in fuzzy_only)
    keyword_coverage = kw_matched / kw_total if kw_total > 0 else 0.0

    # 2. Couverture du message (IDF-pondérée, sans stop words)
    msg_meaningful = {t for t in msg_tokens if t not in STOP_WORDS}
    if not msg_meaningful:
        # Message 100% stop-words ("je", "un", "c est") : aucun signal
        # sémantique, on ne peut pas deviner l'intention -> aucun match.
        # EXCEPTION identité : si le message couvre quasi entièrement une
        # question connue (ex: « qui es tu » ↔ « qui es tu »), c'est une
        # vraie question identité, pas du bruit -> on autorise le match.
        if keyword_coverage >= 0.8:
            return keyword_coverage * 0.85
        return 0.0

    msg_total = sum(idf.get(t, 1.0) for t in msg_meaningful)
    msg_matched = sum(idf.get(t, 1.0) for t in exact_set if t in msg_meaningful) + 0.9 * sum(
        idf.get(t, 1.0) for t in fuzzy_only if t in msg_meaningful)
    message_coverage = msg_matched / msg_total if msg_total > 0 else 1.0

    # 3. Moyenne harmonique des deux couvertures
    if keyword_coverage <= 0 or message_coverage <= 0:
        base_score = 0.0
    else:
        base_score = 2 * keyword_coverage * message_coverage / (keyword_coverage + message_coverage)

    # 4. Garde-fou phrase entière : sur une phrase de 3+ mots
    # significatifs, un match d'un seul mot n'est pas une vraie réponse
    # (ex: "je cherche une agence pour faire mon site" ne doit pas
    # déclencher une entrée juste parce que "site" matche).
    matched_meaningful = (exact_set | fuzzy_only) & msg_meaningful
    if len(msg_meaningful) >= 3 and len(matched_meaningful) == 1:
        base_score *= 0.35

    # 5. Boost/pénalité d'intention
    if msg_intent and kw_intent:
        if msg_intent == kw_intent:
            base_score *= 1.3  # même intention → boost
        else:
            base_score *= 0.7  # intention différente → pénalité

    return base_score


_RESOURCE_CACHE: dict[bytes, tuple[dict[str, float], list, list, list]] = {}
_LAST_ANSWER: str = ""


def _prepare_resources(knowledge_base, local_faq, local_dialogues):
    """Cache prepared questions by actual content, not just corpus lengths.

    Different languages and equal-sized bases cannot share unrelated answers.
    Edits to questions, answers or variants invalidate their previous cache key.
    """
    payload = json.dumps([knowledge_base, local_faq, local_dialogues],
                         ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    fp = hashlib.blake2b(payload.encode("utf-8"), digest_size=20).digest()
    cached = _RESOURCE_CACHE.get(fp)
    if cached is not None:
        return cached

    # Build from the exact serialized snapshot used as cache key.
    # Concurrent learning cannot associate new data with an old fingerprint.
    knowledge_base, local_faq, local_dialogues = json.loads(payload)

    all_questions: list[list[str]] = []
    kb_entries: list[tuple[list[tuple[str, set[str]]], Any, str | None]] = []
    for item in knowledge_base:
        questions = _get_questions(item)
        all_questions.append(questions)
        combined = ' '.join(questions)
        kw_intent = _detect_intent(_tokenize(combined))
        qtok = [(q, _tokenize(q)) for q in questions]
        # réponse brute : str, ou liste de variantes (« answers ») →
        # le tirage au sort se fait AU moment de répondre.
        raw = item.get("answers")
        if not isinstance(raw, list) or not raw:
            raw = item.get("answer", "")
        kb_entries.append((qtok, raw, kw_intent))

    faq_entries: list[tuple[str, set[str], str, str | None]] = []
    for item in local_faq:
        q = item.get("question", "")
        all_questions.append([q])
        kw_intent = _detect_intent(_tokenize(q))
        faq_entries.append((q, _tokenize(q), item.get("answer", ""), kw_intent))

    dialogue_entries: list[tuple[str, set[str], Any, str | None]] = []
    for item in local_dialogues:
        q = item.get("question", "")
        all_questions.append([q])
        kw_intent = _detect_intent(_tokenize(q))
        raw = item.get("answers")
        if not isinstance(raw, list) or not raw:
            raw = item.get("answer", "")
        dialogue_entries.append((q, _tokenize(q), raw, kw_intent))

    idf = _compute_idf(all_questions)
    prepared = (idf, kb_entries, faq_entries, dialogue_entries)
    if len(_RESOURCE_CACHE) >= 12:
        _RESOURCE_CACHE.clear()
    _RESOURCE_CACHE[fp] = prepared
    return prepared


def trouver_meilleure_reponse(
    message: str,
    knowledge_base: List[dict[str, Any]],
    local_faq: List[dict[str, str]],
    local_dialogues: List[dict[str, str]] = None
) -> str | None:
    """
    Retourne la meilleure réponse avec scoring sémantique bidirectionnel + fuzzy matching.

    Tolérant aux fautes d'orthographe, abréviations SMS, français approximatif.
    """
    if local_dialogues is None:
        local_dialogues = []

    if not message:
        return None

    msg_tokens = _tokenize(message)
    if not msg_tokens:
        return None

    msg_intent = _detect_intent(msg_tokens)

    # Ressources préparées en cache (IDF + questions pré-tokenisées) :
    # réponse en quelques dizaines de millisecondes même en balayant les
    # 4 langues — largement sous la barre des 3 secondes.
    idf, kb_entries, faq_entries, dialogue_entries = _prepare_resources(
        knowledge_base, local_faq, local_dialogues
    )

    # Scoring de tous les candidats
    candidates: List[Tuple[float, str]] = []

    for questions, answer, _kw_intent_combined in kb_entries:
        # Intention calculee PAR QUESTION (pas combinee):
        # une entree avec plusieurs questions de contextes differents
        # (ex: prix photo + prix bot) ne doit pas etre penalisee par
        # une intention mixte qui ne correspond a aucune question prise seule.
        best_score = max(
            (_score_bidirectional(msg_tokens, q, idf, msg_intent,
                                   _detect_intent(qtok), kw_tokens=qtok)
             for q, qtok in questions),
            default=0.0
        )
        if best_score >= 0.22:
            # on garde la question qui a RÉELLEMENT gagné (pas questions[0])
            # pour pouvoir départager les ex æquo sur sa proximité de longueur.
            best_q = max(
                questions,
                key=lambda qt: _score_bidirectional(
                    msg_tokens, qt[0], idf, msg_intent,
                    _detect_intent(qt[1]), kw_tokens=qt[1]),
                default=("", set()),
            )[0] if questions else ""
            candidates.append((best_score, answer, best_q))

    for q, qtok, answer, kw_intent in faq_entries:
        score = _score_bidirectional(msg_tokens, q, idf, msg_intent, kw_intent, kw_tokens=qtok)
        if score >= 0.22:
            candidates.append((score, answer, q))

    for q, qtok, answer, kw_intent in dialogue_entries:
        score = _score_bidirectional(msg_tokens, q, idf, msg_intent, kw_intent, kw_tokens=qtok)
        if score >= 0.22:
            candidates.append((score, answer, q))

    if not candidates:
        return None

    # ── RERANKER + SEUIL (Boss 09/10) ──────────────────────────────────────
    # Le moteur lexical peut classer une fiche hors-sujet devant la bonne
    # (égalité de mots-clés). Le CrossEncoder RELIT chaque paire
    # (message / QUESTION de la fiche — Boss 09/10) et le SEUIL rejette
    # les candidats trop faibles :
    # JAMAIS de réponse devinée. Si le reranker n'est pas installé, on
    # retombe EXACTEMENT sur le comportement lexical d'avant.
    global _LAST_ANSWER
    # ── GARDE-FOU SERVICE (Boss 09/10, capture 23h48) : « tu peux me créer
    # un logo » ne doit JAMAIS recevoir la fiche « tu crées des chatbots ».
    # Si le client nomme un service, on écarte les fiches d'un AUTRE service.
    # Appliqué avant le reranker ET avant la voie lexicale.
    import service_guard
    _kept = [c for c in candidates
             if service_guard.is_compatible(message, c[2] if len(c) > 2 and c[2] else "",
                                            c[1] if isinstance(c[1], str) else "")]
    if len(_kept) != len(candidates):
        logging.getLogger("komara.rag").info(
            "[SERVICE-GUARD] Query=%s | %d fiche(s) d'un autre service écartée(s)",
            message[:60], len(candidates) - len(_kept))
    if not _kept:
        return None          # aucune fiche du bon service -> pas de réponse devinée
    candidates = _kept
    try:                       # reranker optionnel : moteur lexical sans lui
        import reranker
    except Exception:
        reranker = None
    if reranker is not None and reranker._load() is not None:
        _top = sorted(candidates, key=lambda x: x[0], reverse=True)[:reranker.top_k()]
        _rr = reranker.rerank(message, _top)
        if _rr is not None:
            try:
                logging.getLogger("komara.rag").info(
                    "[RERANK] Query=%s | Best=%s | %d/%d candidats >= seuil %.2f",
                    message[:60], round(_rr[0][2], 3),
                    sum(1 for _a, _q, _s in _rr if reranker.is_relevant(_s)),
                    len(_rr), reranker.threshold(),
                )
            except Exception:
                pass
            if not reranker.is_relevant(_rr[0][2]):
                # Trop faible : on NE répond PAS à côté. Le pipeline amont
                # (question en attente, message générique) prend le relais.
                logging.getLogger("komara.rag").info(
                    "[RERANK-REJET] Query=%s | score %.3f < seuil %.2f -> pas de fiche",
                    message[:60], _rr[0][2], reranker.threshold(),
                )
                return None
            # Parmi les candidats au-dessus du seuil, ne tire que les
            # PARAPHrases (score rerank quasi identique au meilleur).
            _best_s = _rr[0][2]
            _pool: list[str] = []
            for _ans, _q, _s in _rr:
                if _s < _best_s - 0.02:
                    continue
                if isinstance(_ans, list):
                    _pool.extend(a for a in _ans if a)
                elif _ans:
                    _pool.append(_ans)
            if _pool:
                _pick = random.choice(_pool)
                if len(_pool) > 1 and _pick == _LAST_ANSWER:
                    _others = [a for a in _pool if a != _LAST_ANSWER]
                    if _others:
                        _pick = random.choice(_others)
                _LAST_ANSWER = _pick
                return _pick
            # pool vide (réponse vide) -> on continue sur la voie lexicale

    # ── Sélection aléatoire anti-répétition ──
    # 1. toutes les entrées ex æquo (ex : familles de salutations à 1.0)
    #    participent au tirage, pas seulement la première arrivée ;
    # 2. chaque entrée apporte TOUTES ses variantes au pool ;
    # 3. random.choice dans le pool, et on ne retombe jamais sur la
    #    phrase exacte renvoyée au tirage précédent.
    best_score = max(candidates, key=lambda x: x[0])[0]
    try:
        logging.getLogger("komara.rag").info(
            "[RAG-GEN] Query=%s | Retrieved=%s",
            message[:80],
            max(candidates, key=lambda x: x[0])[2][:60],
        )
    except Exception:
        pass
    tied = [c for c in candidates if c[0] >= best_score - 1e-9]
    # BUG BOSS 07/10 (screenshot « c'est quoi un chatbot ») : la fiche dont
    # une variante est le mot seul « chatbot » fait ÉGALITÉ à 1.0 avec la
    # vraie définition, et random.choice tirait entre deux SUJETS différents
    # (réponses « mélangées »). On départage d'abord par proximité de
    # longueur : la question qui a autant de mots que le message gagne ;
    # le tirage anti-répétition ne joue qu'entre vraies paraphrases.
    if len(tied) > 1:
        n_msg = len(msg_tokens)
        def _gap(c):
            return abs(len(_tokenize(c[2])) - n_msg) if c[2] else 99
        best_gap = min(_gap(c) for c in tied)
        tied = [c for c in tied if _gap(c) == best_gap]
    pool: list[str] = []
    for _s, raw, _q in tied:
        if isinstance(raw, list):
            pool.extend(a for a in raw if a)
        elif raw:
            pool.append(raw)
    if not pool:
        return None
    if len(pool) == 1:
        pick = pool[0]
    else:
        pick = random.choice(pool)
        if pick == _LAST_ANSWER:
            # on évite de répéter la phrase d'avant, SAUF si le pool
            # ne contient qu'elle (entrées en double au texte identique)
            others = [a for a in pool if a != _LAST_ANSWER]
            if others:
                pick = random.choice(others)
    _LAST_ANSWER = pick
    return pick


# Compatibilité: garder score_match pour les imports existants (ancien format)
def score_match(user_message: str, keyword: str) -> float:
    """Score de compatibilité (ancien format unidirectionnel, pour tests)."""
    if not user_message or not keyword:
        return 0.0
    words_msg = _tokenize(user_message)
    words_kw = _tokenize(keyword)
    if not words_kw or not words_msg:
        return 0.0
    intersection = _fuzzy_intersection(words_msg, words_kw)
    return len(intersection) / len(words_kw)
