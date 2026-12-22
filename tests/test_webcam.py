"""Fait tourner le fil de la webcam avec une fausse caméra et de faux détecteurs."""

import time

import numpy as np
import pytest

from handcontrole import webcam
from handcontrole.webcam import ErreurCamera, SuiviWebcam


class Detecteur:
    def __init__(self, modele): ...
    def analyser(self, image, instant): return None
    def close(self): ...


class DetecteurMains(Detecteur):
    def analyser(self, image, instant): return []


class Capture:
    ouvertes = 0

    def __init__(self):
        Capture.ouvertes += 1
        assert Capture.ouvertes == 1, "deux captures à la fois"

    def read(self):
        time.sleep(0.01)
        return True, np.zeros((72, 128, 3), np.uint8)

    def release(self):
        Capture.ouvertes -= 1


def attendre(condition):
    fin = time.monotonic() + 5
    while not condition():
        assert time.monotonic() < fin
        time.sleep(0.01)


def test_apercu_erreur_et_relance(monkeypatch):
    monkeypatch.setattr(webcam, "Analyseur", Detecteur)
    monkeypatch.setattr(webcam, "AnalyseurMains", DetecteurMains)

    def ouvrir(camera):
        if camera == 1:
            raise ErreurCamera("pas de caméra")
        return Capture()

    monkeypatch.setattr(SuiviWebcam, "_ouvrir", staticmethod(ouvrir))
    suivi = SuiviWebcam("", "", 0)
    suivi.demarrer()
    try:
        attendre(lambda: suivi.lire().numero > 3)
        assert suivi.lire_apercu() is None  # personne ne regarde
        suivi.montrer((64, 64))
        attendre(suivi.lire_apercu)
        assert (suivi.lire_apercu().largeur, suivi.lire_apercu().hauteur) == (64, 36)

        suivi.relancer(1)
        attendre(lambda: suivi.erreur)
        assert suivi.erreur == "pas de caméra" and suivi.lire().numero == 0
        # Plusieurs changements rapides : une seule caméra ouverte à la fin.
        for camera in (0, 2, 0):
            suivi.relancer(camera)
        assert suivi.erreur is None
        attendre(lambda: suivi.lire().numero > 3)
        assert Capture.ouvertes == 1
    finally:
        suivi.arreter()
    assert Capture.ouvertes == 0
