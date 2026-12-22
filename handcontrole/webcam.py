"""Lit la webcam et y cherche les yeux et les mains."""

from __future__ import annotations

import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from pathlib import Path
from typing import NamedTuple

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


class SuiviWebcam:
    """Analyse la webcam en arrière-plan et garde le dernier résultat."""

    def __init__(self, modele_visage: Path, modele_mains: Path, camera: int):
        self._modele_visage = modele_visage
        self._modele_mains = modele_mains
        self._camera = camera
        self._arret = threading.Event()
        self._verrou = threading.Lock()
        self._chercher = (True, True)
        self._derniere = Image(0, 0.0, None, [])
        self.erreur: str | None = None
        self._fil = threading.Thread(target=self._boucle, daemon=True)

    def demarrer(self) -> None:
        self._fil.start()

    def arreter(self) -> None:
        self._arret.set()
        self._fil.join(timeout=3)

    def choisir(self, yeux: bool, mains: bool) -> None:
        """Dit quoi chercher dans les prochaines images, pour ne pas calculer pour rien."""
        self._chercher = (yeux, mains)

    def lire(self) -> Image:
        with self._verrou:
            return self._derniere

    def _boucle(self) -> None:
        try:
            with (
                closing(Analyseur(self._modele_visage)) as visage,
                closing(AnalyseurMains(self._modele_mains)) as mains,
                ThreadPoolExecutor(max_workers=1) as fil_mains,
            ):
                capture = self._ouvrir()
                try:
                    self._analyser_en_continu(capture, visage, mains, fil_mains)
                finally:
                    capture.release()
        except ErreurCamera as erreur:
            self.erreur = str(erreur)
        except Exception as erreur:  # le fil ne doit jamais s'arrêter en silence
            self.erreur = f"Le suivi par la webcam s'est arrêté : {erreur}"

    def _ouvrir(self):
        import cv2

        api = cv2.CAP_DSHOW if sys.platform == "win32" else cv2.CAP_ANY
        capture = cv2.VideoCapture(self._camera, api)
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

    def _analyser_en_continu(self, capture, visage: Analyseur, mains: AnalyseurMains, fil_mains) -> None:
        import cv2

        numero = 0
        derniere_image = time.monotonic()
        while not self._arret.is_set():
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
            with self._verrou:
                self._derniere = Image(numero, instant, mesure, mains_vues)
