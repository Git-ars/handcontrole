"""Télécharge les modèles de détection de Google et vérifie leur contenu."""

from __future__ import annotations

import hashlib
import urllib.request
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class Modele:
    fichier: str
    url: str
    sha256: str
    description: str


def obtenir_modele(modele: Modele, dossier: Path) -> Path:
    """Télécharge le modèle au premier lancement, puis réutilise le fichier."""
    chemin = dossier / modele.fichier
    if chemin.exists() and _empreinte(chemin.read_bytes()) == modele.sha256:
        return chemin
    print(f"Téléchargement du modèle de {modele.description}...")
    with urllib.request.urlopen(modele.url, timeout=60) as reponse:
        contenu = reponse.read()
    if _empreinte(contenu) != modele.sha256:
        raise OSError("Le modèle téléchargé n'est pas celui attendu.")
    dossier.mkdir(parents=True, exist_ok=True)
    chemin.write_bytes(contenu)
    return chemin


def _empreinte(contenu: bytes) -> str:
    return hashlib.sha256(contenu).hexdigest()
