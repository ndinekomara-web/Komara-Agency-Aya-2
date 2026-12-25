"""
Routeur de messages : découpe la logique de _process_text en fonctions modulaires.
Chaîne de responsabilité pour traiter les messages dans le bon ordre.
"""
import os
import re
import appointments
import aya_seed
import brain_local
import files_kind
import images_ia
import llm_local
import opening_hours
import followups
import sales_guard
import tracking
import utils
from utils import clean_text, is_secret_probe, GENERIC_MESSAGES
from language_detector import detect_language
from pending_question import get_pending, is_valid_answer, clear_pending
from logical_steps import process_devis_step, get_flow_state, start_devis_flow
from farewell_guard import is_farewell, get_farewell_response
from sector_reply import get_sector_response
import seed_engine
import checkout
import client_memory
import conversation
import closer_skills
import phone_validation
import chat_store


_PHONE_THANKS = {
    "fr": "Bien reçu 🙌 J'ai noté ton numéro, l'équipe Komara te contacte rapidement. On prépare quoi en premier ?",
    "en": "Got it 🙌 I saved your number, the Komara team will reach out shortly. What should we prepare first?",
    "es": "Anotado 🙌 El equipo de Komara te contacta pronto. ¿Qué preparamos primero?",
    "ar": "تم الحفظ 🙌 سيتواصل فريق كومارا قريباً. ماذا نحضر أولاً؟",
}


_CANCEL_MSG = {
    "fr": "D'accord, on laisse le devis de côté. Dis-moi ce qui t'intéresse 👇",
    "en": "Alright, let's drop the quote. Tell me what you need 👇",
    "es": "De acuerdo, dejamos el presupuesto. Dime qué necesitas 👇",
    "ar": "حسناً، نترك عرض السعر. أخبرني بما تحتاجه 👇",
}
_CANCEL_RX = re.compile(r"\b(annul\w*|stop|abandon\w*|laisse tomber|cancel)\b", re.I)


def _is_cancel(text: str) -> bool:
    return bool(_CANCEL_RX.search(text))


_PHONE_RX = re.compile(r"(?:\+|00)?\d[\d\s.\-]{6,}\d")


_RDV = re.compile(r"\b(rendez[- ]?vous|rdv|appointment|reserver|r[ée]server un appel)\b", re.I)
_SUIVI = re.compile(r"\b(suivi|o[ùu] est ma commande|ma commande|statut de (ma|la) commande|"
                    r"commande en cours|tracking)\b", re.I)


def _is_rdv_intent(text: str) -> bool:
    return bool(_RDV.search(text or ""))


def _is_tracking_intent(text: str) -> bool:
    return bool(_SUIVI.search(text or ""))


_RX_AGENCE_ADRESSE = re.compile(
    r"\b(vous\s+(?:etes|êtes)\s+bas[ée]s?|ou\s+(?:etes|êtes)[- ]vous|vous\s+(?:etes|êtes)\s+ou\b|"
    r"votre\s+adresse|c.est\s+quoi\s+votre\s+adresse|vous\s+travaillez\s+(?:depuis|d.ou))",
    re.IGNORECASE,
)
_RX_AGENCE_SITE = re.compile(
    r"\b(votre\s+site(?:\s+(?:web|internet|officiel))?|l.adresse\s+de\s+votre\s+site|votre\s+adresse\s+web)",
    re.IGNORECASE,
)

# Le client repose la meme question : on repond autrement, sans rien inventer.
_ACCROCHE_RX = re.compile(
    r"^(?:(?:je te le redis simplement|pour (?:etre|être) clair|en r[ée]sum[ée]|je reprends|"
    r"sans jargon|pardon,?\s*je reprends simplement)\s*[:\u263a\U0001F60A\U0001F60B\u270D\U0001F91D\s]*)+",
    re.IGNORECASE,
)

_ENTETES_RELANCE = (
    "Je te le redis simplement 😊 ",
    "Pour être clair : ",
    "En résumé : ",
    "Je reprends : ",
    "Sans jargon : ",
)


