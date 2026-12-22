"""Apprend à passer des mesures des yeux à une hauteur sur l'écran."""

from __future__ import annotations

import json
import math
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from .regard import ECARTS_MINIMAUX, NOMS_MESURES, Mesure

HAUTEUR_CAMERA = -0.15  # place attribuée à la webcam, au-dessus de l'écran
ERREUR_ACCEPTABLE = 0.15  # fraction de la hauteur de l'écran
MESURES_MINIMALES = 5  # par point regardé
REGULARISATION = 0.02
HORS_ECRAN = math.inf  # position renvoyée quand le regard est ailleurs
ROTATION_TETE_MAXIMALE = math.radians(20)  # au-delà de ce qui a été vu au calibrage


@dataclass(frozen=True)
class Cible:
    x: float
    y: float
    passage: int

    @property
    def est_camera(self) -> bool:
        return self.y < 0


# Le second passage se fait la tête un peu déplacée, pour apprendre à en tenir compte.
CIBLES = tuple(
    [
        Cible(x, y, 0)
        for x, y in ((0.5, HAUTEUR_CAMERA), (0.1, 0.1), (0.9, 0.3), (0.5, 0.5), (0.1, 0.7), (0.9, 0.95))
    ]
    + [
        Cible(x, y, 1)
        for x, y in ((0.1, 0.95), (0.9, 0.7), (0.5, 0.5), (0.1, 0.3), (0.9, 0.1), (0.5, HAUTEUR_CAMERA))
    ]
)


class CalibrageImpossible(Exception):
    """Les mesures récoltées ne permettent pas de calibrer."""


@dataclass
class Calibrage:
    centre: np.ndarray
    echelle: np.ndarray
    poids: np.ndarray
    constante: float
    seuil_yeux_fermes: float
    erreur: float  # erreur moyenne d'un passage à l'autre, en fraction de l'écran
    # Passage du point visé (en cm) à l'écran, pour savoir si le regard en sort.
    pente_ecran: np.ndarray
    origine_ecran: np.ndarray
    tete_min: np.ndarray
    tete_max: np.ndarray
    decalage: float = 0.0

    @property
    def est_fiable(self) -> bool:
        return self.erreur <= ERREUR_ACCEPTABLE

    def position(self, mesure: Mesure | None, marge: float) -> float | None:
        """Hauteur regardée (0 = haut, 1 = bas).

        None si les yeux sont fermés, HORS_ECRAN si le regard dépasse l'écran de plus
        de `marge`, en fraction de l'écran.
        """
        if mesure is None or mesure.fermeture > self.seuil_yeux_fermes:
            return None
        hauteur = self._hauteur(mesure)
        return HORS_ECRAN if self._est_dehors(mesure, hauteur, marge) else hauteur

    def _est_dehors(self, mesure: Mesure, hauteur: float, marge: float) -> bool:
        if hauteur > 1 + marge:
            return True
        trop_tournee = (mesure.tete < self.tete_min - ROTATION_TETE_MAXIMALE) | (
            mesure.tete > self.tete_max + ROTATION_TETE_MAXIMALE
        )
        if trop_tournee.any():
            return True
        # Le point visé est moins précis, surtout en hauteur : la marge est plus large.
        x, y = mesure.point * self.pente_ecran + self.origine_ecran
        return bool(abs(x - 0.5) > 0.5 + 2 * marge or y > 1 + 3 * marge or y < HAUTEUR_CAMERA - 3 * marge)

    def _hauteur(self, mesure: Mesure) -> float:
        normalisee = (mesure.valeurs - self.centre) / self.echelle
        return float(normalisee @ self.poids + self.constante + self.decalage)

    def recentrer(self, mesures: list[Mesure]) -> bool:
        """Corrige le décalage à partir de mesures prises en regardant le centre."""
        ouvertes = [m for m in mesures if m.fermeture <= self.seuil_yeux_fermes]
        if len(ouvertes) < MESURES_MINIMALES:
            return False
        self.decalage += 0.5 - float(np.median([self._hauteur(m) for m in ouvertes]))
        self.origine_ecran = 0.5 - np.median([m.point for m in ouvertes], axis=0) * self.pente_ecran
        return True

    def enregistrer(self, chemin: Path) -> None:
        chemin.parent.mkdir(parents=True, exist_ok=True)
        contenu = {
            "mesures": list(NOMS_MESURES),
            "centre": self.centre.tolist(),
            "echelle": self.echelle.tolist(),
            "poids": self.poids.tolist(),
            "constante": self.constante,
            "seuil_yeux_fermes": self.seuil_yeux_fermes,
            "erreur": self.erreur,
            "pente_ecran": self.pente_ecran.tolist(),
            "origine_ecran": self.origine_ecran.tolist(),
            "tete_min": self.tete_min.tolist(),
            "tete_max": self.tete_max.tolist(),
            "decalage": self.decalage,
        }
        chemin.write_text(json.dumps(contenu, indent=2), encoding="utf-8")

    @classmethod
    def charger(cls, chemin: Path) -> Calibrage | None:
        """Renvoie None si aucun calibrage utilisable n'est enregistré."""
        try:
            c = json.loads(chemin.read_text(encoding="utf-8"))
            if c.pop("mesures") != list(NOMS_MESURES):
                return None
            for nom in ("centre", "echelle", "poids", "pente_ecran", "origine_ecran", "tete_min", "tete_max"):
                c[nom] = np.array(c[nom], dtype=float)
            return cls(**c)
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            return None


