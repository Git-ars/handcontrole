"""Prépare l'installation sous Windows : modèles, raccourci du Bureau, version des outils."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

RACINE = Path(__file__).resolve().parent.parent  # dossier qui contient lancer.bat
ICONE = Path(__file__).resolve().parent / "icone.ico"
ENVIRONNEMENT = RACINE / ".venv"

_SCRIPT_RACCOURCI = """
$ErrorActionPreference = 'Stop'
$bureau = [Environment]::GetFolderPath('Desktop')
$lien = (New-Object -ComObject WScript.Shell).CreateShortcut((Join-Path $bureau 'HandControle.lnk'))
$lien.TargetPath = $env:HC_PROGRAMME
$lien.Arguments = '-m handcontrole'
$lien.WorkingDirectory = $env:HC_DOSSIER
$lien.IconLocation = $env:HC_ICONE
$lien.Save()
"""


def outils_a_jour(racine: Path = RACINE) -> bool:
    """Faux si une mise à jour demande d'autres outils que ceux installés par lancer.bat."""
    if Path(sys.prefix) != racine / ".venv":
        return True  # lancé autrement : rien à vérifier
    try:
        return (racine / ".venv" / "installe.txt").read_bytes() == (racine / "requirements.txt").read_bytes()
    except OSError:
        return False


def creer_raccourci() -> None:
    """Met sur le Bureau un raccourci qui ouvre l'application sans terminal."""
    environnement = {
        **os.environ,
        "HC_PROGRAMME": str(ENVIRONNEMENT / "Scripts" / "pythonw.exe"),
        "HC_DOSSIER": str(RACINE),
        "HC_ICONE": str(ICONE),
    }
    commande = ["powershell", "-NoProfile", "-NonInteractive", "-Command", _SCRIPT_RACCOURCI]
    try:
        subprocess.run(commande, env=environnement, check=True, timeout=60)
    except (OSError, subprocess.SubprocessError) as erreur:
        print(f"Le raccourci du Bureau n'a pas pu être créé ({erreur}). Utilise lancer.bat pour ouvrir l'application.")