def _reformuler_si_repetition(message: str, profile: dict) -> str:
    """Meme reponse que la precedente : on la reformule au lieu de la recopier.

    On ne touche qu'aux mots d'accroche et on garde la phrase porteuse de faits :
    aucun prix, aucun delai, aucun service n'est invente.
    """
    if not message:
        return message
    actuelle = message.strip()
    # On compare a toutes les reponses deja envoyees dans ce fil, pas seulement
    # la derniere : sinon la 3e repetition identique repartait telle quelle.
    vues = list(profile.get("reponses_vues") or [])
    if not vues and profile.get("derniere_reponse"):
        vues = [profile["derniere_reponse"]]
    deja = any(actuelle[:150] == str(v).strip()[:150] for v in vues)
    if not deja:
        vues.append(actuelle)
        profile["reponses_vues"] = vues[-6:]
        return message
    n = len(vues) - 1  # une accroche differente a chaque repetition
    profile["relances_repetition"] = n + 1
    entete = _ENTETES_RELANCE[n % len(_ENTETES_RELANCE)]
    # Une reponse qui commence deja par une accroche ne doit pas en recevoir une
    # deuxieme : « Pour etre clair : Pardon, je reprends simplement » (vu en direct).
    actuelle = _ACCROCHE_RX.sub("", actuelle).strip() or actuelle
    phrases = [p.strip() for p in re.split(r"(?<=[.!?])\s+", actuelle) if p.strip()]
    if not phrases:
        return message
    coeur = phrases[0]
    question = phrases[-1] if len(phrases) > 1 and phrases[-1].endswith("?") else ""
    texte = f"{entete}{coeur}"
    vues.append(texte)
    profile["reponses_vues"] = vues[-6:]
    if question and question != coeur:
        texte = f"{texte} {question}"
    return texte


_AGENCE_REPONSES = {
    "adresse": {
        "fr": "Nous travaillons à distance 😊 Komara Agency 🇬🇳 est une agence digitale guinéenne : "
              "tout se fait en ligne, où que tu sois. Tu as un projet en tête ?",
        "en": "Komara Agency is a Guinean digital agency 🇬🇳 Ndine, the founder, is currently "
              "in Morocco, and we work online and remotely with clients everywhere. "
              "Want to see our work, or talk to Ndine directly on WhatsApp ?",
        "ar": "كومارا إيجنسي وكالة رقمية غينية 🇬🇳 المؤسس ندين موجود حاليا في المغرب، ونعمل "
              "عبر الإنترنت وعن بعد مع عملاء في كل مكان. هل تريد رؤية أعمالنا أو التحدث "
              "مباشرة مع ندين على واتساب؟",
    },
    "site": {
        "fr": "Notre site : https://komaraagency.github.io/komara-agency-site/ "
              "Tu y trouves les services, les tarifs et le formulaire de devis. "
              "Je te donne aussi le WhatsApp de Ndine ?",
        "en": "Our site: https://komaraagency.github.io/komara-agency-site/ "
              "You will find the services, the prices and the quote form there. "
              "Shall I give you Ndine's WhatsApp too ?",
        "ar": "موقعنا: https://komaraagency.github.io/komara-agency-site/ "
              "تجد فيه الخدمات والأسعار واستمارة طلب عرض السعر. هل أعطيك رقم واتساب ندين أيضاً؟",
    },
}


def _reponse_agence(text: str, lang: str) -> str | None:
    """Repond aux questions sur l'agence elle-meme, quel que soit le projet en cours."""
    propre = (text or "").strip()
    if not propre:
        return None
    if _RX_AGENCE_SITE.search(propre):
        table = _AGENCE_REPONSES["site"]
    elif _RX_AGENCE_ADRESSE.search(propre):
        table = _AGENCE_REPONSES["adresse"]
    else:
        return None
    return table.get(lang) or table["fr"]


def _base_publique() -> str:
    """Adresse publique de l'app, pour que le client puisse ouvrir le lien."""
    for nom in ("PUBLIC_BASE_URL", "RAILWAY_PUBLIC_DOMAIN", "APP_BASE_URL"):
        valeur = (os.getenv(nom) or "").strip().rstrip("/")
        if valeur:
            if not valeur.startswith("http"):
                valeur = "https://" + valeur
            return valeur
    # Aucune adresse de production dans le depot : elle se declare dans Railway.
    return ""


