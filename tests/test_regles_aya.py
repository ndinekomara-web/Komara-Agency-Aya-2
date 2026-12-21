"""Les 8 regles de ton donnees par Ndine le 21 decembre 2026."""
import llm_local
from utils import detect_language_simple, un_seul_emoji


def test_les_huit_regles_sont_dans_le_prompt():
    prompt = llm_local._CONSIGNE
    assert "langue du client" in prompt
    assert "darija" in prompt
    assert "2 a 3 phrases" in prompt
    assert "ne repetes jamais la meme phrase" in prompt
    assert "seul emoji" in prompt
    assert "en tant qu'IA" in prompt
    assert "prix invente" in prompt
    assert "tes propres mots" in prompt


def test_un_seul_emoji_et_drapeau_preserve():
    sortie = un_seul_emoji("Salut 👋 je suis Aya 😊 de Komara 🇬🇳")
    assert sortie.count("👋") == 1
    assert "😊" not in sortie
    assert "🇬🇳" in sortie


def test_darija_latine_envoyee_en_arabe():
    for phrase in ("wach kayn chi site", "bghit wahed logo", "chhal hadi"):
        assert detect_language_simple(phrase) == "ar", phrase
    assert detect_language_simple("bonjour ça va") == "fr"
