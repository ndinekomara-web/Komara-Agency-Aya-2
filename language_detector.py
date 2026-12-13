"""
Détection de langue améliorée avec gestion des caractères arabes.
"""
import re
from utils import detect_language_simple, LAST_LANG_CACHE


_ARABE = re.compile(r'[\u0600-\u06FF\u0750-\u077F\u08A0-\u08FF]')
_SALAM = re.compile(r"\s*(salam|salam\s*aleykoum|salam\s*alaykoum|slm|salam\s*3likoum)\s*[!.?]*\s*")

# Langues établies par une vraie phrase (3 mots ou plus), par conversation.
_LANGUE_ETABLIE: dict = {}


def _nb_mots(text: str) -> int:
    return len(re.findall(r"[^\W\d_]+", (text or "").casefold()))


def detect_language(text: str, chat_id: int = None) -> str:
    """
    Détecte la langue d'un message.

    Recalculée à chaque message : un « Hi » de politesse n'enferme plus un client
    francophone en anglais. Un message court et ambigu (« ok », « 2 ») garde la langue
    qu'une vraie phrase (3 mots ou plus) a établie plus tôt dans la conversation.
    """
    lang = detect_language_simple(text)

    if _SALAM.fullmatch((text or "").casefold()):
        lang = "ar"
    if _ARABE.search(text or ""):
        lang = "ar"

    if chat_id:
        if _nb_mots(text) >= 3 or lang == "ar":
            _LANGUE_ETABLIE[chat_id] = lang
        elif _nb_mots(text) <= 2 and lang == "fr" and _LANGUE_ETABLIE.get(chat_id) in ("ar", "es"):
            # Message court sans indice : on reste dans la langue déjà établie.
            lang = _LANGUE_ETABLIE[chat_id]
        LAST_LANG_CACHE[chat_id] = lang

    return lang


def change_language(chat_id: int, new_lang: str):
    """Change la langue préférée d'un chat (choix explicite du client)."""
    LAST_LANG_CACHE[chat_id] = new_lang
    _LANGUE_ETABLIE[chat_id] = new_lang


def get_language(chat_id: int) -> str:
    """Récupère la langue actuelle d'un chat."""
    from config import DEFAULT_LANGUAGE
    return LAST_LANG_CACHE.get(chat_id, DEFAULT_LANGUAGE)