def _devis_lien(chat_id, profile, lang: str) -> str:
    """Crée le devis et renvoie son lien, à ajouter à la réponse."""
    service = profile.get("service", "") or "projet"
    chat_store.add_quote(str(chat_id), service, profile.get("budget", ""), lang)
    rows = chat_store.quotes(1)
    if not rows:
        return ""
    qid = int(rows[0]["id"])
    lien = f"{_base_publique()}/api/quotes/{qid}/devis.pdf?session_id={chat_id}"
    return (
        f"\n\nTon devis est prêt, tu peux le télécharger ici : {lien}\n"
        "Ndine te confirme le délai sur WhatsApp."
    )


def _digits(value: str) -> str:
    return "".join(ch for ch in str(value or "") if ch.isdigit())


def _is_team_number(phone: str) -> bool:
    """Vrai si le numéro est celui de l'équipe (lu dans KOMARA_WHATSAPP)."""
    import os

    team = _digits(os.getenv("KOMARA_WHATSAPP", ""))
    given = _digits(phone)
    return bool(team) and len(given) >= 8 and (given == team or given.endswith(team[-9:]))


def _looks_like_phone(text: str) -> bool:
    """Un numéro dans un message court (« mon numero est 620123456 »)."""
    stripped = text.strip()
    if len(stripped) > 45:
        return False
    match = _PHONE_RX.search(stripped)
    if not match:
        return False
    digits = sum(ch.isdigit() for ch in match.group(0))
    return 8 <= digits <= 15


