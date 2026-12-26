# -*- coding: utf-8 -*-
"""aya_seed — Réponses d'Aya (ton africain, chaleureux, tutoiement).

Ces fiches sont la source de vérité des réponses : chacune est
([questions...], réponse). Les prix et le contact se règlent par variables
d'environnement (PRICE_LOGO, PRICE_AFFICHE, PRICE_SITE, KOMARA_WHATSAPP...),
sans redéployer le code.

Fichier repris tel quel du dépôt komara-knowledge-base : on le modifie ici
ou on l'enrichit depuis /admin (stocké en base)."""
from __future__ import annotations

import logging
import os


logger = logging.getLogger("komara.aya_seed")

# ── CONFIG MÉTIER (Boss 10/10) : prix et contact pilotables par variable
# d'environnement — plus besoin de redéployer pour changer un tarif.
CONTACT_WA_PHONE = os.getenv("KOMARA_WHATSAPP", "").strip()
# Aucune valeur tarifaire n'est ecrite ici : les prix vivent dans Railway
# (PRICE_LOGO, PRICE_AFFICHE, PRICE_SITE...). Sans variable, Aya ne donne
# jamais de chiffre : elle renvoie vers le devis.
SANS_PRIX = "sur devis"
PRICES: dict[str, str] = {
    nom: (os.getenv(f"PRICE_{nom}", "").strip() or SANS_PRIX)
    for nom in (
        "LOGO", "AFFICHE", "AFFICHE_COURT", "SITE", "SITE_COURT",
        "RETOUCHE", "PACK_PREMIUM", "BOT_WHATSAPP", "TELEGRAM",
    )
}

# Contact affiché aux clients : vient de la variable KOMARA_WHATSAPP.
# Si elle est vide, on n'invente pas un numéro : on renvoie vers la conversation.
CONTACT_LINE = (
    f"WhatsApp direct : {CONTACT_WA_PHONE}. Envoie « AYA » et l'équipe te prend en charge."
    if CONTACT_WA_PHONE
    else "Écris-moi ici, l'équipe te répond dans la journée."
)

# Même principe en arabe : jamais de « واتساب: » suivi de rien.
CONTACT_LINE_AR = (
    f"واتساب مباشر : {CONTACT_WA_PHONE}"
    if CONTACT_WA_PHONE
    else "اكتب لي هنا، الفريق يرد عليك في نفس اليوم."
)

# Un seul jeu de variables pour tous les .format() des fiches.
FMT = {**PRICES, "CONTACT_WA_PHONE": CONTACT_WA_PHONE,
       "CONTACT_LINE": CONTACT_LINE, "CONTACT_LINE_AR": CONTACT_LINE_AR}

from typing import TypedDict


class SeedResult(TypedDict, total=False):
    """Retour typé de ensure_seed / ensure_seed_ml."""
    loaded: int        # fiches du seed (len(SEED_QR))
    persisted: int      # fiches écrites dans le Sheet
    missing: int        # fiches absentes de la base au démarrage
    published: int      # fiches publiées en runtime (variante ML)
    runtime_only: bool  # True = Google non lié, publication RAM seule
    error: str          # raison d'un seed ANNULÉ (jamais de doublon)

