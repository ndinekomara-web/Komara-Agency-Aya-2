"""Le dépôt doit rester propre : une seule cible de déploiement, pas de débris.

Ces tests empêchent le retour silencieux d'une configuration Docker abandonnée
ou d'une documentation qui décrirait un déploiement qui n'existe plus.
"""
import json
from pathlib import Path

RACINE = Path(__file__).resolve().parent.parent
README = (RACINE / "README.md").read_text(encoding="utf-8")
RAILWAY = json.loads((RACINE / "railway.json").read_text(encoding="utf-8"))


def test_aucun_fichier_docker_ne_revient():
    """Railway/Nixpacks est la seule cible : l'historique Git garde l'ancienne."""
    for nom in ("Dockerfile", "docker-compose.yml", "docker-compose.yaml", ".dockerignore"):
        assert not (RACINE / nom).exists(), f"{nom} ne doit pas exister"


def test_readme_ne_promet_pas_de_deploiement_docker():
    assert "docker compose" not in README.lower()
    assert "dockerfile" not in README.lower().replace("aucun dockerfile n'est", "")


def test_railway_est_la_cible_unique():
    assert RAILWAY["build"]["builder"] == "NIXPACKS"
    assert RAILWAY["deploy"]["startCommand"] == "python app.py"
    assert RAILWAY["deploy"]["healthcheckPath"] == "/api/health"