def calibrer(recolte: list[tuple[Cible, list[Mesure]]]) -> Calibrage:
    """Calcule le calibrage à partir des mesures prises sur chaque cible."""
    valeurs, hauteurs, passages, fermetures = [], [], [], []
    points, tetes = [], []
    for cible, mesures in recolte:
        if len(mesures) < MESURES_MINIMALES:
            raise CalibrageImpossible("Ton visage n'a pas été assez vu par la caméra.")
        # Les clignements sont très au-dessus de la fermeture habituelle sur ce point.
        habituelle = float(np.median([m.fermeture for m in mesures]))
        ouvertes = [m for m in mesures if m.fermeture <= habituelle + 0.2]
        # Une seule valeur par cible, pour que chacune compte autant.
        valeurs.append(np.median([m.valeurs for m in ouvertes], axis=0))
        points.append(np.median([m.point for m in ouvertes], axis=0))
        tetes.append(np.median([m.tete for m in ouvertes], axis=0))
        hauteurs.append(cible.y)
        passages.append(cible.passage)
        fermetures.append(habituelle)

    x, y, passage = np.array(valeurs), np.array(hauteurs), np.array(passages)
    erreurs = []
    for exclu in (0, 1):
        appris = _ajuster(x[passage != exclu], y[passage != exclu])
        erreurs.extend(np.abs(_predire(x[passage == exclu], *appris) - y[passage == exclu]))

    centre, echelle, poids, constante = _ajuster(x, y)
    pente, origine = _situer_ecran(np.array(points), np.array([(c.x, c.y) for c, _ in recolte]))
    return Calibrage(
        centre=centre,
        echelle=echelle,
        poids=poids,
        constante=constante,
        # Les paupières baissent quand on regarde en bas : le seuil doit rester au-dessus.
        seuil_yeux_fermes=min(max(0.5, max(fermetures) + 0.15), 0.9),
        erreur=float(np.mean(erreurs)),
        pente_ecran=pente,
        origine_ecran=origine,
        tete_min=np.min(tetes, axis=0),
        tete_max=np.max(tetes, axis=0),
    )


def _situer_ecran(points: np.ndarray, cibles: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Droite des moindres carrés, séparément pour chaque axe.

    Si les mesures sont trop bruitées la pente s'aplatit : on ne croit alors pas à tort
    que le regard est dehors.
    """
    ecarts = points - points.mean(axis=0)
    pente = (ecarts * cibles).sum(axis=0) / np.maximum((ecarts**2).sum(axis=0), 1e-6)
    return pente, cibles.mean(axis=0) - points.mean(axis=0) * pente


def _ajuster(x: np.ndarray, y: np.ndarray):
    """Régression linéaire régularisée."""
    centre = x.mean(axis=0)
    # Sans plancher, une mesure presque constante deviendrait démesurément sensible.
    echelle = np.maximum(x.std(axis=0), ECARTS_MINIMAUX)
    normalisees = (x - centre) / echelle
    constante = float(y.mean())
    penalite = REGULARISATION * len(y) * np.eye(x.shape[1])
    poids = np.linalg.solve(
        normalisees.T @ normalisees + penalite, normalisees.T @ (y - constante)
    )
    return centre, echelle, poids, constante


def _predire(x, centre, echelle, poids, constante) -> np.ndarray:
    return (x - centre) / echelle @ poids + constante
