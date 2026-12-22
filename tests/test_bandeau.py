"""Déplace le bandeau avec de vrais événements de souris."""

import tkinter as tk

import pytest

from handcontrole.interface import Bandeau
from handcontrole.reglages import Reglages

ZONE = (0, 0, 1000, 700)


@pytest.fixture
def racine():
    try:
        racine = tk.Tk()
    except tk.TclError as erreur:
        pytest.skip(f"pas d'écran : {erreur}")
    racine.withdraw()
    yield racine
    racine.destroy()


def creer(racine, reglages, appels=None):
    def noter(nom):
        return lambda *_: appels.append(nom) if appels is not None else None

    noms = (
        "pause", "basculer_yeux", "basculer_mains", "recentrer", "calibrer", "ouvrir", "quitter",
        "changer_vitesse", "changer_vitesse_main", "enregistrer_place",
    )
    bandeau = Bandeau(racine, reglages, ZONE, **{nom: noter(nom) for nom in noms})
    racine.update()
    return bandeau


def cadre(bandeau):
    f = bandeau.fenetre
    f.update()
    return f.winfo_x(), f.winfo_y(), f.winfo_width(), f.winfo_height()


def glisser(bandeau, x, y):
    """Tient le bandeau par son texte et amène son coin en (x, y)."""
    poignee = bandeau.bouton_montrer if bandeau.reglages.bandeau_masque else bandeau.etat
    gauche, haut, _, _ = cadre(bandeau)
    prise = (poignee.winfo_rootx() + 3, poignee.winfo_rooty() + 3)
    arrivee = (prise[0] + x - gauche, prise[1] + y - haut)
    poignee.event_generate("<Button-1>", x=3, y=3, rootx=prise[0], rooty=prise[1])
    poignee.event_generate("<B1-Motion>", rootx=arrivee[0], rooty=arrivee[1])
    poignee.event_generate("<ButtonRelease-1>", rootx=arrivee[0], rooty=arrivee[1])
    bandeau.fenetre.update()


@pytest.mark.parametrize("coin, vertical", [
    ((0, 300), True), ((-150, 300), True), ((900, 250), True), ((300, 5), False), ((300, 690), False),
])
def test_le_sens_suit_le_bord_et_tout_reste_visible(racine, coin, vertical):
    for depart in (False, True):
        bandeau = creer(racine, Reglages(bandeau_vertical=depart, bandeau_x=0.5, bandeau_y=0.5))
        glisser(bandeau, *coin)
        x, y, largeur, hauteur = cadre(bandeau)
        assert (hauteur > largeur) is vertical
        assert 0 <= x <= ZONE[2] - largeur and 0 <= y <= ZONE[3] - hauteur
        bord = min(x, ZONE[2] - x - largeur) if vertical else min(y, ZONE[3] - y - hauteur)
        assert bord <= 10
        # Le contenu tient dans la fenêtre, même avec le libellé le plus long.
        bandeau.reglages.vitesse_max, bandeau.reglages.vitesse_main = 3000, 6000
        bandeau.montrer_reglages()
        bandeau.afficher("Pose la souris sur ton document", "white", 0.5, True)
        bandeau.fenetre.update()
        assert bandeau._contenu.winfo_reqwidth() <= largeur
        assert bandeau._contenu.winfo_reqheight() <= hauteur


def test_au_milieu_il_reste_ou_on_le_pose_sans_changer_de_sens(racine):
    for vertical in (False, True):
        bandeau = creer(racine, Reglages(bandeau_vertical=vertical, bandeau_x=0.9, bandeau_y=0.5))
        glisser(bandeau, 280, 200)
        x, y, largeur, hauteur = cadre(bandeau)
        assert (x, y) == (280, 200) and (hauteur > largeur) is vertical


def test_la_place_est_retrouvee_au_lancement_suivant(racine, tmp_path):
    chemin = tmp_path / "reglages.json"
    reglages, appels = Reglages(), []
    premier = creer(racine, reglages, appels)
    glisser(premier, 0, 200)
    assert appels == ["enregistrer_place"]
    reglages.enregistrer(chemin)
    second = creer(racine, Reglages.charger(chemin))
    assert cadre(second) == pytest.approx(cadre(premier), abs=1)


def test_les_boutons_marchent_dans_les_deux_sens(racine):
    for vertical in (False, True):
        appels = []
        bandeau = creer(racine, Reglages(bandeau_vertical=vertical), appels)
        for bouton in (bandeau.bouton_pause, *bandeau.interrupteurs):
            bouton.event_generate("<Button-1>")
            bouton.event_generate("<ButtonRelease-1>")
        racine.update()
        assert appels == ["pause", "basculer_yeux", "basculer_mains"]


def test_les_interrupteurs_montrent_ce_qui_est_actif(racine):
    bandeau = creer(racine, Reglages(yeux_actifs=False))
    assert [i.cget("text") for i in bandeau.interrupteurs] == ["Yeux : non", "Mains : oui"]
    bandeau.reglages.yeux_actifs, bandeau.reglages.mains_actives = True, False
    bandeau.montrer_reglages()
    assert [i.cget("text") for i in bandeau.interrupteurs] == ["Yeux : oui", "Mains : non"]


def cliquer(bouton):
    bouton.event_generate("<Button-1>", x=3, y=3, rootx=503, rooty=503)
    bouton.event_generate("<B1-Motion>", rootx=505, rooty=504)  # la main tremble un peu
    bouton.event_generate("<ButtonRelease-1>", rootx=505, rooty=504)
    bouton.winfo_toplevel().update()


@pytest.mark.parametrize("vertical, x", [(False, 0.98), (True, 1.0), (True, 0.0)])
def test_masquer_puis_reafficher(racine, vertical, x):
    appels = []
    bandeau = creer(racine, Reglages(bandeau_vertical=vertical, bandeau_x=x), appels)
    avant = cadre(bandeau)

    bandeau.masquer(True)
    gauche, _, largeur, hauteur = cadre(bandeau)
    assert max(largeur, hauteur) < 80
    assert bandeau._contenu.winfo_reqwidth() <= largeur
    assert bandeau._contenu.winfo_reqheight() <= hauteur
    if vertical:  # reste collé au même bord
        assert min(gauche, ZONE[2] - gauche - largeur) <= 10
    # L'application continue de mettre à jour l'état et la vitesse sans erreur.
    bandeau.afficher("▼ Descend", "green", 0.9, False)

    cliquer(bandeau.bouton_montrer)
    assert cadre(bandeau) == pytest.approx(avant, abs=1)
    assert bandeau.etat.cget("text") == "▼ Descend"
    assert appels == ["enregistrer_place"] * 2


def test_glisser_le_petit_bouton_le_deplace_sans_reafficher(racine):
    bandeau = creer(racine, Reglages(bandeau_masque=True))
    glisser(bandeau, 0, 300)
    assert bandeau.reglages.bandeau_masque
    assert cadre(bandeau)[0] <= 10
    # Il se rouvre dans le sens du bord où on l'a posé.
    cliquer(bandeau.bouton_montrer)
    _, _, largeur, hauteur = cadre(bandeau)
    assert hauteur > largeur
