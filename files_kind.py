"""Reconnaître ce que le client envoie : image, PDF, tableau, document, JSON, audio, lien, code."""
from __future__ import annotations

import json
import re

IMAGES = ("image/",)
SHEETS = (".csv", ".xls", ".xlsx", ".ods")
DOCS = (".doc", ".docx", ".odt", ".txt", ".rtf", ".ppt", ".pptx")
PDF = (".pdf",)
ARCHIVES = (".zip", ".rar", ".7z")
LINKS = re.compile(r"https?://\S+", re.I)
CODE = re.compile(r"^[A-Z0-9][A-Z0-9._-]{4,24}$")


def classify(filename: str = "", content_type: str = "", text: str = "") -> str:
    """Type réel du fichier, sans se fier au seul nom."""
    ctype = (content_type or "").lower()
    name = (filename or "").lower()
    if ctype.startswith(IMAGES) or name.endswith((".jpg", ".jpeg", ".png", ".webp", ".gif", ".heic")):
        return "image"
    if ctype.startswith("video/") or name.endswith((".mp4", ".mov", ".mkv", ".avi", ".3gp", ".m4v")):
        return "video"
    if ctype == "application/pdf" or name.endswith(PDF):
        return "pdf"
    if name.endswith(".json") or ctype == "application/json":
        return "json"
    if "spreadsheet" in ctype or "excel" in ctype or name.endswith(SHEETS):
        return "tableau"
    if ctype.startswith("audio/") or name.endswith((".ogg", ".mp3", ".wav", ".m4a", ".webm")):
        return "audio"
    if name.endswith(ARCHIVES):
        return "archive"
    if "word" in ctype or "text/" in ctype or name.endswith(DOCS):
        return "document"
    if LINKS.search(text or ""):
        return "lien"
    if CODE.match((text or "").strip()):
        return "code"
    return "document"


def is_link(text: str) -> bool:
    return bool(LINKS.search(text or ""))


def first_link(text: str) -> str:
    m = LINKS.search(text or "")
    return m.group(0) if m else ""


def is_code(text: str) -> bool:
    """Une référence ou un code, pas une phrase."""
    t = (text or "").strip()
    return bool(CODE.match(t)) and not t.replace("-", "").isdigit()


ATTENDU = {
    "image": "l'image",
    "pdf": "le PDF",
    "tableau": "le tableau",
    "document": "le document",
    "audio": "le message vocal",
    "archive": "l'archive",
}


def ack(kind: str, filename: str = "") -> str:
    """Ce qu'Aya dit en recevant le fichier, selon son type réel."""
    nom = f" « {filename} »" if filename else ""
    if kind == "image":
        return f"Bien reçu, j'ai ton image{nom} 📎 Ndine la voit dans son espace. Tu veux qu'on en fasse quoi : la retoucher, s'en inspirer pour un visuel, ou la garder pour ton projet ?"
    if kind == "pdf":
        return f"Bien reçu, j'ai ton PDF{nom} 📄 Ndine le voit dans son espace, je le garde pour ton dossier. Tu veux que je note une demande précise dessus ?"
    if kind == "tableau":
        return f"Bien reçu, j'ai ton tableau{nom} 📊 Ndine le voit dans son espace. Si tu veux, on peut en sortir un visuel ou un récap propre."
    if kind == "video":
        return f"Bien reçu, j'ai ta vidéo{nom} 🎬 Ndine la regarde dans son espace. Dis-moi en une phrase ce que tu veux qu'on regarde dedans, pour qu'il corrige ou crée au bon endroit."
    if kind == "audio":
        return "Bien reçu, j'ai ton message vocal 🎧 Je l'écoute et je te réponds ici."
    if kind == "archive":
        return f"Bien reçu, j'ai ton archive{nom} 📦 Je la transmets à Ndine avec ton projet."
    return f"Bien reçu, j'ai ton document{nom} 📎 Ndine le voit dans son espace, je le garde pour ton dossier."


# ---------------------------------------------------------------------------
# Liste blanche : seuls les formats utiles à Aya passent.
# On vérifie l'extension ET les octets d'en-tête (le type réel), jamais le
# seul nom ni le content-type annoncé par le navigateur.
# ---------------------------------------------------------------------------
TYPES_AUTORISES: dict[str, tuple[str, ...]] = {
    "image": (".jpg", ".jpeg", ".png", ".webp", ".gif", ".heic", ".heif"),
    "pdf": (".pdf",),
    "document": (".doc", ".docx", ".odt", ".txt", ".rtf"),
    "tableau": (".csv", ".xls", ".xlsx", ".ods"),
    "json": (".json",),
    "audio": (".mp3", ".ogg", ".oga", ".wav", ".m4a", ".aac", ".opus", ".webm"),
    "video": (".mp4", ".mov", ".m4v", ".webm"),
}

EXTENSIONS_INTERDITES = (
    ".exe", ".bat", ".cmd", ".com", ".msi", ".scr", ".pif", ".cpl", ".dll", ".sys",
    ".vbs", ".vbe", ".wsf", ".hta", ".lnk", ".reg", ".js", ".mjs", ".jse",
    ".html", ".htm", ".xhtml", ".shtml", ".svg", ".svgz",
    ".sh", ".bash", ".zsh", ".ps1", ".psm1", ".php", ".phtml", ".py", ".pyc",
    ".rb", ".pl", ".jar", ".class", ".apk", ".dmg", ".iso", ".bin",
    ".zip", ".rar", ".7z", ".tar", ".gz", ".bz2", ".xz",
    ".sql", ".xml", ".xsl", ".yaml", ".yml", ".ini", ".conf",
)

