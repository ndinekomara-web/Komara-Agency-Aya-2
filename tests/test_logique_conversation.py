"""La conversation doit se suivre : Aya retient ce qui est dit et n'y revient pas.

Reproduit la vidéo de Ndine (2 décembre) : après « vitrine » puis « d'accord »,
Aya ne doit ni redemander ce qui est déjà choisi, ni répondre à côté.
"""
import pytest

import app as aya
import chat_store
import client_memory
from fastapi.testclient import TestClient


@pytest.fixture()
def say(monkeypatch):
    monkeypatch.setattr(aya, "APP_ACCESS_TOKEN", "")
    monkeypatch.setattr(aya, "RESPONSE_DELAY_MIN", 0.0)
    monkeypatch.setattr(aya, "RESPONSE_DELAY_MAX", 0.0)
    client = TestClient(aya.app)

    def _say(text, session):
        return client.post("/api/chat", json={"message": text, "session_id": session}).json()["reply"]

    return _say


def _dialogue(say, session, messages):
    return [say(m, session) for m in messages]


def test_vitrine_choisie_est_retenue(say):
    """Après « une vitrine », Aya ne redemande plus vitrine ou boutique."""
    r = _dialogue(say, "l1", ["Je souhaite créer un site Web", "Une vitrine", "D'accord", "Un site"])
    assert "vitrine ou une boutique" not in r[2].lower(), r[2]
    assert "vitrine ou une boutique" not in r[3].lower(), r[3]


def test_dakkord_apres_le_prix_fait_avancer(say):
    """« D'accord » après le prix du site : on avance vers le devis, pas vers « bot, site, logo ? »."""
    r = _dialogue(say, "l2", ["Je souhaite créer un site Web", "Une vitrine", "D'accord"])
    assert "un bot, un site, un logo ou une affiche" not in r[2].lower(), r[2]
    assert any(m in r[2].lower() for m in ("devis", "numéro", "whatsapp", "activité", "prénom")), r[2]


def test_boutique_donne_la_boutique_pas_une_fiche_generale(say):
    """« Boutique » après la question vitrine/boutique : on parle de la boutique en ligne."""
    r = _dialogue(say, "l3", ["Je souhaite créer un site Web", "Boutique"])
    assert "boutique" in r[1].lower(), r[1]
    assert not r[1].startswith("Sites web"), "fiche brute affichée telle quelle : " + r[1][:60]


def test_je_ne_comprends_plus_rien_reformule_le_dernier_sujet(say):
    """Le client est perdu : Aya reformule SON dernier sujet, pas une phrase générique."""
    r = _dialogue(say, "l4", ["Je souhaite créer un site Web", "Une vitrine", "Je ne comprends plus rien"])
    assert "bots whatsapp qui vendent à ta place" not in r[2].lower(), r[2]
    assert "site" in r[2].lower() or "vitrine" in r[2].lower(), r[2]


def test_aucune_question_identique_deux_fois_de_suite(say):
    """Aya ne pose jamais deux fois la même question d'affilée."""
    session = "l5"
    msgs = ["Je souhaite créer un site Web", "Une vitrine", "D'accord", "Un site", "Je souhaite un site vitrine"]
    questions = []
    for m in msgs:
        rep = say(m, session)
        q = [s for s in rep.replace("\n", " ").split(".") if "?" in s]
        questions.append(q[-1].strip().casefold() if q else "")
    repetes = [q for i, q in enumerate(questions) if q and i and q == questions[i - 1]]
    assert not repetes, f"question répétée : {repetes}"


def test_le_detail_du_projet_est_memorise(say):
    """La mémoire retient « vitrine », pas seulement « site »."""
    say("Je souhaite créer un site Web", "l6")
    say("Une vitrine", "l6")
    profile = client_memory.get("l6")
    assert profile.get("service") == "site"
    assert profile.get("site_type") == "vitrine", profile


# ----------------------------------------------------- parcours supplémentaires
def test_logo_dakkord_repond_a_la_question_posee(say):
    """« Tu as déjà un nom ? » + « d'accord » : on demande le nom, pas l'activité."""
    r = _dialogue(say, "m1", ["Je veux un logo", "D'accord"])
    assert "nom" in r[1].lower(), r[1]
    assert "comme activité" not in r[1].lower(), r[1]


def test_changement_davis_ne_genere_pas_dimage(say):
    """« En fait je veux plutôt une affiche » est un choix de service, pas un ordre de création."""
    r = _dialogue(say, "m2", ["Je veux un logo", "En fait je veux plutôt une affiche"])
    assert "[[file:" not in r[1], r[1]
    assert "affiche" in r[1].lower() and "événement" in r[1].lower(), r[1]


def test_une_vraie_demande_de_creation_genere_toujours_une_image(say):
    import message_router
    assert message_router._demande_image("fais-moi un logo pour ma boutique")
    assert not message_router._demande_image("En fait je veux plutôt une affiche")
    assert not message_router._demande_image("je veux un logo")


def test_choix_repete_ne_tombe_jamais_sur_une_fiche_brute(say):
    """« Boutique » dit trois fois : jamais la fiche « Sites web » telle quelle."""
    r = _dialogue(say, "m3", ["Je souhaite un site", "Boutique", "Un site", "Boutique", "Boutique"])
    for rep in r[3:]:
        assert not rep.startswith("Un site vitrine pour présenter"), rep
        assert not rep.startswith("Sites web"), rep


def test_troisieme_repetition_propose_une_sortie(say):
    """Au 3e tour sur la même question, Aya propose le numéro / Ndine au lieu de tourner en rond."""
    r = _dialogue(say, "m4", ["Je souhaite un site", "Boutique", "Boutique", "Boutique", "Boutique"])
    assert any(("numéro" in x.lower() or "ndine" in x.lower()) for x in r[3:]), r[3:]


def test_les_reponses_ne_s_empilent_pas(say):
    """Une réponse ne contient jamais deux fois la même phrase d'ouverture."""
    r = _dialogue(say, "m5", ["Je souhaite créer un site Web", "Une vitrine", "D'accord", "Un site", "Un site", "Un site"])
    for rep in r:
        assert rep.count("Oui, c'est bien") <= 1, rep


def test_un_mot_de_service_n_est_pas_une_activite(say):
    """« Un site » n'est pas l'activité du client : Aya ne passe pas au numéro pour autant."""
    r = _dialogue(say, "m6", ["Je souhaite créer un site Web", "Une vitrine", "D'accord", "Un site"])
    assert "laisse-moi ton numéro" not in r[3].lower(), r[3]


def test_je_vends_des_habits_est_bien_une_activite(say):
    """Une vraie description d'activité fait avancer vers le numéro."""
    r = _dialogue(say, "m7", ["Je veux un bot", "Vendre", "Je vends des habits"])
    assert "numéro" in r[2].lower() or "whatsapp" in r[2].lower(), r[2]
