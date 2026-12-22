import pytest

from handcontrole.calibrage import HORS_ECRAN
from handcontrole.defilement import Defileur, Molette
from handcontrole.reglages import Reglages


class Lecteur:
    """Envoie 30 mesures par seconde au défileur."""

    def __init__(self):
        self.defileur = Defileur(Reglages())
        self.instant = 100.0

    def regarder(self, position, duree):
        vitesses = []
        for _ in range(round(duree * 30)):
            self.instant += 1 / 30
            vitesses.append(self.defileur.mettre_a_jour(self.instant, position))
        return vitesses


@pytest.fixture
def lecteur():
    lecteur = Lecteur()
    lecteur.regarder(0.4, 1)
    return lecteur


@pytest.mark.parametrize("position", [0.15, 0.3, 0.5, 0.57])
def test_ne_bouge_pas_pendant_la_lecture(lecteur, position):
    assert not any(lecteur.regarder(position, 5))


def test_descend_en_bas_et_remonte_vers_la_camera(lecteur):
    assert lecteur.regarder(0.9, 2)[-1] > 0
    assert lecteur.regarder(0.4, 1)[-1] == 0
    assert lecteur.regarder(-0.12, 2)[-1] < 0


def test_un_coup_d_oeil_ne_declenche_rien(lecteur):
    assert not any(lecteur.regarder(0.95, 0.35) + lecteur.regarder(0.4, 1))


def test_s_arrete_vite_quand_on_reprend_la_lecture(lecteur):
    lecteur.regarder(0.95, 3)
    vitesses = lecteur.regarder(0.4, 1)
    assert not any(vitesses[8:])  # moins de 0,3 seconde


@pytest.mark.parametrize("positions", [(0.62, 0.70, 0.78, 0.86, 0.94), (0.04, 0.0, -0.04, -0.08, -0.12)])
def test_la_vitesse_est_proportionnelle_au_regard(lecteur, positions):
    vitesses = [abs(lecteur.regarder(p, 3)[-1]) for p in positions]
    ecarts = [b - a for a, b in zip(vitesses, vitesses[1:])]
    assert min(ecarts) > 0 and max(ecarts) == pytest.approx(min(ecarts))


def test_la_vitesse_reste_sous_le_maximum(lecteur):
    assert lecteur.regarder(1.3, 3)[-1] == Reglages().vitesse_max


def test_continue_pendant_un_clignement(lecteur):
    lecteur.regarder(0.9, 3)
    assert all(lecteur.regarder(None, 0.2))


def test_s_arrete_quand_les_yeux_disparaissent(lecteur):
    lecteur.regarder(0.9, 3)
    assert lecteur.regarder(None, 1)[-1] == 0
    # Et le délai recommence au retour.
    assert not any(lecteur.regarder(0.9, 0.35))


def test_s_arrete_quand_on_regarde_ailleurs(lecteur):
    lecteur.regarder(0.9, 3)
    vitesses = lecteur.regarder(HORS_ECRAN, 3)
    assert not any(vitesses[8:])
    # Le regard traverse le bas de l'écran au retour, sans rien déclencher.
    assert not any(lecteur.regarder(0.9, 0.2) + lecteur.regarder(0.4, 1))


def test_hesiter_autour_du_seuil_ne_hache_pas_le_defilement(lecteur):
    lecteur.regarder(0.8, 3)
    assert all(lecteur.regarder(0.56, 2))


@pytest.mark.parametrize("sens", [1, -1])
def test_molette_respecte_la_vitesse(sens):
    molette = Molette(30)
    envois = [molette.avancer(sens * 240, 0.015) for _ in range(200)]
    assert set(envois) == {0, sens * 30}
    assert abs(sum(envois) - sens * 720) <= 30
