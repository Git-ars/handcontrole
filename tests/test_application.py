"""Fait tourner toute l'application avec un lecteur simulé."""

import time
import tkinter

import pytest
from simulation import SuiviSimule, SystemeSimule, doigt_simule, main_simulee

from handcontrole import application
from handcontrole.application import Application
from handcontrole.calibrage import CIBLES
from handcontrole.maj import MisesAJour
from handcontrole.reglages import Reglages


@pytest.fixture
def appli(tmp_path, monkeypatch):
    monkeypatch.setattr(application, "DUREE_FIXATION", 0.1)
    monkeypatch.setattr(application, "DUREE_MESURE", 0.4)
    try:
        appli = Application(SuiviSimule(), SystemeSimule(), Reglages(), tmp_path, MisesAJour("1.0.0", tmp_path), "1.0.0")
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


def bouger_doigt(appli, depart, arrivee, duree=0.3, attente=0.0):
    debut = time.monotonic()

    def placer():
        fraction = min((time.monotonic() - debut) / duree, 1)
        appli.suivi.mains = [doigt_simule(depart + fraction * (arrivee - depart))]

    avancer(appli, duree + attente, placer)


def test_balayer_avec_l_index_defile(appli):
    envois = appli.systeme.envois
    appli.basculer_yeux()
    bouger_doigt(appli, 400, 400, 0.4)
    # Doigt vers le haut : on descend, et son retour ne fait pas remonter.
    bouger_doigt(appli, 400, 200)
    bouger_doigt(appli, 200, 400)
    bouger_doigt(appli, 400, 400, 1.5)
    assert min(envois) > 0 and 500 < sum(envois) < 1500
    assert not appli.balayage.actif
    # Dans l'autre sens après une pause ; pincer arrête l'élan.
    envois.clear()
    bouger_doigt(appli, 400, 600, attente=0.1)
    assert envois and max(envois) < 0 and appli.balayage.actif
    bouger_main(appli, 460, 460, duree=0.1)
    assert appli.pince.tenue and not appli.balayage.actif

    # Replacer la main après avoir lâché la page ne balaie pas.
    envois.clear()
    bouger_doigt(appli, 600, 400, attente=0.3)
    assert envois == []

    # Désactivé : plus rien, et le choix est retenu.
    avancer(appli, 1)
    appli.fenetre.case_balayage.invoke()
    bouger_doigt(appli, 400, 400, 0.4)
    bouger_doigt(appli, 400, 200, attente=0.3)
    assert envois == [] and not Reglages.charger(appli.chemin_reglages).balayage_actif


def test_le_balayage_passe_avant_les_yeux(appli):
    calibrer(appli)
    envois = appli.systeme.envois
    appli.suivi.hauteur, appli.suivi.cote = 0.92, 0.5
    bouger_doigt(appli, 200, 200, 1.5)
    assert envois and min(envois) > 0
    # Les yeux demandent de descendre, le doigt de remonter : le doigt gagne.
    bouger_doigt(appli, 200, 400, 0.2)
    envois.clear()
    bouger_doigt(appli, 400, 400, 0.8)
    assert envois and max(envois) < 0
    avancer(appli, 3)
    assert envois[-1] > 0


def test_activer_les_yeux_sans_calibrage_le_demande(appli):
    appli.basculer_yeux()
    assert appli._ecran is None
    appli.basculer_yeux()
    assert appli._ecran is not None
    avancer(appli, 0.1)
    assert appli.suivi.cherche == (True, False)


def tirer(appli, nom, fraction):
    """Amène un curseur de la fenêtre à cette fraction de sa longueur."""
    appli.racine.update()
    toile = appli.fenetre.curseurs[nom].toile
    x = round(6 + fraction * (toile.winfo_width() - 12))
    toile.event_generate("<Button-1>", x=x, y=5)
    toile.event_generate("<B1-Motion>", x=x, y=5)
    toile.event_generate("<ButtonRelease-1>", x=x, y=5)
    appli.racine.update()