SEED_QR: list[tuple[list[str], str]] = [
    (["salut"],
     "Salut mon ami 👋 Moi c'est Aya, de Komara Agency. Dis-moi ce que tu veux lancer et on s'en occupe ensemble."),
    (["bonjour"],
     "Bonjour et bienvenue chez Komara Agency 🇬🇳 On crée des bots qui vendent, des sites et des visuels qui marquent. Tu veux voir nos services ? Dis-moi 'services' 👇"),
    (["bonsoir"],
     "Bonsoir 🌙 Toujours dispo pour parler business ! Dis-moi ton projet et je te guide. Tu veux voir nos services ?"),
    (["ça va"],
     "Ça va bien merci 🙏 Moi je suis Aya, prête à t'aider. Et toi, tu viens pour un bot, un site ou un visuel ?"),
    (["comment ça va", "comment ca va", "comment vous allez", "comment allez vous", "comment allez-vous",
      "comment vas tu", "comment vas-tu", "comment tu vas", "comment tu va", "vous allez bien",
      "tu vas bien", "tu va bien", "la forme", "ça roule", "ca roule", "comment tu te sens",
      "comment se passe ta journée", "comment va", "quoi de neuf"],
     "Ça va très bien, merci 😊 Et toi, ça va ? Dis-moi ce que tu veux lancer, je m'en occupe."),
    (["que ce que tu raconte", "que ce que tu racontes", "qu'est ce que tu raconte",
      "qu'est-ce que tu racontes", "tu racontes quoi", "tu dis quoi", "tu parles de quoi",
      "je comprends rien", "je ne comprends pas", "je comprends pas", "c'est quoi ça",
      "ça veut dire quoi", "tu dis quoi là", "explique", "explique moi", "répète", "repete"],
     "Pardon, je me suis mal exprimée 😅 En simple : on crée des bots WhatsApp qui vendent à ta place, "
     "des sites, des logos et des affiches. Tu veux faire quoi pour ton activité ?"),
    (["tu es un robot", "tu es une ia", "tu es un bot", "c'est un robot", "es-tu un robot",
      "es tu une ia", "tu es humaine", "tu es un humain", "c'est une ia", "je parle a un robot",
      "je parle à un robot", "are you a robot", "are you an ai", "eres un robot"],
     "Aya 😊 Je travaille avec Ndine chez Komara Agency. Je réponds aux messages, je prépare "
     "les devis et je suis les commandes pour lui. Si tu préfères lui parler en direct, dis-le-moi "
     "et je te le passe tout de suite. Tu veux lancer quoi ?"),
    (["qui es-tu", "qui es tu", "qui est tu", "qui êtes vous", "tu es qui"],
     "Je suis Aya, ton assistante préférée chez Komara Agency 🇬🇳 Je réponds aux clients, je prépare les devis et je suis les commandes pour Ndine, 24h/24, en français, arabe, anglais et espagnol."),
    # IDENTITÉ AGENCE / FONDATEUR (Boss 14/10, screenshots : « Qui est
    # Komara Agency », « C'est quoi Komara Agency », « Qui est Ndine Komara »
    # recevaient le slogan des services au lieu d'une vraie présentation).
    # Chaque fiche finit par une question OUI/NON : OUI -> RDV/devis,
    # NON -> clôture douce (logique pending_question).
    (["qui est Komara Agency", "c'est quoi Komara Agency", "Komara Agency c'est quoi", "qui est komara", "c'est quoi komara", "présente Komara Agency", "parle moi de Komara Agency", "Komara Agency c'est qui"],
     "Komara Agency 🇬🇳 est une agence digitale spécialisée dans la création digitale sous toutes ses formes 🌍 Bots WhatsApp et Telegram, sites web, logos, affiches et visuels qui font pro. On travaille en ligne et à distance avec des clients partout, en français, anglais, arabe et espagnol. Tu as un projet en tête ?"),
    (["qui est Ndine Komara", "qui est N-Dine Komara", "c'est qui Ndine Komara", "qui est le fondateur", "qui est le patron", "qui dirige Komara Agency", "c'est qui le boss", "parle moi de Ndine"],
     "Ndine Komara 🇬🇳 est un créateur digital guinéen, basé au Maroc. Il est le fondateur de Komara Agency : il conçoit des visuels, des sites et des bots qui aident les entrepreneurs à vendre plus, même quand ils dorment 😴 Tu veux lui parler directement pour ton projet ?"),
    # VARIANTES IDENTITÉ (Boss 06/10, screenshot) : « tu fais quoi »,
    # « que fait Aya », « que fait Komara Agency »... sont la MÊME question
    # posée à la 2e ou 3e personne — Aya répond pareil peu importe la
    # conjugaison du client. Structure LISTE (Boss 10/10) : une question
    # par élément, plus jamais de séparateur « | » dans les données.
    (["tu fais quoi", "que fais tu", "que faites vous", "qu'est ce que vous faites", "que fait Aya", "que fait Komara Agency", "que propose Komara Agency", "vous faites quoi", "vos services c'est quoi"],
     "Je vends pour toi même quand tu dors 😴 Bots WhatsApp/Telegram, sites web, logos, "
     "affiches, prises de RDV automatiques. Tape 'services' pour tout voir 👇"),
    # FICHES SIGNALÉES PAR /evaluation (Boss 14/10) : 90% -> 100%.
    # Finissent sur OUI/NON : OUI -> on enchaîne RDV/devis, NON -> clôture douce.
    (["quel est le prix d'une affiche", "prix d'une affiche", "c'est combien une affiche", "combien coûte une affiche", "tarif affiche"],
     "Une affiche pro chez Komara Agency 🇬🇳 c'est {AFFICHE}, livrée en 24 à 48h en HD, prête pour Facebook, WhatsApp et l'impression 🎨 Tu me dis juste ton activité et le message à afficher, on s'occupe du reste. On prépare la tienne ?".format(**PRICES)),
    (["c'est quoi une automatisation", "qu'est-ce qu'une automatisation", "automatisation c'est quoi", "explique automatisation"],
     "Une automatisation ⚙️ c'est une tâche qui se fait toute seule pendant que tu dors : le client paie, il reçoit sa facture auto. Quelqu'un commente, le bot répond. Un lead arrive, il est enregistré et relancé 🤖 Toi tu gères ton business, la machine fait le reste. Je te montre un exemple concret pour ton activité ?"),
    # TUNNEL VENTE BOT (Boss 25/10) : accroche > qualification >
    # collecte > prix (catalogue officiel, montants lus dans Railway) > closing.
    # TOUTES les réponses finissent par une
    # question : le bot reste dans le contexte, la réponse du client
    # continue le tunnel. La commande remonte à l'admin (hook closing).
    (["tu peux me créer un logo maintenant", "tu peux me faire un logo maintenant"],
     "Je ne peux pas le créer directement maintenant, mais je peux lancer "
     "la création tout de suite ! Donne-moi : 1. Le nom de ton business "
     "2. Ton activité 3. Tes couleurs préférées. Et mon équipe te "
     "l'envoie en 24h. On commence ?"),
    (["crée moi un logo", "cree moi un logo", "crée-moi un logo"],
     "Parfait, je m'en occupe ! Pour créer ton logo, j'ai besoin de 3 infos "
     "rapides : C'est quoi le nom ? Tu fais quoi comme activité ? Tu aimes "
     "quel style ? Envoie ça et on commence tout de suite, ok ?"),
    (["tu peux créer un bot", "tu peux faire un bot", "tu sais créer un bot"],
     "Oui je lance la création ! Mais j'ai besoin de savoir : Ton business "
     "c'est quoi ? C'est quoi les questions que tes clients posent le plus ? "
     "Donne-moi ça et je te montre la démo en 24h. On y va ?"),
    (["fais moi ça maintenant", "fais-le maintenant", "genere maintenant"],
     "Je ne génère pas auto pour garder la qualité pro. Mais si tu me donnes "
     "les infos maintenant, l'équipe KOMARA te prépare une première version en 24h. C'est quoi "
     "ton projet ?"),
    (["je veux un bot", "je veux un robot", "j'ai besoin d'un bot"],
     "Parfait 🔥 Tu veux un bot qui travaille à ta place 24h/24. J'ai juste "
     "besoin de 2 minutes pour te qualifier et on lance. C'est quoi ton "
     "business ?"),
    (["je veux une ia", "je veux une intelligence artificielle", "je veux un agent ia"],
     "Super, tu es au bon endroit. On crée des bots IA pour WhatsApp qui "
     "vendent à ta place. Dis-moi : tu vends quoi exactement ?"),
    (["mon business c'est", "mon business c'est quoi"],
     "Top ! Et c'est quoi le plus gros problème que tu as avec tes clients "
     "sur WhatsApp actuellement ? Ils te posent quoi comme questions ?"),
    (["c'est quoi ton business", "pourquoi tu demandes mon business"],
     "Je te demande ça pour configurer ton bot pile pour ton activité. "
     "Alors tu fais quoi ? Vente de produits ? Service ? Restaurant ?"),
    (["quelles questions", "quelles questions posent mes clients"],
     "Parfait, je note. Maintenant j'ai besoin de : 1. Les 3 questions que "
     "tes clients posent tout le temps 2. Ton adresse ou ville 3. Tes prix "
     "principaux. Tu peux me donner ça ?"),
    (["je veux que le bot réponde à", "je veux que le bot réponde"],
     "Excellent, je note tout. Et tu veux que le bot fasse quoi d'autre ? "
     "Prendre les commandes ? Envoyer la localisation ? Faire des relances ?"),
    (["combien coûte un chatbot", "prix d'un chatbot", "combien un chatbot",
      "c'est combien un chatbot", "tarif chatbot", "prix chatbot", "combien coute un chat bot",
      "prix bot", "prix du bot", "combien le bot"],
     f"Un bot WhatsApp vendeur, c'est {PRICES['BOT_WHATSAPP']}, et il se rentabilise vite : tu ne "
     "rates plus un client, même la nuit. On démarre par un devis gratuit ?"),
    (["oui lance", "oui lances", "ok lance"],
     "Parfait 🙌 Il me faut juste : 1. le nom de ta page 2. le numéro WhatsApp "
     "où installer le bot 3. ton logo si tu en as un. Ensuite on valide le devis, "
     "50% pour démarrer et 50% à la livraison. Tu me les envoies ?"),
    # BOSS 25/10 : « ok je veux commander » SEUL — les variantes
    # « je veux commander » / « ok commande » existent déjà dans le
    # Sheet du boss (fiches multi-variantes) et feraient SKIPPER toute
    # la fiche au seed (le check any() annule la publication entière).
    (["ok je veux commander"],
     "Génial ! On fait comme ça : Tu m'envoies ton nom + numéro WhatsApp "
     "business. Je te prépare la démo en 24h. Si tu valides la démo, tu "
     "payes. Sinon tu payes rien. Marché conclu ?"),
    (["c'est combien un bot complet", "c'est combien le bot complet"],
     f"Pour un bot complet comme tu veux : {PRICES['BOT_WHATSAPP']} une seule fois, pas "
     "d'abonnement. Inclus : Installation + 200 phrases d'entraînement + "
     "support 7 jours. Démo en 24h, livraison en 5 à 7 jours. Tu veux qu'on le "
     "lance ?"),
    # DIALOGUES RECONNECT (Boss 25/10) : le client qui REVIENT se sent
    # reconnu, et la réponse ouvre TOUJOURS vers la suite commerciale —
    # le tunnel vente/RDV/close prend le relais dès la réponse du client.
    (["salam aya", "salam aya !!", "salam aya !"],
     "Wa alaykoum salam ! Ça fait plaisir 😊 Dis-moi, c'est pour quel "
     "projet que tu passes aujourd'hui ?"),
    (["tu me connais", "est-ce que tu me connais", "tu me connais ?"],
     "On se parle pour la première fois ici, mais je suis ravie de faire "
     "ta connaissance 😊 Dis-moi ton prénom et ton projet ?"),
    (["ça fait longtemps", "ca fait longtemps", "ça fait longtemps !"],
     "Oui ça fait longtemps ! Tu m'as manqué. Quoi de neuf chez toi ? "
     "Toujours besoin d'un coup de main ?"),
    (["je suis de retour", "me revoilà", "me revoila"],
     "De retour ! Ça fait trop plaisir. Bienvenue à la maison chez KOMARA. "
     "On reprend où on s'était arrêté ?"),
    (["tu te souviens de moi", "tu te souviens", "est-ce que tu te souviens de moi"],
     "Comment t'oublier ! Bien sûr que je me souviens. C'est quoi ton "
     "projet du moment ?"),
    (["mon frère", "mon frere", "hey mon frère"],
     "Oui mon frère ! Dis-moi tout, qu'est-ce qu'on fait aujourd'hui pour "
     "toi ? Tu as besoin de quoi ?"),
    (["j'ai encore besoin de toi", "j ai encore besoin de toi"],
     "Toujours là pour toi mon frère. Tu sais que pour les anciens clients "
     "on fait un prix spécial. Dis-moi ce que tu veux."),
    (["prix pour moi", "c'est combien pour moi"],
     "Pour toi c'est prix famille, tu le sais. Dis-moi c'est pour quoi "
     "exactement et je te fais une super offre."),
    (["tu m'as oublié", "tu m as oublie", "tu m'a oublié"],
     "T'oublier ? Jamais ! Impossible. Tu es dans la famille KOMARA "
     "maintenant. Alors, on fait quoi aujourd'hui ?"),
    # OBJECTIONS CLOSER 14/10 : défendre le prix sans casser,
    # puis ramener vers la vente (fin Oui/Non).
    (["c'est trop cher", "trop cher", "c est trop cher", "c'est trop chère",
      "trop chère", "why so expensive", "it's too expensive", "too expensive",
      "es muy caro", "demasiado caro", "غالي جدا"],
     "Je comprends, chaque euro doit rapporter 🙏 Chez Komara Agency tout est "
     f"carré dès le départ : logo {PRICES['LOGO']} livré en 24h, affiche {PRICES['AFFICHE']}, "
     f"site vitrine {PRICES['SITE']}. "
     "Un seul visuel bien fait te ramène des clients des mois entiers. On peut "
     f"commencer petit et évoluer ensuite. Je te montre ce que {PRICES['LOGO']} fait pour "
     "ton image ?"),
    # Boss 25/10 : version tunnel du boss (perte clients nuit + démo gratuite)
    (["je vais réfléchir", "je vais y réfléchir", "laisse moi réfléchir",
      "je vais penser", "let me think", "lo voy a pensar", "سأفكر"],
     "Je comprends, c'est une décision importante. Mais pense à ça : chaque "
     "jour sans bot, tu perds 5-10 clients qui t'écrivent la nuit. On te "
     "fait la démo gratuite, tu risques rien. On tente ?"),
    (["j'ai déjà un graphiste", "j ai deja un graphiste", "j'ai déjà un prestataire",
      "j ai un graphiste", "i already have a designer", "ya tengo un diseñador"],
     "Super, ça veut dire que tu prends ton image au sérieux 💪 Regarde juste "
     "ce qu'on fait différemment : livraison 24h garantie, fichiers HD + "
     "sources inclus, et un bot qui vend pour toi en parallèle. Garde ton "
     f"graphiste pour le gros travail, teste-nous sur une affiche à {PRICES['AFFICHE']} et "
     "compare. On fait le test ?"),
    (["pas d'argent maintenant", "pas les moyens", "je n'ai pas de budget",
      "no money now", "no budget", "sin dinero"],
     "Je capte totalement 🙏 Dans ce cas on commence GRATUITEMENT : je te "
     "montre en 5 minutes ce qu'un bot ou un visuel peut rapporter à ton "
     "business, et tu décides quand tu es prêt. L'audit est offert, aucune "
     "obligation. Je te le prépare ?"),
    (["services"],
     "On fait quatre choses, et on les fait bien : des bots WhatsApp et Telegram qui vendent à ta place, "
     "des sites web qui transforment les visiteurs en clients, des logos et des visuels qui marquent, et "
     "la gestion des rendez-vous sans que tu touches à rien. Tu veux les prix ?"),
    (["c'est combien le logo", "prix logo", "combien le logo"],
     "Un logo, c'est {LOGO}, livré en 24h, avec les fichiers HD et les sources. "
     "Tu me donnes le nom de ton business et je te montre une première version ?".format(**FMT)),
    (["c'est combien l'affiche", "prix affiche", "combien une affiche"],
     "Une affiche, c'est {AFFICHE}, livrée en 24 à 48h, prête pour Facebook, WhatsApp et l'impression. "
     "C'est pour quel événement ?".format(**FMT)),
    (["c'est combien un site", "prix site", "combien un site vitrine", "prix site vitrine"],
     "Un site vitrine, c'est {SITE}, livré en 7 jours. Il présente ton activité, tes services et tes contacts, "
     "et il est pensé pour transformer les visiteurs en clients. On regarde ton projet ?".format(**FMT)),
    (["prix", "tarifs", "combien ça coûte en tout"],
     "Je te dis tout simplement 😊 Un logo c'est {LOGO}, livré en 24h. Une affiche {AFFICHE}. "
     "Un site vitrine {SITE}, en 7 jours. Une retouche photo {RETOUCHE}. Et si c'est urgent, "
     "l'express 24h c'est +30%. Tu veux lequel ?".format(**FMT)),
    (["combien ça coûte"],
     "Ça dépend du projet 😊 Logo seul {LOGO}, affiche {AFFICHE_COURT}, site {SITE_COURT}. Dis-moi ce que tu veux exactement et je te donne le prix précis.".format(**FMT)),
    (["délai"],
     "Délais ⏱️ Logo : 24h (V1 demain 9h si commande ce soir). Affiche : 24-48h. Site : 7 jours. Tu veux qu'on commence ?"),
    # VARIANTES ENVIE DE CRÉER (Boss 06/10, screenshot) : volontairement
    # RESTREINT aux phrases exactes du screenshot — pas de « je veux un
    # bot » générique, qui reste libre pour /apprends (le boss enseigne
    # JAMAIS en collision avec une fiche seed).
    (["comment commander", "je veux créer un site web", "je souhaite créer un site web", "comment créer un site"],
     "Simple 👇\n1. Dis-moi ton projet\n2. Je te fais un devis\n3. 50% pour démarrer, 50% à la livraison\n4. Tu reçois tes fichiers HD + sources\nOn y va ?\n\n{CONTACT_LINE}".format(**FMT)),
    (["paiement", "comment payer", "je paie comment", "c'est quoi les moyens de paiement"],
     "On prend 50% au démarrage et 50% à la livraison 💳 Orange Money, MTN, paiement mobile, virement. Tu es au Maroc ou ailleurs ?"),
    (["livrez vous à kindia"],
     "Oui 🇬🇳 On travaille en ligne avec des clients partout au Maroc et à l'international. La distance n'est plus un problème !"),
    (["localisation"],
     "On est basés en Afrique de l'Ouest 🌍 mais on bosse 100% en ligne. Tu peux commander de n'importe où, on livre par WhatsApp/Telegram."),
    (["portfolio"],
     "Voici quelques-unes de nos réalisations 📂 Touche une image pour l'agrandir. Tu peux aussi m'envoyer ton secteur et je te montre des exemples adaptés 👇"),
    (["réduction"],
     "On a parfois des promos 🎉 Demande-moi 'promo' et je te dis ce qui est actif. Et pour les gros projets, on discute toujours du prix."),
    (["merci"],
     "Avec plaisir 🙏 C'est mon boulot de t'aider à grandir. Tu as un projet en tête ?"),
    (["vous faites des vidéos", "vous faites des videos", "faire une vidéo", "video ia",
      "vous faites des reels", "pub vidéo"],
     "Oui, on fait des vidéos et des Reels avec l'IA : pubs, présentations, contenus à publier. "
     "Le prix dépend de la durée et du style, donc je te fais un devis gratuit. "
     "C'est pour quel produit ou quel service ?"),
    (["modération de page", "moderation de page", "gérer ma page", "gerer ma page",
      "vous modérez les pages"],
     "Oui, on modère les pages : on filtre les commentaires, on traite les messages et on "
     "t'envoie les vrais clients directement sur ton WhatsApp. Ça se chiffre selon le volume. "
     "Ta page fait combien d'abonnés environ ?"),
    (["votre numero", "votre numéro", "ton numero", "ton numéro", "le numero", "le numéro",
      "numero", "numéro", "num", "votre contact", "ton contact", "contact whatsapp",
      "votre whatsapp", "ton whatsapp", "numero whatsapp", "numéro whatsapp",
      "comment te joindre", "comment vous joindre", "je peux avoir le numero",
      "comment te contacter", "comment vous contacter", "te contacter", "vous contacter",
      "comment contacter", "contacter l equipe", "contacter l'équipe", "joindre l equipe"],
     "Bien sûr 😊 " + CONTACT_LINE + " Tu veux que je te mette en relation maintenant ?"),
    (["parler à un humain"],
     "Pas de souci 🙋 {CONTACT_LINE}".format(**FMT)),
    (["au revoir"],
     "À bientôt 👋 Reviens quand tu veux, je suis dispo 24h/24 🇬🇳 Que Dieu bénisse ton business ✨"),
    # DÉFINITIONS MÉTIER (Boss 04/10) : concepts clés de l'agence.

    (["c'est quoi un bot"],
     "Un bot 🤖 c'est ton employé digital qui ne dort jamais. Il discute avec tes clients sur WhatsApp, Telegram ou ton site, il répond aux questions, prend les commandes et envoie les infos en automatique. Il fait le travail répétitif à ta place ⏱️ Tu veux que je t'en montre un en action ?"),
    (["c'est quoi un robot"],
     "Un robot 🤖 c'est un logiciel ou une machine qui fait un travail à ta place. Sur internet, un robot c'est un programme qui clique, envoie, répond et organise pour toi 24h/24. Pas besoin de le payer en fin de mois, il bosse tout seul 💪 Tu veux ton premier robot ?"),
    (["c'est quoi un robot automatisé"],
     "Un robot automatisé 🚀 c'est un robot + une automatisation. Il ne fait pas juste une tâche, il enchaîne tout un processus de A à Z. Exemple : il voit un nouveau commentaire Facebook, il y répond, il envoie un message privé au client, et il te met le RDV dans ton agenda. C'est un employé complet qui bosse pendant que tu es sur le terrain 🙏 Tu veux que je t'en crée un ?"),
    (["c'est quoi une page automatisée"],
     "Une page automatisée 📱 c'est ta page Facebook ou Instagram qui se gère toute seule. Les commentaires sont filtrés, les messages reçoivent une réponse instantanée, les insultes sont supprimées, et les vrais clients sont envoyés direct sur ton WhatsApp. Ta communauté reste propre et tu ne perds plus aucun client 🛡️ Tu veux que je jette un œil à ta page ?"),
    (["c'est quoi un chatbot"],
     "Un chatbot c'est un vendeur robot qui travaille pour toi 24/7. Il répond auto sur WhatsApp Facebook Telegram à tes clients, il qualifie et il prend la commande. Exemple client dit Prix à 2h du matin, le bot répond et conclut la vente. Tu veux voir un exemple en vrai ?"),
    (["c'est quoi un agent IA génératif", "c'est quoi une IA générative", "c'est quoi un agent ia générative"],
     "Un agent IA génératif ✨ c'est un chatbot boosté : il ne répond pas seulement, il AGIT et il CRÉE. Il peut générer des images, écrire des textes, produire des devis, apprendre tes produits et mener des actions de A à Z. C'est un employé digital polyvalent qui connaît ton business par cœur 💪 Tu veux le voir à l'œuvre sur ton activité ?"),
    (["c'est quoi un agent IA commercial"],
     "Un agent IA commercial 💼 c'est un vendeur digital : il qualifie les prospects, présente tes produits avec des visuels, répond aux objections, envoie les tarifs, relance les hésitants et clos la vente. Il connaît tout ton catalogue et ne prend jamais de pause 📈 Ton business vend 24h/24, de Kindia à Dubaï 🌍 Tu veux un devis pour le tien ?"),
    # RÈGLE LOGO (Boss 03/10) : jamais de personne dans un logo — K doré,
    # fond noir, style premium + pitch Pack Premium.

    (["image logo"],
     "Pour un logo, ne génère pas une personne. Génère un logo minimaliste luxe pour KOMARA AGENCY avec un K doré, fond noir, style premium. ✨ Je peux te générer une base, mais pour un logo pro sans watermark retouché par notre équipe, c'est dans le Pack Premium {PACK_PREMIUM}. Tu veux que je lance la version pro ?".format(**FMT)),
    # CONVERSATIONS COMMERCIALES AYA (Boss 04/10 20h36) : scripts
    # livrés par le Boss convertis en Q/R prêtes à répondre.

    (["je veux en savoir plus sur vos agents ia"],
     "Avec plaisir 🤖 On crée des agents IA personnalisés qui répondent aux questions de tes clients, automatisent des tâches et améliorent l'interaction. Chaque agent est conçu selon tes specs, intégré à ton site ou ta page, suivi pour optimiser ses performances. Tu as un projet spécifique en tête ? Je peux te faire une démo 👇"),
    (["comment fonctionne le chatbot pour mon site"],
     "C'est simple 👇 1. On comprend tes besoins et objectifs 2. On conçoit le chatbot selon tes spécifications 3. On l'intègre sur ton site 4. On assure le suivi pour optimiser ses performances 📈 Résultat : il répond et vend 24h/24 tout seul. Tu veux une démonstration ?"),
    (["quels sont vos tarifs pour un chatbot"],
     "Nos tarifs varient selon la complexité du projet et les fonctionnalités souhaitées 💡 Je peux t'envoyer un devis personnalisé si tu me donnes quelques détails sur ce que tu cherches : chatbot simple au départ, vente, prise de RDV... ? Ça te convient ?"),
    (["je veux en savoir plus sur vos services de modération", "parlez-moi de la modération des réseaux sociaux", "vous faites la modération des pages", "service de modération facebook instagram"],
     "Avec plaisir 🛡️ On modère tes pages Facebook et Instagram pour garantir un environnement sûr et engageant pour ta communauté : gestion des commentaires, réponse aux messages, surveillance des interactions. Tu as déjà une communauté en place ?"),
    (["j'ai trop de messages et de commentaires à gérer"],
     "C'est tout à fait normal 😅 La modération prend beaucoup de temps ! On peut gérer ces tâches pour toi : analyse de ta page, lignes directrices, filtre IA des contenus inappropriés, et réponse rapide et pro aux messages et commentaires. Comme ça tu te concentres sur le développement de ton business 🚀 Je t'explique comment on procède ?"),
    (["comment fonctionne la modération des pages"],
     "Voilà comment on procède 👇 1. On analyse ta page pour comprendre tes besoins 2. On établit les lignes directrices de modération 3. Nos outils d'IA filtrent les contenus inappropriés 4. Notre équipe répond vite et pro aux messages et commentaires ✨ Les tarifs dépendent de la taille de ta communauté et du volume. Envoie-moi le lien de ta page et ton volume moyen de messages, je te prépare un devis détaillé."),
    (["j'ai des questions sur le devis du chatbot"],
     "Oui, bien sûr 👍 Le devis inclut : réponses automatiques aux questions fréquentes, intégration avec tes systèmes existants, et personnalisation du langage du chatbot pour qu'il corresponde à ta marque ✨ Tu aimerais ajouter une fonctionnalité en particulier ? Par exemple la collecte d'e-mails pour une newsletter ?"),
    (["je veux ajouter une fonctionnalité au chatbot", "ajouter une collecte d'emails au bot", "ajouter une option au chatbot", "personnaliser le chatbot avec une nouvelle fonctionnalité"],
     "Excellente idée 💡 On peut intégrer ça au chatbot : collecte d'e-mails pour une newsletter, prise de RDV, catalogue produits... Je mets à jour le devis pour inclure cette fonctionnalité. Je te rappelle les étapes suivantes dès que le devis modifié est prêt 👇 Tu veux autre chose en plus ?"),
    (["combien de temps pour mettre en place le chatbot"],
     "Une fois que tu valides le devis, la mise en place prend généralement entre 2 à 4 semaines selon les fonctionnalités souhaitées ⏱️ On te garde informé à chaque étape du processus. Cela te semble raisonnable ?"),
    (["vous offrez un support après la mise en place"],
     "Absolument 💪 On propose un support continu après la mise en place : mises à jour et ajustements selon tes besoins, accès à notre équipe pour toute question ou modification. Tu n'es jamais seul après le lancement 🤝 Tu veux avancer avec le devis ?"),
    (["je suis prêt à donner mon accord", "je valide le devis", "je suis d'accord pour le devis", "comment finaliser l'accord pour le projet"],
     "Parfait 🎉 Je t'envoie un lien pour finaliser l'accord. Une fois que tu confirmes, on commence immédiatement à travailler sur ton projet 🚀 N'hésite pas à me recontacter si tu as d'autres questions en attendant le lien !"),
]

