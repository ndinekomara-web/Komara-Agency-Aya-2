"""Port d'accès aux fiches ajoutées depuis /admin.

La couche connaissance ne parle jamais directement à la base : elle demande ici.
C'est l'interface (app.py) qui branche la vraie source au démarrage. Sans ce
branchement, la connaissance fonctionne sur le seul fichier aya_seed.py.
"""
from __future__ import annotations

from typing import Any, Callable

_loader: Callable[..., list[dict[str, Any]]] | None = None


def set_loader(fonction: Callable[..., list[dict[str, Any]]]) -> None:
    """Branche la lecture des fiches (appelé une fois par app.py)."""
    global _loader
    _loader = fonction


def entries(lang: str | None = None) -> list[dict[str, Any]]:
    """Les fiches ajoutées depuis /admin, ou une liste vide si rien n'est branché."""
    if _loader is None:
        return []
    try:
        return _loader(lang) if lang else _loader()
    except Exception:
        return []
