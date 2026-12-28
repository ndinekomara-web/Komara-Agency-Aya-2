"""Connexion : la vidéo du 28/12 (« Problème de connexion » sur Bonjour).

Deux défauts réunis :
- les jetons d'accès vivaient en mémoire : chaque redémarrage de Railway rendait
  invalides les cookies déjà posés dans les téléphones ;
- si le démarrage de la page échouait (réseau mobile), le front gardait
  auth_required=false et ne rouvrait plus jamais la connexion sur un 401.
"""
import re
import time
from pathlib import Path

from fastapi.testclient import TestClient

import app as aya

MOT_DE_PASSE = "motdepasse-test"
JS = (Path(__file__).resolve().parent.parent / "web" / "static" / "app.js").read_text(encoding="utf-8")


def _client_protege(monkeypatch) -> TestClient:
    monkeypatch.setattr(aya, "APP_ACCESS_TOKEN", MOT_DE_PASSE)
    client = TestClient(aya.app)
    assert client.post("/api/login", json={"token": MOT_DE_PASSE}).status_code == 200
    return client


def test_la_connexion_survit_a_un_redemarrage(monkeypatch):
    """Le cœur du bug : aucun état en mémoire, donc rien à perdre au redémarrage."""
    client = _client_protege(monkeypatch)
    assert client.post("/api/chat", json={"message": "bonjour", "lang": "fr"}).status_code == 200

    # Redémarrage simulé : tout ce que le module garde en mémoire est effacé.
    for nom, valeur in list(vars(aya).items()):
        if nom.startswith("_sessions") and isinstance(valeur, dict):
            valeur.clear()

    apres = client.post("/api/chat", json={"message": "Bonjour", "lang": "fr"})
    assert apres.status_code == 200, "le cookie doit rester valable après un redémarrage"


def test_le_cookie_ne_contient_jamais_le_mot_de_passe(monkeypatch):
    client = _client_protege(monkeypatch)
    cookie = client.cookies.get("aya_access")
    assert cookie and MOT_DE_PASSE not in cookie
    assert re.fullmatch(r"\d+\.[\w-]+\.[0-9a-f]{40}", cookie), cookie


def test_un_cookie_forge_est_refuse(monkeypatch):
    monkeypatch.setattr(aya, "APP_ACCESS_TOKEN", MOT_DE_PASSE)
    pirate = TestClient(aya.app)
    maintenant = str(int(time.time()))
    for faux in (
        "n-importe-quoi",
        f"{maintenant}.abc.{'0' * 40}",          # signature inventée
        f"{maintenant}.abc",                      # format incomplet
        f"abc.def.{'0' * 40}",                    # horodatage invalide
        "",
    ):
        pirate.cookies.set("aya_access", faux)
        assert pirate.post("/api/chat", json={"message": "x", "lang": "fr"}).status_code == 401, faux


def test_un_cookie_expire_est_refuse(monkeypatch):
    monkeypatch.setattr(aya, "APP_ACCESS_TOKEN", MOT_DE_PASSE)
    ts, nonce = str(int(time.time()) - aya._ACCES_TTL - 60), "vieux"
    expire = f"{ts}.{nonce}.{aya._signer_acces(ts, nonce)}"
    assert aya._jeton_acces_valide(expire) is False
    futur = str(int(time.time()) + 3600)
    assert aya._jeton_acces_valide(f"{futur}.n.{aya._signer_acces(futur, 'n')}") is False


def test_changer_le_mot_de_passe_revoque_tous_les_acces(monkeypatch):
    client = _client_protege(monkeypatch)
    assert client.post("/api/chat", json={"message": "a", "lang": "fr"}).status_code == 200
    monkeypatch.setattr(aya, "APP_ACCESS_TOKEN", "nouveau-mot-de-passe")
    assert client.post("/api/chat", json={"message": "b", "lang": "fr"}).status_code == 401


def test_sans_mot_de_passe_le_site_reste_ouvert(monkeypatch):
    monkeypatch.setattr(aya, "APP_ACCESS_TOKEN", "")
    assert TestClient(aya.app).post("/api/chat", json={"message": "bonjour", "lang": "fr"}).status_code == 200
    assert aya._jeton_acces_valide("1.a.b") is False


# ------------------------------------------------------------------ le front
def test_un_401_rouvre_toujours_la_connexion():
    """Sans condition sur config : c'est la ligne qui manquait dans la vidéo."""
    bloc = JS[JS.index("async function api("):JS.index("return response.status === 204")]
    ligne = next(l for l in bloc.splitlines() if "response.status === 401" in l)
    assert "config.auth_required" not in ligne, "le 401 ne doit plus dépendre de la config"
    assert 'path !== "/api/login"' in ligne, "un mauvais mot de passe ne doit pas reboucler"
    assert "showLogin()" in bloc


def test_demarrage_rate_relit_la_config():
    fin = JS[JS.index("start().catch("):]
    assert 'api("/api/config")' in fin, "un démarrage raté doit relire la config en arrière-plan"
