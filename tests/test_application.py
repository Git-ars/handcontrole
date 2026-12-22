"""Fait tourner toute l'application avec un lecteur simulé."""

import time
import tkinter

import pytest
from simulation import SuiviSimule, SystemeSimule, main_simulee

from handcontrole import application
from handcontrole.application import Application
from handcontrole.calibrage import CIBLES
from handcontrole.reglages import Reglages


@pytest.fixture
def appli(tmp_path, monkeypatch):
    monkeypatch.setattr(application, "DUREE_FIXATION", 0.1)
    monkeypatch.setattr(application, "DUREE_MESURE", 0.4)
    try:
        appli = Application(SuiviSimule(), SystemeSimule(), Reglages(), tmp_path)
    except tkinter.TclError as erreur:
        pytest.skip(f"pas d'écran : {erreur}")
    appli.racine.after(0, appli._tic)
    yield appli
    appli.racine.destroy()


def avancer(appli, duree, chaque_fois=lambda: None):
    fin = time.monotonic() + duree
    while time.monotonic() < fin:
        chaque_fois()
        appli.racine.update()
        time.sleep(0.002)


def calibrer(appli):
    def suivre_la_cible():
        cible = CIBLES[min(len(appli._recolte), len(CIBLES) - 1)]
        appli.suivi.hauteur, appli.suivi.cote = cible.y, cible.x

    appli.demander_calibrage()
    avancer(appli, 0.3)
    appli._commencer_calibrage()
    fin = time.monotonic() + 20
    while appli._ecran is not None and time.monotonic() < fin:
        avancer(appli, 0.05, suivre_la_cible)
    assert appli.calibrage is not None and appli.chemin_calibrage.exists()


def test_parcours_complet(appli):
    calibrer(appli)
    envois = appli.systeme.envois

    appli.suivi.hauteur, appli.suivi.cote = 0.4, 0.5
    avancer(appli, 1)
    envois.clear()
    avancer(appli, 1.5)
    assert envois == []

    appli.suivi.hauteur = 0.92
    avancer(appli, 2)
    assert envois and min(envois) > 0

    # Regarder à côté ou sous l'écran arrête tout.
    for ailleurs in ((0.92, 1.7), (1.6, 0.5)):
        appli.suivi.hauteur, appli.suivi.cote = ailleurs
        avancer(appli, 0.6)
        envois.clear()
        avancer(appli, 1)
        assert envois == []

    appli.suivi.hauteur, appli.suivi.cote = -0.15, 0.5
    avancer(appli, 1)
    envois.clear()
    avancer(appli, 1.5)
    assert envois and max(envois) < 0

    # La pause, la souris ailleurs et une webcam figée arrêtent le défilement.
    appli.systeme.appuis.put("P")
    avancer(appli, 0.2)
    envois.clear()
    avancer(appli, 1.2)
    assert appli.en_pause and envois == []

    appli.basculer_pause()
    appli.systeme.sur_document = False
    avancer(appli, 1.5)
    assert envois == []

    appli.systeme.sur_document = True
    avancer(appli, 0.5)
    assert envois
    appli.suivi.fige = True
    avancer(appli, 0.7)
    envois.clear()
    avancer(appli, 0.5)
    assert envois == []


def test_les_boutons_de_vitesse_sont_retenus(appli):
    avant = appli.reglages.vitesse_max
    appli.changer_vitesse(0.8)
    assert Reglages.charger(appli.chemin_reglages).vitesse_max == pytest.approx(avant * 0.8)
    for _ in range(40):
        appli.changer_vitesse(0.8)
    assert 0 < appli.reglages.vitesse_min < appli.reglages.vitesse_max


def test_calibrage_refuse_puis_annule(appli):
    appli.suivi.visible = False
    appli.demander_calibrage()
    avancer(appli, 0.2)
    appli._commencer_calibrage()
    avancer(appli, 0.55 * len(CIBLES) + 1)
    assert appli.calibrage is None and appli._ecran is not None
    appli._fermer_calibrage()
    avancer(appli, 0.1)
    assert appli._ecran is None and appli.systeme.envois == []


def bouger_main(appli, depart, arrivee, pince=True, duree=0.6):
    debut = time.monotonic()

    def placer():
        fraction = min((time.monotonic() - debut) / duree, 1)
        appli.suivi.mains = [main_simulee(depart + fraction * (arrivee - depart), pince)]

    avancer(appli, duree + 0.2, placer)


def test_la_main_seule_defile_sans_calibrage(appli):
    envois = appli.systeme.envois
    appli.systeme.appuis.put("Y")
    avancer(appli, 0.2)
    assert not appli.reglages.yeux_actifs and appli.suivi.cherche == (False, True)

    bouger_main(appli, 400, 200, pince=False)
    assert envois == []
    # Deux paumes vers le haut : on descend dans le document d'environ deux fois la vitesse.
    bouger_main(appli, 400, 400, duree=0.2)
    bouger_main(appli, 400, 200)
    assert min(envois) > 0 and 700 < sum(envois) <= 960
    # Lâcher puis replacer la main ne fait rien bouger.
    envois.clear()
    bouger_main(appli, 200, 200, pince=False, duree=0.1)
    bouger_main(appli, 200, 400, pince=False)
    assert envois == []
    bouger_main(appli, 200, 200, duree=0.2)
    bouger_main(appli, 200, 400)
    assert max(envois) < 0

    # Mains désactivées : plus rien, et le choix est retenu.
    envois.clear()
    appli.basculer_mains()
    avancer(appli, 0.2)
    bouger_main(appli, 400, 200)
    assert envois == [] and appli.suivi.cherche == (False, False)
    relus = Reglages.charger(appli.chemin_reglages)
    assert (relus.yeux_actifs, relus.mains_actives) == (False, False)


def test_la_main_passe_avant_les_yeux(appli):
    calibrer(appli)
    envois = appli.systeme.envois
    appli.suivi.hauteur, appli.suivi.cote = 0.92, 0.5
    avancer(appli, 1.5)
    assert envois and min(envois) > 0

    # Les yeux demandent de descendre, la main de remonter : la main gagne.
    bouger_main(appli, 200, 200, duree=0.2)
    envois.clear()
    bouger_main(appli, 200, 400)
    assert envois and max(envois) < 0
    # Les yeux attendent un peu après, puis reprennent.
    appli.suivi.mains = []
    avancer(appli, 0.4)
    envois.clear()
    avancer(appli, 0.4)
    assert envois == []
    avancer(appli, 2)
    assert envois and min(envois) > 0

    # Yeux désactivés : regarder en bas ne fait plus rien.
    appli.basculer_yeux()
    avancer(appli, 0.2)
    envois.clear()
    avancer(appli, 1)
    assert envois == []
    # Réactivés, ils n'ont pas besoin d'un nouveau calibrage.
    appli.basculer_yeux()
    assert appli._ecran is None
    avancer(appli, 1.5)
    assert envois


def test_activer_les_yeux_sans_calibrage_le_demande(appli):
    appli.basculer_yeux()
    assert appli._ecran is None
    appli.basculer_yeux()
    assert appli._ecran is not None
    avancer(appli, 0.1)
    assert appli.suivi.cherche == (True, False)