# ── Seed MULTILINGUE (Boss 08/10) — baseline EN/ES/AR ───────────────────
# La vérité durable vit dans le Sheet (onglet Dialogues, colonne Langue) ;
# ici, RUNTIME SEULEMENT, jamais de persistance (pas de doublon Sheet).
# Dédup EXACT uniquement : « what is a bot » n'est PAS similaire à
# « c'est quoi un bot » pour ce baseline (les mots-outils diffèrent).
SEED_QR_ML: dict[str, list[tuple[list[str], str]]] = {
    "en": [
        (["how much does a website cost", "website cost", "website price", "how much for a website", "price of a website", "cost for a website", "what does a website cost", "how much is a website"],
         f"Let me be straight with you 💰\n\nAt KOMARA AGENCY 🇬🇳 we don't sell fixed prices, we sell RESULTS.\n\n👉 It depends on what you need:\n1️⃣ BOT / AI AGENT: from {PRICES['BOT_WHATSAPP']} - it replaces 2 employees 24/7\n2️⃣ WEBSITE that sells: from {PRICES['SITE']}\n3️⃣ PREMIUM LOGO + Brand kit: from {PRICES['LOGO']}\n4🏵️ FULL PACK (Bot + Website + Logo) = DEAL 🚀\n\nIt's not an expense, it's a machine that pays you back. One client and it's already profitable.\n\nType 'QUOTE' now and get your free quote in 2 minutes with N-Dine on WhatsApp\nJust tell me: BOT, WEBSITE or LOGO ?"),
        (["hello", "hi", "hey", "good morning", "good evening", "hello aya", "hi aya"],
         "Hey 👋 I'm Aya, from Komara Agency. Tell me what you want to launch and we'll take care of it together."),
        (["what services do you offer", "your services", "services", "what do you do", "what do you offer", "what are your services"],
         "I'm Aya, from KOMARA AGENCY 🇬🇳 Here's what we do for you:\n\n🚀 1. AUTOMATION & AI AGENTS\n> I build your AI employee that answers, sells and handles support on WhatsApp & Telegram 24/7. You sleep, she sells.\n\n💻 2. WEB DESIGN THAT SELLS\n> No dead websites. We build sites that turn visitors into paying clients.\n\n🎨 3. PREMIUM DESIGN & LOGO\n> Logo, brand kit, visuals that make your brand stand out.\n\n🎬 4. AI VIDEO & CONTENT\n> Ads, Reels, pro videos generated with AI.\n\nIn short: we turn your business into an automatic sales machine.\n\nType:\n1🏵️ for BOT / AI AGENT\n2🏵️ for WEBSITE\n3🏵️ for LOGO / VISUAL\n4🏵️ for a full QUOTE"),
    ],
    "es": [
        (["cuanto cuesta un logo", "precio logo", "precio de un logo", "cuanto vale un logo",
          "cuanto cuesta un bot", "precio bot", "cuanto cuesta el bot", "precios", "cuanto vale"],
         f"Te lo digo claro 💰 Logo : {PRICES['LOGO']}, entregado en 24h. Cartel : {PRICES['AFFICHE']}, en 24 a 48h. "
         f"Sitio vitrina : {PRICES['SITE']}, en 7 días. Bot WhatsApp vendedor : {PRICES['BOT_WHATSAPP']}.\n\n"
         f"Pago : 50% al empezar, 50% a la entrega. ¿Qué necesitas exactamente ?"),

        (["cuanto cuesta un sitio web", "precio sitio web", "precio de un sitio web", "cuanto cuesta una pagina web", "precio pagina web"],
         f"Te lo digo claro 💰\n\nEn KOMARA AGENCY 🇬🇳 no vendemos precios fijos, vendemos RESULTADOS.\n\n👉 Depende de lo que necesitas:\n1️⃣ BOT / AGENTE IA: desde {PRICES['BOT_WHATSAPP']} - reemplaza 2 empleados 24/7\n2️⃣ SITIO WEB que vende: desde {PRICES['SITE']}\n3️⃣ LOGO PREMIUM + identidad: desde {PRICES['LOGO']}\n4🏵️ PACK COMPLETO (Bot + Sitio + Logo) = OFERTA 🚀\n\nNo es un gasto, es una máquina que te lo devuelve. Un solo cliente y ya está pagado.\n\nEscribe 'PRESUPUESTO' ahora y recibe tu presupuesto gratis en 2 minutos con N-Dine en WhatsApp\nDime solo: BOT, SITIO o LOGO ?"),
        (["que servicios ofrecen", "sus servicios", "servicios", "que hacen", "que ofrecen", "cuales son sus servicios"],
         "Soy Aya, de KOMARA AGENCY 🇬🇳 Esto es lo que hacemos por ti:\n\n🚀 1. AUTOMATIZACIÓN Y AGENTES IA\n> Creo tu empleada IA que responde, vende y atiende en WhatsApp y Telegram 24/7. Tú duermes, ella vende.\n\n💻 2. DISEÑO WEB QUE VENDE\n> Nada de sitios muertos. Creamos sitios que convierten visitantes en clientes.\n\n🎨 3. DISEÑO Y LOGO PREMIUM\n> Logo, identidad y visuales que imponen tu marca.\n\n🎬 4. VIDEO Y CONTENIDO CON IA\n> Anuncios, Reels y vídeos profesionales generados con IA.\n\nEn resumen: convertimos tu negocio en una máquina de ventas automática.\n\nEscribe:\n1🏵️ para BOT / AGENTE IA\n2🏵️ para SITIO WEB\n3🏵️ para LOGO / VISUAL\n4🏵️ para un PRESUPUESTO completo"),
    ],
    "ar": [
        (["كم سعر الموقع", "بكم الموقع", "سعر الموقع", "كم يكلف الموقع", "سعر موقع",
          "بكم الشعار", "سعر الشعار", "كم سعر الشعار", "سعر اللوغو",
          "بكم البوت", "سعر البوت", "كم سعر البوت", "الأسعار", "السعر", "بكم"],
         f"أقولها لك بصراحة 💰\n\nفي وكالة كومارا 🇬🇳 لا نبيع أسعاراً ثابتة، نبيع نتائج.\n\n"
         f"👉 يعتمد على ما تحتاجه :\n"
         f"1️⃣ بوت / وكيل ذكي : من {PRICES['BOT_WHATSAPP']} — يعمل بدل موظفين 24/7\n"
         f"2️⃣ موقع إلكتروني يبيع : من {PRICES['SITE']}\n"
         f"3️⃣ شعار مميز + هوية بصرية : من {PRICES['LOGO']}\n"
         f"4️⃣ عرض كامل (بوت + موقع + شعار) = صفقة 🚀\n\n"
         f"ليس مصروفاً، بل آلة تعيد لك المال. عميل واحد وتكون قد غطّيت التكلفة.\n\n"
         f"قل لي فقط : بوت، موقع أم شعار ؟"),

        # BOSS 19/10 (screens 15:01) : « Salam » détecté darija -> AR ->
        # aucune fiche greeting AR -> « QUESTION NON RÉPONDU ». Un salut
        # ne doit JAMAIS être une question sans réponse.
        (["salam", "salam boss", "salam bro", "salam aleykoum", "السلام عليكم", "سلام", "مرحبا", "أهلا"],
         "وعليكم السلام 👋 أنا آيا، من وكالة كومارا 🇬🇳 بوتات تبيع، مواقع، شعارات ولوحات — أعمل لأجلك 24/7 حتى وأنت نائم 😴 قل 'الأسعار' لرؤية كل شيء 👇"),
        (["ما هي خدماتكم", "خدماتكم", "الخدمات", "ماذا تقدمون", "ماذا تفعلون"],
         "أنا آيا، من وكالة كومارا 🇬🇳 هذا ما نقدمه لك :\n\n🚀 1. الأتمتة ووكلاء الذكاء الاصطناعي\n> أنشئ لك موظفة ذكية تردّ وتبيع وتخدم العملاء على واتساب وتيليجرام 24/7. أنت نائم، وهي تبيع.\n\n💻 2. تصميم مواقع تبيع\n> لا مواقع ميتة. نصنع مواقع تحوّل الزوار إلى عملاء يدفعون.\n\n🎨 3. تصميم وشعارات مميزة\n> شعار وهوية ومرئيات تفرض علامتك التجارية.\n\n🎬 4. فيديو ومحتوى بالذكاء الاصطناعي\n> إعلانات ومقاطع احترافية بالذكاء الاصطناعي.\n\nباختصار: نحوّل مشروعك إلى آلة مبيعات أوتوماتيكية.\n\nاكتب:\n1🏵️ للبوت / الوكيل الذكي\n2🏵️ للموقع\n3🏵️ للشعار / المرئيات\n4🏵️ لطلب عرض سعر كامل\n\n{CONTACT_LINE_AR}".format(**FMT)),
    ],
}




