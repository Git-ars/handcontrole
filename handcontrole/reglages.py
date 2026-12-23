"""Réglages modifiables, enregistrés dans un fichier JSON."""

from __future__ import annotations

import json
import os
from dataclasses import asdict, dataclass, fields
from pathlib import Path

from .fichiers import ecrire

VERSION = 4
# Valeurs par défaut des versions précédentes, que le programme écrivait dans le fichier.
ANCIENS_DEFAUTS = {
    1: {
        "seuil_bas": 0.75, "seuil_haut": -0.03, "delai_bas": 0.6, "delai_haut": 0.7,
        "vitesse_min": 200.0, "vitesse_max": 600.0, "pas_molette": 30,
    },
    2: {"seuil_haut": 0.05, "vitesse_min": 40.0, "vitesse_max": 700.0, "pas_molette": 30},
    3: {"pas_molette": 30},
}
VITESSES_POSSIBLES = (30.0, 3000.0)
VITESSES_MAIN_POSSIBLES = (60.0, 6000.0)
VITESSES_BALAYAGE_POSSIBLES = (30.0, 3000.0)


def dossier_donnees() -> Path:
    base = os.environ.get("APPDATA") or Path.home() / ".config"
    return Path(base) / "handcontrole"


@dataclass
class Reglages:
    # Positions verticales du regard : 0 = haut de l'écran, 1 = bas de l'écran.
    # Une valeur négative est au-dessus de l'écran, là où se trouve la webcam.
    seuil_bas: float = 0.60
    seuil_haut: float = 0.12
    # Marge à franchir pour sortir d'une zone, contre les hésitations.
    marge_sortie: float = 0.06

    # Durée du regard dans une zone avant que le défilement commence (secondes).
    delai_bas: float = 0.4
    delai_haut: float = 0.5

    # Vitesse, en unités de molette par seconde (120 = un cran de molette).
    # Elle grandit en proportion, du minimum au bord de la zone au maximum tout au bout.
    vitesse_min: float = 15.0
    vitesse_max: float = 250.0
    # Taille d'un envoi : petite, pour que la page réagisse dès le début du geste.
    # Mettre 120 si un logiciel ignore les petits mouvements.
    pas_molette: int = 10

    # Dépassement toléré avant de considérer que le regard a quitté l'écran.
    marge_ecran: float = 0.15

    # Suivis en marche, choisis sur le bandeau.
    yeux_actifs: bool = True
    mains_actives: bool = True

    # Défilement en pinçant, en unités de molette pour un déplacement d'une paume (9 cm environ).
    vitesse_main: float = 480.0
    # Faux : la page suit la main, comme sur un téléphone. Vrai : le contraire.
    main_inversee: bool = False
    # Écart entre le pouce et l'index, en longueurs de paume, sous lequel on pince.
    seuil_pince: float = 0.35
    # Défilement en balayant l'air avec l'index, dans la même unité que la vitesse de la main.
    balayage_actif: bool = True
    vitesse_balayage: float = 240.0

    camera: int = 0

    # Place du bandeau, retenue quand on le déplace : de 0 (gauche, haut) à 1 (droite, bas).
    bandeau_x: float = 0.98
    bandeau_y: float = 1.0
    bandeau_vertical: bool = False
    bandeau_masque: bool = False

    @classmethod
    def charger(cls, chemin: Path) -> Reglages:
        """Lit le fichier, ou le crée avec les valeurs par défaut."""
        if not chemin.exists():
            reglages = cls()
            reglages._essayer_d_enregistrer(chemin)
            return reglages
        try:
            contenu = json.loads(chemin.read_text(encoding="utf-8-sig"))
            # Garde ce que la personne a changé, met à jour le reste.
            anciens = ANCIENS_DEFAUTS.get(contenu.get("version", 1), {})
            contenu = {n: v for n, v in contenu.items() if anciens.get(n) != v}
            connus = {f.name: type(f.default) for f in fields(cls)}
            valeurs = {n: connus[n](v) for n, v in contenu.items() if n in connus}
        except (ValueError, TypeError, AttributeError) as erreur:
            raise ValueError(f"Le fichier de réglages {chemin} est illisible : {erreur}") from erreur
        reglages = cls(**valeurs)
        if reglages.pas_molette < 1:
            raise ValueError(f"pas_molette doit valoir au moins 1 dans {chemin}")
        if len(valeurs) < len(connus):  # montre aussi les nouveaux réglages
            reglages._essayer_d_enregistrer(chemin)
        return reglages

    @classmethod
    def charger_ou_reparer(cls, chemin: Path) -> tuple[Reglages, str]:
        """Comme `charger`, mais un fichier abîmé est mis de côté. Renvoie aussi le message à montrer, ou ""."""
        try:
            return cls.charger(chemin), ""
        except ValueError as erreur:
            print(erreur)
        copie = chemin.with_name("reglages-abime.json")
        os.replace(chemin, copie)
        return cls.charger(chemin), (
            "Le fichier de réglages était abîmé : les réglages par défaut ont été remis.\n"
            f"L'ancien fichier est gardé ici : {copie}"
        )

    def multiplier_vitesse(self, facteur: float) -> None:
        lente, rapide = VITESSES_POSSIBLES
        voulue = min(max(self.vitesse_max * facteur, lente), rapide)
        self.vitesse_min *= voulue / self.vitesse_max
        self.vitesse_max = voulue

    def multiplier_vitesse_main(self, facteur: float) -> None:
        lente, rapide = VITESSES_MAIN_POSSIBLES
        self.vitesse_main = min(max(self.vitesse_main * facteur, lente), rapide)
        lente, rapide = VITESSES_BALAYAGE_POSSIBLES
        self.vitesse_balayage = min(max(self.vitesse_balayage * facteur, lente), rapide)

    def enregistrer(self, chemin: Path) -> None:
        ecrire(chemin, json.dumps({"version": VERSION, **asdict(self)}, indent=2))

    def _essayer_d_enregistrer(self, chemin: Path) -> None:
        """Au démarrage, mieux vaut s'ouvrir sans enregistrer que ne pas s'ouvrir."""
        try:
            self.enregistrer(chemin)
        except OSError as erreur:
            print(f"Réglages non enregistrés : {erreur}")
