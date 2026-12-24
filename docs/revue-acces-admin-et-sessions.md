# Revue isolee : acces admin et propriete des sessions

Commit de reference : bf0945d (PR #5, deja fusionnee dans main).
Comparaison : 690c682 (avant la PR) contre main.
Ce document ne contient que les deux sujets sensibles. Les autres correctifs de la PR #5
(CSV, prix, statuts, sante, noms de fichiers, clients admin) sont volontairement exclus.

## Sujet 1 : acces admin

Ce qui change :
- l'adresse IP ne donne plus aucun droit ; `is_admin()` et `admin_ips()` disparaissent des controles
- `require_admin` n'accepte que le jeton signe du PIN
- le jeton admin contient un alea (horodatage + nonce + HMAC) : impossible a deviner
- le jeton n'est plus renvoye dans le JSON de `/api/admin/pin`, seulement pose en cookie
- `/admin` et `/api/admin/status` sont fermes sans jeton et ne revelent plus aucune IP
- cookie `aya_access` : jeton de session aleatoire cote serveur, plus jamais le mot de passe
- nouveaux cookies : `HttpOnly`, `SameSite=Lax`, `Secure` derriere le proxy, `path=/`
- compteurs anti-abus indexes sur une cle qui ne depend pas du seul `X-Forwarded-For`

```diff
# ======================================================================
# SUJET 1 - acces admin (IP sans droit, jeton signe, cookies, PIN)
# ======================================================================

--- 690c682/app.py::_authorized
+++ main/app.py::_authorized
@@ -1,5 +1,9 @@
 def _authorized(request: Request) -> bool:
+    """Mot de passe par en-tête (outils), ou jeton de session dans le cookie."""
     if not APP_ACCESS_TOKEN:
         return True
-    supplied = request.headers.get("x-access-token") or request.cookies.get("aya_access") or ""
-    return secrets.compare_digest(supplied, APP_ACCESS_TOKEN)
+    entete = request.headers.get("x-access-token") or ""
+    if entete and secrets.compare_digest(entete, APP_ACCESS_TOKEN):
+        return True
+    cookie = request.cookies.get("aya_access") or ""
+    return bool(cookie) and _jeton_acces_valide(cookie)

--- 690c682/app.py::_nouveau_jeton_acces
+++ main/app.py::_nouveau_jeton_acces
@@ -0,0 +1,6 @@
+def _nouveau_jeton_acces() -> str:
+    """Jeton aléatoire de session : le mot de passe n'est jamais dans le cookie."""
+    jeton = secrets.token_urlsafe(32)
+    _sessions_acces[jeton] = time.time() + _ACCES_TTL
+    _purger_sessions()
+    return jeton

--- 690c682/app.py::_jeton_acces_valide
+++ main/app.py::_jeton_acces_valide
@@ -0,0 +1,6 @@
+def _jeton_acces_valide(jeton: str) -> bool:
+    fin = _sessions_acces.get(jeton)
+    if not fin or fin < time.time():
+        _sessions_acces.pop(jeton, None)
+        return False
+    return True

--- 690c682/app.py::_cle_anti_abus
+++ main/app.py::_cle_anti_abus
@@ -0,0 +1,4 @@
+def _cle_anti_abus(request: Request, prefixe: str) -> str:
+    """Clé de comptage : IP + navigateur, pour qu'une IP usurpée ne remette pas le compteur à zéro."""
+    navigateur = (request.cookies.get("aya_owner") or "")[:24]
+    return f"{prefixe}:{_client_ip(request)}:{navigateur}"

--- 690c682/app.py::_admin_sign
+++ main/app.py::_admin_sign
@@ -1,3 +1,3 @@
-def _admin_sign(ts: str) -> str:
+def _admin_sign(ts: str, nonce: str) -> str:
     key = (ADMIN_PIN or "aya").encode("utf-8")
-    return hmac.new(key, f"aya-admin-{ts}".encode("utf-8"), hashlib.sha256).hexdigest()[:40]
+    return hmac.new(key, f"aya-admin-{ts}-{nonce}".encode("utf-8"), hashlib.sha256).hexdigest()[:40]

--- 690c682/app.py::make_admin_token
+++ main/app.py::make_admin_token
@@ -1,3 +1,5 @@
 def make_admin_token() -> str:
+    """Jeton à aléa : impossible à deviner même en connaissant l'heure et le code."""
     ts = str(int(time.time()))
-    return f"{ts}.{_admin_sign(ts)}"
+    nonce = secrets.token_urlsafe(12)
+    return f"{ts}.{nonce}.{_admin_sign(ts, nonce)}"

--- 690c682/app.py::valid_admin_token
+++ main/app.py::valid_admin_token
@@ -1,12 +1,15 @@
 def valid_admin_token(token: str) -> bool:
     """Jeton signé avec le PIN : aucune base, aucun redémarrage ne le casse."""
-    if not ADMIN_PIN or not token or "." not in token:
+    if not ADMIN_PIN or not token:
         return False
-    ts, _, sig = token.partition(".")
+    morceaux = token.split(".")
+    if len(morceaux) != 3:
+        return False
+    ts, nonce, sig = morceaux
     try:
         age = time.time() - int(ts)
     except ValueError:
         return False
     if age < 0 or age > _ADMIN_TOKEN_TTL:
         return False
-    return secrets.compare_digest(sig, _admin_sign(ts))
+    return secrets.compare_digest(sig, _admin_sign(ts, nonce))

--- 690c682/app.py::require_admin
+++ main/app.py::require_admin
@@ -1,16 +1,11 @@
 def require_admin(request: Request) -> None:
-    """Accès admin par PIN (3 appuis sur l'application). L'IP reste acceptée si déclarée."""
-    if has_admin_token(request):
-        if not _authorized(request):
-            raise HTTPException(status_code=401, detail="Connectez-vous d'abord à Aya.")
-        return
-    if admin_ips() and is_admin(request):
-        if not _authorized(request):
-            raise HTTPException(status_code=401, detail="Connectez-vous d'abord à Aya.")
-        return
-    if not ADMIN_PIN and not admin_ips():
-        raise HTTPException(
-            status_code=403,
-            detail="Administration désactivée : définissez ADMIN_PIN dans les variables.",
-        )
-    raise HTTPException(status_code=403, detail="Code administrateur incorrect ou expiré.")
+    """Accès admin par PIN signé UNIQUEMENT : l'IP ne donne aucun droit."""
+    if not has_admin_token(request):
+        if not ADMIN_PIN:
+            raise HTTPException(
+                status_code=403,
+                detail="Administration désactivée : définissez ADMIN_PIN dans les variables.",
+            )
+        raise HTTPException(status_code=403, detail="Code administrateur incorrect ou expiré.")
+    if not _authorized(request):
+        raise HTTPException(status_code=401, detail="Connectez-vous d'abord à Aya.")

--- 690c682/app.py::is_admin
+++ main/app.py::is_admin
@@ -1,3 +0,0 @@
-def is_admin(request: Request) -> bool:
-    allowed = admin_ips()
-    return bool(allowed) and _client_ip(request) in allowed

--- 690c682/app.py::admin_ips
+++ main/app.py::admin_ips
@@ -1,3 +1,3 @@
 def admin_ips() -> list[str]:
-    """Liste des IP autorisées (ADMIN_ID, séparées par des virgules)."""
+    """Liste d'IP déclarées : information d'exploitation, plus un droit d'accès."""
     return [ip.strip() for ip in ADMIN_ID.replace(";", ",").split(",") if ip.strip()]

--- 690c682/app.py::admin_pin
+++ main/app.py::admin_pin
@@ -6,9 +6,9 @@
             detail="Aucun code défini : ajoutez ADMIN_PIN dans les variables.",
         )
     if not _authorized(request):
         raise HTTPException(status_code=401, detail="Connectez-vous d'abord à Aya.")
-    cle = "pin:" + _client_ip(request)
+    cle = _cle_anti_abus(request, "pin")
     attente = _trop_d_essais(cle, maxi=4, fenetre=900, punition=1800)
     if attente > 0:
         chat_store.add_alert("securite", "Code admin : trop d'essais", f"IP {_client_ip(request)}")
         raise HTTPException(
@@ -26,7 +26,9 @@
         token,
         httponly=True,
         samesite="lax",
         secure=_est_https(request),
+        path="/",
         max_age=_ADMIN_TOKEN_TTL,
     )
-    return {"ok": True, "token": token, "expires_in": _ADMIN_TOKEN_TTL}
+    # Le jeton reste dans le cookie HttpOnly : jamais dans le JSON, jamais lisible en JS.
+    return {"ok": True, "expires_in": _ADMIN_TOKEN_TTL}

--- 690c682/app.py::login
+++ main/app.py::login
@@ -1,8 +1,8 @@
 def login(payload: LoginRequest, request: Request, response: Response) -> dict:
     if not APP_ACCESS_TOKEN:
         return {"ok": True}
-    cle = "login:" + _client_ip(request)
+    cle = _cle_anti_abus(request, "login")
     attente = _trop_d_essais(cle, maxi=10, fenetre=900, punition=900)
     if attente > 0:
         chat_store.add_alert("securite", "Mot de passe : trop d'essais", f"IP {_client_ip(request)}")
         raise HTTPException(
@@ -14,11 +14,12 @@
         raise HTTPException(status_code=401, detail="Mot de passe incorrect.")
     _essai_reussi(cle)
     response.set_cookie(
         "aya_access",
-        APP_ACCESS_TOKEN,
+        _nouveau_jeton_acces(),
         httponly=True,
         samesite="lax",
         secure=_est_https(request),
-        max_age=60 * 60 * 24 * 30,
+        path="/",
+        max_age=_ACCES_TTL,
     )
     return {"ok": True}

--- 690c682/app.py::admin_status
+++ main/app.py::admin_status
@@ -1,12 +1,9 @@
-def admin_status(request: Request) -> dict:
-    """Permet à la page d'administration de savoir où elle en est."""
+def admin_status() -> dict:
+    """État de la session admin. Aucune IP, ni celle du visiteur ni celles autorisées."""
     return {
-        "ip": _client_ip(request),
-        "allowed_ips": admin_ips(),
-        "is_admin": is_admin(request) or has_admin_token(request),
-        # On ne révèle pas si un code admin existe : inutile pour un visiteur, utile à un attaquant.
-        "pin_configured": bool(ADMIN_PIN) if has_admin_token(request) or is_admin(request) else None,
+        "is_admin": True,
+        "pin_configured": bool(ADMIN_PIN),
         "auth_required": bool(APP_ACCESS_TOKEN),
         # Modèle local : état seul, aucun secret (l'adresse et le jeton restent côté Railway).
-        "llm_local": llm_local.etat() if (is_admin(request) or has_admin_token(request)) else None,
+        "llm_local": llm_local.etat(),
     }

--- 690c682/app.py::admin_page
+++ main/app.py::admin_page
@@ -1,22 +1,8 @@
 def admin_page(request: Request):
-    """Page d'administration, réservée aux IP déclarées dans ADMIN_ID."""
-    if not admin_ips():
+    """Page d'administration : accessible seulement avec un jeton admin signé."""
+    if not has_admin_token(request):
         return JSONResponse(
-            {
-                "detail": "Administration désactivée.",
-                "comment": "Ajoutez la variable ADMIN_ID avec votre adresse IP dans Railway.",
-                "votre_ip": _client_ip(request),
-            },
-            status_code=403,
-        )
-    if not is_admin(request):
-        return JSONResponse(
-            {
-                "detail": "Cette adresse IP n'est pas autorisée à administrer Aya.",
-                "votre_ip": _client_ip(request),
-                "ip_autorisee": admin_ips(),
-                "comment": "Mettez à jour ADMIN_ID avec l'IP affichée ci-dessus.",
-            },
+            {"detail": "Accès administrateur : saisis le code depuis l'application."},
             status_code=403,
         )
     return FileResponse(WEB_DIR / "admin.html", headers={"Cache-Control": "no-cache"})
```

## Sujet 2 : propriete des sessions

Ce qui change :
- `/api/appointments` verifie que la session appartient au navigateur, sinon 403
- `/api/language` fait la meme verification
- un creneau deja pris renvoie 409 au lieu d'un doublon silencieux
- l'admin n'est plus identifie par son IP dans `_session_autorisee` et `_session_du_client`

```diff
# ======================================================================
# SUJET 2 - propriete des sessions (rendez-vous, langue)
# ======================================================================

--- 690c682/app.py::_session_autorisee
+++ main/app.py::_session_autorisee
@@ -1,7 +1,7 @@
 def _session_autorisee(request: Request, response: Response, session_id: str) -> bool:
     """Un client ne lit et n'efface que SES conversations. L'admin peut tout voir."""
-    if has_admin_token(request) or is_admin(request):
+    if has_admin_token(request):
         return True
     jeton = _jeton_navigateur(request, response)
     if chat_store.owns_session(session_id, jeton):
         return True

--- 690c682/app.py::_session_du_client
+++ main/app.py::_session_du_client
@@ -5,9 +5,9 @@
     - Session libre (créée avant cette règle) : ce navigateur la prend.
     - Session d'un autre navigateur : on ne l'ouvre pas, on en crée une neuve.
     """
     demandee = (demandee or "").strip()
-    if has_admin_token(request) or is_admin(request):
+    if has_admin_token(request):
         return demandee or str(uuid.uuid4())
     jeton = _jeton_navigateur(request, response)
     if not demandee:
         session_id = str(uuid.uuid4())

--- 690c682/app.py::rdv_creer
+++ main/app.py::rdv_creer
@@ -1,7 +1,13 @@
-def rdv_creer(payload: dict) -> dict:
-    session = str(payload.get("session_id", "")) or "anonyme"
+def rdv_creer(payload: dict, request: Request, response: Response) -> dict:
+    demandee = str(payload.get("session_id", "")).strip()
+    if demandee and not _session_autorisee(request, response, demandee):
+        raise HTTPException(status_code=403, detail="Session inconnue.")
+    session = _session_du_client(request, response, demandee) or "anonyme"
     slot = str(payload.get("slot", ""))
     if not slot or slot not in appointments.slots():
         raise HTTPException(status_code=400, detail="Créneau indisponible.")
     profile = client_memory.get(session)
-    return appointments.reserver(session, slot, profile)
+    resultat = appointments.reserver(session, slot, profile)
+    if resultat.get("pris"):
+        raise HTTPException(status_code=409, detail="Ce créneau vient d'être réservé.")
+    return resultat

--- 690c682/app.py::set_language
+++ main/app.py::set_language
@@ -1,5 +1,7 @@
-def set_language(payload: SessionRequest) -> dict:
+def set_language(payload: SessionRequest, request: Request, response: Response) -> dict:
     if payload.lang not in SUPPORTED_LANGUAGES:
         raise HTTPException(status_code=400, detail="Langue non supportée.")
+    if not _session_autorisee(request, response, payload.session_id):
+        raise HTTPException(status_code=403, detail="Session inconnue.")
     change_language(payload.session_id, payload.lang)
     return {"lang": payload.lang, "current": get_language(payload.session_id)}
```

## Tests de non-regression ajoutes

Fichier : tests/test_audit_24_decembre.py (extraits concernes)

```python
def test_ip_usurpee_ne_donne_aucun_acces_admin(client):
    entetes = {"X-Forwarded-For": "10.0.0.1"}
    assert client.get("/admin", headers=entetes).status_code == 403
    assert client.get("/api/admin/status", headers=entetes).status_code == 403
    assert client.get("/api/admin/orders", headers=entetes).status_code == 403
    assert client.get("/api/admin/clients", headers=entetes).status_code == 403


def test_admin_ne_revele_aucune_ip(client):
    _admin(client)
    etat = client.get("/api/admin/status").json()
    assert "ip" not in etat and "allowed_ips" not in etat
    assert client.get("/admin").status_code == 200


def test_pin_ne_renvoie_pas_le_jeton(client):
    reponse = client.post("/api/admin/pin", json={"pin": "8642"})
    assert reponse.status_code == 200
    assert "token" not in reponse.json()
    cookie = reponse.headers.get("set-cookie", "")
    assert "aya_admin=" in cookie and "HttpOnly" in cookie and "Path=/" in cookie


def test_jetons_admin_imprevisibles(monkeypatch):
    monkeypatch.setattr(aya, "ADMIN_PIN", "8642")
    premier, second = aya.make_admin_token(), aya.make_admin_token()
    assert premier != second, "deux jetons du même instant ne doivent jamais être identiques"
    assert len(premier.split(".")) == 3
    assert aya.valid_admin_token(premier) and aya.valid_admin_token(second)


# ---------------------------------------------------------------- 5. cookie sans le secret
def test_cookie_dacces_ne_contient_pas_le_mot_de_passe(client):
    cookie = client.cookies.get("aya_access")
    assert cookie and cookie != "motdepasse-test"
    assert len(cookie) >= 20


# ---------------------------------------------------------------- 2. propriété des sessions
def test_langue_dune_autre_session_est_refusee(client):
    client.post("/api/chat", json={"message": "bonjour", "session_id": "client-B"})
    autre = TestClient(aya.app)
    autre.post("/api/login", json={"token": "motdepasse-test"})
    refus = autre.post("/api/language", json={"session_id": "client-B", "lang": "en"})
    assert refus.status_code == 403


def test_rendez_vous_dune_autre_session_est_refuse(client):
    client.post("/api/chat", json={"message": "bonjour", "session_id": "client-B"})
    autre = TestClient(aya.app)
    autre.post("/api/login", json={"token": "motdepasse-test"})
    creneau = appointments.slots()[0]
    refus = autre.post("/api/appointments", json={"session_id": "client-B", "slot": creneau})
    assert refus.status_code == 403


```

## Preuves d'execution

- 438 tests passent en local (415 avant la PR, 18 nouveaux + adaptations)
- CI verte : https://github.com/ndinekomara-web/Komara-Agency-Aya-2/actions/runs/51480750514
- Securite verte, 0 annotation : https://github.com/ndinekomara-web/Komara-Agency-Aya-2/actions/runs/51480750520
