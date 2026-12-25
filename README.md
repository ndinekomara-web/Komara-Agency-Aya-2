# Aya — Komara Agency

Assistante conversationnelle de Komara Agency, en application web autonome.
Plus de Telegram : Aya tourne comme un serveur web et s'installe sur ordinateur
et sur téléphone, comme une application classique (PWA).

## Démarrage rapide

```bash
git clone https://github.com/ndinekomara-web/Komara-Agency-Aya-2.git
cd Komara-Agency-Aya-2
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env          # puis renseigner les variables ci-dessous
python app.py                 # http://localhost:8000
```

En production :

```bash
uvicorn app:app --host 0.0.0.0 --port ${PORT:-8000}
```

## Variables obligatoires

À définir côté hébergement (Railway). Aucune n'est écrite dans le dépôt.

| Variable | Rôle | Obligatoire |
| --- | --- | --- |
| `ADMIN_PIN` | Code d'accès à `/admin` (4 essais puis blocage 30 min) | Oui |
| `APP_ACCESS_TOKEN` | Mot de passe d'accès à l'application cliente | Oui en ligne |
| `DATABASE_URL` | PostgreSQL ; sans elle, SQLite locale | Recommandée |
| `MEMORY_DIR` | Dossier des données locales | Non |
| `UPLOAD_MAX_MO` | Taille maximale d'un fichier reçu (défaut 25) | Non |
| `RAG_BACKEND` | `auto`, `keyword` ou `embed` | Non |
| `ENABLE_API_DOCS` | `1` pour rouvrir `/api/docs` (fermé par défaut) | Non |
| `ADMIN_ID` | IP(s) autorisées en plus du PIN | Non |
| `PRICE_LOGO`, `PRICE_AFFICHE`, `PRICE_SITE`… | Grille tarifaire complète | Oui en ligne |
| `PRICE_BOT_WHATSAPP`, `PRICE_TELEGRAM`, `PRICE_RETOUCHE`, `PRICE_PACK_PREMIUM`, `PRICE_MAINTENANCE` | Reste de la grille | Oui en ligne |
| `PUBLIC_BASE_URL` | Adresse publique utilisée dans les liens de devis | Recommandée |
| `LLM_LOCAL_URL`, `LLM_LOCAL_MODEL` | Modèle local Ollama, si utilisé | Non |

## Ce que fait Aya

- Répond avec les fiches de `aya_seed.py` (ton d'Aya, tes prix, tunnel de vente,
  objections) : correspondance sur les questions, aucune IA ni API, la réponse
  est exactement celle écrite dans le seed. `knowledge_base/` et les
  informations ajoutées depuis `/admin` complètent ce que le seed ne couvre pas.
- Affiche une galerie du portfolio (`web/static/portfolio/`).
- Reconnaît les salutations et les adieux, et bloque les tentatives
  d'extraction de prompt.
- Guide le client dans un parcours de devis (service, budget, confirmation),
  puis enregistre la demande : elle est consultable sur `/api/quotes`.
- Garde l'historique de chaque conversation dans une base locale SQLite.

## Installation sur ordinateur

```bash
git clone https://github.com/ndinekomara-web/Komara-Agency-Aya-2.git
cd Komara-Agency-Aya-2
python -m venv .venv
source .venv/bin/activate        # Windows : .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env
python app.py
```

Ouvrez ensuite `http://localhost:8000`.

## Installation sur téléphone (et sur ordinateur) comme une application

L'application est une PWA : elle s'installe depuis le navigateur, sans store.

1. Mettez Aya en ligne, ou lancez-la sur un ordinateur du même réseau.
2. Ouvrez l'adresse affichée dans le navigateur du téléphone.
3. **Android / Chrome** : menu ⋮ → « Installer l'application ».
4. **iPhone / Safari** : bouton Partager → « Sur l'écran d'accueil ».
5. **Ordinateur / Chrome ou Edge** : icône d'installation dans la barre d'adresse.

Aya s'ouvre alors en plein écran, avec son icône, comme ChatGPT.

> Une PWA exige HTTPS pour s'installer proprement en dehors de `localhost`.
> En production, mettez Aya derrière un domaine avec certificat (Railway le
> fournit automatiquement).

## Déploiement

Railway est la seule cible : `railway.json` demande le constructeur Nixpacks, qui
installe `requirements.txt` et lance `python app.py`. Aucun Dockerfile n'est
nécessaire, et l'historique Git conserve l'ancienne configuration si un jour un
serveur dédié devient utile.

### Railway

Le dépôt est prêt : `railway.json` fixe la commande de démarrage et la sonde
de santé (`/api/health`).

