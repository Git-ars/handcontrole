"""Point d'entrée : python -m handcontrole"""

from __future__ import annotations

import os
import subprocess
import sys
import time
import traceback
from pathlib import Path

from .reglages import Reglages, dossier_donnees

JOURNAL_MAXIMAL = 500_000  # octets ; au-delà, on en commence un nouveau


def main() -> int:
    if sys.platform != "win32":
        print("handcontrole fonctionne seulement sous Windows.")
        return 1
    dossier = dossier_donnees()
    if sys.argv[1:] == ["--preparer"]:
        return preparer(dossier)

    # Ces modules n'ont besoin d'aucun outil installé : sinon, un outil abîmé ne pourrait pas être signalé.
    from . import TITRE
    from .installation import RACINE, outils_a_jour
    from .windows import InstanceUnique, SystemeWindows, montrer_erreur

    instance = InstanceUnique()
    if instance.deja_lancee:
        instance.montrer_l_autre(TITRE)
        return 0
    try:
        dossier.mkdir(parents=True, exist_ok=True)
        if sys.stdout is None:
            sys.stdout = sys.stderr = _ouvrir_journal(dossier)
        systeme = SystemeWindows()
        systeme.preparer()
        if not outils_a_jour():
            os.startfile(RACINE / "lancer.bat")  # installe ce qui manque, puis relance l'application
            return 0
        redemarrer = _lancer(systeme, dossier)
    except Exception as erreur:  # sans terminal, toute erreur doit se voir
        traceback.print_exc()
        montrer_erreur(TITRE, _expliquer(erreur, dossier))
        return 1
    finally:
        instance.liberer()
    if redemarrer:
        subprocess.Popen([sys.executable, "-m", "handcontrole"], cwd=RACINE)
    return 0


def _ouvrir_journal(dossier: Path):
    """Sans terminal, les messages vont dans un fichier, à la suite de ceux des lancements précédents."""
    chemin = dossier / "journal.txt"
    try:
        if chemin.stat().st_size > JOURNAL_MAXIMAL:
            os.replace(chemin, dossier / "journal-precedent.txt")
    except OSError:
        pass  # pas encore de journal, ou ouvert ailleurs : on écrit à la suite
    journal = open(chemin, "a", encoding="utf-8", buffering=1)
    journal.write(f"--- Lancement du {time.strftime('%d/%m/%Y à %H:%M:%S')} ---\n")
    return journal


def _expliquer(erreur: Exception, dossier: Path) -> str:
    if isinstance(erreur, (ValueError, OSError)):
        return str(erreur)
    return (
        f"Une erreur imprévue empêche le programme de s'ouvrir :\n{type(erreur).__name__} : {erreur}\n\n"
        f"Les détails sont dans {dossier / 'journal.txt'}"
    )


def _lancer(systeme, dossier: Path) -> bool:
    """Ouvre l'application ; renvoie True si elle doit redémarrer après une mise à jour."""
    from . import __version__
    from .application import Application
    from .installation import ICONE, RACINE
    from .maj import MisesAJour
    from .webcam import SuiviWebcam

    reglages, avertissement = Reglages.charger_ou_reparer(dossier / "reglages.json")
    suivi = SuiviWebcam(*_modeles(dossier), reglages.camera)
    application = Application(suivi, systeme, reglages, dossier, MisesAJour(__version__, RACINE), __version__)
    application.racine.iconbitmap(default=str(ICONE))
    if avertissement:
        application.prevenir(avertissement)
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
