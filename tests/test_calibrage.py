import numpy as np
import pytest
from simulation import mesure_simulee, recolte_simulee

from handcontrole.calibrage import Calibrage, CalibrageImpossible, calibrer


@pytest.fixture
def hasard():
    return np.random.default_rng(0)


def test_retrouve_la_hauteur_regardee(hasard):
    calibrage = calibrer(recolte_simulee(hasard))
    assert calibrage.est_fiable
    for hauteur in (-0.15, 0.2, 0.5, 0.9):
        positions = [calibrage.position(mesure_simulee(hauteur, hasard, tete=0.02)) for _ in range(50)]
        assert abs(np.median(positions) - hauteur) < 0.08


def test_signale_un_calibrage_sans_rapport_avec_les_points(hasard):
    recolte = recolte_simulee(hasard, regarde=lambda _: hasard.uniform(-0.1, 1))
    assert not calibrer(recolte).est_fiable


def test_refuse_quand_le_visage_n_est_pas_vu(hasard):
    recolte = recolte_simulee(hasard)
    recolte[3] = (recolte[3][0], [])
    with pytest.raises(CalibrageImpossible):
        calibrer(recolte)


def test_reconnait_les_yeux_fermes_mais_pas_le_regard_en_bas(hasard):
    calibrage = calibrer(recolte_simulee(hasard))
    assert calibrage.position(mesure_simulee(0.5, hasard, fermeture=0.9)) is None
    assert calibrage.position(mesure_simulee(1.0, hasard)) is not None
    assert calibrage.position(None) is None


def test_recentrer_corrige_un_decalage(hasard):
    calibrage = calibrer(recolte_simulee(hasard))
    decalees = [mesure_simulee(0.7, hasard) for _ in range(30)]
    assert calibrage.recentrer(decalees)
    assert abs(np.median([calibrage.position(m) for m in decalees]) - 0.5) < 0.01
    assert not calibrage.recentrer([])


def test_enregistrer_puis_charger(hasard, tmp_path):
    calibrage = calibrer(recolte_simulee(hasard))
    chemin = tmp_path / "é" / "calibrage.json"
    calibrage.enregistrer(chemin)
    mesure = mesure_simulee(0.6, hasard)
    assert Calibrage.charger(chemin).position(mesure) == pytest.approx(calibrage.position(mesure))


@pytest.mark.parametrize("contenu", ["", "[]", "{}", '{"mesures": ["autre"]}'])
def test_ignore_un_fichier_abime(tmp_path, contenu):
    chemin = tmp_path / "calibrage.json"
    assert Calibrage.charger(chemin) is None
    chemin.write_text(contenu)
    assert Calibrage.charger(chemin) is None