def route_message(chat_id: int, user_text: str, bot_send_func) -> bool:
    """
    Route un message texte vers le bon handler.

    Args:
        chat_id: ID du chat
        user_text: Texte du message
        bot_send_func: Fonction pour envoyer une réponse (bot.send_message)

    Returns:
        True si le message a été traité, False sinon
    """
    # 1. Nettoyage
    text = clean_text(user_text)
    if not text:
        return False

    # 2. Détection de langue
    lang = detect_language(text, chat_id)

    # 2b. Mémoire du client : on retient ce qu'il dit, on charge ce qu'on sait déjà.
    profile = client_memory.get(str(chat_id))
    welcome_back = conversation.greeting_prefix(profile) if profile.get("turns", 0) > 0 else ""
    before = dict(profile)
    profile = client_memory.learn(str(chat_id), text, profile)

    def nonlocal_welcome_off() -> None:
        nonlocal welcome_back
        welcome_back = ""

    def reply(message: str) -> bool:
        """Envoie la réponse et enregistre la mémoire (une seule fois par tour)."""
        message = _reformuler_si_repetition(message, profile)
        if welcome_back and not message.startswith("Content de te revoir"):
            message = welcome_back + message
        # Aya ne se présente jamais comme une IA ou un robot.
        message = utils.never_say_robot(message, lang)
        message = utils.un_seul_emoji(message)
        conversation.remember_question(profile, message)
        # Trace de la dernière réponse : permet de comprendre « 2 » après une liste.
        profile["derniere_reponse"] = message[-800:]
        client_memory.save(str(chat_id), profile)
        bot_send_func(chat_id, message)
        return True

    # 2c. Darija en lettres latines : meme alphabet que le client, avant toute autre
    #     regle (sinon une fiche arabe ou « je n'ai pas compris » en lettres arabes).
    if utils.est_darija_latine(text):
        bas = text.casefold()
        for questions, reponse in aya_seed.SEED_QR_DARIJA_LATINE:
            if any(q in bas for q in questions):
                return reply(reponse)

    # 2c. Salutation ou « comment tu vas » : on répond humainement.
    small_talk = conversation.wellbeing_reply(text, profile, lang)
    if small_talk:
        return reply(small_talk)

    # 3. Sécurité : bloquer les tentatives d'extraction de prompts
    if is_secret_probe(text):
        bot_send_func(chat_id, GENERIC_MESSAGES[lang]["secret_blocked"])
        return True

    # 3b. Demandes interdites (faux documents, piratage, deepfakes...)
    if closer_skills.is_offlimits(text):
        bot_send_func(chat_id, closer_skills.refusal_message(lang))
        return True

    # 3c. Client mécontent : empathie + passage direct au boss
    if closer_skills.is_negative_emotion(text):
        bot_send_func(chat_id, closer_skills.empathy_message(lang))
        return True

    # 3d. Numéro de téléphone laissé par le client : on le garde pour l'équipe
    if _looks_like_phone(text):
        valid, _reason = phone_validation.check(text)
        if valid:
            phone = phone_validation.normalize(text)
            # C'est le numéro de l'équipe Komara : un client ne le donne jamais pour lui.
            # On ne l'enregistre pas comme un lead, on demande SON numéro.
            if _is_team_number(phone):
                profile["phone"] = before.get("phone", "")
                return reply(
                    "Ce numéro, c'est celui de l'équipe Komara 😊 "
                    "Donne-moi ton propre numéro WhatsApp, pour que Ndine puisse te contacter."
                )
            # Même numéro déjà enregistré dans cette conversation : on ne le redemande pas.
            # (on compare avec le numéro d'AVANT ce message : la mémoire vient de l'enregistrer)
            if before.get("phone") and _digits(before["phone"]) == _digits(phone):
                return reply(
                    "C'est déjà noté 👍 Ndine te contacte très vite. "
                    "Si tu as autre chose à ajouter pour ton projet, dis-moi."
                )
            chat_store.add_lead(chat_id, phone, text)
            try:
                import notify

                notify.phone_captured(str(chat_id), phone)
            except Exception:
                pass
            profile["phone"] = phone
            profile["open_question"] = ""
            client_memory.set_stage(profile, "closing")

            # Relances J+1 / J+3 programmées automatiquement
            try:
                followups.plan(1, str(chat_id), phone, profile.get("service", ""))
            except Exception:
                pass

            base = conversation.phone_thanks(profile, lang) or _PHONE_THANKS.get(lang, _PHONE_THANKS["fr"])
            # Devis envoyé tout de suite dans la conversation (aucune vente, aucun paiement)
            try:
                lien = _devis_lien(chat_id, profile, lang)
            except Exception:
                lien = ""
            return reply(f"{base}{lien}")

    # 3z. Rendez-vous : le client choisit un créneau réel
    if lang == "fr":
        choix = appointments.choisir(profile, text)
        if choix:
            rdv = appointments.reserver(str(chat_id), choix, profile)
            client_memory.save(str(chat_id), profile)
            return reply(
                f"C'est noté 🙌 Rendez-vous {rdv['human']}. "
                "Ndine te le confirme sur WhatsApp. Tu veux ajouter quelque chose ?"
            )
        # Créneaux déjà proposés : « autre moment » donne les suivants, sans repartir de zéro.
        if profile.get("rdv_slots") and appointments.autre_moment(text):
            return reply(appointments.proposer(profile, suivants=True))
        if _is_rdv_intent(text):
            return reply(appointments.proposer(profile))

    # 3y. Suivi de commande côté client
    if lang == "fr" and _is_tracking_intent(text):
        ref = "".join(c for c in text if c.isdigit())
        return reply(tracking.reponse(ref, profile.get("phone", "")))

    # 4b. Mode devis : aucune vente directe, aucune prise de commande.
    # 3d-bis. Paiement en ligne suspendu : on n'encaisse rien, on renvoie à Ndine.
    if not sales_guard.paiement_en_ligne() and sales_guard.is_payment(text):
        chat_store.add_alert("paiement", "Demande de paiement en ligne",
                             f"Session {chat_id} : {user_text[:120]}")
        return reply(sales_guard.payment_reply(profile, lang))

    # 3d-ter. Mode devis seulement (optionnel) : aucune vente, tout part à Ndine.
    if not sales_guard.ventes_directes() and sales_guard.is_purchase(text):
        return reply(sales_guard.redirect_reply(profile, lang))

    # 3e. Hors horaires (08h-23h) : on note, on ne prend aucune commande.
    if not opening_hours.is_open() and _est_demande_commerciale(user_text):
        profil_service = (profile or {}).get("service", "")
        chat_store.add_alert("hors_horaires", f"Demande hors horaires : {user_text[:80]}",
                             f"Service : {profil_service or 'à préciser'}")
        bot_send_func(chat_id, opening_hours.closed_reply(lang, profil_service))
        return True

    # 3f. Le client envoie un lien : on l'accueille, sans inventer ce qu'il contient.
    if files_kind.is_link(user_text):
        lien = files_kind.first_link(user_text)
        bot_send_func(chat_id, (
            f"J'ai bien ton lien 📎 {lien}\n\n"
            "Dis-moi ce que je dois en faire : m'en inspirer pour un visuel, reprendre le contenu sur ton site, "
            "ou le garder pour ton dossier ?"
        ))
        return True

    # 3g. Génération d'image gratuite (Pollinations, sans clé) si le client le demande.
    if images_ia.disponible() and _demande_image(user_text):
        service = brain_local.service_demande(user_text) or "logo"
        resultat = images_ia.generer(user_text, (profile or {}).get("sector", ""), service)
        if resultat:
            upload_id, nom = resultat
            bot_send_func(chat_id, (
                f"Voilà une première piste pour {service} 🎨\n\n"
                "C'est une proposition de départ, pas le visuel final : on l'ajuste avec toi "
                "(couleurs, texte, style). Tu veux qu'on parte là-dessus ?"
            ))
            bot_send_func(chat_id, f"[[file:{upload_id}:img:{nom}]]")
            return True

    # 4c. Commande guidée en cours (panier -> nom -> livraison -> confirmation)
    if checkout.in_checkout(chat_id):
        order_reply = checkout.step(chat_id, text, lang)
        if order_reply:
            bot_send_func(chat_id, order_reply)
            return True

    # 4c. Question factuelle sur l'AGENCE (adresse, site officiel) : elle passe avant
    #     le tunnel, sinon « quel est votre site web ? » etait lu comme « je veux un site »
    #     et le client recevait un prix au lieu de l'adresse demandee.
    reponse_agence = _reponse_agence(text, lang)
    if reponse_agence:
        bot_send_func(chat_id, reponse_agence)
        return True

    # 4d. Catalogue, panier, ajout, commande
    shop_reply = checkout.handle(chat_id, text, lang)
    if shop_reply:
        bot_send_func(chat_id, shop_reply)
        return True

    # 4e. Remerciement pur : on ferme proprement, même si une question est en attente.
    #     Sans ça, « Ok merci beaucoup » etait lu comme un « oui » et Aya renvoyait
    #     un prix et une demande de numero apres un au revoir.
    if is_farewell(text, lang) and _merci_seul(text):
        bot_send_func(chat_id, get_farewell_response(lang))
        return True

    # 5. Vérifier les questions en attente
    pending = get_pending(chat_id)
    if pending:
        is_valid, answer = is_valid_answer(chat_id, text)
        if is_valid:
            # Traiter la réponse
            flow_response = process_devis_step(chat_id, text, lang)
            if flow_response:
                bot_send_func(chat_id, flow_response)
                return True

    # 6. Vérifier les flux actifs (devis, etc.)
    flow = get_flow_state(chat_id)
    if flow and _is_cancel(text):
        from logical_steps import clear_flow_state
        clear_flow_state(chat_id)
        clear_pending(chat_id)
        bot_send_func(chat_id, _CANCEL_MSG.get(lang, _CANCEL_MSG["fr"]))
        return True
    if flow:
        flow_response = process_devis_step(chat_id, text, lang)
        if flow_response:
            bot_send_func(chat_id, flow_response)
            return True

    # 3d-bis. Le client demande un lien ou dit ne pas l'avoir reçu : réponse honnête.
    link_reply = conversation.reply_link_question(text, profile)
    if link_reply:
        return reply(link_reply)

    # 3d-choix. « boutique » / « vitrine » seul, pendant qu'on parle d'un site : on avance.
    if lang == "fr":
        choix = conversation.choix_type_de_site(profile, text)
        if choix:
            return reply(choix)

    # 3d-repete. « un site » répété pendant qu'on parle déjà du site : on reste dans le fil.
    if lang == "fr":
        repete = conversation.repetition_du_sujet(profile, text)
        if repete:
            return reply(repete)

    # 3d-slash. « /google », « /start » : une commande, pas une phrase. On répond utilement.
    if conversation.is_slash_command(text):
        return reply(conversation.reply_slash_command(text))

    # 3d-capacite. « Tu peux me générer une image ? » : oui, et on demande quel visuel.
    if lang == "fr" and conversation.is_image_capacity_question(text):
        return reply(conversation.reply_image_capacity(profile))

    # 3d-abandon. « oublie », « laisse tomber » : on lâche le sujet, on n'insiste pas.
    if lang == "fr" and conversation.is_abandon(text):
        return reply(conversation.reply_abandon(profile))

    # 3d-perdu. « Je ne comprends plus rien » : on reformule le dernier sujet, simplement.
    if lang == "fr" and conversation.is_perdu(text):
        simplifie = conversation.reply_perdu(profile)
        if simplifie:
            return reply(simplifie)

    # 3d-ter. Simple confirmation (« d'accord », « ok ») : on réagit à ce qui précède.
    if lang == "fr" and conversation.is_confirmation(text) and profile.get("turns", 0) >= 1:
        confirmed = conversation.reply_confirmation(profile)
        if confirmed:
            return reply(confirmed)

    # 3d-00. Le client se présente ou décrit son activité : on accueille, on avance.
    if lang == "fr" and conversation.is_introduction(text):
        intro_reply = conversation.reply_introduction(profile, text, before)
        if intro_reply:
            return reply(intro_reply)

    # 3d-0. Un client connu dit bonjour : salutation personnalisée, une seule voix.
    if lang == "fr" and conversation.is_greeting_only(text):
        known = conversation.reply_returning_greeting(profile)
        if known:
            nonlocal_welcome_off()
            return reply(known)

    # 3d-pre-num. « 1 », « 2 »… en réponse à une liste de services, toutes langues.
    num = conversation.choix_numerique(profile, text, lang)
    if num:
        return reply(num)

    # 3d-pre. Le client répond à la question qu'Aya vient de poser.
    if lang == "fr":
        answered = conversation.reply_to_last_question(profile, text)
        if answered:
            return reply(answered)

    # 3d-quater. Le client exprime un projet : on répond en vendeur, pas en dictionnaire.
    if lang == "fr" and conversation.is_buy_intent(text):
        buy_reply = conversation.reply_buy_intent(profile, text)
        if buy_reply:
            return reply(buy_reply)

    # 3e. Demande de devis explicite : parcours guidé (service, budget, confirmation)
    if is_quote_intent(text) and not get_flow_state(chat_id):
        bot_send_func(chat_id, start_devis_flow(chat_id, lang))
        return True

    # 3f. Connaissances écrites par l'équipe via /admin : elles font foi
    admin_answer = seed_engine.find_admin_answer(text, lang)
    if admin_answer:
        return reply(conversation.build_reply(profile, "admin:" + admin_answer[:40], "", admin_answer))

    # 4b. Adieux (repli si le seed n'a pas de fiche)
    # Un « merci » qui accompagne une vraie question (« merci, combien pour un site ? »)
    # n'est pas un adieu : sinon Aya dit au revoir au lieu de repondre.
    if is_farewell(text, lang) and _merci_seul(text):
        bot_send_func(chat_id, get_farewell_response(lang))
        return True

    # 4. Réponses d'Aya (seed) : prioritaires, y compris « merci » / « au revoir »
    #    qui ont leur propre fiche au ton de l'agence. Un parcours en cours
    #    (devis) garde la main, voir plus bas.
    in_flow = bool(get_flow_state(chat_id)) or bool(get_pending(chat_id))
    if not in_flow:
        seed_hit = seed_engine.find_answer(text, lang)
        if seed_hit:
            title = seed_hit.get("question") or ""
            topic = title or seed_hit["answer"][:40]
            return reply(
                conversation.build_reply(
                    profile, topic, title, seed_hit["answer"], first_message=False, lang=lang
                )
            )

    # 8. Connaissances ajoutées via /admin + anciens fichiers génériques
    rag_response = get_sector_response(text, lang)
    if rag_response:
        # Même traitement que les fiches : titre de document retiré, question retenue,
        # profil sauvegardé. Avant, ce chemin ne retenait rien et la suite perdait le fil.
        return reply(conversation.clean_answer(rag_response))

    # 9. Modèle local (téléphone, optionnel) : seulement si le lien est réglé.
    #    Délai court et appels limités : téléphone éteint = Aya répond quand même.
    if llm_local.disponible():
        locale = llm_local.demander(user_text, lang, profile)
        if locale:
            locale = utils.never_say_robot(locale, lang)
            conversation.remember_question(profile, locale)
            profile["derniere_reponse"] = locale[-800:]
            client_memory.save(str(chat_id), profile)
            bot_send_func(chat_id, locale)
            return True

    # 10. Aucune fiche ne répond : on reprend le fil, sinon on propose nos services.
    if lang == "fr":
        reprise = conversation.reprise_du_fil(profile)
        if reprise:
            return reply(reprise)
    # Rien ne répond : plutôt qu'une phrase d'échec, on propose ce qu'on sait faire.
    return reply(conversation.reply_inconnu(profile, lang))