def test_les_curseurs_changent_le_comportement_et_sont_retenus(appli):
    calibrer(appli)
    envois = appli.systeme.envois
    appli.suivi.hauteur = 0.75
    avancer(appli, 1.5)
    assert envois and min(envois) > 0

    # Zone du bas repoussée tout en bas : le même regard ne fait plus descendre.
    tirer(appli, "seuil_bas", 1)
    avancer(appli, 0.6)
    envois.clear()
    avancer(appli, 0.8)
    assert envois == []

    tirer(appli, "vitesse_min", 0.9)
    assert appli.reglages.vitesse_min == appli.reglages.vitesse_max
    tirer(appli, "vitesse_max", 0.2)
    tirer(appli, "seuil_pince", 0.5)
    appli.fenetre.case_crans.invoke()
    assert appli.molette.pas == 120
    relus = Reglages.charger(appli.chemin_reglages)
    assert relus == appli.reglages
    assert relus.seuil_bas == pytest.approx(0.95) and relus.vitesse_max < 100
    assert appli.bandeau.vitesses[0].cget("text") == f"{relus.vitesse_max:.0f}"

    appli.reglages.camera, appli.reglages.bandeau_x = 2, 0.3
    appli.reglages_par_defaut()
    assert appli.reglages == Reglages(
        camera=2, bandeau_x=0.3, bandeau_y=appli.reglages.bandeau_y
    )
    assert appli.molette.pas == Reglages.pas_molette


def test_la_fenetre_montre_le_point_regarde(appli):
    calibrer(appli)
    montres = []
    appli.fenetre.montrer_regard = lambda point, message: montres.append((point, message))
    appli.suivi.hauteur, appli.suivi.cote = 0.8, 0.2
    avancer(appli, 1)
    (cote, hauteur), message = montres[-1]
    assert hauteur == pytest.approx(0.8, abs=0.12) and cote == pytest.approx(0.2, abs=0.15) and not message
    # En pause aussi, pour pouvoir régler tranquillement.
    appli.basculer_pause()
    appli.suivi.hauteur = 0.2
    avancer(appli, 1)
    assert montres[-1][0][1] == pytest.approx(0.2, abs=0.12)
    appli.suivi.visible = False
    avancer(appli, 0.8)
    assert montres[-1] == (None, "Je ne vois pas tes yeux")


def test_une_camera_en_panne_se_relance_depuis_la_fenetre(appli):
    appli.demander_calibrage()
    avancer(appli, 0.2)
    appli.suivi.erreur = "La webcam ne s'ouvre pas."
    avancer(appli, 0.2)
    assert appli._ecran is None
    assert appli.fenetre.etat.cget("text") == "Caméra indisponible"
    appli.fenetre.bouton_reessayer.invoke()
    appli.fenetre._changer_camera(1)
    assert appli.suivi.relances == [0, 1]
    avancer(appli, 0.2)
    assert appli.fenetre.etat.cget("text") != "Caméra indisponible"


def test_reduite_la_fenetre_ne_demande_plus_d_image(appli):
    avancer(appli, 0.1)
    assert appli.suivi.taille_apercu == appli.fenetre.taille_camera
    appli.racine.withdraw()
    avancer(appli, 0.1)
    assert appli.suivi.taille_apercu is None
    appli.fenetre.ouvrir()
    avancer(appli, 0.2)
    assert appli.suivi.taille_apercu is not None


def test_une_mise_a_jour_installee_redemarre(appli):
    appli.maj.installee = True
    appli.racine.after(3000, appli.racine.quit)
    appli.racine.mainloop()
    assert appli.redemarrer


def test_un_enregistrement_refuse_previent_une_fois_et_continue(appli, monkeypatch):
    messages = []
    monkeypatch.setattr(application.messagebox, "showwarning", lambda titre, texte: messages.append(texte))

    def refuser(*_):
        raise PermissionError("accès refusé")

    monkeypatch.setattr(Reglages, "enregistrer", refuser)
    appli.racine.after(0, appli.basculer_mains)
    avancer(appli, 0.2)
    appli.racine.after(0, appli.basculer_mains)
    avancer(appli, 0.2)
    assert appli.reglages.mains_actives
    assert len(messages) == 1 and "accès refusé" in messages[0]
