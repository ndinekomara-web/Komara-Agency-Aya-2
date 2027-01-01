## [1.2.7] - 2027-01-01

### Apprentissage admin : statut, écriture vérifiée, anti-doublon, validation

- Supabase est le seul dépôt : plus aucune copie SQLite, insertion puis relecture de la ligne renvoyée.
- Chaque fiche naît `en_attente` ; le RAG ne charge que les fiches `active`.
- `GET /api/admin/apprendre/attente`, `POST /api/admin/apprendre/{id}/valider` (active et recharge le RAG tout de suite), `POST /api/admin/apprendre/{id}/ignorer` (supprime).
- Anti-doublon avant écriture sur texte normalisé (casse, accents, ponctuation, espaces) : motifs `doublon_exact`, `question_deja_connue`, `doublon_dans_le_lot`.
- Panneau `/admin` : carte « Fiches apprises en attente » avec boutons Valider et Ignorer.
- Erreurs renvoyées en codes : `supabase_indisponible`, `colonne_statut_absente`, `verification_echouee`, `statut_non_applique`.

# Journal des versions

Toutes les évolutions notables d'Aya sont consignées ici.
Format : [Keep a Changelog](https://keepachangelog.com/fr/1.1.0/), versionnement SemVer.

## [1.2.2] - 2026-12-25

### Un test qui démarre vraiment l'application

- `tests/test_demarrage_reel.py` lance `python app.py` comme Railway, sur un port
  libre, attend `/api/health` (45 s maximum), puis arrête le groupe de processus
  en SIGTERM et vérifie qu'il s'est bien arrêté.
- Toutes les intégrations sont neutralisées par des valeurs factices de CI :
  aucune clé réelle, base SQLite locale, port LLM fermé.
- Le test échoue si le port ne répond pas, si le serveur s'arrête seul, si le
  module manque ou si le port est déjà pris. Vérifié en le pointant sur un port
  fermé : il lève bien « /api/health n'a pas répondu ».
- Couvre le seul chemin que les autres tests ne touchaient pas : le point
  d'entrée de production (`if __name__ == "__main__"` -> uvicorn sur `$PORT`).

## [1.2.1] - 2026-12-25

### Interface mobile lisible sans zoom

- Texte fluide : `clamp(16px, 4.4vw, 18px)` au lieu de 15,5 px fixes, donc plus
  grand sur un téléphone à forte densité et jamais minuscule sur petit écran.
- Bulles à 86 % de la largeur utile (au lieu de 78 %), 90 % sous 360 px.
- Cibles tactiles : bouton d'envoi à 44 px, avatar à 32 px.
- Toutes les petites polices (horodatage, notes, légendes) passent par
  `--fs-meta`, aucune taille fixe sous 13 px.
- Huit tests d'interface vérifient ces règles, plus l'absence d'icône manquante
  ou orpheline.

## [1.2.0] - 2026-12-25

### Dépôt public : plus aucune information métier

- Grille tarifaire entièrement retirée du code, de la documentation et de la base
  de connaissances. Les prix vivent dans Railway (`PRICE_*`) et dans `/admin`.
- Sans variable, Aya ne donne aucun chiffre : elle répond « sur devis » et propose
  un devis gratuit.
- L'adresse Railway de production n'est plus écrite dans `message_router.py` :
  `PUBLIC_BASE_URL` (ou `RAILWAY_PUBLIC_DOMAIN`) la fournit.
- README : tableau de prix remplacé par la liste des variables à saisir.
- `.env.example` : noms des variables de prix, sans aucune valeur.

### Doublons supprimés

- 6 fichiers d'icônes identiques ou non référencés retirés (il reste les trois
  icônes du manifeste plus le logo et l'avatar).
- `GRILLE` morte dans les tests, et rechargement de module qui laissait
  `aya_seed` dans un état incohérent entre deux tests.

### Tests

- 438 tests, dont la grille de test posée dans `conftest.py` (valeurs fictives)
  pour vérifier que le code respecte les variables sans jamais les coder en dur.

## [1.1.0] - 2026-12-24

### Sécurité (audit du 24 décembre)

- Admin : le PIN signé est le seul chemin d'accès. `X-Forwarded-For` et `ADMIN_ID`
  ne donnent plus aucun droit, même usurpés.
- Page `/admin` et `/api/admin/status` fermées sans jeton ; plus aucune adresse IP
  renvoyée par l'API.
- Jeton admin à aléa (horodatage + nonce) et jamais renvoyé en JSON : il reste
  dans le cookie `HttpOnly`.
- Cookies `aya_access` : jeton de session aléatoire côté serveur, le mot de passe
  n'est plus stocké dans le navigateur. `Path=/`, `HttpOnly`, `SameSite=Lax`,
  `Secure` derrière proxy.
- Propriété de session vérifiée sur `/api/appointments` et `/api/language` (403).
- `/api/track` exige la référence ET le téléphone, avec limitation d'essais (429).
- Rendez-vous atomiques : index unique sur `slot_iso`, doublon refusé.
- `/api/health` public réduit à `ok` / `degraded` ; diagnostics réservés à l'admin.
- Compteurs anti-abus purgés automatiquement (mémoire bornée).
- Noms de fichiers neutralisés (`Content-Disposition` RFC 5987).
- Export CSV : formules Excel neutralisées (`=`, `+`, `-`, `@`).
- Prix contrôlés (0 à 1 000 000, deux décimales, pas de NaN ni d'infini) et
  statuts de commande sur liste blanche.
- Nouvel endpoint `/api/admin/clients` et facture de commande
  `/api/admin/orders/{id}/invoice.pdf`.

### Tests

- 438 tests, dont 23 nouveaux qui prouvent chaque point ci-dessus.

## [1.0.0] - 2026-12-23

Première version durcie, prête pour la mise en ligne.

### Sécurité

- Isolation des données : `/api/search` vérifie que la session appartient au
  client (403 sinon), `/api/leads` et `/api/quotes` réservés à l'administrateur.
- Fichiers : liste blanche d'extensions (images, pdf, doc/docx/odt/txt/rtf,
  xls/xlsx/csv/ods, audio, vidéo mp4/mov/webm) et vérification du type réel par
  les octets d'en-tête. `.exe`, `.bat`, `.html`, `.svg`, `.js`, `.sh`, archives
  et le reste refusés en 415.
- `/api/docs` et `/openapi.json` fermés sauf `ENABLE_API_DOCS=1`.
- Code admin limité à 4 essais, puis 429 pendant 30 minutes.
- Cookies `HttpOnly`, `SameSite=Lax`, `Secure` reconnu derrière le proxy.
- Panneau admin : plus aucun `innerHTML` sur du texte venu d'un client.
- Dépendances vulnérables corrigées : fastapi 0.168.4, starlette 1.11.2,
  uvicorn 0.58.0, pydantic 2.14.4, python-dotenv 1.2.4, python-multipart 0.0.37.
  `pip-audit` ne remonte plus aucune vulnérabilité connue.

### Ajouté

- Workflow `CI` : compilation, tests, lint bloquant puis complet.
- Workflow `Sécurité` : CodeQL, gitleaks sur tout l'historique, pip-audit, bandit.
- `CHANGELOG.md`, procédure de release et protection de `main`.
- 30 tests de sécurité supplémentaires (isolation, liste blanche de fichiers,
  vidéos : mp4/mov/webm acceptés, faux fichiers refusés, 413 au-delà de 25 Mo).

### Modifié

- README : démarrage rapide, variables obligatoires, qualité et CI, branches,
  releases.
- Branche `web-app-pwa` archivée dans le tag `archive-web-app-pwa`.

### Tests

- 415 tests passent en local et en CI.
