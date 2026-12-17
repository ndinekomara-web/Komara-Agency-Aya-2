"""
Étapes logiques de conversation (flux commerciaux).
Gère les séquences : devis -> services -> tarifs -> confirmation.
"""
import time
from pending_question import set_pending, clear_pending

# === États du flux ===
FLOW_STATES = {}


def set_flow_state(chat_id: int, state: str, data: dict = None):
    """Définit l'état du flux pour un chat."""
    FLOW_STATES[chat_id] = {
        "state": state,
        "data": data or {},
        "updated_at": time.time(),
    }


def get_flow_state(chat_id: int) -> dict | None:
    """Récupère l'état du flux pour un chat."""
    state = FLOW_STATES.get(chat_id)
    if state is None:
        return None
    # Expirer après 30 minutes
    if time.time() - state.get("updated_at", 0) > 1800:
        clear_flow_state(chat_id)
        return None
    return state


def clear_flow_state(chat_id: int):
    """Efface l'état du flux pour un chat."""
    if chat_id in FLOW_STATES:
        del FLOW_STATES[chat_id]


# === Flux de conversation ===
def start_devis_flow(chat_id: int, lang: str) -> str:
    """Démarre le flux de demande de devis."""
    set_flow_state(chat_id, "devis_services", {})

    messages = {
        "fr": "Avec plaisir 🙌 On part sur quoi ? Dis-moi le numéro 👇\n\n1️⃣ Bot WhatsApp\n2️⃣ Bot Telegram ou chatbot IA\n3️⃣ Site web ou boutique en ligne\n4️⃣ Logo, affiche ou visuel",
        "ar": "ممتاز! لتحضير عرض سعر، ما هي الخدمة التي تهمك؟\n\n1️⃣ بوت واتساب\n2️⃣ بوت تلغرام أو روبوت محادثة\n3️⃣ موقع إلكتروني أو متجر\n4️⃣ شعار أو لوحة أو مرئي\n\nأجب بالرقم.",
        "en": "Great! To prepare a quote, which service interests you?\n\n1️⃣ WhatsApp bot\n2️⃣ Telegram bot or AI chatbot\n3️⃣ Website or online store\n4️⃣ Logo, poster or visual\n\nReply with the number.",
    }
    set_pending(chat_id, "choice", "devis_services")
    return messages.get(lang, messages["fr"])


def process_devis_step(chat_id: int, user_text: str, lang: str) -> str | None:
    """Traite une étape du flux de devis. Retourne None si pas dans un flux."""
    flow = get_flow_state(chat_id)
    if flow is None:
        return None

    state = flow["state"]

    if state == "devis_services":
        from utils import is_single_digit
        is_digit, num = is_single_digit(user_text)
        if not is_digit:
            # Le client pose une autre question : on abandonne proprement le
            # parcours au lieu de le bloquer dans « réponds 1 à 4 ».
            clear_flow_state(chat_id)
            clear_pending(chat_id)
            return None

        services = {
            1: "Bot WhatsApp",
            2: "Bot Telegram / chatbot IA",
            3: "Site web ou boutique en ligne",
            4: "Logo, affiche ou visuel",
        }
        flow["data"]["service"] = services.get(num, "Autre")
        set_flow_state(chat_id, "devis_budget", flow["data"])

        messages = {
            "fr": f"Nickel, {services[num]} 👍 Tu as un budget en tête, même large ?",
            "ar": f"لقد اخترت: {services[num]}. ما هي ميزانيتك التقريبية؟",
            "en": f"You chose: {services[num]}. What is your approximate budget?",
        }
        set_pending(chat_id, "open", "devis_budget")
        return messages.get(lang, messages["fr"])

    elif state == "devis_budget":
        flow["data"]["budget"] = user_text
        # Sans ça, le devis PDF affichait « A confirmer » alors que le client
        # venait de donner son budget.
        try:
            import client_memory
            profil = client_memory.get(chat_id)
            profil["budget"] = user_text
            client_memory.save(chat_id, profil)
        except Exception:
            pass
        set_flow_state(chat_id, "devis_confirm", flow["data"])

        messages = {
            "fr": f"Je récapitule 👇\n• Service : {flow['data'].get('service', 'N/A')}\n• Budget : {user_text}\n\nJe valide et je lance ? (oui / non)",
            "ar": f"ملخص:\n• الخدمة: {flow['data'].get('service', 'N/A')}\n• الميزانية: {user_text}\n\nهل تؤكد هذا الطلب؟ (نعم/لا)",
            "en": f"Summary:\n• Service: {flow['data'].get('service', 'N/A')}\n• Budget: {user_text}\n\nDo you confirm this request? (Yes/No)",
        }
        set_pending(chat_id, "confirmation", "devis_confirm")
        return messages.get(lang, messages["fr"])

    elif state == "devis_confirm":
        from pending_question import is_valid_answer
        is_valid, answer = is_valid_answer(chat_id, user_text)
        if not is_valid:
            return None

        if answer == "oui":
            # La demande est enregistrée : elle ne se perd plus à la fermeture
            # de la page et reste consultable côté Komara Agency.
            try:
                import chat_store

                chat_store.add_quote(
                    str(chat_id),
                    flow["data"].get("service", ""),
                    flow["data"].get("budget", ""),
                    lang,
                )
                import notify

                notify.quote_confirmed(
                    str(chat_id),
                    flow["data"].get("service", ""),
                    flow["data"].get("budget", ""),
                    lang,
                )
            except Exception:
                pass
            clear_flow_state(chat_id)
            clear_pending(chat_id)
            messages = {
                "fr": "C'est noté 🙌 Je transmets à l'équipe, elle te rappelle dans les 24h sur WhatsApp.",
                "ar": "✅ تم تسجيل طلب عرض السعر الخاص بك! سنتواصل معك خلال 24 ساعة.",
                "en": "✅ Your quote request has been recorded! We will contact you within 24h.",
            }
            return messages.get(lang, messages["fr"])
        else:
            clear_flow_state(chat_id)
            clear_pending(chat_id)
            messages = {
                "fr": "Pas de souci 👍 Si tu changes d'avis, je suis là.",
                "ar": "لا مشكلة. لا تتردد إذا غيرت رأيك!",
                "en": "No problem. Don't hesitate if you change your mind!",
            }
            return messages.get(lang, messages["fr"])

    return None
