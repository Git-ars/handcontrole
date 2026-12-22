"""Point d'entrée : python -m handcontrole"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

from .reglages import Reglages, dossier_donnees


def main() -> int:
    if sys.platform != "win32":
        print("handcontrole fonctionne seulement sous Windows.")
        return 1
    dossier = dossier_donnees()
    dossier.mkdir(parents=True, exist_ok=True)
    if sys.argv[1:] == ["--preparer"]:
        return preparer(dossier)
    if sys.stdout is None:
        # Sans terminal, les messages vont dans un fichier.
        sys.stdout = sys.stderr = open(dossier / "journal.txt", "w", encoding="utf-8", buffering=1)

    from .fenetre import TITRE
    from .installation import RACINE, outils_a_jour
    from .windows import InstanceUnique, SystemeWindows, montrer_erreur

    systeme = SystemeWindows()
    systeme.preparer()
    if not outils_a_jour():
        os.startfile(RACINE / "lancer.bat")  # installe ce qui manque, puis relance l'application
        return 0
    instance = InstanceUnique()
    if instance.deja_lancee:
        instance.montrer_l_autre(TITRE)
        return 0
    try:
        redemarrer = _lancer(systeme, dossier)
    except (ValueError, OSError) as erreur:
        print(erreur)
        montrer_erreur(TITRE, str(erreur))
        return 1
    finally:
        instance.liberer()
    if redemarrer:
        subprocess.Popen([sys.executable, "-m", "handcontrole"], cwd=RACINE)
    return 0


def _lancer(systeme, dossier: Path) -> bool:
    """Ouvre l'application ; renvoie True si elle doit redémarrer après une mise à jour."""
    from . import __version__
    from .application import Application
    from .installation import ICONE, RACINE
    from .maj import MisesAJour
    from .webcam import SuiviWebcam

    reglages = Reglages.charger(dossier / "reglages.json")
    suivi = SuiviWebcam(*_modeles(dossier), reglages.camera)
    application = Application(suivi, systeme, reglages, dossier, MisesAJour(__version__, RACINE), __version__)
    application.racine.iconbitmap(default=str(ICONE))
    application.lancer()
    return application.redemarrer


def preparer(dossier: Path) -> int:
    """Dernière étape de lancer.bat, pendant que son terminal est encore ouvert."""
    from .installation import creer_raccourci

    try:
        _modeles(dossier)
    except OSError as erreur:
        print(erreur)
        return 1
    creer_raccourci()
    return 0


def _modeles(dossier: Path) -> tuple[Path, Path]:
    from .mains import MODELE_MAINS
    from .modeles import obtenir_modele
    from .regard import MODELE_VISAGE

    try:
        return obtenir_modele(MODELE_VISAGE, dossier), obtenir_modele(MODELE_MAINS, dossier)
    except OSError as erreur:
        raise OSError(f"Impossible de télécharger le modèle : {erreur}") from erreur


if __name__ == "__main__":
    sys.exit(main())
