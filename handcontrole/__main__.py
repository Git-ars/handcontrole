"""Point d'entrée : python -m handcontrole"""

from __future__ import annotations

import sys
import urllib.error

from .reglages import Reglages, dossier_donnees


def main() -> int:
    if sys.platform != "win32":
        print("handcontrole fonctionne seulement sous Windows.")
        return 1

    from .application import Application
    from .regard import SuiviWebcam, obtenir_modele
    from .windows import SystemeWindows

    dossier = dossier_donnees()
    try:
        reglages = Reglages.charger(dossier / "reglages.json")
    except ValueError as erreur:
        print(erreur)
        return 1
    try:
        modele = obtenir_modele(dossier)
    except (urllib.error.URLError, OSError) as erreur:
        print(f"Impossible de télécharger le modèle : {erreur}")
        return 1

    systeme = SystemeWindows()
    systeme.preparer()
    Application(
        SuiviWebcam(modele, reglages.camera), systeme, reglages, dossier / "calibrage.json"
    ).lancer()
    return 0


if __name__ == "__main__":
    sys.exit(main())
