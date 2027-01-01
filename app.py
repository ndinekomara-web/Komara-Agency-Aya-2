"""
Aya — application web autonome (sans Telegram).

Lancement :
    python app.py                 # http://localhost:8000
    uvicorn app:app --reload      # développement

L'interface est une PWA : elle s'installe sur ordinateur et sur téléphone
depuis le navigateur, comme une application classique.
"""
from __future__ import annotations

import asyncio
import logging
import hashlib
import hmac
import math
import time
import os
import secrets
from urllib.parse import quote
import uuid
from config import env_float, env_int

from pathlib import Path

from fastapi import UploadFile, File, Depends, FastAPI, HTTPException, Request, Response
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from starlette.concurrency import run_in_threadpool

import catalogue
import chat_store
import conversation
from message_router import route_message
import client_memory
import llm_local
import db
import invoices
import notify
import portfolio
import supabase_log
import rag_engine
import seed_engine
from config import (
    ADMIN_ID,
    APP_ACCESS_TOKEN,
    APP_NAME,
    APP_PORT,
    DEFAULT_LANGUAGE,
    SUPPORTED_LANGUAGES,
)
from language_detector import change_language, detect_language, get_language
import apprentissage
import appointments
import backup
import extras
import files_kind
import knowledge_source
import scheduler
import tracking
import utils
from utils import GENERIC_MESSAGES

logging.basicConfig(
    level=os.getenv("LOG_LEVEL", "INFO").upper(),
    format="%(asctime)s %(levelname)s %(name)s: %(message)s",
)
logger = logging.getLogger("aya.web")

# La couche connaissance ne touche jamais la base directement : on lui branche ici
# la lecture des fiches ajoutées depuis /admin.
# Le RAG ne voit que les fiches validées dans Supabase : une fiche en attente
# n'influence jamais une réponse tant que personne ne l'a validée.
def _fiches_pour_le_rag(lang: str | None = None) -> list[dict]:
    """Ce que le RAG a le droit de lire.

    Les fiches apprises ne comptent que si leur statut est « active ».
    Les fiches saisies directement dans le panneau restent valables : c'est
    l'admin qui les a écrites, sans passer par une proposition à valider.
    """
    fiches: list[dict] = []
    try:
        fiches.extend(supabase_log.connaissances_actives(lang))
    except Exception:
        logger.warning("Supabase injoignable : le RAG garde les fiches saisies à la main")
    try:
        fiches.extend(chat_store.knowledge_entries(lang))
    except Exception:
        logger.warning("Fiches saisies à la main illisibles")
    return fiches


knowledge_source.set_loader(_fiches_pour_le_rag)
ANSWER_TIMEOUT = env_float("ANSWER_TIMEOUT", 25.0)

WEB_DIR = Path(__file__).resolve().parent / "web"

_DOCS_PUBLICS = (os.getenv("ENABLE_API_DOCS", "") or "").strip().lower() in ("1", "true", "yes", "oui")
app = FastAPI(
    title=APP_NAME,
    docs_url="/api/docs" if _DOCS_PUBLICS else None,
    redoc_url=None,
    openapi_url="/openapi.json" if _DOCS_PUBLICS else None,
)
chat_store.init_db()


# ---------------------------------------------------------------------------
# Modèles
# ---------------------------------------------------------------------------
# Temps de « réflexion » perçu : une réponse instantanée fait robot.
# Bornes réglables sans redéployer le code.
RESPONSE_DELAY_MIN = env_float("RESPONSE_DELAY_MIN", 3.0)
RESPONSE_DELAY_MAX = env_float("RESPONSE_DELAY_MAX", 8.0)


def _thinking_delay(reply: str) -> float:
    """Durée d'attente avant d'afficher la réponse, entre 3 et 8 secondes.

    Une réponse courte se prépare vite, une longue demande plus de temps :
    l'attente suit la longueur, dans les bornes demandées.
    """
    low = max(0.0, RESPONSE_DELAY_MIN)
    high = max(low, RESPONSE_DELAY_MAX)
    if high <= 0:
        return 0.0
    scaled = low + len(reply or "") / 260.0
    return round(min(high, max(low, scaled)), 2)


# Anti-spam : quelques messages par minute et par session, jamais bloquant
# pour un client normal.
RATE_LIMIT = env_int("RATE_LIMIT_PER_MINUTE", 15)
_rate_seen: dict[str, list[float]] = {}


