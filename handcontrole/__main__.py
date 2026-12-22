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
    from .mains import MODELE_MAINS
    from .modeles import obtenir_modele
    from .regard import MODELE_VISAGE
    from .webcam import SuiviWebcam
    from .windows import SystemeWindows

    dossier = dossier_donnees()
    try:
        reglages = Reglages.charger(dossier / "reglages.json")
    except ValueError as erreur:
        print(erreur)
        return 1
    try:
        modele_visage = obtenir_modele(MODELE_VISAGE, dossier)
        modele_mains = obtenir_modele(MODELE_MAINS, dossier)
    except (urllib.error.URLError, OSError) as erreur:
        print(f"Impossible de télécharger le modèle : {erreur}")
        return 1

    systeme = SystemeWindows()
    systeme.preparer()
    suivi = SuiviWebcam(modele_visage, modele_mains, reglages.camera)
    Application(suivi, systeme, reglages, dossier).lancer()
    return 0


if __name__ == "__main__":
    sys.exit(main())
