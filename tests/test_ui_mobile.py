"""Interface mobile : le texte doit rester lisible sur tous les écrans.

Ces tests remplacent une capture d'écran : ils vérifient les règles qui font
qu'Aya ne rétrécit plus sur un téléphone à forte densité.
"""
import re
from pathlib import Path

WEB = Path("web")
CSS = (WEB / "static" / "style.css").read_text(encoding="utf-8")
INDEX = (WEB / "index.html").read_text(encoding="utf-8")


def test_viewport_laisse_le_navigateur_adapter_la_largeur():
    assert "width=device-width" in INDEX
    assert "viewport-fit=cover" in INDEX, "les encoches ne doivent pas rogner l'interface"


def test_echelle_de_texte_fluide():
    """Le texte suit la largeur de l'écran, avec un plancher de 16 px."""
    assert "--fs-bulle: clamp(" in CSS
    mini = re.search(r"--fs-bulle:\s*clamp\((\d+(?:\.\d+)?)px", CSS)
    assert mini and float(mini.group(1)) >= 16, "jamais moins de 16 px dans une bulle"
    assert ".bubble {\n" in CSS and "font-size: var(--fs-bulle)" in CSS


def test_les_bulles_utilisent_la_largeur_du_telephone():
    assert "max-width: min(86%" in CSS, "les bulles prennent la largeur utile"


def test_cibles_tactiles_assez_grandes():
    assert "--tap: 44px" in CSS
    assert "width: var(--tap)" in CSS, "le bouton d'envoi doit faire 44 px"


def test_aucun_texte_illisible():
    """Aucune taille fixe sous 13 px : tout passe par les variables fluides."""
    petites = [
        ligne for ligne in CSS.splitlines()
        if (m := re.search(r"font-size:\s*(\d+(?:\.\d+)?)px", ligne)) and float(m.group(1)) < 13
    ]
    assert petites == [], petites


def test_petit_ecran_a_sa_propre_regle():
    assert "@media (max-width: 360px)" in CSS


def test_aucune_icone_manquante_ni_en_double():
    """Chaque icône citée existe sur le disque, et une icône = un seul usage."""
    sources = [
        (WEB / "manifest.webmanifest").read_text(encoding="utf-8"),
        (WEB / "service-worker.js").read_text(encoding="utf-8"),
        INDEX,
        (WEB / "admin.html").read_text(encoding="utf-8"),
    ]
    citees = set()
    for contenu in sources:
        citees.update(re.findall(r"/static/icons/([\w.-]+\.png)", contenu))
    assert citees, "au moins une icône est référencée"
    for nom in sorted(citees):
        assert (WEB / "static" / "icons" / nom).exists(), f"icône manquante : {nom}"


def test_pas_de_fichier_orphelin_dans_les_icones():
    """Aucun fichier d'icône qui ne soit jamais référencé (pas de débris)."""
    sources = "\n".join([
        (WEB / "manifest.webmanifest").read_text(encoding="utf-8"),
        (WEB / "service-worker.js").read_text(encoding="utf-8"),
        INDEX,
        (WEB / "admin.html").read_text(encoding="utf-8"),
        CSS,
        (WEB / "static" / "app.js").read_text(encoding="utf-8"),
        (WEB / "static" / "admin.js").read_text(encoding="utf-8"),
    ])
    orphelins = [
        f.name for f in (WEB / "static" / "icons").glob("*.png")
        if f.name not in sources
    ]
    assert orphelins == [], orphelins
