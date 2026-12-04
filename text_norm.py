"""Normalisations de texte d'Aya, nommées par ce qu'elles font.

Trois niveaux coexistent volontairement : les fusionner changerait le comportement
des règles (une comparaison stricte de confirmation n'a pas le droit d'ignorer les
accents, alors que la recherche tolérante en a besoin). Chaque module prend celui
qui lui convient, au lieu de réécrire sa propre version.
"""
from __future__ import annotations

import re
import unicodedata


def simple(texte: str) -> str:
    """Minuscules seulement. Pour comparer des listes fermées (« oui », « ok »)."""
    return (texte or "").casefold()


def sans_ponctuation(texte: str) -> str:
    """Minuscules, ponctuation remplacée par une espace, apostrophes gardées.

    Pour reconnaître un message court (« d'accord ! », « ok. ») sans perdre
    « d'accord » ni « c'est ».
    """
    return re.sub(r"[^\w\s']", " ", (texte or "").casefold()).strip()


def complete(texte: str) -> str:
    """Minuscules, sans accents, sans ponctuation, espaces réduits, arabe conservé.

    Pour la recherche tolérante : « Écrivez-moi » et « ecrivez moi » se rejoignent.
    """
    texte = unicodedata.normalize("NFD", (texte or "").casefold())
    texte = "".join(ch for ch in texte if unicodedata.category(ch) != "Mn")
    texte = re.sub(r"[^a-z0-9\u0600-\u06ff]+", " ", texte)
    return re.sub(r"\s+", " ", texte).strip()