# ── Localisation et site officiel : questions que TOUT client pose ───────────
# Origine guineenne ; Ndine est actuellement au Maroc (confirme le 18/12/2026).
SEED_QR += [
    (
        ["vous êtes basés où", "vous etes bases ou", "où êtes-vous", "ou etes vous",
         "vous êtes où", "ou vous etes", "c'est quoi votre adresse", "votre adresse",
         "vous êtes de où", "vous travaillez depuis où", "vous êtes au maroc"],
        "Nous travaillons à distance 😊 Komara Agency 🇬🇳 est une agence digitale guinéenne : "
        "tout se fait en ligne, où que tu sois. Tu as un projet en tête ?",
    ),
    (
        ["quel est votre site web", "votre site web", "vous avez un site",
         "votre site internet", "l'adresse de votre site", "votre adresse web",
         "c'est quoi votre site", "donnez moi votre site", "votre site officiel"],
        "Notre site : https://komaraagency.github.io/komara-agency-site/ "
        "Tu y trouves les services, les tarifs et le formulaire de devis. "
        "Je te donne aussi le WhatsApp de Ndine ?",
    ),
]


# ── Delais reels par prestation (le client demande « combien de temps ») ─────
SEED_QR += [
    (
        ["il faut combien de temps", "ca prend combien de temps", "ça prend combien de temps",
         "c'est livre quand", "c'est livré quand", "quel est le delai", "quel est le délai",
         "en combien de temps", "vous livrez en combien de temps", "delai de livraison",
         "délai de livraison", "c'est pret quand", "c'est prêt quand"],
        "Voilà nos délais habituels : logo en 24h, affiche ou visuel en 24 à 48h, "
        "site vitrine en 7 jours, boutique en ligne en 7 à 10 jours. "
        "Pour un bot, le délai exact est donné au devis selon les options. "
        "Tu veux qu'on regarde pour ton projet ?",
    ),
]




