"""Écrit des fichiers qui restent lisibles même si l'ordinateur s'éteint en route."""

from __future__ import annotations

import os
from pathlib import Path


def ecrire(chemin: Path, texte: str) -> None:
    """Remplace le fichier d'un seul coup : il contient l'ancien texte ou le nouveau, jamais la moitié d'un."""
    chemin.parent.mkdir(parents=True, exist_ok=True)
    attente = chemin.with_name(chemin.name + ".tmp")
    try:
        with attente.open("w", encoding="utf-8") as fichier:
            fichier.write(texte)
            fichier.flush()
            os.fsync(fichier.fileno())
        os.replace(attente, chemin)
    except OSError:
        attente.unlink(missing_ok=True)
        raise