1. Sur [railway.app](https://railway.app), **New Project → Deploy from GitHub repo**,
   puis choisissez `Komara-Agency-Aya-2`.

   > La commande de démarrage est `python app.py` : l'application lit elle-même
   > la variable `PORT`. N'utilisez pas `uvicorn --port $PORT` dans Railway,
   > qui passe la valeur littérale et provoque
   > `Invalid value for '--port'`.
2. **Settings → Networking → Generate Domain** : vous obtenez une adresse HTTPS.
   C'est celle que le téléphone ouvrira.
3. **Réglages** : les options se règlent dans les variables d'environnement
   de la plateforme d'hébergement. Elles ne sont volontairement pas listées ici.
4. **PostgreSQL** (recommandé) : *New → Database → Add PostgreSQL* dans le
   même projet. La connexion est fournie par la plateforme : l'historique
   survit aux redéploiements.
5. Déployez, puis ouvrez l'adresse HTTPS sur le téléphone et installez
   l'application.

Le port est lu depuis `$PORT`. Sans PostgreSQL, Aya écrit dans un fichier
SQLite (`/app/data` en production, `./data` en local) : cela fonctionne, mais
le fichier est perdu à chaque déploiement.

## Base de données

| Situation | Base utilisée |
| --- | --- |
| Base PostgreSQL fournie par l'hébergement | PostgreSQL |
| Aucune base configurée (local, VPS) | SQLite dans le dossier de données |

Le schéma est créé automatiquement au démarrage (`sessions`, `messages`).
La connexion PostgreSQL réessaie plusieurs fois si la base démarre après
l'application, et force `sslmode=require` si le paramètre est absent.

Pour vérifier la base active :

```bash
curl https://votre-domaine/api/health
```

## Configuration

Les options se règlent uniquement par variables d'environnement, côté
hébergement. Ce dépôt ne documente ni leurs noms ni leurs valeurs : il reste
lisible publiquement sans rien exposer.

### Deux moteurs de recherche

- **Mots-clés** (défaut) : aucune dépendance lourde, démarrage instantané.
- **Embeddings** : `pip install -r requirements-embeddings.txt`, puis
  `RAG_BACKEND=embed`. Meilleure compréhension, mais télécharge un modèle
  d'environ 120 Mo au premier lancement.

En mode `auto`, Aya utilise les embeddings s'ils sont installés et bascule
sinon sur les mots-clés : l'application ne tombe jamais en panne à cause
d'une dépendance manquante.

## Interface

Messagerie façon WhatsApp : horodatage des messages, séparateurs de jour,
appui long sur un message pour le copier, panneau *Réglages* (langue,
installation, vider la conversation, lien d'administration).

Les icônes viennent de l'affiche officielle (`web/static/icons/logo-aya.png`,
`icon-192-v3.png`, `icon-512-v3.png`, `icon-maskable-512-v3.png`). Pour changer
d'affiche, remplacez ces fichiers en gardant les mêmes noms, puis incrémentez
`VERSION` dans `web/service-worker.js`.

## Fonctionnement détaillé

Messagerie, réponses du seed, moteur tolérant aux fautes, parcours de devis,
photos reçues, alertes, facture PDF, statistiques, exports, anti-spam.
La documentation interactive FastAPI (`/api/docs`) est fermée en production :
elle ne s'ouvre qu'avec `ENABLE_API_DOCS=1`, pour éviter d'exposer le schéma
des routes.

## Reranker (pertinence des réponses)

`reranker.py` relit chaque réponse candidate avant de l'envoyer.

- Moteur par défaut : **lexical pondéré**, sans aucune dépendance (IDF sur les
  questions du seed, trigrammes pour les fautes et le langage SMS, synonymes
  bot/robot/chatbot, bonus de phrase exacte). Score dans [0, 1].
- Si `sentence_transformers` est installé, le cross-encoder ms-marco prend le
  relais automatiquement (meilleur, mais ~2 Go : inutile sur Railway).
- En dessous du seuil de pertinence, Aya ne
  répond pas une fiche au hasard : elle demande de reformuler.

Le moteur et le seuil se règlent côté hébergement.

## Prix officiels

Les prix suivent la grille du site officiel (komaraagency.github.io/komara-agency-site) :

Les tarifs ne sont pas écrits dans le dépôt. Ils vivent dans les variables
Railway (`PRICE_LOGO`, `PRICE_AFFICHE`, `PRICE_SITE`, `PRICE_RETOUCHE`,
`PRICE_PACK_PREMIUM`, `PRICE_BOT_WHATSAPP`, `PRICE_TELEGRAM`,
`PRICE_MAINTENANCE`), et le catalogue se modifie ensuite depuis `/admin`.

Sans variable définie, Aya ne donne aucun chiffre : elle annonce « sur devis » et
propose un devis gratuit. Les conditions commerciales (express 24h, acompte)
se disent dans la conversation, jamais dans le dépôt.

Express 24h : +30 %. Paiement : 50 % pour démarrer, 50 % à la livraison.

## Catalogue et panier

`catalogue.py` reprend les offres officielles, sans aucun montant : les prix
viennent des variables `PRICE_*` puis de `/admin`. Dans la conversation :
*catalogue*, *ajoute 2*, *panier*, *commander*, *vider*.
La commande suit trois questions (nom, livraison, confirmation) puis est
enregistrée, une alerte est créée et le panier est vidé.

Les questions de prix (« tarifs », « prix ») restent servies par le seed :
c'est la grille design, distincte du catalogue.

## Administration (`/admin`)

Une page d'administration permet d'ajouter des connaissances, de suivre les
devis et les commandes, sans toucher au code. L'accès est restreint côté
serveur (adresse autorisée configurée dans l'hébergement).

Les informations sont stockées en base (`knowledge_entries`), donc elles
survivent aux redéploiements.

## Modifier les réponses d'Aya

Tout se joue dans `aya_seed.py` : une fiche est `(["question 1", "question 2"], "réponse")`.

- *Prix et contact* : réglés côté hébergement, sans toucher au code. Aucun
  tarif ni numéro n'est écrit dans ce dépôt.
- *Ajouter une réponse sans redéployer* : page `/admin` (stockée en base).
- *Portfolio* : déposez une image dans `web/static/portfolio/`, légende dans `captions.json`.

Ordre de réponse : seed, puis connaissances `/admin`, puis `knowledge_base/`.

## Enrichir les connaissances

Les réponses viennent de fichiers Markdown versionnés, un dossier par langue :

```
knowledge_base/
├── fr/   (services.md, tarifs.md, faq.md)
├── en/
└── ar/
```

Ajoutez ou modifiez un fichier, puis redémarrez l'application. Les titres
`##` délimitent les sections ; un titre clair améliore nettement la recherche.

## Tests

```bash
pip install -r requirements-dev.txt
python -m pytest tests -q
```

## Structure

| Fichier | Rôle |
| --- | --- |
| `app.py` | Serveur web FastAPI et API de conversation |
| `web/` | Interface (HTML, CSS, JS), manifeste et service worker PWA |
| `message_router.py` | Enchaînement des traitements d'un message |
| `rag_engine.py` | Recherche dans la base de connaissances |
| `logical_steps.py` | Parcours de devis |
| `db.py` | Connexion PostgreSQL / SQLite |
| `chat_store.py` | Historique des conversations et demandes de devis |
| `memory_sheets.py` | Journal Google Sheets (facultatif) |

## Qualité, sécurité et CI

Deux workflows tournent sur chaque `push` et chaque `pull_request` vers `main` :

| Workflow | Étapes |
| --- | --- |
| `CI` | compilation (`compileall`), tests (`pytest`), lint bloquant (erreurs réelles), lint complet informatif |
| `Sécurité` | CodeQL, recherche de secrets sur tout l'historique (gitleaks), `pip-audit` sur les dépendances, bandit (bloquant en sévérité haute) |

En local :

```bash
python -m pytest -q
ruff check . --select E9,F63,F7,F82
pip-audit -r requirements.txt
bandit -r . -x ./tests -lll
```

La branche `main` est protégée : les tests doivent passer avant toute fusion.

## Branches

| Branche | État |
| --- | --- |
| `main` | Branche de référence, seule maintenue |
| `web-app-pwa` | Ancienne lignée, entièrement contenue dans `main` (0 commit en avance). Archivée dans le tag `archive-web-app-pwa` avant suppression : `git show archive-web-app-pwa` pour la consulter |

## Versions et releases

Le versionnement suit SemVer. Chaque version est un tag `vX.Y.Z` accompagné
d'une entrée dans `CHANGELOG.md` et d'une release GitHub.

```bash
git tag -a v1.0.1 -m "Correctifs de sécurité"
git push origin v1.0.1
```

## Licence

MIT, copyright 2026 Komara. Voir `LICENSE`.

MIT couvre le code : n'importe qui peut le réutiliser, y compris commercialement,
en conservant la mention de copyright. Le texte de la licence ne couvre ni le nom
Komara Agency, ni les logos, ni la base de connaissances (`knowledge_base/`,
`aya_seed.py`), qui restent la propriété de Komara.

Si le dépôt reste privé et qu'Aya est un produit commercial fermé, une licence
propriétaire (« Tous droits réservés ») est plus cohérente que MIT.