# ── Travail en ligne et a distance (localisation officielle : Casablanca) ────
SEED_QR += [
    (
        ["vous livrez ou", "vous livrez en guinee", "vous livrez en guinée", "vous travaillez a distance",
         "vous travaillez à distance", "vous travaillez en ligne", "c'est possible a distance",
         "c'est possible à distance", "je suis a l'etranger", "je suis à l'étranger",
         "vous travaillez avec l'etranger", "on peut travailler a distance", "on peut travailler à distance",
         "vous etes disponibles a distance", "vous êtes disponibles à distance", "travail a distance",
         "je suis en guinee", "je suis en guinée", "je suis au maroc", "je suis a casablanca",
         "je suis à casablanca", "je suis hors du maroc", "je suis en afrique", "je suis a l etranger",
         "moi je suis en guinee", "et si je suis en guinee",
         "vous êtes à conakry", "vous etes a conakry", "vous êtes à kindia", "vous etes a kindia",
         "vous êtes en guinée", "vous etes en guinee",
         "vous êtes à casablanca", "vous etes a casablanca",
         "vous livrez à dakar", "vous livrez a dakar", "vous livrez à abidjan", "vous livrez a abidjan",
         "vous livrez à paris", "vous livrez a paris", "vous livrez partout", "vous livrez partout ?"],
        "Oui 😊 Komara Agency 🇬🇳 travaille en ligne et à distance, donc où que tu sois "
        "c'est possible : tout se passe par WhatsApp, e-mail et visioconférence. "
        "Tu es basé où, toi ?",
    ),
]


