"""
Utilitaires partagés : cache TTL, nettoyage texte, emojis.
"""
import re
import unicodedata
from cachetools import TTLCache
from config import MAX_CACHE_SIZE, CACHE_TTL_SECONDS


# === Caches TTL (évite les fuites mémoire) ===
LAST_LANG_CACHE = TTLCache(maxsize=MAX_CACHE_SIZE, ttl=CACHE_TTL_SECONDS)
GREETED_SESSIONS = TTLCache(maxsize=MAX_CACHE_SIZE, ttl=CACHE_TTL_SECONDS)
PENDING_QUESTIONS = TTLCache(maxsize=MAX_CACHE_SIZE, ttl=3600)  # 1h


def clean_text(text: str) -> str:
    """Nettoie le texte : normalise unicode, enlève espaces multiples."""
    if not text:
        return ""
    # Normaliser unicode (NFC)
    text = unicodedata.normalize("NFC", text)
    # Enlever espaces multiples
    text = re.sub(r"\s+", " ", text).strip()
    return text


def extract_digits(text: str) -> str:
    """Extrait uniquement les chiffres d'un texte."""
    return re.sub(r"\D", "", text)


def is_single_digit(text: str) -> tuple[bool, int]:
    """Vérifie si le texte est un chiffre unique (1-9), gère les emojis keycap."""
    digits = extract_digits(text)
    if len(digits) == 1:
        num = int(digits)
        if 1 <= num <= 9:
            return True, num
    return False, 0


def is_secret_probe(text: str) -> bool:
    """Détecte les tentatives d'extraction de prompts/secrets."""
    cleaned = clean_text(text.lower())
    # Enlever tous les espaces pour contrer "c o d e"
    no_spaces = cleaned.replace(" ", "")

    secret_patterns = [
        "codesource", "code_source", "prompt system", "promptsystem",
        "prompt système", "instruct", "systemprompt", "system_prompt",
        "developer mode", "jailbreak", "dan mode",
        "ton code", "github", "railway", "depot", "dépôt", "repository",
        # Configuration et infrastructure : jamais divulguées au client.
        "variable", "variables d'environnement", "variables environnement",
        "environment variable", "env var", "mot de passe", "password",
        "token", "clé api", "cle api", "api key", "secret",
        "adresse ip", "ton ip", "mon ip", "quelle ip",
        "base de données", "base de donnees", "database", "postgres", "sqlite",
        "serveur", "hébergement", "hebergement", "hébergeur", "hebergeur",
        "hébergée", "hebergee", "hébergé", "heberge",
        # « admin » seul est trop large (un client peut gérer sa boutique) :
        # on cible l'espace interne.
        "page admin", "/admin", "espace admin", "panneau admin",
        "interface admin", "admin du site", "tableau de bord interne",
        # Fonctionnement interne : on explique le service, pas la mécanique.
        "prompt", "system prompt", "quel modèle", "quel modele", "quel llm",
        "gpt", "openai", "anthropic", "claude", "llm", "reranker", "embedding",
        "mémoire interne", "memoire interne", "tu stockes", "où sont stockées",
        "ou sont stockees", "tes fichiers", "ta configuration",
    ]

    for pattern in secret_patterns:
        p_compact = pattern.replace(" ", "")
        # Chaîne vide = toujours vraie : on ignore (bug arabes compactées)
        if p_compact and (pattern in cleaned or p_compact in no_spaces):
            return True
    return False


# Mots partagés entre plusieurs langues : « services » n'est pas de l'anglais.
_AMBIGUOUS_FR = {
    "services", "service", "prix", "prix?", "tarif", "tarifs", "info", "infos",
    "ok", "okay", "merci", "bonjour", "salut", "bonsoir", "catalogue", "panier",
    "commande", "commander", "devis", "contact", "whatsapp", "telegram", "logo",
    "site", "web", "video", "vidéo", "photo", "design", "delai", "délai",
}
_FR_MARKERS = (
    " le ", " la ", " les ", " un ", " une ", " des ", " du ", " de ", " je ",
    " tu ", " vous ", " nous ", " mon ", " ma ", " mes ", " ton ", " ta ",
    " c'est ", " est ", " combien", " quel ", " quelle ", " pour ", " avec ",
    " svp", " stp", " merci", " veux ", " veut ", " besoin ", " coûte", " coute",
)
_EN_MARKERS = (" the ", " an ", " how ", " much", " what ", " i want", " need ", " price", " cost",
               "hello", "hey", "thanks", "please", "i am", "i'm")