def _purger_compteurs() -> None:
    """Les dictionnaires anti-abus ne doivent jamais grossir indéfiniment."""
    now = time.monotonic()
    for cle, horodatages in list(_rate_seen.items()):
        restants = [t for t in horodatages if now - t < 60]
        if restants:
            _rate_seen[cle] = restants
        else:
            _rate_seen.pop(cle, None)
    for cle, horodatages in list(_bruteforce.items()):
        restants = [t for t in horodatages if now - t < 3600]
        if restants:
            _bruteforce[cle] = restants
        else:
            _bruteforce.pop(cle, None)
    for cle, fin in list(_bruteforce_bloque.items()):
        if fin < now:
            _bruteforce_bloque.pop(cle, None)
    for nom, table, limite in (("_rate_seen", _rate_seen, 20000),
                               ("_bruteforce", _bruteforce, 20000),
                               ("_bruteforce_bloque", _bruteforce_bloque, 20000)):
        if len(table) > limite:
            for cle in list(table)[:limite // 2]:
                table.pop(cle, None)


def _rate_ok(key: str) -> bool:
    if RATE_LIMIT <= 0:
        return True
    now = time.monotonic()
    if len(_rate_seen) > 5000:
        _purger_compteurs()
    window = [t for t in _rate_seen.get(key, []) if now - t < 60]
    if len(window) >= RATE_LIMIT:
        _rate_seen[key] = window
        return False
    window.append(now)
    _rate_seen[key] = window
    return True


# Taille maximale d'un fichier envoyé par un client (photo, PDF, capture vidéo).
LIMITE_FICHIER = env_int("UPLOAD_MAX_MO", 25) * 1024 * 1024

# Anti-force brute : compteur par clé (IP), fenêtre glissante, indépendant de l'anti-spam client.
_bruteforce: dict[str, list[float]] = {}
_bruteforce_bloque: dict[str, float] = {}


def _trop_d_essais(cle: str, maxi: int, fenetre: float, punition: float) -> float:
    """Retourne 0 si l'essai est permis, sinon le nombre de secondes à attendre.

    Après « maxi » essais dans la fenêtre, la clé est bloquée « punition » secondes.
    Un essai réussi doit appeler _essai_reussi(cle) pour repartir à zéro.
    """
    now = time.monotonic()
    if (fin := _bruteforce_bloque.get(cle, 0)) > now:
        return fin - now
    recents = [t for t in _bruteforce.get(cle, []) if now - t < fenetre]
    if len(recents) >= maxi:
        _bruteforce_bloque[cle] = now + punition
        _bruteforce[cle] = []
        return punition
    recents.append(now)
    _bruteforce[cle] = recents
    return 0.0


def _essai_reussi(cle: str) -> None:
    _bruteforce.pop(cle, None)
    _bruteforce_bloque.pop(cle, None)


class ChatRequest(BaseModel):
    message: str = Field(min_length=1, max_length=4000)
    session_id: str | None = Field(default=None, max_length=80)
    lang: str | None = None
    reply_to: dict | None = None  # {author, excerpt} quand le client répond à un message


class SessionRequest(BaseModel):
    session_id: str = Field(min_length=1, max_length=80)
    lang: str | None = None


class LoginRequest(BaseModel):
    token: str = Field(min_length=1, max_length=200)


# ---------------------------------------------------------------------------
# Accès (facultatif)
# ---------------------------------------------------------------------------
_ACCES_TTL = 60 * 60 * 24 * 7  # une semaine


def _signer_acces(ts: str, nonce: str) -> str:
    """Signature du jeton d'accès. La clé dérive du mot de passe du site : changer
    APP_ACCESS_TOKEN sur Railway révoque d'un coup tous les accès déjà ouverts."""
    cle = hashlib.sha256(("aya-acces|" + APP_ACCESS_TOKEN).encode("utf-8")).digest()
    return hmac.new(cle, f"{ts}.{nonce}".encode("utf-8"), hashlib.sha256).hexdigest()[:40]


def _nouveau_jeton_acces() -> str:
    """Jeton signé : le mot de passe n'est jamais dans le cookie, et un redémarrage
    de Railway ne déconnecte plus personne (rien n'est gardé en mémoire)."""
    ts = str(int(time.time()))
    nonce = secrets.token_urlsafe(12)
    return f"{ts}.{nonce}.{_signer_acces(ts, nonce)}"


def _jeton_acces_valide(jeton: str) -> bool:
    if not APP_ACCESS_TOKEN or not jeton:
        return False
    morceaux = jeton.split(".")
    if len(morceaux) != 3:
        return False
    ts, nonce, signature = morceaux
    try:
        age = time.time() - int(ts)
    except ValueError:
        return False
    if age < 0 or age > _ACCES_TTL:
        return False
    return secrets.compare_digest(signature, _signer_acces(ts, nonce))


def _authorized(request: Request) -> bool:
    """Mot de passe par en-tête (outils), ou jeton de session dans le cookie."""
    if not APP_ACCESS_TOKEN:
        return True
    entete = request.headers.get("x-access-token") or ""
    if entete and secrets.compare_digest(entete, APP_ACCESS_TOKEN):
        return True
    cookie = request.cookies.get("aya_access") or ""
    return bool(cookie) and _jeton_acces_valide(cookie)


def _est_https(request: Request) -> bool:
    """HTTPS réel, même derrière le proxy Railway (X-Forwarded-Proto)."""
    proto = (request.headers.get("x-forwarded-proto") or "").split(",")[0].strip().lower()
    return proto == "https" or request.url.scheme == "https"

# Railway (comme la plupart des plateformes) écrase X-Forwarded-For à l'entrée.
# L'IP ne sert plus qu'à compter les essais, jamais à autoriser une action.
_TRUST_FORWARDED = os.getenv("TRUST_FORWARDED_HEADERS", "1").strip().lower() not in ("0", "false", "non")


def _client_ip(request: Request) -> str:
    """IP réelle du visiteur, même derrière le proxy de Railway."""
    if _TRUST_FORWARDED:
        forwarded = request.headers.get("x-forwarded-for", "")
        if forwarded:
            return forwarded.split(",")[0].strip()
    return (request.client.host if request.client else "") or ""


def _cle_anti_abus(request: Request, prefixe: str) -> str:
    """Clé de comptage : IP + navigateur, pour qu'une IP usurpée ne remette pas le compteur à zéro."""
    navigateur = (request.cookies.get("aya_owner") or "")[:24]
    return f"{prefixe}:{_client_ip(request)}:{navigateur}"


def admin_ips() -> list[str]:
    """Liste d'IP déclarées : information d'exploitation, plus un droit d'accès."""
    return [ip.strip() for ip in ADMIN_ID.replace(";", ",").split(",") if ip.strip()]


# --------------------------------------------------------------- PIN admin
ADMIN_PIN = os.getenv("ADMIN_PIN", "").strip()
_ADMIN_TOKEN_TTL = 12 * 60 * 60  # 12 heures


def _admin_sign(ts: str, nonce: str) -> str:
    key = (ADMIN_PIN or "aya").encode("utf-8")
    return hmac.new(key, f"aya-admin-{ts}-{nonce}".encode("utf-8"), hashlib.sha256).hexdigest()[:40]


def make_admin_token() -> str:
    """Jeton à aléa : impossible à deviner même en connaissant l'heure et le code."""
    ts = str(int(time.time()))
    nonce = secrets.token_urlsafe(12)
    return f"{ts}.{nonce}.{_admin_sign(ts, nonce)}"


def valid_admin_token(token: str) -> bool:
    """Jeton signé avec le PIN : aucune base, aucun redémarrage ne le casse."""
    if not ADMIN_PIN or not token:
        return False
    morceaux = token.split(".")
    if len(morceaux) != 3:
        return False
    ts, nonce, sig = morceaux
    try:
        age = time.time() - int(ts)
    except ValueError:
        return False
    if age < 0 or age > _ADMIN_TOKEN_TTL:
        return False
    return secrets.compare_digest(sig, _admin_sign(ts, nonce))


def has_admin_token(request: Request) -> bool:
    supplied = request.headers.get("x-admin-token") or request.cookies.get("aya_admin") or ""
    return valid_admin_token(supplied)


def require_admin(request: Request) -> None:
    """Accès admin par PIN signé UNIQUEMENT : l'IP ne donne aucun droit."""
    if not has_admin_token(request):
        if not ADMIN_PIN:
            raise HTTPException(
                status_code=403,
                detail="Administration désactivée : définissez ADMIN_PIN dans les variables.",
            )
        raise HTTPException(status_code=403, detail="Code administrateur incorrect ou expiré.")
    if not _authorized(request):
        raise HTTPException(status_code=401, detail="Connectez-vous d'abord à Aya.")


def require_access(request: Request) -> None:
    if not _authorized(request):
        raise HTTPException(status_code=401, detail="Accès protégé par mot de passe.")


def _nom_sur(nom: str, defaut: str = "fichier") -> str:
    """Nom de fichier utilisable dans un en-tête, sans retour à la ligne ni guillemet."""
    propre = "".join(c for c in str(nom or "") if c.isprintable() and c not in '"\\/\r\n')
    propre = propre.strip()[:120]
    return propre or defaut


def _disposition(nom: str, inline: bool = False) -> str:
    """Content-Disposition robuste : nom simple + version encodée RFC 5987."""
    propre = _nom_sur(nom)
    enc = quote(propre, safe="")
    type_ = "inline" if inline else "attachment"
    return f"{type_}; filename=\"{propre}\"; filename*=UTF-8''{enc}"


# ---------------------------------------------------------------------------
# Logique de conversation
# ---------------------------------------------------------------------------
def _wants_gallery(question: str) -> bool:
    """La galerie s'affiche quand la fiche « portfolio » du seed répond."""
    hit = seed_engine.find_answer(question)
    if not hit:
        return False
    return "portfolio" in hit["question"].casefold() or hit["answer"].startswith("Voici quelques-unes de nos réalisations")


def _answer(session_id: str, text: str, is_new_session: bool = False) -> dict:
    """Traite un message et renvoie la réponse (exécuté dans un thread)."""
    lang = detect_language(text, session_id)
    replies: list[str] = []

    def send(_session: str, message: str) -> None:
        if message and message not in replies:
            replies.append(message)

    route_message(session_id, text, send)

    generic = GENERIC_MESSAGES.get(lang, GENERIC_MESSAGES["fr"])["no_understand"]
    reply = "\n\n".join(r for r in replies if r != generic).strip() or generic
    reply = utils.never_say_robot(reply, lang)
    return {"reply": reply, "lang": lang, "gallery": _wants_gallery(text)}


# ---------------------------------------------------------------------------
# Routes API
# ---------------------------------------------------------------------------
@app.on_event("startup")
async def _demarrer_taches() -> None:
    """Relances + sauvegarde quotidienne, en tâche de fond, sans bloquer le site."""
    try:
        extras.init()
        scheduler.demarrer()
    except Exception:
        logger.exception("tâches de fond non démarrées")


@app.get("/api/health")
def health(request: Request) -> dict:
    """Vue publique minimale ; les diagnostics techniques restent à l'admin."""
    etat = {"status": "ok" if db.ok() else "degraded", "app": APP_NAME}
    if has_admin_token(request):
        etat.update(
            {
                "version": os.getenv("RAILWAY_GIT_COMMIT_SHA", "dev")[:7],
                "supabase": supabase_log.etat(),
                "llm": {
                    "configure": llm_local.disponible(),
                    "fournisseur": llm_local.fournisseur(),
                    "modele": llm_local.etat().get("modele", ""),
                    "derniere_erreur": llm_local.etat().get("derniere_erreur", ""),
                },
            }
        )
    if has_admin_token(request):
        etat.update(
            {
                "database": db.describe(),
                "database_stats": db.stats(),
                "rag": rag_engine.stats(),
                "store": chat_store.stats(),
                "auth": bool(APP_ACCESS_TOKEN),
            }
        )
    return etat


@app.post("/api/admin/pin")
def admin_pin(payload: dict, request: Request, response: Response) -> dict:
    """Trois appuis sur l'application -> ce code -> accès admin pour 12 heures."""
    if not ADMIN_PIN:
        raise HTTPException(
            status_code=403,
            detail="Aucun code défini : ajoutez ADMIN_PIN dans les variables.",
        )
    if not _authorized(request):
        raise HTTPException(status_code=401, detail="Connectez-vous d'abord à Aya.")
    cle = _cle_anti_abus(request, "pin")
    attente = _trop_d_essais(cle, maxi=4, fenetre=900, punition=1800)
    if attente > 0:
        chat_store.add_alert("securite", "Code admin : trop d'essais", f"IP {_client_ip(request)}")
        raise HTTPException(
            status_code=429,
            detail=f"Trop d'essais. Réessaie dans {int(attente // 60) + 1} minute(s).",
        )
    code = str(payload.get("pin", "")).strip()
    if not code or not secrets.compare_digest(code, ADMIN_PIN):
        chat_store.add_alert("securite", "Code admin refusé", f"IP {_client_ip(request)}")
        raise HTTPException(status_code=403, detail="Code incorrect.")
    _essai_reussi(cle)
    token = make_admin_token()
    response.set_cookie(
        "aya_admin",
        token,
        httponly=True,
        samesite="lax",
        secure=_est_https(request),
        path="/",
        max_age=_ADMIN_TOKEN_TTL,
    )
    # Le jeton reste dans le cookie HttpOnly : jamais dans le JSON, jamais lisible en JS.
    return {"ok": True, "expires_in": _ADMIN_TOKEN_TTL}


@app.post("/api/admin/logout")
def admin_logout(response: Response) -> dict:
    """Ferme la session admin du navigateur."""
    response.delete_cookie("aya_admin", path="/")
    return {"ok": True}


@app.post("/api/login")
def login(payload: LoginRequest, request: Request, response: Response) -> dict:
    if not APP_ACCESS_TOKEN:
        return {"ok": True}
    cle = _cle_anti_abus(request, "login")
    attente = _trop_d_essais(cle, maxi=10, fenetre=900, punition=900)
    if attente > 0:
        chat_store.add_alert("securite", "Mot de passe : trop d'essais", f"IP {_client_ip(request)}")
        raise HTTPException(
            status_code=429,
            detail=f"Trop d'essais. Réessaie dans {int(attente // 60) + 1} minute(s).",
        )
    if not secrets.compare_digest(payload.token, APP_ACCESS_TOKEN):
        chat_store.add_alert("securite", "Mot de passe refusé", f"IP {_client_ip(request)}")
        raise HTTPException(status_code=401, detail="Mot de passe incorrect.")
    _essai_reussi(cle)
    response.set_cookie(
        "aya_access",
        _nouveau_jeton_acces(),
        httponly=True,
        samesite="lax",
        secure=_est_https(request),
        path="/",
        max_age=_ACCES_TTL,
    )
    return {"ok": True}


@app.exception_handler(Exception)
async def _erreur_imprevue(request: Request, exc: Exception):
    """Dernier filet : le client ne voit jamais « Internal Server Error »."""
    logger.exception("Erreur imprévue sur %s", request.url.path)
    if request.url.path.startswith("/api/chat"):
        return JSONResponse(
            {"reply": GENERIC_MESSAGES["fr"]["no_understand"], "lang": "fr",
             "session_id": "", "gallery": False},
            status_code=200,
        )
    return JSONResponse({"detail": "Erreur interne."}, status_code=500)


@app.post("/api/chat", dependencies=[Depends(require_access)])
async def chat(payload: ChatRequest, request: Request, response: Response) -> dict:
    text = payload.message.strip()
    if not text:
        raise HTTPException(status_code=400, detail="Message vide.")

    if not _rate_ok(payload.session_id or "anonyme"):
        raise HTTPException(
            status_code=429,
            detail="Trop de messages d'un coup. Patiente une minute, je réponds à tout.",
        )

    session_id = _session_du_client(request, response, payload.session_id)
    if payload.lang in SUPPORTED_LANGUAGES:
        change_language(session_id, payload.lang)

    try:
        is_new_session = not chat_store.history(session_id, limit=1)
        chat_store.touch_session(session_id, payload.lang)
    except Exception:  # pragma: no cover - la mémoire ne bloque pas la conversation
        logger.exception("Session non lue")
        is_new_session = True
    # Réponse à un message : on garde la citation pour l'affichage, jamais dans l'analyse.
    cite = ""
    if payload.reply_to:
        auteur = str(payload.reply_to.get("author", ""))[:20].replace("]", "")
        extrait = str(payload.reply_to.get("excerpt", ""))[:80].replace("]", "")
        if extrait:
            cite = f"[[cite:{auteur}:{extrait}]]\n"
    # Une panne de stockage ne doit jamais coûter sa réponse au client.
    try:
        chat_store.add_message(session_id, "user", cite + text, payload.lang)
    except Exception:  # pragma: no cover - le stockage ne bloque pas la conversation
        logger.exception("Message client non enregistré")

    started = time.monotonic()
    try:
        result = await asyncio.wait_for(
            run_in_threadpool(_answer, session_id, text, is_new_session),
            timeout=ANSWER_TIMEOUT,
        )
    except (Exception, asyncio.TimeoutError):  # pragma: no cover - garde-fou
        logger.exception("Erreur ou dépassement pendant le traitement du message")
        lang = get_language(session_id)
        result = {
            "reply": GENERIC_MESSAGES.get(lang, GENERIC_MESSAGES["fr"])["no_understand"],
            "lang": lang,
        }

    # Question restée sans réponse : notée pour /admin (le bot s'améliore ensuite)
    generic = GENERIC_MESSAGES.get(result["lang"], GENERIC_MESSAGES["fr"])["no_understand"]
    if result["reply"].strip() == generic or conversation.est_reponse_inconnu(result["reply"]):
        notify.unanswered(session_id, text, result["lang"])

    # Attente maîtrisée : jamais moins de 3 s, jamais plus de 8 s au total.
    wait = _thinking_delay(result["reply"]) - (time.monotonic() - started)
    if wait > 0:
        await asyncio.sleep(wait)

    try:
        chat_store.add_message(session_id, "assistant", result["reply"], result["lang"])
    except Exception:  # pragma: no cover - le client a déjà sa réponse
        logger.exception("Réponse non enregistrée")
    # Copie dans Supabase, en arrière-plan : une panne ne touche jamais le client.
    supabase_log.enregistrer_echange(session_id, text, result["reply"])
    return {
        "reply": result["reply"],
        "lang": result["lang"],
        "session_id": session_id,
        "gallery": bool(result.get("gallery")),
    }


def _jeton_navigateur(request: Request, response: Response) -> str:
    """Jeton anonyme qui identifie CE navigateur (aucune donnée personnelle).

    C'est lui, et pas l'IP, qui dit à qui appartient une conversation. Posé une fois,
    il revient à chaque visite : le client retrouve ses conversations, et lui seul.
    """
    jeton = (request.cookies.get("aya_owner") or "").strip()
    if jeton and len(jeton) >= 20:
        return jeton
    jeton = secrets.token_urlsafe(32)
    response.set_cookie(
        "aya_owner",
        jeton,
        httponly=True,
        samesite="lax",
        secure=_est_https(request),
        path="/",
        max_age=60 * 60 * 24 * 180,
    )
    return jeton


def _session_du_client(request: Request, response: Response, demandee: str | None) -> str:
    """La session à utiliser pour ce message.

    - Admin : la session qu'il indique (support).
    - Session libre (créée avant cette règle) : ce navigateur la prend.
    - Session d'un autre navigateur : on ne l'ouvre pas, on en crée une neuve.
    """
    demandee = (demandee or "").strip()
    if has_admin_token(request):
        return demandee or str(uuid.uuid4())
    jeton = _jeton_navigateur(request, response)
    if not demandee:
        session_id = str(uuid.uuid4())
        chat_store.claim_session(session_id, jeton)
        return session_id
    if chat_store.owns_session(demandee, jeton):
        return demandee
    if chat_store.session_is_free(demandee) and chat_store.claim_session(demandee, jeton):
        return demandee
    # Appartient à quelqu'un d'autre : on n'y touche pas, on repart sur du neuf.
    session_id = str(uuid.uuid4())
    chat_store.claim_session(session_id, jeton)
    return session_id


def _session_autorisee(request: Request, response: Response, session_id: str) -> bool:
    """Un client ne lit et n'efface que SES conversations. L'admin peut tout voir."""
    if has_admin_token(request):
        return True
    jeton = _jeton_navigateur(request, response)
    if chat_store.owns_session(session_id, jeton):
        return True
    # Session héritée d'avant la règle : le premier navigateur qui la lit la prend.
    return chat_store.session_is_free(session_id) and chat_store.claim_session(session_id, jeton)


@app.get("/api/history", dependencies=[Depends(require_access)])
def history(request: Request, response: Response, session_id: str, limit: int = 100) -> dict:
    limit = max(1, min(limit, 500))
    # Session d'un autre client : liste vide, sans rien révéler.
    if not _session_autorisee(request, response, session_id):
        return {"messages": []}
    return {"messages": chat_store.history(session_id, limit)}


@app.post("/api/reset", dependencies=[Depends(require_access)])
def reset(payload: SessionRequest, request: Request, response: Response) -> dict:
    # Effacer la conversation d'un autre client est refusé.
    if not _session_autorisee(request, response, payload.session_id):
        raise HTTPException(status_code=403, detail="Cette conversation n'est pas la tienne.")
    removed = chat_store.clear(payload.session_id)
    chat_store.release_session(payload.session_id)
    return {"removed": removed}


class KnowledgeRequest(BaseModel):
    lang: str = Field(default="fr", max_length=5)
    title: str = Field(min_length=2, max_length=120)
    content: str = Field(min_length=5, max_length=4000)


class ApprendreRequest(BaseModel):
    texte: str = Field(min_length=1, max_length=200_000)
    lang: str = Field(default="fr", max_length=5)
    source: str = Field(default="admin", max_length=40)


@app.get("/api/admin/status", dependencies=[Depends(require_admin)])
def admin_status() -> dict:
    """État de la session admin. Aucune IP, ni celle du visiteur ni celles autorisées."""
    return {
        "is_admin": True,
        "pin_configured": bool(ADMIN_PIN),
        "auth_required": bool(APP_ACCESS_TOKEN),
        # Modèle local : état seul, aucun secret (l'adresse et le jeton restent côté Railway).
        "llm_local": llm_local.etat(),
    }


@app.get("/api/admin/knowledge", dependencies=[Depends(require_admin)])
def admin_list_knowledge(lang: str | None = None) -> dict:
    return {"entries": chat_store.knowledge_entries(lang)}


@app.post("/api/admin/knowledge", dependencies=[Depends(require_admin)])
def admin_add_knowledge(payload: KnowledgeRequest) -> dict:
    if payload.lang not in SUPPORTED_LANGUAGES:
        raise HTTPException(status_code=400, detail="Langue non supportée.")
    entry_id = chat_store.add_knowledge(payload.lang, payload.title.strip(), payload.content.strip())
    rag_engine.reload_knowledge_base()
    return {"id": entry_id, "sections": rag_engine.stats()["sections"]}


@app.delete("/api/admin/knowledge/{entry_id}", dependencies=[Depends(require_admin)])
def admin_delete_knowledge(entry_id: int) -> dict:
    removed = chat_store.delete_knowledge(entry_id)
    rag_engine.reload_knowledge_base()
    return {"removed": removed}


@app.post("/api/admin/apprendre", dependencies=[Depends(require_admin)])
def admin_apprendre(payload: ApprendreRequest) -> dict:
    """Apprend depuis le chat admin : /apprends, Q/R, Q/A, question -> réponse.

    Chaque fiche est écrite en base locale puis dans Supabase.
    """
    if payload.lang not in SUPPORTED_LANGUAGES:
        raise HTTPException(status_code=400, detail="Langue non supportée.")
    fiches = apprentissage.fiches_depuis_commande(payload.texte)
    if not fiches:
        raise HTTPException(
            status_code=400,
            detail="Aucun couple question/réponse trouvé. Écris « Q: ta question » puis « R: ta réponse ».",
        )
    rapport = apprentissage.enregistrer(fiches, payload.lang, payload.source)
    # Volontairement aucun rechargement du RAG ici : la fiche attend une validation.
    return rapport


@app.post("/api/admin/apprendre/fichier", dependencies=[Depends(require_admin)])
async def admin_apprendre_fichier(
    file: UploadFile = File(...),
    lang: str = "fr",
    source: str = "admin-fichier",
) -> dict:
    """Apprend depuis un JSON, un CSV, un PDF ou un texte envoyé par l'admin."""
    if lang not in SUPPORTED_LANGUAGES:
        raise HTTPException(status_code=400, detail="Langue non supportée.")
    data = await file.read()
    if not data:
        raise HTTPException(status_code=400, detail="Fichier vide.")
    if len(data) > LIMITE_FICHIER:
        raise HTTPException(
            status_code=413,
            detail=f"Fichier trop lourd ({len(data) // (1024 * 1024)} Mo). Maximum {LIMITE_FICHIER // (1024 * 1024)} Mo.",
        )
    accepte, genre, raison = files_kind.verifier(file.filename or "", file.content_type or "", data)
    if not accepte:
        raise HTTPException(status_code=400, detail=raison)
    if genre not in ("json", "tableau", "pdf", "document"):
        raise HTTPException(
            status_code=400,
            detail="Apprentissage possible depuis un JSON, un CSV, un PDF ou un fichier texte.",
        )
    fiches = apprentissage.fiches_depuis_fichier(file.filename or "", data)
    if not fiches:
        detail = "Aucune connaissance lisible dans ce fichier."
        if genre == "pdf":
            detail = "Ce PDF ne contient pas de texte (scan ou image) : envoie un PDF texte ou un JSON."
        raise HTTPException(status_code=400, detail=detail)
    rapport = apprentissage.enregistrer(fiches, lang, source[:40])
    # Aucun rechargement ici non plus : la validation est un geste explicite.
    return rapport


STATUTS_COMMANDE = {
    "en_attente", "confirme", "en_cours", "livre", "annule", "rembourse",
    "paye", "cloture", "nouveau", "relance", "termine",
}
PRIX_MAX = 1_000_000


def _prix_valide(valeur: object) -> float:
    """Prix sûr : fini, positif, borné, deux décimales maximum."""
    try:
        prix = float(valeur)
    except (TypeError, ValueError):
        raise HTTPException(status_code=400, detail="Prix invalide.")
    if not math.isfinite(prix):
        raise HTTPException(status_code=400, detail="Prix invalide.")
    if prix < 0 or prix >= PRIX_MAX:
        raise HTTPException(status_code=400, detail=f"Le prix doit être entre 0 et {PRIX_MAX}.")
    if round(prix, 2) != prix:
        raise HTTPException(status_code=400, detail="Deux décimales maximum.")
    return prix


@app.get("/api/catalogue", dependencies=[Depends(require_access)])
def public_catalogue() -> dict:
    """Offres et prix publics (aucune donnée client)."""
    return {"products": catalogue.products()}


@app.get("/api/admin/apprendre/attente", dependencies=[Depends(require_admin)])
def admin_apprendre_attente() -> dict:
    """Les fiches proposées par l'admin, pas encore validées."""
    try:
        return {"fiches": apprentissage.en_attente()}
    except supabase_log.SupabaseIndisponible:
        raise HTTPException(status_code=503, detail="Supabase n'est pas configuré.")
    except Exception:
        logger.exception("Lecture des fiches en attente impossible")
        raise HTTPException(status_code=503, detail="Supabase est injoignable.")


@app.post("/api/admin/apprendre/{fiche_id}/valider", dependencies=[Depends(require_admin)])
def admin_apprendre_valider(fiche_id: int) -> dict:
    """Active la fiche, puis recharge le RAG tout de suite."""
    try:
        ok = apprentissage.valider(fiche_id)
    except supabase_log.SupabaseIndisponible:
        raise HTTPException(status_code=503, detail="Supabase n'est pas configuré.")
    except Exception:
        logger.exception("Validation impossible pour la fiche %s", fiche_id)
        raise HTTPException(status_code=503, detail="Supabase est injoignable.")
    if not ok:
        raise HTTPException(status_code=404, detail="Fiche introuvable ou non activée.")
    rag_engine.reload_knowledge_base()
    return {"ok": True, "id": fiche_id, "statut": "active",
            "sections": rag_engine.stats()["sections"]}


@app.post("/api/admin/apprendre/{fiche_id}/ignorer", dependencies=[Depends(require_admin)])
def admin_apprendre_ignorer(fiche_id: int) -> dict:
    """Supprime la fiche : elle ne sera jamais apprise."""
    try:
        apprentissage.ignorer(fiche_id)
    except supabase_log.SupabaseIndisponible:
        raise HTTPException(status_code=503, detail="Supabase n'est pas configuré.")
    except Exception:
        logger.exception("Suppression impossible pour la fiche %s", fiche_id)
        raise HTTPException(status_code=503, detail="Supabase est injoignable.")
    return {"ok": True, "id": fiche_id, "supprimee": True}


@app.get("/api/admin/orders", dependencies=[Depends(require_admin)])
def admin_orders(limit: int = 50) -> dict:
    return {"orders": catalogue.orders(max(1, min(limit, 200)))}


@app.post("/api/admin/orders/{order_id}/status", dependencies=[Depends(require_admin)])
def admin_order_status(order_id: int, payload: dict) -> dict:
    status = str(payload.get("status", "")).strip()
    if not status:
        raise HTTPException(status_code=400, detail="Statut manquant.")
    if status not in STATUTS_COMMANDE:
        raise HTTPException(
            status_code=400,
            detail="Statut inconnu. Valeurs acceptées : " + ", ".join(sorted(STATUTS_COMMANDE)),
        )
    catalogue.set_order_status(order_id, status)
    return {"ok": True, "status": status}


@app.get("/api/admin/clients", dependencies=[Depends(require_admin)])
def admin_clients(limit: int = 100) -> dict:
    """Clients appris par Aya (réservé à l'équipe)."""
    profils = client_memory.all_profiles(max(1, min(limit, 300)))
    clients = [
        {
            "session_id": p.get("session_id", ""),
            "name": p.get("name") or "Sans nom",
            "service": p.get("service") or "—",
            "stage": p.get("stage") or "—",
            "phone": p.get("phone") or "",
            "turns": p.get("turns") or 0,
        }
        for p in profils
    ]
    return {"clients": clients}


@app.get("/api/admin/orders/{order_id}/invoice.pdf", dependencies=[Depends(require_admin)])
def admin_order_invoice(order_id: int):
    """Facture d'une COMMANDE (le devis a sa propre route)."""
    rows = [o for o in catalogue.orders(500) if int(o["id"]) == order_id]
    if not rows:
        raise HTTPException(status_code=404, detail="Commande introuvable.")
    commande = rows[0]
    pdf = invoices.build_quote_pdf(
        reference=f"CMD-{order_id:05d}",
        service=commande.get("summary", ""),
        budget=str(commande.get("total", "")),
        created_at=commande.get("created_at"),
        deposit_link=os.getenv("DEPOSIT_LINK", "").strip(),
        contact=os.getenv("CONTACT_PHONE") or os.getenv("KOMARA_WHATSAPP", ""),
    )
    return Response(
        content=pdf,
        media_type="application/pdf",
        headers={"Content-Disposition": _disposition(f"facture-commande-{order_id}.pdf", inline=True)},
    )


@app.get("/api/admin/products", dependencies=[Depends(require_admin)])
def admin_products() -> dict:
    return {"products": catalogue.products(active_only=False)}


@app.post("/api/admin/products", dependencies=[Depends(require_admin)])
def admin_add_product(payload: dict) -> dict:
    name = str(payload.get("name", "")).strip()
    if not name:
        raise HTTPException(status_code=400, detail="Nom manquant.")
    price = _prix_valide(payload.get("price", 0))
    product_id = catalogue.add_product(
        str(payload.get("category", "Service")).strip() or "Service",
        name,
        str(payload.get("description", "")).strip(),
        price,
    )
    return {"id": product_id}


@app.patch("/api/admin/products/{product_id}", dependencies=[Depends(require_admin)])
def admin_update_product(product_id: int, payload: dict) -> dict:
    if "price" in payload:
        catalogue.update_price(product_id, _prix_valide(payload["price"]))
    return {"ok": True}


@app.delete("/api/admin/products/{product_id}", dependencies=[Depends(require_admin)])
def admin_delete_product(product_id: int) -> dict:
    catalogue.deactivate_product(product_id)
    return {"ok": True}


@app.middleware("http")
async def en_tetes_de_securite(request: Request, call_next):
    """En-têtes de sécurité sur TOUTES les réponses.

    - CSP stricte : le navigateur ne charge que nos fichiers et n'exécute que notre JS.
    - Interdiction d'afficher Aya dans une iframe (anti-clickjacking).
    - Pas de mise en cache des pages sensibles, pas de fuite d'URL, pas de géoloc/caméra.
    """
    reponse = await call_next(request)
    chemin = request.url.path
    reponse.headers.setdefault("X-Content-Type-Options", "nosniff")
    reponse.headers.setdefault("X-Frame-Options", "DENY")
    reponse.headers.setdefault("Referrer-Policy", "no-referrer")
    reponse.headers.setdefault("Permissions-Policy", "geolocation=(), camera=(), microphone=(), payment=()")
    reponse.headers.setdefault("Cross-Origin-Opener-Policy", "same-origin")
    if _est_https(request):
        reponse.headers.setdefault("Strict-Transport-Security", "max-age=31536000; includeSubDomains")
    if chemin.startswith("/api/admin") or chemin in ("/admin", "/api/login"):
        reponse.headers.setdefault("Cache-Control", "no-store")
    if not chemin.startswith(("/static/", "/uploads/", "/api/upload-file")):
        reponse.headers.setdefault(
            "Content-Security-Policy",
            "default-src 'self'; img-src 'self' data: blob:; media-src 'self' blob:; "
            "style-src 'self' 'unsafe-inline'; script-src 'self'; connect-src 'self'; "
            "font-src 'self' data:; frame-ancestors 'none'; base-uri 'self'; form-action 'self'",
        )
    return reponse


@app.get("/api/portfolio")
def get_portfolio() -> dict:
    return {"items": portfolio.list_items()}


@app.post("/api/upload", dependencies=[Depends(require_access)])
async def upload(request: Request, response: Response, file: UploadFile = File(...), session_id: str = "") -> dict:
    """Photo ou fichier envoyé par un client (logo, produit, ancienne affiche)."""
    data = await file.read()
    if len(data) > LIMITE_FICHIER:
        raise HTTPException(
            status_code=413,
            detail=f"Fichier trop lourd ({len(data) // (1024 * 1024)} Mo). Maximum {LIMITE_FICHIER // (1024 * 1024)} Mo.",
        )
    if not data:
        raise HTTPException(status_code=400, detail="Fichier vide.")
    accepte, genre_valide, raison = files_kind.verifier(file.filename or "", file.content_type or "", data)
    if not accepte:
        raise HTTPException(status_code=415, detail=raison)
    session = _session_du_client(request, response, session_id) or "anonyme"
    upload_id = chat_store.add_upload(session, file.filename or "fichier", file.content_type or "", data)
    notify.file_received(session, file.filename or "fichier")

    lang = get_language(session)
    # Réponse adaptée au type RÉEL du fichier (image, PDF, tableau, doc, audio).
    genre = files_kind.classify(file.filename or "", file.content_type or "")
    reply = files_kind.ack(genre, file.filename or "")
    # Le message du client garde un lien vers SON fichier : l'image s'affiche
    # dans la bulle, et revient après rechargement de la page.
    is_image = (file.content_type or "").startswith("image/")
    is_audio = (file.content_type or "").startswith("audio/")
    is_video = genre == "video"
    kind = "img" if is_image else ("aud" if is_audio else ("vid" if is_video else "doc"))
    marker = f"[[file:{upload_id}:{kind}:{file.filename or 'fichier'}]]"
    chat_store.add_message(session, "user", marker, lang)
    chat_store.add_message(session, "assistant", reply, lang)
    return {
        "id": upload_id,
        "filename": file.filename,
        "is_image": is_image,
        "is_audio": is_audio,
        "url": f"/api/upload/{upload_id}?session_id={session}",
        "reply": reply,
        "session_id": session,
    }


@app.get("/api/upload/{upload_id}", dependencies=[Depends(require_access)])
def my_upload(upload_id: int, session_id: str = ""):
    """Le client revoit son propre fichier (jamais celui d'un autre)."""
    row = chat_store.upload_for_session(upload_id, session_id or "anonyme")
    if not row:
        raise HTTPException(status_code=404, detail="Fichier introuvable.")
    content_type = row.get("content_type") or "application/octet-stream"
    # Images et vidéos s'affichent dans la page ; le reste se télécharge.
    visible = content_type.startswith(("image/", "video/"))
    return Response(
        content=row["data"],
        media_type=content_type,
        headers={
            "Content-Disposition": _disposition(row["filename"], inline=visible),
            "X-Content-Type-Options": "nosniff",
            "Cache-Control": "private, max-age=3600",
        },
    )


@app.get("/api/admin/uploads", dependencies=[Depends(require_admin)])
def admin_uploads(limit: int = 50) -> dict:
    """Fichiers reçus, avec le client tel qu'Aya l'a appris dans la conversation."""

    files = chat_store.uploads(max(1, min(limit, 200)))
    for file in files:
        profile = client_memory.get(str(file.get("session_id", "")))
        file["client"] = profile.get("name") or "Client sans prénom"
        file["project"] = profile.get("service") or ""
        file["is_image"] = str(file.get("content_type", "")).startswith("image/")
    return {"uploads": files}


@app.get("/api/admin/uploads/{upload_id}", dependencies=[Depends(require_admin)])
def admin_upload(upload_id: int):
    row = chat_store.upload_data(upload_id)
    if not row:
        raise HTTPException(status_code=404, detail="Fichier introuvable.")
    return Response(
        content=row["data"],
        media_type=row.get("content_type") or "application/octet-stream",
        headers={"Content-Disposition": _disposition(row["filename"], inline=True)},
    )


@app.get("/api/admin/appointments", dependencies=[Depends(require_admin)])
def admin_rdv(limit: int = 50) -> dict:
    items = appointments.liste(max(1, min(limit, 200)))
    for item in items:
        item["human"] = appointments.lisible(str(item.get("slot_iso", "")))
    return {"appointments": items}


@app.post("/api/admin/appointments/{rdv_id}/status", dependencies=[Depends(require_admin)])
def admin_rdv_statut(rdv_id: int, payload: dict) -> dict:
    statut = str(payload.get("status", "")).strip() or "confirme"
    return {"ok": appointments.changer_statut(rdv_id, statut)}


@app.get("/api/admin/backups", dependencies=[Depends(require_admin)])
def admin_backups() -> dict:
    return {"backups": backup.liste(10)}


@app.post("/api/admin/backup", dependencies=[Depends(require_admin)])
def admin_backup_now() -> dict:
    return backup.run(force=True)


@app.get("/api/admin/backup/latest", dependencies=[Depends(require_admin)])
def admin_backup_latest():
    row = backup.dernier()
    if not row:
        raise HTTPException(status_code=404, detail="Aucune sauvegarde.")
    return Response(
        content=bytes(row["data"]),
        media_type="application/gzip",
        headers={"Content-Disposition": 'attachment; filename="komara-backup.json.gz"'},
    )


@app.get("/api/admin/alerts", dependencies=[Depends(require_admin)])
def admin_alerts(limit: int = 40) -> dict:
    return {"alerts": chat_store.alerts(max(1, min(limit, 200)))}


@app.post("/api/admin/alerts/{alert_id}/seen", dependencies=[Depends(require_admin)])
def admin_alert_seen(alert_id: int) -> dict:
    return {"updated": chat_store.mark_alert_seen(alert_id)}


@app.get("/api/admin/unanswered", dependencies=[Depends(require_admin)])
def admin_unanswered(limit: int = 30) -> dict:
    return {"questions": chat_store.unanswered_top(max(1, min(limit, 200)))}


@app.get("/api/admin/analytics", dependencies=[Depends(require_admin)])
def admin_analytics(days: int = 14) -> dict:
    return chat_store.analytics(max(1, min(days, 90)))


@app.get("/api/admin/export/{kind}.csv", dependencies=[Depends(require_admin)])
def admin_export(kind: str):
    if kind == "quotes":
        rows, header = chat_store.quotes(500), ["id", "service", "budget", "lang", "created_at"]
    elif kind == "leads":
        rows, header = chat_store.leads(500), ["id", "phone", "note", "created_at"]
    else:
        raise HTTPException(status_code=404, detail="Export inconnu (quotes ou leads).")
    def cellule(valeur: object) -> str:
        """Une cellule qui commence par = + - @ est une formule Excel : on la neutralise."""
        texte = str(valeur if valeur is not None else "").replace(";", ",").replace("\n", " ")
        texte = texte.replace("\r", " ")
        if texte[:1] in ("=", "+", "-", "@", "\t"):
            texte = "'" + texte
        return texte

    lines = [";".join(header)]
    for row in rows:
        lines.append(";".join(cellule(row.get(key, "")) for key in header))
    return Response(
        content="\ufeff" + "\n".join(lines),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="aya-{kind}.csv"'},
    )


@app.get("/api/quotes/{quote_id}/invoice.pdf", dependencies=[Depends(require_admin)])
def quote_invoice(quote_id: int):
    rows = [q for q in chat_store.quotes(500) if int(q["id"]) == quote_id]
    if not rows:
        raise HTTPException(status_code=404, detail="Devis introuvable.")
    quote = rows[0]
    pdf = invoices.build_quote_pdf(
        reference=f"AYA-{quote_id:05d}",
        service=quote.get("service", ""),
        budget=quote.get("budget", ""),
        created_at=quote.get("created_at"),
        deposit_link=os.getenv("DEPOSIT_LINK", "").strip(),
        contact=os.getenv("KOMARA_WHATSAPP", ""),
    )
    return Response(
        content=pdf,
        media_type="application/pdf",
        headers={"Content-Disposition": f'inline; filename="facture-{quote_id}.pdf"'},
    )


@app.delete("/api/message/{message_id}", dependencies=[Depends(require_access)])
def delete_message(message_id: int, session_id: str) -> dict:
    return {"removed": chat_store.delete_message(message_id, session_id)}


@app.get("/api/search", dependencies=[Depends(require_access)])
def search(request: Request, response: Response, session_id: str, q: str) -> dict:
    if not _session_autorisee(request, response, session_id):
        raise HTTPException(status_code=403, detail="Cette conversation n'est pas la tienne.")
    needle = q.strip()
    if len(needle) < 2:
        return {"messages": []}
    return {"messages": chat_store.search_messages(session_id, needle)}


@app.get("/api/leads", dependencies=[Depends(require_admin)])
def list_leads(limit: int = 50) -> dict:
    """Numéros laissés par les clients (équipe uniquement)."""
    limit = max(1, min(limit, 200))
    return {"leads": chat_store.leads(limit)}


@app.get("/api/appointments/slots", dependencies=[Depends(require_access)])
def rdv_slots() -> dict:
    return {"slots": [{"iso": s, "human": appointments.lisible(s)} for s in appointments.slots()]}


@app.post("/api/appointments", dependencies=[Depends(require_access)])
def rdv_creer(payload: dict, request: Request, response: Response) -> dict:
    demandee = str(payload.get("session_id", "")).strip()
    if demandee and not _session_autorisee(request, response, demandee):
        raise HTTPException(status_code=403, detail="Session inconnue.")
    session = _session_du_client(request, response, demandee) or "anonyme"
    slot = str(payload.get("slot", ""))
    if not slot or slot not in appointments.slots():
        raise HTTPException(status_code=400, detail="Créneau indisponible.")
    profile = client_memory.get(session)
    resultat = appointments.reserver(session, slot, profile)
    if resultat.get("pris"):
        raise HTTPException(status_code=409, detail="Ce créneau vient d'être réservé.")
    return resultat


@app.get("/api/track", dependencies=[Depends(require_access)])
def suivi(request: Request, reference: str = "", phone: str = ""):
    """Suivi de commande : il faut la référence ET le téléphone, et pas d'énumération."""
    cle = _cle_anti_abus(request, "track")
    if _trop_d_essais(cle, maxi=20, fenetre=600, punition=600) > 0:
        raise HTTPException(status_code=429, detail="Trop de recherches. Réessaie plus tard.")
    reference = reference.strip()
    phone = phone.strip()
    if not reference or not phone:
        raise HTTPException(
            status_code=400,
            detail="Donne la référence de commande ET le numéro utilisé pour commander.",
        )
    return {"reply": tracking.reponse(reference, phone)}


@app.get("/api/quotes/{quote_id}/devis.pdf", dependencies=[Depends(require_access)])
def quote_pdf_client(quote_id: int, session_id: str = ""):
    """Le client télécharge SON devis, sans accès admin."""
    rows = [q for q in chat_store.quotes(500) if int(q["id"]) == quote_id]
    if not rows or str(rows[0].get("session_id")) != str(session_id):
        raise HTTPException(status_code=404, detail="Devis introuvable.")
    quote = rows[0]
    pdf = invoices.build_quote_pdf(
        reference=f"AYA-{quote_id:05d}",
        service=quote.get("service", ""),
        budget=quote.get("budget", ""),
        created_at=quote.get("created_at"),
        contact=os.getenv("KOMARA_WHATSAPP", "").strip(),
    )
    return Response(
        content=pdf,
        media_type="application/pdf",
        headers={"Content-Disposition": f'inline; filename="devis-AYA-{quote_id:05d}.pdf"'},
    )


@app.get("/api/quotes", dependencies=[Depends(require_admin)])
def list_quotes(limit: int = 50) -> dict:
    """Demandes de devis confirmées (équipe uniquement)."""
    limit = max(1, min(limit, 200))
    return {"quotes": chat_store.quotes(limit)}


@app.post("/api/language", dependencies=[Depends(require_access)])
def set_language(payload: SessionRequest, request: Request, response: Response) -> dict:
    if payload.lang not in SUPPORTED_LANGUAGES:
        raise HTTPException(status_code=400, detail="Langue non supportée.")
    if not _session_autorisee(request, response, payload.session_id):
        raise HTTPException(status_code=403, detail="Session inconnue.")
    change_language(payload.session_id, payload.lang)
    return {"lang": payload.lang, "current": get_language(payload.session_id)}


@app.get("/api/config")
def client_config() -> dict:
    return {
        "app_name": APP_NAME,
        "default_language": DEFAULT_LANGUAGE,
        "upload_max_mo": LIMITE_FICHIER // (1024 * 1024),
        "languages": SUPPORTED_LANGUAGES,
        "auth_required": bool(APP_ACCESS_TOKEN),
        "contact_whatsapp": os.getenv("KOMARA_WHATSAPP", "").strip(),
        "deposit_available": bool(os.getenv("DEPOSIT_LINK", "").strip()),
    }


# ---------------------------------------------------------------------------
# Interface (PWA)
# ---------------------------------------------------------------------------
class NoCacheStatic(StaticFiles):
    """Fichiers statiques revalidés à chaque visite : un correctif atteint
    immédiatement les téléphones, sans vider le cache à la main."""

    async def get_response(self, path, scope):
        response = await super().get_response(path, scope)
        response.headers["Cache-Control"] = "no-cache"
        return response


if (WEB_DIR / "static").is_dir():
    app.mount("/static", NoCacheStatic(directory=WEB_DIR / "static"), name="static")


@app.get("/manifest.webmanifest", include_in_schema=False)
def manifest():
    return FileResponse(WEB_DIR / "manifest.webmanifest", media_type="application/manifest+json")


@app.get("/service-worker.js", include_in_schema=False)
def service_worker():
    return FileResponse(
        WEB_DIR / "service-worker.js",
        media_type="application/javascript",
        headers={"Cache-Control": "no-cache"},
    )


@app.get("/admin", include_in_schema=False)
def admin_page(request: Request):
    """Page d'administration : accessible seulement avec un jeton admin signé."""
    if not has_admin_token(request):
        return JSONResponse(
            {"detail": "Accès administrateur : saisis le code depuis l'application."},
            status_code=403,
        )
    return FileResponse(WEB_DIR / "admin.html", headers={"Cache-Control": "no-cache"})


@app.get("/", include_in_schema=False)
def index():
    return FileResponse(WEB_DIR / "index.html", headers={"Cache-Control": "no-cache"})


@app.exception_handler(404)
def not_found(_request: Request, _exc):  # pragma: no cover
    return JSONResponse({"detail": "Introuvable"}, status_code=404)


if __name__ == "__main__":
    import uvicorn

    uvicorn.run("app:app", host="0.0.0.0", port=APP_PORT, reload=False)