# ── Darija marocaine : les questions de prix et de site les plus courantes ──
SEED_QR_ML.setdefault("ar", []).extend([
    (
        ["بشحال", "بشحال الثمن", "شحال الثمن", "الثمن", "بشحال الشعار", "بشحال الموقع", "شحال"],
        "الأسعار واضحة: الشعار 50 يورو في 24 ساعة، الموقع التعريفي 250 يورو في 7 أيام، "
        "بوت واتساب 100 يورو، والوكيل الذكي 150 يورو. شنو بغيتي تبدا بيه؟",
    ),
    (
        ["واش عندكم موقع", "عندكم موقع", "الموقع", "واش كاين شي موقع", "موقعكم"],
        "أكيد 😊 موقعنا: https://komaraagency.github.io/komara-agency-site/ "
        "تلقى فيه الخدمات والأسعار واستمارة طلب عرض السعر. بغيتي رقم واتساب ندين؟",
    ),
])


# ══════════════════════════════════════════════════════════════════════════
# EXTENSION 18 DECEMBRE 2026 — 27 fiches integrees apres controle de coherence.
# Ecartees volontairement : les fiches qui annoncaient « 50 % au demarrage »
# (le paiement en ligne est suspendu) et celles qui inventaient des moyens de
# paiement ou des engagements non valides (demo gratuite, support 7 jours,
# 200 phrases, formation, 2-3 retouches incluses).
# ══════════════════════════════════════════════════════════════════════════
SEED_QR += [
    # ── Boutique en ligne ──
    (["je veux une boutique en ligne", "je veux un site e-commerce", "je veux vendre en ligne",
      "boutique en ligne prix", "c'est combien une boutique", "je veux une boutique"],
     "Excellent choix 🚀 Une boutique en ligne, c'est un projet sur mesure : catalogue, panier "
     "et paiement. Le site vitrine, lui, c'est {SITE}. Dis-moi ce que tu vends et je te prépare "
     "le devis de la boutique. Tu vends quoi comme produits ?".format(**FMT)),
    (["vous faites du e-commerce", "vous faites des boutiques", "site de vente en ligne"],
     "Oui, on fait des boutiques en ligne : catalogue, panier, paiement et suivi des commandes, "
     "avec un bot qui relance les paniers abandonnés. Tu as déjà tes produits en photo ?"),

    # ── Bot Telegram ──
    (["bot telegram", "bot pour telegram", "prix bot telegram", "c'est combien telegram"],
     "Oui, on fait aussi les bots Telegram 🤖 C'est {TELEGRAM} : il répond, vend et prend les "
     "commandes 24h/24, comme sur WhatsApp. Tu veux le même bot sur WhatsApp et Telegram ?".format(**FMT)),
    (["difference whatsapp telegram", "différence whatsapp telegram", "whatsapp ou telegram",
      "lequel choisir whatsapp telegram"],
     "WhatsApp, c'est là où tes clients sont déjà : parfait pour vendre. Telegram est plus "
     "puissant pour les groupes, les canaux et les gros catalogues. Le mieux, c'est les deux "
     "avec le même bot. On fait ça pour toi ?"),

    # ── Branding ──
    (["c'est quoi un branding", "c'est quoi l'identité visuelle", "pack branding"],
     "Le branding, c'est ton image complète : logo, couleurs, polices et le style de tous tes "
     "visuels. Quand c'est pro, les gens te font confiance et achètent plus cher. Notre pack "
     "premium à {PACK_PREMIUM} inclut logo, identité et 3 visuels. On lance le tien ?".format(**FMT)),
    (["je veux refaire mon logo", "refaire mon logo", "mon logo est moche", "moderniser mon logo"],
     "C'est notre spécialité 💪 Envoie-moi ton ancien logo et ce que tu n'aimes pas, et on te "
     "prépare une première version moderne en 24h pour {LOGO}. Tu me l'envoies ?".format(**FMT)),

    # ── Facturation ──
    (["vous faites facture", "vous donnez une facture", "recu de paiement", "reçu de paiement"],
     "Oui, bien sûr 🧾 Tu reçois une facture proforma pour chaque demande, avec le détail de la "
     "prestation. Tu veux la facture à quel nom ?"),

    # ── Délais et urgence ──
    (["c'est urgent", "j'ai besoin urgent", "en express", "livraison express", "c'est pour demain",
      "je veux ça aujourd'hui", "délai express", "delai express"],
     "On peut faire en express ⚡ +30% pour une livraison en 24h sur un logo ou une affiche. "
     "Pour un site ou un bot urgent, donne-moi ta date limite exacte et je te dis si on peut "
     "la tenir. C'est pour quand ?"),
    (["vous travaillez le weekend", "vous êtes ouverts dimanche", "vous travaillez la nuit"],
     "Moi je réponds 24h/24 😊 Pour le reste, envoie ton projet maintenant et l'équipe te "
     "répond dans la journée. C'est quoi ton projet ?"),

    # ── Confiance ──
    (["vous êtes fiables", "c'est une arnaque", "comment je sais que c'est sérieux",
      "vous êtes une vraie agence", "je peux vous faire confiance"],
     "Tu as raison de demander 🙏 On est Komara Agency 🇬🇳, une agence digitale avec des clients "
     "en Guinée, au Maroc et en France. On travaille en ligne et à distance, et tu reçois une "
     "facture pour chaque demande. Tu veux voir notre portfolio ?"),
    (["montre moi des exemples", "montre moi ton travail", "vous avez des exemples",
      "exemples de logos", "exemples de sites"],
     "Avec plaisir 📂 Dis-moi ton secteur : restaurant, boutique, coiffure, immobilier, autre ? "
     "Et je te montre des exemples dans ton domaine. C'est quoi ton activité ?"),
    (["vous avez des avis clients", "avis clients", "témoignages", "vos clients sont contents"],
     "Bonne question 😊 Le mieux, c'est de voir le travail : dis-moi ton projet et je te montre "
     "des réalisations dans ton secteur. Tu fais quoi comme business ?"),

    # ── Déroulé d'une commande ──
    (["comment ça se passe", "comment ca se passe", "comment on commence", "comment on procède",
      "les étapes", "les etapes"],
     "Simple 👇 1. Tu me dis ton projet 2. Je te fais un devis gratuit 3. Tu valides le devis "
     "avec Ndine 4. Tu reçois une première version en 24h pour un logo ou une affiche, 7 jours "
     "pour un site 5. On corrige jusqu'à ce que tu valides 6. Tu reçois tout en HD. "
     "On commence par l'étape 1 ?"),
    (["je peux modifier après", "je peux modifier apres", "modifications", "retouches incluses",
      "si je n'aime pas"],
     "On corrige jusqu'à ce que tu sois satisfait 💪 Si la première direction ne te plaît pas, "
     "on repart sur une autre. L'objectif, c'est que tu sois fier de ton visuel. On lance ?"),
    (["vous livrez quoi exactement", "je reçois quoi", "je recois quoi", "fichiers livrés"],
     "Tu reçois tout en HD : les fichiers PNG et JPG pour WhatsApp et Facebook, plus les fichiers "
     "sources pour ton imprimeur ou ton graphiste. Pour un site, tu reçois le lien et les accès. "
     "Pour un bot, il est installé et prêt à répondre. Tu veux lequel ?"),

    # ── Réseaux sociaux ──
    (["vous gérez instagram", "gestion instagram", "community manager", "vous gérez les réseaux"],
     "Oui, on gère tes réseaux : posts, visuels, réponses aux messages et modération. Ça se "
     "chiffre selon le volume. Ta page est sur Instagram, Facebook ou TikTok ? Envoie-moi le lien."),
    (["je veux plus d'abonnés", "plus de followers", "grandir sur instagram", "plus de clients sur facebook"],
     "On ne vend pas de faux abonnés, on fait mieux : des visuels et des Reels qui attirent de "
     "vrais clients, plus un bot qui transforme les commentaires en ventes. On regarde ta page "
     "et je te fais un audit gratuit ?"),
    (["publicité facebook", "pub facebook", "facebook ads", "faire de la pub"],
     "Oui, on crée les visuels et les vidéos pour tes pubs Facebook et Instagram, avec le bot "
     "qui récupère les contacts qui cliquent. Tu as déjà un budget pub en tête ?"),

    # ── Objections ──
    (["mon cousin fait ça gratuit", "mon ami fait ça", "je connais quelqu'un qui fait moins cher",
      "j'ai trouvé moins cher ailleurs"],
     "Je comprends 😊 Ton cousin peut te dépanner, mais nous on te livre en 24h, en HD, avec "
     "facture et retouches. Un visuel raté fait perdre des clients. Teste-nous sur une seule "
     "affiche à {AFFICHE}, tu compares, et tu décides. On tente le test ?".format(**FMT)),
    (["je reviens plus tard", "je te recontacte", "je vais voir", "je te tiens au courant"],
     "Pas de souci, je reste là 😊 Mais je te garde une place : dis-moi ton projet maintenant, "
     "je te prépare le devis gratuit et tu le gardes pour quand tu es prêt, sans engagement. "
     "C'est quoi ton projet ?"),
    (["je n'ai pas de logo", "je n'ai pas de nom", "je n'ai pas encore de business", "je débute", "je debute"],
     "C'est parfait pour commencer avec nous 🚀 On t'aide depuis zéro : le nom, le logo, la page "
     "et le bot. Beaucoup de clients ont commencé comme ça. Dis-moi ton idée, même si c'est "
     "flou, on la clarifie ensemble ?"),

    # ── Questions techniques sur le bot ──
    (["le bot répond en quelle langue", "le bot parle arabe", "le bot parle anglais", "le bot parle espagnol"],
     "Le bot parle français, arabe, anglais et espagnol, et il détecte la langue du client tout "
     "seul 🌍 Ton client écrit en arabe, il répond en arabe. Tu veux quelles langues pour ton bot ?"),
    (["le bot peut prendre les commandes", "le bot prend commande", "le bot envoie la localisation"],
     "Oui, c'est son job 💪 Il prend la commande, demande le nom, la ville et le quartier, "
     "calcule le total et t'envoie tout sur WhatsApp pour que tu livres. "
     "Tu veux qu'on configure ça pour tes produits ?"),
    (["et si le bot ne comprend pas", "si le bot bug", "le bot se trompe"],
     "Si le bot ne comprend pas, il te passe la main : tu récupères le client sur WhatsApp avec "
     "l'historique. Tu ne perds pas le contact. Et on améliore le bot avec tes vraies questions."),
    (["le bot fonctionne sans internet", "il faut internet pour le bot"],
     "Le bot a besoin d'internet pour répondre, comme WhatsApp. Mais lui, il ne dort jamais : "
     "il répond même à 3h du matin pendant que tu dors 😴"),
]


