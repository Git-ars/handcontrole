"""Réglages modifiables, enregistrés dans un fichier JSON."""

from __future__ import annotations

import json
import os
from dataclasses import asdict, dataclass, fields
from pathlib import Path


VERSION = 2
# Valeurs par défaut de la version 1, que le programme écrivait dans le fichier.
ANCIENS_DEFAUTS = {
    "seuil_bas": 0.75, "seuil_haut": -0.03, "delai_bas": 0.6, "delai_haut": 0.7,
    "vitesse_min": 200.0, "vitesse_max": 600.0,
}


def dossier_donnees() -> Path:
    base = os.environ.get("APPDATA") or Path.home() / ".config"
    return Path(base) / "handcontrole"


@dataclass
class Reglages:
    # Positions verticales du regard : 0 = haut de l'écran, 1 = bas de l'écran.
    # Une valeur négative est au-dessus de l'écran, là où se trouve la webcam.
    seuil_bas: float = 0.60
    seuil_haut: float = 0.05
    # Marge à franchir pour sortir d'une zone, contre les hésitations.
    marge_sortie: float = 0.06

    # Durée du regard dans une zone avant que le défilement commence (secondes).
    delai_bas: float = 0.4
    delai_haut: float = 0.5

    # Vitesse, en unités de molette par seconde (120 = un cran de molette).
    # Elle grandit en proportion, du minimum au bord de la zone au maximum tout au bout.
    vitesse_min: float = 40.0
    vitesse_max: float = 700.0
    # Taille d'un envoi. Mettre 120 si un logiciel ignore les petits mouvements.
    pas_molette: int = 30

    # Dépassement toléré avant de considérer que le regard a quitté l'écran.
    marge_ecran: float = 0.15

    camera: int = 0

    @classmethod
    def charger(cls, chemin: Path) -> Reglages:
        """Lit le fichier, ou le crée avec les valeurs par défaut."""
        if not chemin.exists():
            reglages = cls()
            reglages._enregistrer(chemin)
            return reglages
        try:
            contenu = json.loads(chemin.read_text(encoding="utf-8-sig"))
            if contenu.get("version", 1) < VERSION:
                # Garde ce que la personne a changé, met à jour le reste.
                contenu = {n: v for n, v in contenu.items() if ANCIENS_DEFAUTS.get(n) != v}
            connus = {f.name: type(f.default) for f in fields(cls)}
            valeurs = {n: connus[n](v) for n, v in contenu.items() if n in connus}
        except (ValueError, TypeError, AttributeError) as erreur:
            raise ValueError(f"Le fichier de réglages {chemin} est illisible : {erreur}") from erreur
        reglages = cls(**valeurs)
        if reglages.pas_molette < 1:
            raise ValueError(f"pas_molette doit valoir au moins 1 dans {chemin}")
        if len(valeurs) < len(connus):  # montre aussi les nouveaux réglages
            reglages._enregistrer(chemin)
        return reglages

    def _enregistrer(self, chemin: Path) -> None:
        chemin.parent.mkdir(parents=True, exist_ok=True)
        contenu = {"version": VERSION, **asdict(self)}
        chemin.write_text(json.dumps(contenu, indent=2), encoding="utf-8")
