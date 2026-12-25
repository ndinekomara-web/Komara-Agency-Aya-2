"""Démarrage réel : on lance `python app.py` comme Railway, puis on l'arrête.

Les autres tests importent l'application dans le processus de pytest ; celui-ci
vérifie ce que personne d'autre ne couvre : le vrai point d'entrée de production
(`if __name__ == "__main__"` -> uvicorn sur $PORT) répond bien sur /api/health.

Aucune clé réelle : toutes les intégrations sont neutralisées par des valeurs
factices. Le test échoue si le port ne répond pas dans le délai, ou si le
processus ne s'arrête pas proprement.
"""
import json
import os
import signal
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

RACINE = Path(__file__).resolve().parent.parent
DELAI_MAX = 45.0


def _port_libre() -> int:
    """Un port libre, choisi par le système, pour ne jamais gêner un autre test."""
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def _environ_factice(port: int, dossier: Path) -> dict:
    """Variables de CI uniquement : rien de réel n'est contacté."""
    env = {k: v for k, v in os.environ.items() if not k.startswith("PRICE_")}
    env.update(
        {
            "PORT": str(port),
            "APP_HOST": "127.0.0.1",
            "MEMORY_DIR": str(dossier / "memoire"),
            "DATABASE_URL": "",  # SQLite local, pas de base distante
            "SUPABASE_URL": "",
            "SUPABASE_KEY": "",
            "LLM_EXTERNE_KEY": "cle-factice-ci",
            "LLM_EXTERNE_URL": "http://127.0.0.1:9/v1",  # port fermé : échec immédiat
            "LLM_LOCAL_URL": "http://127.0.0.1:9/v1",
            "PAYMENT_ENABLED": "0",
            "APP_ACCESS_TOKEN": "jeton-factice-ci",
            "ADMIN_ID": "127.0.0.1",
            "PYTHONUNBUFFERED": "1",
        }
    )
    return env


def _lire_health(port: int, delai: float) -> dict:
    """Attend que /api/health réponde, sinon échec explicite."""
    url = f"http://127.0.0.1:{port}/api/health"
    limite = time.monotonic() + delai
    derniere = "aucune réponse"
    while time.monotonic() < limite:
        try:
            with urllib.request.urlopen(url, timeout=2) as reponse:
                assert reponse.status == 200, f"HTTP {reponse.status} sur /api/health"
                return json.loads(reponse.read().decode())
        except (urllib.error.URLError, ConnectionError, TimeoutError, OSError) as erreur:
            derniere = str(erreur)
            time.sleep(0.25)
    raise AssertionError(f"/api/health n'a pas répondu en {delai:.0f}s : {derniere}")


def test_l_application_demarre_comme_sur_railway(tmp_path):
    port = _port_libre()
    processus = subprocess.Popen(
        [sys.executable, "app.py"],
        cwd=str(RACINE),
        env=_environ_factice(port, tmp_path),
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        start_new_session=True,  # on arrête tout le groupe, comme un vrai service
    )
    journal = ""
    try:
        etat = _lire_health(port, DELAI_MAX)
        assert etat.get("status") in {"ok", "degraded"}, etat
        assert etat.get("app"), "le nom de l'application doit être renvoyé"
        assert processus.poll() is None, "le serveur ne doit pas s'être arrêté tout seul"
    finally:
        if processus.poll() is None:
            os.killpg(os.getpgid(processus.pid), signal.SIGTERM)
        try:
            journal = processus.communicate(timeout=15)[0] or ""
        except subprocess.TimeoutExpired:
            os.killpg(os.getpgid(processus.pid), signal.SIGKILL)
            journal = processus.communicate(timeout=10)[0] or ""

    assert processus.returncode is not None, "le processus doit être arrêté"
    assert "Uvicorn running" in journal or "Application startup complete" in journal, (
        "le serveur doit avoir démarré pour de vrai :\n" + journal[-2000:]
    )
    assert "Address already in use" not in journal
    assert "ModuleNotFoundError" not in journal, journal[-2000:]