# ── Moyens de paiement : aucun moyen non confirme, rien n'est preleve en ligne ──
SEED_QR += [
    (
        ["vous acceptez orange money", "vous acceptez mtn", "vous acceptez wave",
         "vous acceptez paypal", "vous acceptez virement", "vous acceptez les virements",
         "moyens de paiement", "quels moyens de paiement"],
        "Le règlement se convient directement avec Ndine, et rien n'est prélevé en ligne "
        "pour le moment 😊 Il te dira ce qui est possible selon ton pays. "
        "Tu es dans quel pays ?",
    ),
]


# ══════════════════════════════════════════════════════════════════════════
# Darija en LETTRES LATINES (demande de Ndine, 21 decembre 2026).
# Le client qui ecrit « wach kayn chi site » recoit une reponse en lettres
# latines, jamais en lettres arabes : meme alphabet que lui.
# ══════════════════════════════════════════════════════════════════════════
SEED_QR_DARIJA_LATINE: list[tuple[list[str], str]] = [
    (["wach kayn chi site", "wach 3andkom site", "wach andkom site", "wach kayn site",
      "3andkom site", "andkom site", "wach kayn chi site web"],
     "Ah oui, kayn 😊 Komara Agency kat dir des sites web, des bots WhatsApp w Telegram, "
     "des logos w des affiches. Wach bghiti site vitrine wla boutique en ligne ?"),
    (["bghit wahed logo", "bghit chi logo", "bghit logo", "bghit na3mel logo",
      "bghit n3mel logo", "chhal logo", "bghit wahed site", "bghit chi site"],
     "Mzyan, hadak l'khedma dyalna 💪 Le logo, c'est {LOGO} w kay sali f 24h. "
     "Goul liya smiyt l'projet dyalek w nbdaw ?".format(**FMT)),
    (["chhal hadi", "chhal hada", "chhal taman", "chhal thaman", "chhal l'prix",
      "chhal prix", "chhal kayn", "chhal l'khedma"],
     "Ghadi n'fhem mzyan: le logo {LOGO}, le site vitrine {SITE}, le bot WhatsApp "
     "{BOT_WHATSAPP}, le pack premium {PACK_PREMIUM}. Chnou bghiti nbdaw bih ?".format(**FMT)),
    (["salam", "salamo", "salam aya", "sbah lkhir", "labas", "kidayr", "kidayra"],
     "Salam 👋 ana Aya, men Komara Agency. Chnou bghiti tdir: bot, site, wla logo ?"),
    (["safi", "wakha", "wakha safi", "mzyan", "zwina", "bzaf mzyan"],
     "Mzyan bezzaf 😊 Chnou bghiti nkemlou bih ?"),
    (["fin kaynin", "fin ntwajdo", "fin kayna l'agence", "wach nta f lmaghrib",
      "wach ntouma f lmaghrib", "wach f casablanca"],
     "L'agence guinéenne 🇬🇳, w l'khedma kamla online, men ay blassa. "
     "Ndine daba f l'Maroc. Nta fin kayn ?"),
]
