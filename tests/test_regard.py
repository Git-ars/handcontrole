"""Essaie la vraie détection sur un portrait (téléchargé des exemples de MediaPipe)."""

import urllib.request

import numpy as np
import pytest

from handcontrole.modeles import obtenir_modele
from handcontrole.regard import MODELE_VISAGE, Analyseur

URL_PORTRAIT = "https://storage.googleapis.com/mediapipe-assets/portrait.jpg"


@pytest.fixture(scope="module")
def dossier(tmp_path_factory):
    return tmp_path_factory.mktemp("modèle")


@pytest.fixture(scope="module")
def portrait():
    import cv2

    with urllib.request.urlopen(URL_PORTRAIT, timeout=60) as reponse:
        contenu = np.frombuffer(reponse.read(), np.uint8)
    return cv2.cvtColor(cv2.imdecode(contenu, cv2.IMREAD_COLOR), cv2.COLOR_BGR2RGB)


def analyser(modele, image):
    analyseur = Analyseur(modele)
    try:
        for i in range(5):
            mesure = analyseur.analyser(image, i / 30)
        return mesure
    finally:
        analyseur.close()


def test_mesure_un_visage_meme_penche(dossier, portrait):
    import cv2

    modele = obtenir_modele(MODELE_VISAGE, dossier)
    droite = analyser(modele, portrait)
    assert droite is not None and np.all(np.isfinite(droite.valeurs))
    assert droite.fermeture < 0.5

    hauteur, largeur = portrait.shape[:2]
    rotation = cv2.getRotationMatrix2D((largeur / 2, hauteur / 4), 12, 1)
    penchee = analyser(modele, cv2.warpAffine(portrait, rotation, (largeur, hauteur)))
    # Position de l'iris et ouverture des yeux : presque inchangées.
    assert np.allclose(droite.valeurs[:2], penchee.valeurs[:2], atol=0.03)


def test_aucun_visage(dossier):
    vide = np.zeros((480, 640, 3), np.uint8)
    assert analyser(obtenir_modele(MODELE_VISAGE, dossier), vide) is None
