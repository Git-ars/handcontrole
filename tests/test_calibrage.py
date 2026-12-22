import json
from dataclasses import replace

import numpy as np
import pytest
from simulation import mesure_simulee, recolte_simulee

from handcontrole.calibrage import HORS_ECRAN, Calibrage, CalibrageImpossible, calibrer
from handcontrole.reglages import Reglages

MARGE = Reglages().marge_ecran


@pytest.fixture
def hasard():
    return np.random.default_rng(0)


def test_retrouve_la_hauteur_regardee(hasard):
    calibrage = calibrer(recolte_simulee(hasard))
    assert calibrage.est_fiable
    for hauteur in (-0.15, 0.2, 0.5, 0.9):
        positions = [calibrage.position(mesure_simulee(hauteur, hasard, tete=0.02), MARGE) for _ in range(50)]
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
    assert calibrage.position(mesure_simulee(0.5, hasard, fermeture=0.9), MARGE) is None
    assert calibrage.position(mesure_simulee(1.0, hasard), MARGE) is not None
    assert calibrage.position(None, MARGE) is None


def part_dehors(calibrage, hasard, **regard):
    mesures = [mesure_simulee(hasard=hasard, **regard) for _ in range(200)]
    return np.mean([calibrage.position(m, MARGE) == HORS_ECRAN for m in mesures])


@pytest.mark.parametrize("cote, hauteur", [(0.5, 0.95), (0.05, 0.95), (0.95, 0.95), (0.1, 0.1), (0.5, -0.15)])
def test_tout_l_ecran_est_dedans(hasard, cote, hauteur):
    calibrage = calibrer(recolte_simulee(hasard))
    assert part_dehors(calibrage, hasard, hauteur=hauteur, cote=cote) < 0.1


@pytest.mark.parametrize("cote, hauteur", [(0.5, 1.6), (-0.6, 0.8), (1.6, 0.8)])
def test_regarder_a_cote_est_dehors(hasard, cote, hauteur):
    calibrage = calibrer(recolte_simulee(hasard))
    assert part_dehors(calibrage, hasard, hauteur=hauteur, cote=cote) > 0.9


def test_regarder_plus_haut_que_la_camera_reste_une_remontee(hasard):
    calibrage = calibrer(recolte_simulee(hasard))
    assert part_dehors(calibrage, hasard, hauteur=-0.6) == 0


def test_recentrer_ne_bloque_pas_la_remontee(hasard):
    """Cas réel : après un recentrage de +0,14, regarder la caméra ne remontait plus."""
    recolte = recolte_simulee(hasard)
    calibrage = calibrer(recolte)
    # La personne se redresse : tout se décale, puis elle recentre.
    calibrage.recentrer([mesure_simulee(0.36, hasard) for _ in range(30)])
    positions = [calibrage.position(mesure_simulee(-0.29, hasard), MARGE) for _ in range(50)]
    assert np.median(positions) < Reglages().seuil_haut


def test_la_tete_tournee_pendant_le_calibrage_n_elargit_pas_un_cote(hasard):
    """Cas réel : la tête suivait les points à gauche, et la gauche n'était plus exclue."""
    recolte = [
        (c, [replace(m, tete=np.array([0.19 if c.x < 0.5 else -0.02, 0.0])) for m in mesures])
        for c, mesures in recolte_simulee(hasard)
    ]
    calibrage = calibrer(recolte)
    a_gauche = replace(mesure_simulee(0.8, hasard), tete=np.array([0.45, 0.0]))
    assert calibrage.position(a_gauche, MARGE) == HORS_ECRAN


def test_tete_tournee_est_dehors(hasard):
    calibrage = calibrer(recolte_simulee(hasard))
    mesure = mesure_simulee(0.8, hasard)
    assert calibrage.position(mesure, MARGE) != HORS_ECRAN
    for tete in ([0.5, 0], [-0.5, 0], [0, 0.5]):
        assert calibrage.position(replace(mesure, tete=np.array(tete)), MARGE) == HORS_ECRAN


def test_recentrer_corrige_un_decalage(hasard):
    calibrage = calibrer(recolte_simulee(hasard))
    decalees = [mesure_simulee(0.7, hasard) for _ in range(30)]
    assert calibrage.recentrer(decalees)
    assert abs(np.median([calibrage.position(m, MARGE) for m in decalees]) - 0.5) < 0.01
    assert not calibrage.recentrer([])


def test_enregistrer_puis_charger(hasard, tmp_path):
    calibrage = calibrer(recolte_simulee(hasard))
    chemin = tmp_path / "é" / "calibrage.json"
    calibrage.enregistrer(chemin)
    mesure = mesure_simulee(0.6, hasard)
    assert Calibrage.charger(chemin).position(mesure, MARGE) == pytest.approx(calibrage.position(mesure, MARGE))


@pytest.mark.parametrize("contenu", ["", "[]", "{}", '{"mesures": ["autre"]}'])
def test_ignore_un_fichier_abime(tmp_path, contenu):
    chemin = tmp_path / "calibrage.json"
    assert Calibrage.charger(chemin) is None
    chemin.write_text(contenu)
    assert Calibrage.charger(chemin) is None


def test_un_calibrage_de_l_ancienne_version_est_a_refaire(hasard, tmp_path):
    chemin = tmp_path / "calibrage.json"
    calibrer(recolte_simulee(hasard)).enregistrer(chemin)
    contenu = json.loads(chemin.read_text())
    for nom in ("colonnes", "pente_bas", "origine_bas", "tete", "recolte"):
        del contenu[nom]
    chemin.write_text(json.dumps(contenu))
    assert Calibrage.charger(chemin) is None
