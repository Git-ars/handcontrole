"""Détecte les mains avec MediaPipe Hand Landmarker et suit une main qui pince."""

from __future__ import annotations

import math
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from .modeles import Modele
from .reglages import Reglages

MODELE_MAINS = Modele(
    fichier="hand_landmarker.task",
    url=(
        "https://storage.googleapis.com/mediapipe-models/hand_landmarker/"
        "hand_landmarker/float16/1/hand_landmarker.task"
    ),
    sha256="fbc2a30080c3c557093b5ddfc334698132eb341044ccee322ccf8bcf3607cde1",
    description="détection des mains (8 Mo)",
)

# Repères de la main : poignet, bouts du pouce et de l'index, bases des doigts.
POIGNET, POUCE, INDEX = 0, 4, 8
BASE_INDEX, BASE_MAJEUR, BASE_AURICULAIRE = 5, 9, 17
# Longueur de la paume (poignet - majeur) divisée par sa largeur (index - auriculaire).
PROPORTION_PAUME = 1.6

INDEX_TENDU = 0.4  # en dessous, l'index est replié : c'est un poing, pas une pince
MARGE_OUVERTURE = 0.15  # écart à ajouter au seuil pour lâcher, contre les hésitations
DUREE_FERMETURE = 0.1  # secondes à pincer avant de tenir la page
DUREE_OUVERTURE = 0.08  # secondes à relâcher avant de la lâcher
ABSENCE_TOLEREE = 0.25  # une main rapide est floue, donc parfois perdue un instant
SAUT_MAXIMAL = 2.5  # paumes ; plus loin, c'est l'autre main
ZONE_MORTE = 0.08  # paumes à parcourir avant que la page bouge
LISSAGE = 0.04  # secondes


@dataclass(frozen=True)
class Main:
    x: float  # point entre le pouce et l'index, en pixels
    y: float
    paume: float  # longueur de la paume, en pixels
    ecart: float  # distance entre le pouce et l'index, en paumes
    index: float  # distance du bout de l'index à sa base, en paumes
    # Les 21 repères, de 0 à 1 dans l'image, pour les montrer dans la fenêtre.
    points: tuple[tuple[float, float], ...] = ()


def extraire_main(reperes, reperes_monde, largeur: int, hauteur: int) -> Main:
    image = np.array([[p.x * largeur, p.y * hauteur] for p in reperes])
    monde = np.array([[p.x, p.y, p.z] for p in reperes_monde])

    def distance(points: np.ndarray, a: int, b: int) -> float:
        return float(np.linalg.norm(points[a] - points[b]))

    # La plus grande des deux mesures : l'une ou l'autre raccourcit quand la main s'incline.
    paume = max(
        distance(image, POIGNET, BASE_MAJEUR),
        PROPORTION_PAUME * distance(image, BASE_INDEX, BASE_AURICULAIRE),
        1.0,
    )
    paume_monde = max(distance(monde, POIGNET, BASE_MAJEUR), 1e-6)
    x, y = (image[POUCE] + image[INDEX]) / 2
    return Main(
        x=float(x),
        y=float(y),
        paume=paume,
        # Dans l'image, deux doigts l'un derrière l'autre semblent se toucher : la mesure
        # en trois dimensions doit confirmer.
        ecart=max(distance(image, POUCE, INDEX) / paume, distance(monde, POUCE, INDEX) / paume_monde),
        index=distance(monde, INDEX, BASE_INDEX) / paume_monde,
        points=tuple((p.x, p.y) for p in reperes),
    )


