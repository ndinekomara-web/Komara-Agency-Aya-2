# Architecture d'Aya

Aya est une application Python unique, sans framework d'IA externe. Chaque
message traverse six couches, toujours dans le même ordre. Une couche ne peut
appeler que les couches du dessous : c'est ce qui garantit qu'aucun module ne
dépend de l'interface.

## Les six couches, de bas en haut

1. Socle technique : `config.py`, `db.py`, `utils.py`, `normalize_text.py`,
   `language_detector.py`, `phone_validation.py`.
   Aucune logique commerciale. `db.py` gère le pool PostgreSQL et SQLite.

2. Connaissance : `aya_seed.py` (78 fiches), `seed_engine.py` (recherche exacte
   et approchée), `local_search.py`, `rag_engine.py`, `reranker.py`,
   `brain_local.py` (composition sans API), `sector_reply.py`, plus
   `knowledge_base/` (fiches ajoutées depuis /admin).

3. Mémoire : `chat_store.py` (conversations, leads, alertes, fichiers),
   `client_memory.py` (prénom, projet, étape), `pending_question.py`,
   `logical_steps.py`, `anti_doublon.py`, `memory_sheets.py`.

4. Décision et vente : `message_router.py` (le chef d'orchestre),
   `conversation.py` (réponses et enchaînements), `closer_skills.py`,
   `farewell_guard.py`, `service_guard.py`, `sales_guard.py`, `checkout.py`,
   `catalogue.py`, `invoices.py`, `portfolio.py`, `tracking.py`.

5. Fonctions métier : `appointments.py`, `followups.py`, `backup.py`,
   `notify.py`, `images_ia.py`, `files_kind.py`, `opening_hours.py`,
   `extras.py`, `scheduler.py`. Le modèle local (Ollama sur le téléphone, modèle « aya »)
   est appelé par `llm_local.py` sur `/api/chat`, uniquement si `LLM_LOCAL_URL` est réglé
   dans Railway (jamais dans le dépôt).

6. Interface : `app.py` (API FastAPI), `web/` (interface et /admin),
   `tests/` (vérification).

## Le trajet d'un message

1. `app.py` reçoit le message, vérifie l'accès et l'anti-spam.
2. `message_router.route_message` prend la décision, dans cet ordre :
   sécurité, paiement, ventes, horaires, numéro de téléphone, rendez-vous,
   suivi de commande, salutations, fiches, mémoire, cerveau local.
3. `conversation.py` construit la réponse à partir de la fiche et de la mémoire.
4. `chat_store.py` enregistre, `notify.py` alerte Ndine.
5. `app.py` applique le délai de frappe de 3 à 8 secondes et renvoie.

## Règles tenues par les tests

- `tests/test_structure.py` refuse tout import d'une couche vers une couche
  supérieure, et détecte les cycles.
- Aucun module ne lit un prix en dur : tout passe par `aya_seed.PRICES` ou une
  variable d'environnement.
- Aucun secret dans le dépôt.

## Tenue à la charge

Mesuré le 1er décembre 2026, 2000 clients simultanés, délai réel de 3 à 8 s :
2000 réponses, 0 erreur, 149 réponses par seconde, 253 Mo de mémoire.
