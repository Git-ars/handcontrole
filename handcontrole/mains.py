"""Détecte les mains avec MediaPipe Hand Landmarker et suit une main qui pince ou balaie."""

from __future__ import annotations

import math
from collections import deque
from dataclasses import dataclass
from pathlib import Path
from statistics import median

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
AUTRES_DOIGTS = ((12, 9), (16, 13), (20, 17))  # bout et base du majeur, de l'annulaire et de l'auriculaire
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

# Index levé seul. Sur des photos, les doigts repliés mesurent jusqu'à 0,58 paume et les tendus 0,8 ou plus.
INDEX_LEVE = 0.55
AUTRES_REPLIES = 0.65
# Balayage : vitesses du bout de l'index, en paumes (9 cm environ) par seconde.
FENETRE_VITESSE = 0.1  # secondes sur lesquelles la vitesse est mesurée
VITESSE_CALME = 1.5  # en dessous, le doigt se place
VITESSE_BALAYAGE = 2.5  # au-dessus, il balaie
VITESSE_ELAN_MAXIMALE = 10.0
COURSE_MINIMALE = 0.35  # paumes à parcourir pour balayer
FIN_BALAYAGE = 0.6  # part de la vitesse atteinte sous laquelle le doigt « quitte l'écran »
DUREE_RETOUR = 0.7  # secondes pendant lesquelles le doigt peut revenir sans rien faire bouger
PART_ELAN = 0.8  # part de la vitesse du doigt que garde la page
FREINAGE = 0.4  # secondes
ELAN_MINIMAL = 0.15  # paumes par seconde


@dataclass(frozen=True)
class Main:
    x: float  # point entre le pouce et l'index, en pixels
    y: float
    paume: float  # longueur de la paume, en pixels
    ecart: float  # distance entre le pouce et l'index, en paumes
    index: float  # distance du bout de l'index à sa base, en paumes
    autres: float = 1.0  # la même distance pour le plus tendu des trois autres doigts
    bout: tuple[float, float] = (0.0, 0.0)  # bout de l'index, en pixels
    # Les 21 repères, de 0 à 1 dans l'image, pour les montrer dans la fenêtre.
    points: tuple[tuple[float, float], ...] = ()

    def pointe(self, seuil_pince: float) -> bool:
        """Vrai si seul l'index est levé, sans pincer."""
        return (
            self.index > INDEX_LEVE and self.autres < AUTRES_REPLIES and self.ecart > seuil_pince + MARGE_OUVERTURE
        )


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
        autres=max(distance(monde, bout, base) for bout, base in AUTRES_DOIGTS) / paume_monde,
        bout=(float(image[INDEX][0]), float(image[INDEX][1])),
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


class Balayage:
    """Balayer l'air avec l'index levé fait défiler la page, qui garde de l'élan.

    Une webcam ne voit pas le doigt quitter un écran : le geste commence quand le doigt va vite
    et finit quand il ralentit. Le retour du doigt, juste après, ne compte pas.
    """

    def __init__(self, reglages: Reglages):
        self.reglages = reglages
        self.reinitialiser()

    def reinitialiser(self) -> None:
        self.doigt_vu = False
        self._trace: deque[tuple[float, float, float, float]] = deque()  # instant, x, y, paume
        self._sens = 0  # balayage en cours : 1 = vers le bas, -1 = vers le haut
        self._pic = 0.0  # vitesse la plus grande du balayage en cours
        self._ignore: int | None = None  # sens d'un mouvement qui ne compte pas ; None : pas encore mesuré
        self._dernier_sens = 0
        self._fin = -DUREE_RETOUR
        self._elan = 0.0

    @property
    def actif(self) -> bool:
        return self._sens != 0 or self._elan != 0

    def mettre_a_jour(self, instant: float, mains: list[Main]) -> float:
        """Renvoie le déplacement du doigt qui balaie, en paumes (positif = vers le bas)."""
        doigt = self._trouver(mains)
        self.doigt_vu = doigt is not None
        if doigt is None:
            if self._trace and instant - self._trace[-1][0] > ABSENCE_TOLEREE:
                # Une main qui disparaît vers le bas se repose : la page ne doit pas s'emballer.
                self._terminer(instant, elan=bool(mains) or self._sens < 0)
                self._trace.clear()
                self._ignore = None
            return 0.0

        precedent = self._trace[-1] if self._trace else None
        self._trace.append((instant, *doigt.bout, doigt.paume))
        while len(self._trace) > 2 and instant - self._trace[1][0] >= FENETRE_VITESSE:
            self._trace.popleft()
        debut, x, y, _ = self._trace[0]
        duree = instant - debut
        if duree < FENETRE_VITESSE * 0.9:
            return 0.0
        paume = median(point[3] for point in self._trace)
        course, ecart = (doigt.bout[1] - y) / paume, (doigt.bout[0] - x) / paume
        vitesse = course / duree
        if self._sens:
            return self._suivre(instant, vitesse, (doigt.bout[1] - precedent[2]) / paume)
        return course if self._commence(instant, vitesse, course, ecart) else 0.0

    def avancer(self, duree: float) -> float:
        """Renvoie le déplacement dû à l'élan pendant `duree` secondes."""
        if self._elan == 0:
            return 0.0
        reste = math.exp(-duree / FREINAGE)
        avance = self._elan * FREINAGE * (1 - reste)
        self._elan *= reste
        if abs(self._elan) < ELAN_MINIMAL:
            self._elan = 0.0
        return avance

    def _trouver(self, mains: list[Main]) -> Main | None:
        doigts = [m for m in mains if m.pointe(self.reglages.seuil_pince)]
        if not self._trace:
            return max(doigts, key=lambda m: m.paume, default=None)
        _, x, y, paume = self._trace[-1]

        def distance(main: Main) -> float:
            return math.hypot(main.bout[0] - x, main.bout[1] - y) / paume

        proche = min(doigts, key=distance, default=None)
        return proche if proche is not None and distance(proche) <= SAUT_MAXIMAL else None

    def _commence(self, instant: float, vitesse: float, course: float, ecart: float) -> bool:
        sens = 0 if abs(vitesse) < VITESSE_CALME else 1 if vitesse > 0 else -1
        if self._ignore is None:
            self._ignore = sens  # le doigt arrive devant la caméra
        elif sens != self._ignore:
            self._ignore = 0
        if sens and sens == -self._dernier_sens and instant - self._fin < DUREE_RETOUR:
            self._ignore = sens
        if sens == 0 or sens == self._ignore or abs(vitesse) < VITESSE_BALAYAGE:
            return False
        if abs(course) < max(COURSE_MINIMALE, abs(ecart)):
            return False
        self._sens, self._pic, self._elan = sens, abs(vitesse), 0.0
        return True

    def _suivre(self, instant: float, vitesse: float, avance: float) -> float:
        self._pic = max(self._pic, vitesse * self._sens)
        sens = self._sens
        if vitesse * sens < FIN_BALAYAGE * self._pic:
            self._terminer(instant, elan=True)
        return avance if avance * sens > 0 else 0.0

    def _terminer(self, instant: float, elan: bool) -> None:
        if not self._sens:
            return
        if elan:
            self._elan = self._sens * PART_ELAN * min(self._pic, VITESSE_ELAN_MAXIMALE)
        self._dernier_sens = self._ignore = self._sens
        self._fin = instant
        self._sens = 0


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
                # Avec deux mains, MediaPipe cherche la seconde à chaque image tant qu'elle manque,
                # ce qui double le temps de calcul.
                num_hands=1,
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