_QUOTE_PATTERNS = (
    "devis", "quote", "quotation", "estimation", "offre de prix",
    "عرض سعر", "تسعير", "سعر خاص",
)


def is_quote_intent(text: str) -> bool:
    """Détecte une demande de devis explicite (et non une simple question de prix)."""
    lowered = text.casefold()
    return any(pattern in lowered for pattern in _QUOTE_PATTERNS)


def handle_punctuation_only(text: str) -> bool:
    """Vérifie si le message ne contient que de la ponctuation."""
    cleaned = re.sub(r'[^\w\s]', '', text)
    return len(cleaned.strip()) == 0


def handle_greeting(text: str, lang: str) -> str | None:
    """Détecte et répond aux salutations."""
    greetings = {
        "fr": ["bonjour", "hello", "salut", "hi", "coucou"],
        "ar": ["مرحبا", "السلام", "اهلا", "سلام"],
        "en": ["hello", "hi", "hey", "good morning", "good afternoon"],
    }

    text_lower = text.lower()
    for greeting in greetings.get(lang, []):
        if greeting in text_lower:
            return GENERIC_MESSAGES[lang]["greeting"]

    return None


# ---------------------------------------------------------------- détecteurs
# Seulement ce qui engage une vente. Une question de prix reste une question :
# on y répond même fermé, sinon le client part chez le concurrent.
_COMMERCIAL = (
    "commander", "commande", "acheter", "achat", "panier", "payer", "paiement", "acompte",
    "rendez-vous", "rendez vous", "rdv", "réserv", "reserv",
)