class Pince:
    """Pincer attrape la page, bouger la main la déplace, ouvrir les doigts la lâche."""

    def __init__(self, reglages: Reglages):
        self.reglages = reglages
        self.reinitialiser()

    def reinitialiser(self) -> None:
        self.main_vue = False
        self._debut: float | None = None  # début d'un pincement pas encore confirmé
        self._lacher()

    def tenue_par(self, mains: list[Main]) -> Main | None:
        """Parmi les mains d'une image récente, celle qui tient la page."""
        return min(mains, key=self._distance, default=None) if self.tenue else None

    @property
    def tenue(self) -> bool:
        return self._prise is not None

    def mettre_a_jour(self, instant: float, mains: list[Main]) -> float:
        """Renvoie le déplacement de la main qui pince, en paumes (positif = vers le bas)."""
        self.main_vue = bool(mains)
        if self._prise is None:
            self._chercher_prise(instant, mains)
            return 0.0

        proche = min(mains, key=self._distance, default=None)
        if proche is None or self._distance(proche) > SAUT_MAXIMAL:
            if instant - self._derniere_vue > ABSENCE_TOLEREE:
                self._lacher()
            return 0.0
        if proche.ecart > self.reglages.seuil_pince + MARGE_OUVERTURE:
            if self._ouverture is None:
                self._ouverture = instant
            if instant - self._ouverture >= DUREE_OUVERTURE:
                self._lacher()
            return 0.0
        self._ouverture = None
        return self._suivre(instant, proche)

    def _chercher_prise(self, instant: float, mains: list[Main]) -> None:
        pinces = [m for m in mains if m.ecart < self.reglages.seuil_pince and m.index > INDEX_TENDU]
        if not pinces:
            self._debut = None
            return
        if self._debut is None:
            self._debut = instant
        if instant - self._debut < DUREE_FERMETURE:
            return
        self._debut = None
        # La plus grande est la plus proche de la caméra.
        self._prise = self._derniere = max(pinces, key=lambda m: m.paume)
        self._y = self._prise.y
        self._derniere_vue = instant

    def _suivre(self, instant: float, main: Main) -> float:
        # L'échelle reste celle du début : la taille mesurée varie un peu à chaque image.
        paume = self._prise.paume
        duree = instant - self._derniere_vue
        self._derniere, self._derniere_vue = main, instant
        if not self._en_mouvement:
            if abs(main.y - self._prise.y) < ZONE_MORTE * paume:
                return 0.0
            self._en_mouvement = True
            self._y = main.y
            return 0.0
        avance = (main.y - self._y) * (1 - math.exp(-duree / LISSAGE))
        self._y += avance
        return avance / paume

    def _distance(self, main: Main) -> float:
        return math.hypot(main.x - self._derniere.x, main.y - self._derniere.y) / self._prise.paume

    def _lacher(self) -> None:
        self._prise: Main | None = None  # la main au moment où elle a attrapé la page
        self._derniere: Main | None = None
        self._derniere_vue = 0.0
        self._y = 0.0  # hauteur lissée
        self._en_mouvement = False
        self._ouverture: float | None = None


class AnalyseurMains:
    """Trouve les mains dans les images successives d'une vidéo."""

    def __init__(self, modele: Path):
        import mediapipe
        from mediapipe.tasks.python import BaseOptions, vision

        self._mp = mediapipe
        self._detecteur = vision.HandLandmarker.create_from_options(
            vision.HandLandmarkerOptions(
                base_options=BaseOptions(model_asset_buffer=modele.read_bytes()),
                running_mode=vision.RunningMode.VIDEO,
                num_hands=2,
            )
        )
        self._dernier_ms = -1

    def analyser(self, image_rgb: np.ndarray, instant: float) -> list[Main]:
        # MediaPipe exige des instants strictement croissants.
        self._dernier_ms = max(self._dernier_ms + 1, int(instant * 1000))
        image = self._mp.Image(image_format=self._mp.ImageFormat.SRGB, data=image_rgb)
        resultat = self._detecteur.detect_for_video(image, self._dernier_ms)
        hauteur, largeur = image_rgb.shape[:2]
        return [
            extraire_main(reperes, monde, largeur, hauteur)
            for reperes, monde in zip(resultat.hand_landmarks, resultat.hand_world_landmarks)
        ]

    def close(self) -> None:
        self._detecteur.close()