_EXTENSIONS_AUTORISEES = {ext for exts in TYPES_AUTORISES.values() for ext in exts}


def _genre_extension(nom: str) -> str | None:
    nom = (nom or "").lower()
    for genre, exts in TYPES_AUTORISES.items():
        if any(nom.endswith(ext) for ext in exts):
            return genre
    return None


def _genre_reel(data: bytes) -> str | None:
    """Genre déduit des octets d'en-tête : le contenu réel, pas le nom."""
    b = data[:16]
    if b.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image"
    if b.startswith(b"\xff\xd8\xff"):
        return "image"
    if b[:6] in (b"GIF87a", b"GIF89a"):
        return "image"
    if b[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image"
    if b[:2] == b"BM":
        return "image"
    if b[4:12] in (b"ftypheic", b"ftypheix", b"ftypmif1", b"ftyphevc"):
        return "image"
    if b.startswith(b"%PDF"):
        return "pdf"
    if b.startswith(b"PK\x03\x04"):
        return "office"
    if b.startswith(b"\xd0\xcf\x11\xe0"):
        return "office_ancien"
    if b.startswith(b"ID3") or b[:2] in (b"\xff\xfb", b"\xff\xf3", b"\xff\xf2"):
        return "audio"
    if b.startswith(b"OggS") or b.startswith(b"fLaC"):
        return "audio"
    if b[:4] == b"RIFF" and data[8:12] == b"WAVE":
        return "audio"
    if data[4:8] == b"ftyp":
        # Conteneur MP4 : sert a la video (mp4, mov) comme a l'audio (m4a).
        return "mp4"
    if b.startswith(b"\x1aE\xdf\xa3"):
        # Matroska / WebM : conteneur audio ou video.
        return "webm"
    return None


def _est_texte(data: bytes) -> bool:
    """Un vrai fichier texte : aucun octet nul et décodable."""
    if b"\x00" in data[:8192]:
        return False
    try:
        data[:8192].decode("utf-8")
        return True
    except UnicodeDecodeError:
        try:
            data[:8192].decode("latin-1")
            return True
        except UnicodeDecodeError:
            return False


def verifier(filename: str = "", content_type: str = "", data: bytes = b"") -> tuple[bool, str, str]:
    """Valide un envoi de client.

    Retourne ``(accepte, genre, raison)``. Le genre sert à composer la réponse.
    """
    nom = (filename or "").lower()
    ext = ""
    for candidat in sorted(_EXTENSIONS_AUTORISEES, key=len, reverse=True):
        if nom.endswith(candidat):
            ext = candidat
            break
    if any(nom.endswith(interdit) for interdit in EXTENSIONS_INTERDITES):
        return False, "", "Ce type de fichier est refusé pour raisons de sécurité."
    if not ext:
        return False, "", "Format non autorisé. Envoie une image, un PDF, un document, un tableau ou un fichier audio."
    genre = _genre_extension(nom)
    if genre is None:
        return False, "", "Format non autorisé."
    if ext == ".webm":
        # Meme conteneur pour un vocal et une video : c'est l'en-tete annonce qui tranche.
        genre = "audio" if (content_type or "").lower().startswith("audio/") else "video"
    reel = _genre_reel(data or b"")
    if genre == "image" and reel != "image":
        return False, "", "Le fichier n'est pas une image valide."
    if genre == "pdf" and reel != "pdf":
        return False, "", "Le fichier n'est pas un PDF valide."
    if genre == "audio" and reel not in ("audio", "mp4", "webm"):
        return False, "", "Le fichier n'est pas un audio valide."
    if genre == "video" and reel not in ("mp4", "webm"):
        return False, "", "Le fichier n'est pas une vidéo valide."
    if genre == "document":
        if ext in (".txt", ".rtf"):
            if not _est_texte(data or b""):
                return False, "", "Le fichier texte est illisible."
        elif ext in (".docx", ".odt"):
            if reel != "office":
                return False, "", "Le document n'est pas un fichier Word/ODT valide."
        elif ext == ".doc":
            if reel not in ("office", "office_ancien"):
                return False, "", "Le document n'est pas un fichier Word valide."
    if genre == "json":
        if not _est_texte(data or b""):
            return False, "", "Le fichier JSON est illisible."
        try:
            json.loads((data or b"").decode("utf-8-sig", "ignore"))
        except (ValueError, UnicodeDecodeError):
            return False, "", "Le fichier n'est pas un JSON valide."
    if genre == "tableau":
        if ext == ".csv":
            if not _est_texte(data or b""):
                return False, "", "Le tableau CSV est illisible."
        elif ext in (".xlsx", ".ods"):
            if reel != "office":
                return False, "", "Le tableau n'est pas un fichier Excel/ODS valide."
        elif ext == ".xls":
            if reel not in ("office", "office_ancien"):
                return False, "", "Le tableau n'est pas un fichier Excel valide."
    return True, genre, ""
