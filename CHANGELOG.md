# Journal des versions

Toutes les évolutions notables d'Aya sont consignées ici.
Format : [Keep a Changelog](https://keepachangelog.com/fr/1.1.0/), versionnement SemVer.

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