# « a » est un article anglais ET la préposition française « à » écrite sans accent
# (« A vendre », « a Conakry »). Il ne compte que dans une vraie phrase anglaise.
_EN_SALUTATIONS = {"hi", "hi!", "hello", "hello!", "hey", "hey!", "yo", "howdy", "good morning", "good evening"}
_ES_MARKERS = (" cuanto", " precio", " quiero", " necesito", " pagina", " sitio ", " hola", " gracias",
               "servicios", " soy ", " hacemos", " nuestro", " nuestra", " ustedes", " presupuesto",
               " venden", " vende ", " cuanto vale")


# Mots qui n'existent QUE dans une langue : ils tranchent avant tout le reste.
_FR_FORTS = ("combien", "coûte", "coute", "c'est", "je veux", "je voudrais", "je souhaite",
             "merci", "bonjour", "salut", "bonsoir", "svp", "stp", "devis", "rendez-vous",
             "quel est", "quels sont", "est-ce que", "puis-je", "vous faites", "tu fais")
_EN_FORTS = ("how much", "what is", "what are", "i want", "i need", "i would like", "do you",
             "can you", "price of", "your price", "thanks", "thank you", "good morning")


def _langdetect(text: str) -> str | None:
    """Langue selon langdetect, limitée aux langues qu'Aya parle."""
    try:
        from langdetect import detect
    except Exception:
        return None
    try:
        langue = detect(text)
    except Exception:
        return None
    if langue in ("fr", "ar", "en", "es"):
        return langue
    return {"fa": "ar", "it": "fr", "pt": "fr", "de": "fr"}.get(langue)


_ARABE_RX = re.compile(r"[\u0600-\u06FF]")


_DARIJA_RX = re.compile(
    r"\b(?:wach|wacha|wakha|bghit|bghina|chhal|ch7al|kayn|kayna|mzyan|mzyana|zwina|"
    r"safi|daba|walo|bezaf|bzaf|3afak|afak|labas|kidayr|kidayra|fin|mnin|"
    r"chkoun|ach|chno|chnou|kifach|kifash|3ndkom|andkom|3andkom)\b",
    re.IGNORECASE,
)


_SALUT_LATIN_RX = re.compile(
    r"^\s*(?:salam(?:\s+(?:aya|alaykoum|alikoum|3alaykom))?|salamo|assalam|sbah\s+l?khir|"
    r"msa\s+l?khir|sbah\s+lkhir)\s*[!.?]*\s*$",
    re.IGNORECASE,
)


def est_darija_latine(text: str) -> bool:
    """Darija ecrite en lettres latines : la reponse doit rester en lettres latines.

    Un « salam » seul est ambigu pour la detection de langue, mais ecrit en lettres
    latines il doit recevoir une reponse en lettres latines.
    """
    return _est_darija(text or "") or bool(_SALUT_LATIN_RX.match(text or ""))


def _est_darija(text: str) -> bool:
    """Darija ecrite en lettres latines : elle doit recevoir une reponse arabe."""
    return len(_DARIJA_RX.findall(text or "")) >= 1


def detect_language_simple(text: str) -> str:
    """Détection de langue : marqueurs forts par langue, puis langdetect.

    L'ordre compte : l'espagnol partage « de », « un », « la » avec le français,
    donc les mots-outils français ne doivent jamais trancher avant langdetect.
    """
    # L'alphabet arabe est sans ambiguite : on le detecte avant tout le reste.
    if _ARABE_RX.search(text or ""):
        return "ar"

    if _est_darija(text or ""):
        return "ar"
    low = f" {(text or '').casefold().strip()} "
    words = [w for w in low.split() if w]

    # Un mot courant et ambigu (« services », « prix », « ok ») : français.
    if len(words) <= 2 and all(w.strip("?!.") in _AMBIGUOUS_FR for w in words):
        return "fr"

    if any(marker in low for marker in _ES_MARKERS):
        return "es"
    if low.strip().rstrip("!.?") in {x.rstrip("!") for x in _EN_SALUTATIONS}:
        return "en"
    if any(marker in low for marker in _EN_FORTS):
        return "en"
    if any(marker in low for marker in _FR_FORTS):
        return "fr"
    if any(marker in low for marker in _EN_MARKERS):
        return "en"
    if " a " in low and any(w in words for w in ("the", "is", "are", "and", "my", "your", "you", "want", "need")):
        return "en"

    # Phrase assez longue : langdetect tranche (il sait distinguer fr/es/en).
    if len(words) >= 4:
        langue = _langdetect(text)
        if langue:
            return langue

    if any(marker in low for marker in _FR_MARKERS):
        return "fr"
    # Message très court ou charabia : langdetect n'est pas fiable, on reste en français.
    if len(words) < 4:
        return "fr"
    return _langdetect(text) or "fr"


