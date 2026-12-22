"""Vérifie que la fenêtre tient sur l'écran et dessine ce qu'on lui donne."""

import tkinter as tk

import numpy as np
import pytest
from simulation import main_simulee, mesure_simulee

from handcontrole.fenetre import CHOIX_MAINS, CHOIX_YEUX, Fenetre
from handcontrole.reglages import Reglages
from handcontrole.webcam import Apercu, reduire

ACTIONS = (
    "pause", "basculer_yeux", "basculer_mains", "recentrer", "calibrer", "quitter", "changer_reglage",
    "enregistrer", "reglages_par_defaut", "relancer_camera", "mettre_a_jour",
)


@pytest.fixture
def racine():
    try:
        racine = tk.Tk()
    except tk.TclError as erreur:
        pytest.skip(f"pas d'écran : {erreur}")
    yield racine
    racine.destroy()


def creer(racine, reglages=None, zone=(0, 0, 1366, 728)):
    actions = {nom: lambda *_: None for nom in ACTIONS}
    fenetre = Fenetre(racine, reglages or Reglages(), zone, "1.0.0", **actions)
    racine.update()
    return fenetre


@pytest.mark.parametrize("zone", [(0, 0, 1366, 728), (0, 0, 1920, 1040), (0, 0, 1024, 560)])
def test_tout_tient_dans_la_fenetre(racine, zone):
    fenetre = creer(racine, zone=zone)
    fenetre.montrer_etat("Pose la souris sur ton document", "white", True)
    fenetre.montrer_maj("Aucune version publiée, ou dépôt GitHub privé.", "Installer et redémarrer", True, True)
    racine.update()
    largeur, hauteur = racine.winfo_width(), racine.winfo_height()
    assert largeur <= zone[2] and hauteur <= zone[3]
    assert racine.winfo_reqwidth() <= largeur and racine.winfo_reqheight() <= hauteur
    for enfant in fenetre.contenu.winfo_children():
        assert enfant.winfo_reqwidth() <= enfant.winfo_width()
        assert enfant.winfo_reqheight() <= enfant.winfo_height()


@pytest.mark.parametrize("choix", CHOIX_YEUX + CHOIX_MAINS, ids=lambda c: c.nom)
def test_un_curseur_retrouve_sa_valeur(choix):
    defaut = getattr(Reglages, choix.nom)
    assert choix.mini <= defaut <= choix.maxi
    assert choix.valeur(choix.fraction(defaut)) == pytest.approx(defaut, rel=0.01)
    assert (choix.valeur(-1), choix.valeur(2)) == (choix.mini, choix.maxi)


def test_l_image_est_en_miroir_et_garde_ses_proportions():
    image = np.zeros((480, 640, 3), np.uint8)
    image[:, :320] = 255  # moitié gauche blanche
    ppm, largeur, hauteur = reduire(image, (500, 281))
    assert hauteur == 281 and largeur == pytest.approx(375, abs=1)
    pixels = np.frombuffer(ppm[-largeur * hauteur * 3:], np.uint8).reshape(hauteur, largeur, 3)
    assert pixels[:, 5].max() == 0 and pixels[:, -5].min() == 255


def test_la_main_est_dessinee_a_sa_place(racine):
    fenetre = creer(racine)
    ppm, largeur, hauteur = reduire(np.zeros((720, 1280, 3), np.uint8), fenetre.taille_camera)
    main = main_simulee(300, points=((0.25, 0.5),) * 21)
    mesure = mesure_simulee(0.5, np.random.default_rng(1))
    fenetre.montrer_camera(Apercu(1, ppm, largeur, hauteur, mesure, [main]), None, lambda mains: mains[0])
    toile = fenetre.camera
    ronds = [toile.coords(i) for i in toile.find_all() if toile.type(i) == "oval"]
    assert len(ronds) == 21
    # À gauche dans l'image, donc à droite dans le miroir.
    centre = (ronds[0][0] + ronds[0][2]) / 2
    assert centre == pytest.approx(fenetre.taille_camera[0] * 0.75, abs=2)
    textes = [toile.itemcget(i, "text") for i in toile.find_all() if toile.type(i) == "text"]
    assert textes == ["Page tenue"]
