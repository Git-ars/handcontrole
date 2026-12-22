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
ROTATION_TETE_MAXIMALE = math.radians(20)  # par rapport à la tête pendant le calibrage
DEMI_LARGEUR_MINIMALE = 4.0  # cm ; évite un écran de largeur nulle si le calibrage est bruité
GAUCHE, CENTRE, DROITE = 0.1, 0.5, 0.9  # colonnes des points à regarder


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
        for x, y in (
            (CENTRE, HAUTEUR_CAMERA), (GAUCHE, 0.1), (DROITE, 0.3), (CENTRE, 0.5), (GAUCHE, 0.7), (DROITE, 0.95)
        )
    ]
    + [
        Cible(x, y, 1)
        for x, y in (
            (GAUCHE, 0.95), (DROITE, 0.7), (CENTRE, 0.5), (GAUCHE, 0.3), (DROITE, 0.1), (CENTRE, HAUTEUR_CAMERA)
        )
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
    # Pour savoir si le regard sort de l'écran, à partir du point visé en cm :
    # abscisses mesurées en regardant les colonnes gauche, centrale et droite...
    colonnes: np.ndarray
    # ... et passage de l'ordonnée à la hauteur sur l'écran.
    pente_bas: float
    origine_bas: float
    tete: np.ndarray  # orientation habituelle
    recolte: list  # valeur médiane de chaque cible, pour comprendre un mauvais calibrage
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

    def point_regarde(self, mesure: Mesure | None) -> tuple[float, float] | None:
        """Point regardé (côté, hauteur), de 0 à 1 sur l'écran et au-delà en dehors."""
        if mesure is None or mesure.fermeture > self.seuil_yeux_fermes:
            return None
        return float(self._cote(mesure.point[0])), self._hauteur(mesure)

    def _est_dehors(self, mesure: Mesure, hauteur: float, marge: float) -> bool:
        if hauteur > 1 + marge:
            return True
        if (np.abs(mesure.tete - self.tete) > ROTATION_TETE_MAXIMALE).any():
            return True
        # Le point visé est moins précis, surtout en hauteur : la marge est plus large.
        if abs(self._cote(mesure.point[0]) - 0.5) > 0.5 + 2 * marge:
            return True
        # Rien vers le haut : regarder au-dessus de l'écran sert à remonter.
        return bool(mesure.point[1] * self.pente_bas + self.origine_bas > 1 + 3 * marge)

    def _cote(self, abscisse: float) -> float:
        """Position horizontale sur l'écran, avec une échelle propre à chaque côté."""
        gauche, centre, droite = self.colonnes
        vers_la_gauche = (abscisse - centre) / (gauche - centre)
        if vers_la_gauche > 0:
            return CENTRE + vers_la_gauche * (GAUCHE - CENTRE)
        return CENTRE + (abscisse - centre) / (droite - centre) * (DROITE - CENTRE)

    def _hauteur(self, mesure: Mesure) -> float:
        normalisee = (mesure.valeurs - self.centre) / self.echelle
        return float(normalisee @ self.poids + self.constante + self.decalage)

    def recentrer(self, mesures: list[Mesure]) -> bool:
        """Corrige le décalage à partir de mesures prises en regardant le centre."""
        ouvertes = [m for m in mesures if m.fermeture <= self.seuil_yeux_fermes]
        if len(ouvertes) < MESURES_MINIMALES:
            return False
        self.decalage += 0.5 - float(np.median([self._hauteur(m) for m in ouvertes]))
        abscisse, ordonnee = np.median([m.point for m in ouvertes], axis=0)
        self.colonnes = self.colonnes + abscisse - self.colonnes[1]
        self.origine_bas = 0.5 - float(ordonnee) * self.pente_bas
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
            "colonnes": self.colonnes.tolist(),
            "pente_bas": self.pente_bas,
            "origine_bas": self.origine_bas,
            "tete": self.tete.tolist(),
            "recolte": self.recolte,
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
            for nom in ("centre", "echelle", "poids", "colonnes", "tete"):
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
    essais = np.empty(len(y))
    for exclu in (0, 1):
        appris = _ajuster(x[passage != exclu], y[passage != exclu])
        essais[passage == exclu] = _predire(x[passage == exclu], *appris)

    centre, echelle, poids, constante = _ajuster(x, y)
    # Des mesures bruitées rapprochent tout du centre, et le haut devient inaccessible :
    # on étire d'autant, sans dépasser le raisonnable.
    etendue = float(np.polyfit(y, essais, 1)[0])
    poids = poids / min(max(etendue, 0.6), 1.0)

    points = np.array(points)
    pente, origine = _ajuster_bas(points[:, 1], y)
    return Calibrage(
        centre=centre,
        echelle=echelle,
        poids=poids,
        constante=constante,
        # Les paupières baissent quand on regarde en bas : le seuil doit rester au-dessus.
        seuil_yeux_fermes=min(max(0.5, max(fermetures) + 0.15), 0.9),
        erreur=float(np.mean(np.abs(essais - y))),
        colonnes=_situer_colonnes(points[:, 0], np.array([cible.x for cible, _ in recolte])),
        pente_bas=pente,
        origine_bas=origine,
        tete=np.median(tetes, axis=0),
        recolte=[
            {"x": c.x, "y": c.y, "valeurs": v.tolist(), "point": p.tolist(), "tete": t.tolist()}
            for (c, _), v, p, t in zip(recolte, valeurs, points, tetes)
        ],
    )


def _situer_colonnes(abscisses: np.ndarray, x: np.ndarray) -> np.ndarray:
    """Abscisse mesurée pour chaque colonne de points."""
    gauche, centre, droite = (float(np.median(abscisses[x == c])) for c in (GAUCHE, CENTRE, DROITE))
    # L'image n'est pas en miroir : la gauche de l'écran a la plus grande abscisse.
    return np.array([
        max(gauche, centre + DEMI_LARGEUR_MINIMALE), centre, min(droite, centre - DEMI_LARGEUR_MINIMALE)
    ])


def _ajuster_bas(ordonnees: np.ndarray, y: np.ndarray) -> tuple[float, float]:
    """Droite des moindres carrés. Avec trop de bruit elle s'aplatit et n'exclut plus rien."""
    ecarts = ordonnees - ordonnees.mean()
    pente = float(ecarts @ y / max(ecarts @ ecarts, 1e-6))
    return pente, float(y.mean() - ordonnees.mean() * pente)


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
