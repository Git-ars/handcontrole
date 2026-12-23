"""Vérifie le pincement, puis la vraie détection sur des photos des exemples de MediaPipe."""

import urllib.request

import numpy as np
import pytest
from simulation import doigt_simule, main_simulee

from handcontrole.mains import INDEX_TENDU, MODELE_MAINS, AnalyseurMains, Balayage, Pince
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


def geste(*etapes, cadence=30, depart=400.0, bruit=1.0, **autres):
    """Images d'un doigt qui rejoint chaque hauteur dans la durée donnée, comme un vrai geste : (y, durée)..."""
    hasard = np.random.default_rng(1)
    images, y = [], depart
    for arrivee, duree in etapes:
        for t in np.arange(1, round(duree * cadence) + 1) / round(duree * cadence):
            hauteur = y + (arrivee - y) * (10 * t**3 - 15 * t**4 + 6 * t**5)
            images.append([doigt_simule(hauteur + hasard.normal(0, bruit), **autres)])
        y = arrivee
    return images


def balayer(balayage, images, cadence=30, debut=0.0):
    """Renvoie le déplacement à chaque image, élan compris."""
    return np.array([
        balayage.mettre_a_jour(debut + i / cadence, mains) + balayage.avancer(1 / cadence)
        for i, mains in enumerate(images)
    ])


@pytest.mark.parametrize("cadence", [15, 30])
@pytest.mark.parametrize("sens", [-1, 1])
def test_balayer_suit_le_doigt_puis_garde_de_l_elan(cadence, sens):
    images = geste((400, 0.4), (400 + sens * 200, 0.3), (400 + sens * 200, 2), cadence=cadence)
    pas = balayer(Balayage(Reglages()), images, cadence) * sens
    assert pas.min() >= 0
    # Deux paumes de doigt, plus l'élan ; tout s'arrête ensuite.
    assert 2.5 < pas.sum() < 6
    assert pas[: round(0.4 * cadence)].sum() == 0 and pas[-3:].sum() == 0


@pytest.mark.parametrize("cadence", [15, 30])
@pytest.mark.parametrize("retour", [0.25, 0.5])
def test_le_retour_du_doigt_ne_fait_pas_remonter(cadence, retour):
    aller_retour = [(200, 0.3), (200, 0.1), (400, retour), (400, 0.15)]
    pas = balayer(Balayage(Reglages()), geste((400, 0.4), *aller_retour * 3, cadence=cadence), cadence)
    assert pas.max() <= 0
    # Chacun des trois balayages compte.
    assert pas.sum() < -3 * 2.5


def test_on_peut_changer_de_sens_apres_une_pause():
    pas = balayer(Balayage(Reglages()), geste((400, 0.4), (200, 0.3), (200, 1.2), (400, 0.3), (400, 1)))
    assert pas[: round(1.9 * 30)].max() <= 0 and pas[round(1.9 * 30):].sum() > 2.5


@pytest.mark.parametrize("images", [
    geste((400, 0.4), (200, 2.5)),  # doigt qui se déplace doucement
    geste((400, 3), bruit=3),  # doigt immobile qui tremble
    geste((200, 0.3), (200, 1)),  # main qui arrive devant la caméra
    geste((400, 0.4), (200, 0.3), (200, 1), autres=1.0),  # main ouverte
    geste((400, 0.4), (200, 0.3), (200, 1), ecart=0.2),  # pince
    geste((400, 0.4), (200, 0.3), (200, 1), index=0.3),  # poing
], ids=["lent", "immobile", "arrivée", "ouverte", "pince", "poing"])
def test_les_autres_mouvements_ne_balaient_pas(images):
    assert not balayer(Balayage(Reglages()), images).any()


def test_un_mouvement_de_cote_ne_balaie_pas():
    images = [[doigt_simule(400 - 5 * i, x=600)] for i in range(1)] * 12
    images += [[doigt_simule(400 - 15 * i, x=600 + 30 * i)] for i in range(10)]
    assert not balayer(Balayage(Reglages()), images).any()


def test_baisser_la_main_ne_donne_pas_d_elan():
    balayage = Balayage(Reglages())
    descente = geste((400, 0.4), (700, 0.4))[:-5]  # disparaît en pleine course
    pas = balayer(balayage, descente + [[]] * 30)
    assert pas[len(descente):].sum() == 0 and not balayage.actif


def test_un_doigt_flou_un_instant_continue_de_balayer():
    images = geste((400, 0.4), (200, 0.3), (200, 1.5))
    images[16] = images[17] = []
    pas = balayer(Balayage(Reglages()), images)
    assert pas.max() <= 0 and pas.sum() < -2.5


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
    for nom in ("right_hands", "fist", "victory"):
        image = photo(nom)
        for _ in range(3):
            instant += PAS
            mains = analyseur.analyser(image, instant)
        assert len(mains) == 1, nom  # une seule, même quand la photo en montre deux
        for main in mains:
            assert not (main.ecart < seuil and main.index > INDEX_TENDU), nom
            assert (main.index < INDEX_TENDU) is (nom == "fist"), nom


def test_aucune_main(analyseur):
    assert analyseur.analyser(np.zeros((480, 640, 3), np.uint8), 100.0) == []


def test_seul_l_index_leve_peut_balayer(analyseur):
    seuil = Reglages().seuil_pince
    for i, nom in enumerate(("pointing_up", "pointing_up_rotated", "victory", "fist", "thumb_up", "right_hands")):
        image = photo(nom)
        for j in range(3):
            mains = analyseur.analyser(image, 200 + i + j * PAS)
        assert mains, nom
        for main in mains:
            assert main.pointe(seuil) is nom.startswith("pointing_up"), nom
