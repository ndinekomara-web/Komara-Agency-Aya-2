"""La structure d'Aya est vérifiée, pas seulement documentée.

Une couche ne peut importer que les couches inférieures : sinon l'interface
finit par dépendre du métier, et plus rien n'est testable.
"""
import ast
import pathlib

COUCHES = {
    1: ["config", "db", "utils", "normalize_text", "text_norm", "language_detector", "phone_validation",
        "knowledge_source", "service_guard"],
    2: ["aya_seed", "seed_engine", "local_search", "rag_engine", "reranker", "brain_local",
        "sector_reply", "fallback_ia"],
    3: ["chat_store", "client_memory", "pending_question", "logical_steps", "anti_doublon",
        "memory_sheets", "extras", "notify"],
    4: ["message_router", "conversation", "closer_skills", "farewell_guard",
        "sales_guard", "checkout", "catalogue", "invoices", "portfolio", "tracking",
        "opening_hours", "files_kind", "images_ia", "appointments", "followups", "backup",
        "scheduler"],
    6: ["app"],
}
NIVEAU = {m: n for n, mods in COUCHES.items() for m in mods}
RACINE = pathlib.Path(__file__).resolve().parent.parent


def _imports(fichier: pathlib.Path) -> set[str]:
    arbre = ast.parse(fichier.read_text(encoding="utf-8"))
    noms = set()
    for noeud in ast.walk(arbre):
        if isinstance(noeud, ast.Import):
            noms.update(a.name.split(".")[0] for a in noeud.names)
        elif isinstance(noeud, ast.ImportFrom) and noeud.module and noeud.level == 0:
            noms.add(noeud.module.split(".")[0])
    return noms


def test_toutes_les_couches_sont_declarees():
    for fichier in RACINE.glob("*.py"):
        if fichier.stem in ("conftest", "setup"):
            continue
        assert fichier.stem in NIVEAU, f"{fichier.name} n'est rangé dans aucune couche"


def test_aucun_import_vers_une_couche_superieure():
    fautes = []
    for module, niveau in NIVEAU.items():
        if niveau == 6:  # l'interface a le droit de tout voir
            continue
        for cible in _imports(RACINE / f"{module}.py"):
            if cible in NIVEAU and NIVEAU[cible] > niveau:
                fautes.append(f"{module} (couche {niveau}) importe {cible} (couche {NIVEAU[cible]})")
    assert not fautes, "Dépendances inversées : " + " ; ".join(sorted(fautes))


def test_aucun_cycle_d_import():
    graphe = {m: {c for c in _imports(RACINE / f"{m}.py") if c in NIVEAU} for m in NIVEAU}
    vus, pile = set(), set()

    def visite(noeud, chemin):
        if noeud in pile:
            raise AssertionError("Cycle : " + " -> ".join(chemin + [noeud]))
        if noeud in vus:
            return
        pile.add(noeud)
        for suivant in graphe[noeud]:
            visite(suivant, chemin + [noeud])
        pile.discard(noeud)
        vus.add(noeud)

    for m in graphe:
        visite(m, [])
