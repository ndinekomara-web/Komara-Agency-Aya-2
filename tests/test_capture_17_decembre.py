"""Non-regression : la conversation de la capture du 17 decembre.

Aya repondait « Un projet de logo » a quelqu'un qui parlait d'agents IA, reclamait
l'acompte des qu'il corrigeait (« pas un logo mais plutot chatbot »), et prenait
« Tu connais l'Afrique » pour « Tu me connais ».
"""
import client_memory
import seed_engine


# ------------------------------------------------------------------ service compris
def _apprend(texte, profil=None):
    return client_memory.learn("test-capture", texte, profil if profil is not None else {})


def test_agents_ia_au_pluriel_sont_un_chatbot():
    for phrase in (
        "Mon projet vise à révolutionner, les chat via des agents ia",
        "je veux des agents IA pour mon commerce",
        "j'aimerais un assistant virtuel",
        "des chatbots pour mes clients",
        "une ia conversationnelle",
    ):
        assert _apprend(phrase)["service"] == "chatbot", phrase


def test_service_refuse_n_est_pas_retenu():
    profil = {"service": "logo"}
    _apprend("Pas un logo mais plutôt chatbot", profil)
    assert profil["service"] == "chatbot"


def test_negation_sans_nouveau_service_ne_change_rien():
    profil = {"service": "chatbot"}
    _apprend("pas un logo", profil)
    assert profil["service"] == "chatbot"


def test_logo_reste_logo_sans_negation():
    assert _apprend("Combien coûte un logo")["service"] == "logo"
    assert _apprend("j'ai un bot et je veux un logo")["service"] == "logo"


# --------------------------------------------------------- le tunnel ne reste pas bloque
def test_changer_de_service_sort_du_closing():
    profil = {"service": "logo", "stage": "closing", "relances": {"x": 2}}
    _apprend("plutôt un chatbot", profil)
    assert profil["service"] == "chatbot"
    assert profil["stage"] == "besoin", "l'acompte ne se demande pas pour un projet a peine decrit"
    assert profil["relances"] == {}


def test_meme_service_garde_son_etape():
    profil = {"service": "logo", "stage": "closing"}
    _apprend("oui pour le logo", profil)
    assert profil["stage"] == "closing"


# ----------------------------------------------- « tu connais X » n'est pas « tu me connais »
def test_question_de_culture_generale_ne_prend_pas_la_fiche_tu_me_connais():
    seed_engine.reload()
    for phrase in ("Tu connais l'Afrique", "Tu connais Paris", "Tu connais le Maroc ?", "Tu connais la Guinée"):
        hit = seed_engine.find_answer(phrase, "fr")
        assert not hit or "connais" not in (hit.get("question") or "").lower(), phrase


def test_tu_me_connais_repond_toujours():
    seed_engine.reload()
    for phrase in ("Tu me connais", "tu me connais ?", "est-ce que tu me connais"):
        hit = seed_engine.find_answer(phrase, "fr")
        assert hit and "première fois" in hit["answer"], phrase
