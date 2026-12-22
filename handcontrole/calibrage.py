"""Apprend à passer des mesures des yeux à une hauteur sur l'écran."""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from .regard import ECARTS_MINIMAUX, NOMS_MESURES, Mesure

HAUTEUR_CAMERA = -0.15  # place attribuée à la webcam, au-dessus de l'écran
ERREUR_ACCEPTABLE = 0.15  # fraction de la hauteur de l'écran
MESURES_MINIMALES = 5  # par point regardé
REGULARISATION = 0.02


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
    [Cible(0.5, y, 0) for y in (HAUTEUR_CAMERA, 0.1, 0.3, 0.5, 0.7, 0.95)]
    + [
        Cible(x, y, 1)
        for x, y in ((0.75, 0.95), (0.25, 0.7), (0.75, 0.5), (0.25, 0.3), (0.75, 0.1), (0.5, HAUTEUR_CAMERA))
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
    decalage: float = 0.0

    @property
    def est_fiable(self) -> bool:
        return self.erreur <= ERREUR_ACCEPTABLE

    def position(self, mesure: Mesure | None) -> float | None:
        """Hauteur regardée (0 = haut, 1 = bas), ou None si les yeux sont fermés."""
        if mesure is None or mesure.fermeture > self.seuil_yeux_fermes:
            return None
        normalisee = (mesure.valeurs - self.centre) / self.echelle
        return float(normalisee @ self.poids + self.constante + self.decalage)

    def recentrer(self, mesures: list[Mesure]) -> bool:
        """Corrige le décalage à partir de mesures prises en regardant le centre."""
        positions = [p for m in mesures if (p := self.position(m)) is not None]
        if len(positions) < MESURES_MINIMALES:
            return False
        self.decalage += 0.5 - float(np.median(positions))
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
            for nom in ("centre", "echelle", "poids"):
                c[nom] = np.array(c[nom], dtype=float)
            return cls(**c)
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            return None


def calibrer(recolte: list[tuple[Cible, list[Mesure]]]) -> Calibrage:
    """Calcule le calibrage à partir des mesures prises sur chaque cible."""
    valeurs, hauteurs, passages, fermetures = [], [], [], []
    for cible, mesures in recolte:
        if len(mesures) < MESURES_MINIMALES:
            raise CalibrageImpossible("Ton visage n'a pas été assez vu par la caméra.")
        # Les clignements sont très au-dessus de la fermeture habituelle sur ce point.
        habituelle = float(np.median([m.fermeture for m in mesures]))
        ouvertes = [m for m in mesures if m.fermeture <= habituelle + 0.2]
        # Une seule valeur par cible, pour que chacune compte autant.
        valeurs.append(np.median([m.valeurs for m in ouvertes], axis=0))
        hauteurs.append(cible.y)
        passages.append(cible.passage)
        fermetures.append(habituelle)

    x, y, passage = np.array(valeurs), np.array(hauteurs), np.array(passages)
    erreurs = []
    for exclu in (0, 1):
        appris = _ajuster(x[passage != exclu], y[passage != exclu])
        erreurs.extend(np.abs(_predire(x[passage == exclu], *appris) - y[passage == exclu]))

    centre, echelle, poids, constante = _ajuster(x, y)
    return Calibrage(
        centre=centre,
        echelle=echelle,
        poids=poids,
        constante=constante,
        # Les paupières baissent quand on regarde en bas : le seuil doit rester au-dessus.
        seuil_yeux_fermes=min(max(0.5, max(fermetures) + 0.15), 0.9),
        erreur=float(np.mean(erreurs)),
    )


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