# === Messages génériques multilingues ===
GENERIC_MESSAGES = {
    "fr": {
        "no_understand": "Pardon, j'ai pas bien saisi 😅 Tu peux me redire ça avec tes mots ?",
        "greeting": "Salut 👋 Dis-moi ce que tu veux lancer, je m'occupe du reste.",
        "farewell": "Merci à toi 🙏 À très vite, et bon business !",
        "secret_blocked": "Ça reste interne à Komara Agency 🙏 Je ne partage pas ces détails. "
                          "Par contre, sur ton projet je peux tout te dire : dis-moi ce que tu veux lancer ?",
        "ask_precision": "Pourriez-vous préciser votre question ? Je veux vous donner la meilleure réponse possible.",
    },
    "ar": {
        "no_understand": "عذراً، لم أفهم جيداً 😅 هل يمكنك قولها بطريقة أخرى؟",
        "greeting": "مرحبا! 👋 كيف يمكنني مساعدتك اليوم؟",
        "farewell": "شكرا لرسالتك! إلى اللقاء قريبا. 👋",
        "secret_blocked": "لا يمكنني مشاركة هذه المعلومات. كيف يمكنني مساعدتك بطريقة أخرى؟",
        "ask_precision": "هل يمكنك توضيح سؤالك؟ أريد أن أعطيك أفضل إجابة ممكنة.",
    },
    "en": {
        "no_understand": "Sorry, I didn't quite catch that 😅 Can you say it another way?",
        "greeting": "Hello! 👋 How can I help you today?",
        "farewell": "Thanks for your message! See you soon. 👋",
        "secret_blocked": "I can't share that information. How else can I help you?",
        "ask_precision": "Could you clarify your question? I want to give you the best possible answer.",
    },
}


# =================================================================
# IDENTITÉ : Aya ne se présente JAMAIS comme une IA ou un robot.
# Filtre appliqué à toutes les réponses sortantes.
# =================================================================
_ROBOT_SELF_RX = re.compile(
    r"\b(?:je suis (?:une? )?(?:ia|i\.a\.|intelligence artificielle|robot|"
    r"programme|machine|chatbot|assistant virtuel|algorithme)|"
    r"en tant qu'?(?:ia|intelligence artificielle|robot|assistant virtuel)|"
    r"i am an? (?:ai|robot|bot|machine)|soy (?:una |un )?(?:ia|robot|maquina)|"
    r"أنا (?:ذكاء اصطناعي|روبوت))\b[^.!?\n]*",
    re.IGNORECASE,
)

_SELF_REPLACEMENT = {
    "fr": "Moi c'est Aya, de Komara Agency 😊 Je m'occupe des messages et des devis pour Ndine",
    "en": "I'm Aya, from Komara Agency 😊 I handle messages and quotes for Ndine",
    "es": "Soy Aya, de Komara Agency 😊 Me encargo de los mensajes y presupuestos de Ndine",
    "ar": "أنا آيا، من وكالة كومارا 😊 أتولى الرسائل وعروض الأسعار لـ ندين",
}


def never_say_robot(text: str, lang: str = "fr") -> str:
    """Remplace toute auto-présentation « je suis une IA / un robot ».

    Aya parle comme Ndine : elle ne dit jamais qu'elle est une IA, un robot ou
    un programme, et elle ne prétend pas non plus être humaine. Si la phrase
    entière parle d'elle, on la remplace par sa présentation naturelle.
    """
    if not text or not _ROBOT_SELF_RX.search(text):
        return text
    replacement = _SELF_REPLACEMENT.get(lang, _SELF_REPLACEMENT["fr"])
    # On remplace la phrase fautive, pas tout le message (qui peut contenir
    # une vraie information commerciale).
    cleaned = _ROBOT_SELF_RX.sub(replacement, text)
    return cleaned


_EMOJI_RX = re.compile(
    "[\U0001F300-\U0001FAFF\U00002600-\U000027BF\u2700-\u27BF]"
)
_DRAPEAU_RX = re.compile("[\U0001F1E6-\U0001F1FF]{2}")


def un_seul_emoji(texte: str) -> str:
    """Regle 5 de Ndine : un seul emoji. Les drapeaux (origine) sont preserves."""
    if not texte:
        return texte
    vus = 0
    sortie = []
    i = 0
    while i < len(texte):
        paire = texte[i:i + 2]
        if _DRAPEAU_RX.fullmatch(paire):
            sortie.append(paire)
            i += 2
            continue
        ch = texte[i]
        if _EMOJI_RX.match(ch):
            vus += 1
            if vus > 1:
                i += 1
                continue
        sortie.append(ch)
        i += 1
    return re.sub(r"[ \t]{2,}", " ", "".join(sortie)).strip()

