"""Un lecteur simulé et un faux système, pour essayer l'application sans webcam."""

from __future__ import annotations

import queue
import time

import numpy as np

from handcontrole.calibrage import CIBLES
from handcontrole.mains import Main
from handcontrole.regard import Mesure
from handcontrole.webcam import Image


def mesure_simulee(hauteur: float, hasard: np.random.Generator, tete: float = 0.0, fermeture=None, cote=0.5) -> Mesure:
    """Mesures plausibles pour quelqu'un qui regarde à `hauteur`, bruit compris."""
    if fermeture is None:
        fermeture = 0.1 + 0.25 * max(hauteur, 0)
    valeurs = np.array([
        -0.03 + 0.10 * hauteur - 0.3 * tete,
        0.30 - 0.12 * hauteur,
        0.10 + 0.50 * hauteur,
        0.30 - 0.30 * hauteur,
        fermeture,
        0.05 + tete,
        0.45 + tete / 2,
        0.10,
    ])
    bruit = hasard.normal(0, [0.008, 0.01, 0.04, 0.04, 0.03, 0.005, 0.002, 0.001])
    # Écran de 34 x 19 cm sous la webcam ; l'image n'est pas en miroir.
    point = np.array([(0.5 - cote) * 34, 1 + 19 * hauteur]) + hasard.normal(0, [1.5, 2.5])
    return Mesure(valeurs + bruit, fermeture, point, np.array([0.0, tete]))


def recolte_simulee(hasard, regarde=lambda cible: cible.y):
    return [
        (cible, [mesure_simulee(regarde(cible), hasard, 0.05 * cible.passage, cote=cible.x) for _ in range(25)])
        for cible in CIBLES
    ]


def main_simulee(y: float, pince: bool = True, x: float = 600, paume: float = 100, **autres) -> Main:
    return Main(**{"x": x, "y": y, "paume": paume, "ecart": 0.2 if pince else 0.8, "index": 0.8, **autres})


def doigt_simule(y: float, x: float = 600, **autres) -> Main:
    """Une main qui pointe l'index, dont le bout est à la hauteur `y`."""
    return main_simulee(y + 60, pince=False, x=x, **{"autres": 0.3, "bout": (x, y), **autres})


class SuiviSimule:
    """Remplace la webcam : `hauteur` est ce que regarde la personne simulée, `mains` ce qu'elle montre."""

    def __init__(self):
        self.erreur = None
        self.hauteur = 0.5
        self.cote = 0.5
        self.visible = True
        self.mains = []
        self.cherche = (True, True)
        self.fige = False
        self._hasard = np.random.default_rng(1)
        self._debut = time.monotonic()
        self._derniere = Image(0, 0.0, None, [])

        self.apercu = None
        self.taille_apercu = None
        self.relances = []

    def demarrer(self): ...
    def arreter(self): ...

    def relancer(self, camera):
        self.relances.append(camera)
        self.erreur = None

    def montrer(self, taille):
        self.taille_apercu = taille

    def lire_apercu(self):
        return self.apercu

    def choisir(self, yeux, mains):
        self.cherche = (yeux, mains)

    def lire(self):
        maintenant = time.monotonic()
        numero = int((maintenant - self._debut) * 30) + 1
        if not self.fige and numero != self._derniere[0]:
            yeux, mains = self.cherche
            visage = yeux and self.visible
            mesure = mesure_simulee(self.hauteur, self._hasard, cote=self.cote) if visage else None
            self._derniere = Image(numero, maintenant, mesure, list(self.mains) if mains else [])
        return self._derniere


class SystemeSimule:
    def __init__(self):
        self.envois: list[int] = []
        self.sur_document = True
        self.appuis = queue.SimpleQueue()

    def defiler(self, unites):
        self.envois.append(unites)

    def souris_sur_fenetre_active(self):
        return self.sur_document

    def zone_de_travail(self):
        return 0, 0, 1366, 728

    def ne_jamais_activer(self, identifiant): ...
    def assombrir_titre(self, identifiant): ...
    def fermer(self): ...

    def ecouter_raccourcis(self, lettres):
        return self.appuis, []
