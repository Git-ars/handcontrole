"""Vérifie le pincement, puis la vraie détection sur des photos des exemples de MediaPipe."""

import urllib.request

import numpy as np
import pytest
from simulation import main_simulee

from handcontrole.mains import INDEX_TENDU, MODELE_MAINS, AnalyseurMains, Pince
from handcontrole.modeles import obtenir_modele
from handcontrole.reglages import Reglages

PAS = 1 / 30


def jouer(pince, images, debut=0.0):
    """Donne une liste de mains par image et renvoie le déplacement total."""
    return sum(pince.mettre_a_jour(debut + i * PAS, mains) for i, mains in enumerate(images))


def test_pincer_puis_bouger_deplace_la_page():
    pince = Pince(Reglages())
    immobile = [[main_simulee(400)]] * 6
    trajet = [[main_simulee(y)] for y in np.linspace(400, 200, 20)]
    assert jouer(pince, immobile + trajet + [[main_simulee(200)]] * 10) == pytest.approx(-2, abs=0.25)
    assert pince.tenue


def test_le_tremblement_ne_bouge_rien():
    pince, hasard = Pince(Reglages()), np.random.default_rng(1)
    assert jouer(pince, [[main_simulee(400 + b)] for b in hasard.normal(0, 1.5, 90)]) == 0
    assert pince.tenue


@pytest.mark.parametrize("autres", [{"pince": False}, {"ecart": 0.1, "index": 0.2}])
def test_main_ouverte_ou_poing_ne_tiennent_pas(autres):
    pince = Pince(Reglages())
    assert jouer(pince, [[main_simulee(y, **autres)] for y in range(400, 200, -5)]) == 0
    assert not pince.tenue and pince.main_vue


def test_un_pincement_trop_bref_est_ignore():
    pince = Pince(Reglages())
    jouer(pince, [[main_simulee(400)]] * 2 + [[main_simulee(400, pince=False)]])
    assert not pince.tenue


def test_lacher_arrete_et_une_perte_breve_est_toleree():
    pince = Pince(Reglages())
    jouer(pince, [[main_simulee(400)]] * 6)
    jouer(pince, [[]] * 4, debut=6 * PAS)
    assert pince.tenue
    jouer(pince, [[main_simulee(400)]] + [[main_simulee(400, pince=False)]] * 5, debut=10 * PAS)
    assert not pince.tenue
    jouer(pince, [[main_simulee(400)]] * 6, debut=1)
    assert pince.tenue
    jouer(pince, [[]] * 12, debut=1 + 6 * PAS)
    assert not pince.tenue


def test_l_autre_main_ne_prend_pas_la_page():
    pince = Pince(Reglages())
    tient = main_simulee(400)
    jouer(pince, [[tient]] * 6)
    autres = [[main_simulee(y, x=1100), tient] for y in range(400, 100, -10)]
    assert jouer(pince, autres, debut=6 * PAS) == 0


@pytest.fixture(scope="module")
def analyseur(tmp_path_factory):
    analyseur = AnalyseurMains(obtenir_modele(MODELE_MAINS, tmp_path_factory.mktemp("modèle")))
    yield analyseur
    analyseur.close()


def photo(nom):
    import cv2

    with urllib.request.urlopen(f"https://storage.googleapis.com/mediapipe-assets/{nom}.jpg", timeout=60) as reponse:
        contenu = np.frombuffer(reponse.read(), np.uint8)
    return cv2.cvtColor(cv2.imdecode(contenu, cv2.IMREAD_COLOR), cv2.COLOR_BGR2RGB)


def test_detection_sur_des_photos(analyseur):
    instant = 0.0
    seuil = Reglages().seuil_pince
    for nom, nombre in (("right_hands", 2), ("fist", 1), ("victory", 1)):
        image = photo(nom)
        for _ in range(3):
            instant += PAS
            mains = analyseur.analyser(image, instant)
        assert len(mains) == nombre, nom
        for main in mains:
            assert not (main.ecart < seuil and main.index > INDEX_TENDU), nom
            assert (main.index < INDEX_TENDU) is (nom == "fist"), nom


def test_aucune_main(analyseur):
    assert analyseur.analyser(np.zeros((480, 640, 3), np.uint8), 100.0) == []
