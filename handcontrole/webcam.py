"""Lit la webcam et y cherche les yeux et les mains."""

from __future__ import annotations

import sys
import threading
import time
import traceback
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from pathlib import Path
from typing import NamedTuple

import numpy as np

from .mains import AnalyseurMains, Main
from .regard import Analyseur, Mesure


class ErreurCamera(Exception):
    """La webcam ne peut pas être utilisée."""


class Image(NamedTuple):
    """Ce qui a été trouvé dans une image de la webcam."""

    numero: int  # 0 : pas encore d'image
    instant: float
    mesure: Mesure | None
    mains: list[Main]


class Apercu(NamedTuple):
    """Une image à montrer dans la fenêtre, en miroir, avec ce qui y a été trouvé."""

    numero: int
    ppm: bytes
    largeur: int
    hauteur: int
    mesure: Mesure | None
    mains: list[Main]


PERIODE_APERCU = 1 / 15  # secondes ; plus souvent ralentirait la fenêtre pour rien


class SuiviWebcam:
    """Analyse la webcam en arrière-plan et garde le dernier résultat."""

    def __init__(self, modele_visage: Path, modele_mains: Path, camera: int):
        self._modele_visage = modele_visage
        self._modele_mains = modele_mains
        self._camera = camera
        self._arret = threading.Event()
        self._verrou = threading.Lock()
        self._chercher = (True, True)
        self._taille_apercu: tuple[int, int] | None = None
        self._vider()
        self._fil: threading.Thread | None = None

    def _vider(self) -> None:
        self._derniere = Image(0, 0.0, None, [])
        self._apercu: Apercu | None = None
        self.erreur: str | None = None

    def demarrer(self) -> None:
        self._arret = threading.Event()
        self._fil = threading.Thread(
            target=self._boucle, args=(self._camera, self._arret, self._fil), daemon=True
        )
        self._fil.start()

    def arreter(self) -> None:
        self._arret.set()
        if self._fil is not None:
            self._fil.join(timeout=3)

    def relancer(self, camera: int) -> None:
        """Reprend depuis le début, avec une autre caméra ou après une erreur."""
        with self._verrou:
            self._arret.set()
            self._camera = camera
            self._vider()
        self.demarrer()

    def choisir(self, yeux: bool, mains: bool) -> None:
        """Dit quoi chercher dans les prochaines images, pour ne pas calculer pour rien."""
        self._chercher = (yeux, mains)

    def montrer(self, taille: tuple[int, int] | None) -> None:
        """Dit dans quelle taille préparer l'aperçu ; None s'il n'est pas visible."""
        self._taille_apercu = taille

    def lire_apercu(self) -> Apercu | None:
        with self._verrou:
            return self._apercu

    def lire(self) -> Image:
        with self._verrou:
            return self._derniere

    def _boucle(self, camera: int, arret: threading.Event, precedent: threading.Thread | None) -> None:
        if precedent is not None:
            precedent.join()  # la webcam ne s'ouvre qu'une fois à la fois
        if arret.is_set():
            return
        try:
            with (
                closing(Analyseur(self._modele_visage)) as visage,
                closing(AnalyseurMains(self._modele_mains)) as mains,
                ThreadPoolExecutor(max_workers=1) as fil_mains,
            ):
                capture = self._ouvrir(camera)
                try:
                    self._analyser_en_continu(arret, capture, visage, mains, fil_mains)
                finally:
                    capture.release()
        except ErreurCamera as erreur:
            self._signaler(arret, str(erreur))
        except Exception as erreur:  # le fil ne doit jamais s'arrêter en silence
            traceback.print_exc()
            self._signaler(arret, f"Le suivi par la webcam s'est arrêté : {erreur}")

    def _signaler(self, arret: threading.Event, erreur: str) -> None:
        with self._verrou:
            if not arret.is_set():
                self.erreur = erreur

    @staticmethod
    def _ouvrir(camera: int):
        import cv2

        api = cv2.CAP_DSHOW if sys.platform == "win32" else cv2.CAP_ANY
        capture = cv2.VideoCapture(camera, api)
        if not capture.isOpened():
            capture.release()
            raise ErreurCamera(
                "La webcam ne s'ouvre pas. Ferme les logiciels qui l'utilisent et vérifie "
                "que Windows autorise les applications de bureau à accéder à la caméra."
            )
        capture.set(cv2.CAP_PROP_FOURCC, cv2.VideoWriter_fourcc(*"MJPG"))
        capture.set(cv2.CAP_PROP_FRAME_WIDTH, 1280)
        capture.set(cv2.CAP_PROP_FRAME_HEIGHT, 720)
        capture.set(cv2.CAP_PROP_BUFFERSIZE, 1)
        return capture

    def _analyser_en_continu(
        self, arret: threading.Event, capture, visage: Analyseur, mains: AnalyseurMains, fil_mains
    ) -> None:
        import cv2

        numero = 0
        derniere_image = time.monotonic()
        dernier_apercu = 0.0
        while not arret.is_set():
            reussi, image = capture.read()
            instant = time.monotonic()
            if not reussi:
                if instant - derniere_image > 3:
                    raise ErreurCamera("La webcam n'envoie plus d'images.")
                time.sleep(0.05)
                continue
            derniere_image = instant
            image = cv2.cvtColor(image, cv2.COLOR_BGR2RGB)
            chercher_yeux, chercher_mains = self._chercher
            # En parallèle : chercher les mains ne ralentit pas le suivi des yeux.
            attente = fil_mains.submit(mains.analyser, image, instant) if chercher_mains else None
            mesure = visage.analyser(image, instant) if chercher_yeux else None
            mains_vues = attente.result() if attente is not None else []
            numero += 1
            taille, apercu = self._taille_apercu, None
            if taille is not None and instant - dernier_apercu >= PERIODE_APERCU:
                dernier_apercu = instant
                apercu = Apercu(numero, *reduire(image, taille), mesure, mains_vues)
            with self._verrou:
                if arret.is_set():
                    return
                self._derniere = Image(numero, instant, mesure, mains_vues)
                if apercu is not None:
                    self._apercu = apercu


def reduire(image_rgb: np.ndarray, taille: tuple[int, int]) -> tuple[bytes, int, int]:
    """Image en miroir qui tient dans `taille`, au format PPM que Tk sait afficher."""
    import cv2

    hauteur, largeur = image_rgb.shape[:2]
    rapport = min(taille[0] / largeur, taille[1] / hauteur)
    largeur, hauteur = max(round(largeur * rapport), 1), max(round(hauteur * rapport), 1)
    petite = cv2.flip(cv2.resize(image_rgb, (largeur, hauteur), interpolation=cv2.INTER_AREA), 1)
    return b"P6 %d %d 255\n" % (largeur, hauteur) + petite.tobytes(), largeur, hauteur