_MOTS_POLITESSE = {
    "ok", "okay", "okey", "d'accord", "daccord", "dac", "parfait", "super", "top", "nickel",
    "tres", "très", "bien", "merci", "beaucoup", "mille", "thanks", "thank", "you", "thx",
    "au", "revoir", "a", "à", "bientot", "bientôt", "bonne", "journee", "journée", "soiree",
    "soirée", "bye", "ciao", "adieu", "salam", "alors", "et", "bah", "bon", "c'est", "cest",
    "tout", "gentil", "gentille", "sympa", "pour", "vos", "tes", "reponses", "réponses",
    "reponse", "réponse", "claire", "claires", "vraiment", "encore", "oui", "non", "a", "plus",
}


def _merci_seul(text: str) -> bool:
    """Vrai si le message n'est QUE de la politesse (« ok merci beaucoup »)."""
    propre = conversation._norm(text) if hasattr(conversation, "_norm") else text.casefold()
    mots = [m for m in re.split(r"[^\wà-ÿ']+", propre) if m]
    if not mots or len(mots) > 8:
        return False
    if "?" in text:
        return False
    return all(m in _MOTS_POLITESSE for m in mots)


def _est_demande_commerciale(text: str) -> bool:
    """Une demande qui engage une vente : hors horaires, elle attend l'ouverture."""
    t = (text or "").casefold()
    return any(w in t for w in _COMMERCIAL)


_VERBES_IMAGE = ("fais", "fais-moi", "genere", "génère", "cree", "crée", "dessine", "imagine", "montre-moi")
_MOTS_IMAGE = ("logo", "affiche", "visuel", "flyer", "poster", "banniere", "bannière")


def _demande_image(text: str) -> bool:
    """Le client demande explicitement de CRÉER un visuel, pas d'en connaître le prix.

    Mots entiers uniquement : « en fait » ne doit jamais être lu comme « fais », ni
    « je veux plutôt une affiche » (un choix de service) comme un ordre de création.
    """
    t = (text or "").casefold()
    mots = set(re.findall(r"[a-zà-ÿ'-]+", t))
    verbe = any(v in mots for v in _VERBES_IMAGE)
    objet = any(m in mots for m in _MOTS_IMAGE)
    # « je veux / je souhaite / j'aimerais » = un souhait de service, pas une création immédiate.
    souhait = bool(re.search(r"\b(je veux|je voudrais|je souhaite|j'aimerais|plutot|plutôt)\b", t))
    return verbe and objet and not souhait
