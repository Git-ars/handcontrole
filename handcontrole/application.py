"""Relie la webcam, le calibrage, le défilement et les fenêtres."""

from __future__ import annotations

import time
import tkinter as tk
import traceback
from collections import deque
from pathlib import Path
from statistics import median
from tkinter import messagebox

from .calibrage import CIBLES, HORS_ECRAN, Calibrage, CalibrageImpossible, Cible, calibrer
from .defilement import ABSENCE_TOLEREE, FENETRE_LISSAGE, Defileur, Molette
from .fenetre import REGLAGES_AJUSTABLES, TITRE, Fenetre
from .interface import ACTIF, ALERTE, DISCRET, TEXTE, Bandeau, EcranCalibrage, PointCentral
from .mains import Balayage, Main, Pince
from .maj import MisesAJour
from .regard import Mesure
from .reglages import Reglages

PERIODE_MS = 15
IMAGE_PERIMEE = 0.5  # secondes sans nouvelle image avant d'arrêter de défiler
DUREE_FIXATION = 0.9  # temps laissé aux yeux pour rejoindre le point
DUREE_MESURE = 1.1
# Pause des yeux et du balayage après avoir lâché la page : le temps de replacer la main et de pincer encore.
REPOS_YEUX = 1.0

RACCOURCIS = "PYMRCQ"


class Application:
    def __init__(self, suivi, systeme, reglages: Reglages, dossier: Path, maj: MisesAJour, version: str):
        self.suivi = suivi
        self.systeme = systeme
        self.reglages = reglages
        self.maj = maj
        self.redemarrer = False  # vrai quand une mise à jour vient d'être installée
        self.chemin_reglages = dossier / "reglages.json"
        self.chemin_calibrage = dossier / "calibrage.json"
        self.calibrage = Calibrage.charger(self.chemin_calibrage)
        self.defileur = Defileur(reglages)
        self.pince = Pince(reglages)
        self.balayage = Balayage(reglages)
        self.molette = Molette(reglages.pas_molette)

        self.en_pause = False
        self.vitesse = 0.0  # voulue par les yeux
        self._deplacement = 0.0  # voulu par la main, en unités de molette
        self._yeux_en_repos = False
        self._fin_pince = -REPOS_YEUX
        self._fin_balayage = -REPOS_YEUX
        self._numero_image = 0
        self._instant_image = 0.0
        self._dernier_pas = time.monotonic()
        # Points regardés récemment (instant, côté, hauteur), pour les montrer.
        self._regards: deque[tuple[float, float, float]] = deque()
        self._ecran: EcranCalibrage | None = None
        self._point: PointCentral | None = None
        # Étape en cours d'un calibrage ou d'un recentrage.
        self._recolte: list[tuple[Cible, list[Mesure]]] = []
        self._mesures: list[Mesure] = []
        self._debut_cible: float | None = None
        self._enregistrement_signale = False

        self.racine = tk.Tk()
        self.racine.report_callback_exception = self._signaler_panne
        zone = self.systeme.zone_de_travail()
        self.fenetre = Fenetre(
            self.racine,
            reglages,
            zone,
            version,
            pause=self.basculer_pause,
            basculer_yeux=self.basculer_yeux,
            basculer_mains=self.basculer_mains,
            recentrer=self.recentrer,
            calibrer=self.demander_calibrage,
            quitter=self.quitter,
            changer_reglage=self.changer_reglage,
            enregistrer=self._enregistrer_reglages,
            reglages_par_defaut=self.reglages_par_defaut,
            relancer_camera=self.relancer_camera,
            mettre_a_jour=self.maj.continuer,
        )
        self.bandeau = Bandeau(
            self.racine,
            reglages,
            zone,
            pause=self.basculer_pause,
            basculer_yeux=self.basculer_yeux,
            basculer_mains=self.basculer_mains,
            recentrer=self.recentrer,
            calibrer=self.demander_calibrage,
            ouvrir=self.fenetre.ouvrir,
            quitter=self.quitter,
            changer_vitesse=self.changer_vitesse,
            changer_vitesse_main=self.changer_vitesse_main,
            enregistrer_place=self._enregistrer_reglages,
        )
        self.racine.update()
        self.systeme.assombrir_titre(self.racine.winfo_id())
        self.systeme.ne_jamais_activer(self.bandeau.fenetre.winfo_id())
        self._appuis, refuses = self.systeme.ecouter_raccourcis(RACCOURCIS)
        if refuses:
            touches = ", ".join(f"Ctrl+Alt+{lettre}" for lettre in refuses)
            print(f"Déjà pris par un autre logiciel : {touches}. Utilise les boutons du bandeau.")

    def lancer(self) -> None:
        self.suivi.demarrer()
        self.maj.chercher()
        if self.calibrage is None and self.reglages.yeux_actifs:
            self.demander_calibrage()
        self.racine.after(PERIODE_MS, self._tic)
        try:
            self.racine.mainloop()
        finally:
            self.suivi.arreter()
            self.systeme.fermer()

    def quitter(self) -> None:
        self.racine.quit()

    def _signaler_panne(self, genre, erreur, trace) -> None:
        """Sans terminal, une erreur imprévue doit se voir."""
        traceback.print_exception(genre, erreur, trace)
        messagebox.showerror(TITRE, f"Une erreur imprévue arrête le programme :\n{genre.__name__} : {erreur}")
        self.quitter()

    def prevenir(self, texte: str) -> None:
        """Montre un message dès que possible, sans arrêter le programme."""
        self.racine.after_idle(lambda: messagebox.showwarning(TITRE, texte))

    # --- Commandes -------------------------------------------------------

    def basculer_pause(self) -> None:
        self.en_pause = not self.en_pause
        self._arreter_defilement()

    def basculer_yeux(self) -> None:
        self.reglages.yeux_actifs = not self.reglages.yeux_actifs
        self._appliquer_suivis()
        if self.reglages.yeux_actifs and self.calibrage is None:
            self.demander_calibrage()

    def basculer_mains(self) -> None:
        self.reglages.mains_actives = not self.reglages.mains_actives
        self._appliquer_suivis()

    def _appliquer_suivis(self) -> None:
        self._abandonner_recentrage()
        self._arreter_defilement()
        self._enregistrer_reglages()
        self._montrer_reglages()

    def changer_vitesse(self, facteur: float) -> None:
        self.reglages.multiplier_vitesse(facteur)
        self._enregistrer_reglages()
        self._montrer_reglages()

    def changer_vitesse_main(self, facteur: float) -> None:
        self.reglages.multiplier_vitesse_main(facteur)
        self._enregistrer_reglages()
        self._montrer_reglages()

    def changer_reglage(self, nom: str, valeur: float) -> None:
        """Applique tout de suite un réglage de la fenêtre ; elle l'enregistre à la fin du geste."""
        r = self.reglages
        if nom == "vitesse_max":
            r.multiplier_vitesse(valeur / r.vitesse_max)  # garde la vitesse minimale en proportion
        elif nom == "vitesse_min":
            r.vitesse_min = min(valeur, r.vitesse_max)
        else:
            setattr(r, nom, valeur)
        if nom == "pas_molette":
            self.molette.pas = valeur
        elif nom == "camera":
            self.relancer_camera()
        elif nom == "balayage_actif":
            self._arreter_defilement()
        self._montrer_reglages()

    def reglages_par_defaut(self) -> None:
        """Garde la caméra, les suivis actifs et la place du bandeau."""
        for nom in REGLAGES_AJUSTABLES:
            setattr(self.reglages, nom, getattr(Reglages, nom))
        self.molette.pas = self.reglages.pas_molette
        self._enregistrer_reglages()
        self._montrer_reglages()

    def relancer_camera(self) -> None:
        self._abandonner_recentrage()
        self._arreter_defilement()
        self._regards.clear()
        self.suivi.relancer(self.reglages.camera)

    def _montrer_reglages(self) -> None:
        self.bandeau.montrer_reglages()
        self.fenetre.montrer_reglages()

    def _enregistrer_reglages(self) -> None:
        self._enregistrer(self.reglages, self.chemin_reglages)

    def _enregistrer(self, donnees: Reglages | Calibrage, chemin: Path) -> None:
        """Un enregistrement refusé ne doit pas arrêter le programme. Prévient une seule fois."""
        try:
            donnees.enregistrer(chemin)
        except OSError as erreur:
            print(f"Enregistrement impossible : {erreur}")
            if not self._enregistrement_signale:
                self._enregistrement_signale = True
                self.prevenir(
                    "Tes choix ne peuvent pas être enregistrés. Le programme continue, "
                    f"mais il risque de les oublier en se fermant.\n\n{erreur}"
                )

    def demander_calibrage(self) -> None:
        if self._ecran is not None:
            return
        self._abandonner_recentrage()
        self._arreter_defilement()
        self.bandeau.cacher()
        self._ecran = EcranCalibrage(self.racine, self._fermer_calibrage)
        self._ecran.montrer_message(
            "Calibrage",
            "Installe-toi comme pour lire, le visage bien éclairé.\n"
            "Fixe chaque point jusqu'à ce que son cercle se referme.\n"
            "Bouge les yeux, pas la tête. Cela dure environ 25 secondes.\n\n"
            "Échap pour annuler.",
            "Appuie sur Espace pour commencer",
            self._commencer_calibrage,
        )

    def recentrer(self) -> None:
        """Corrige un décalage sans refaire tout le calibrage."""
        if self.calibrage is None or self._ecran is not None or self._point is not None:
            return
        self._arreter_defilement()
        self._point = PointCentral(self.racine)
        self._mesures = []
        self._debut_cible = time.monotonic()

    # --- Boucle ----------------------------------------------------------

    def _tic(self) -> None:
        while not self._appuis.empty():
            self._executer_raccourci(self._appuis.get())

        maintenant = time.monotonic()
        duree = min(maintenant - self._dernier_pas, 0.1)
        self._dernier_pas = maintenant

        if self.maj.installee:
            self.redemarrer = True
            self.quitter()
            return

        mesure_des_yeux = self._ecran is not None or self._point is not None
        self.suivi.choisir(
            yeux=self.reglages.yeux_actifs or mesure_des_yeux,
            mains=self.reglages.mains_actives and not mesure_des_yeux,
        )
        numero, instant, mesure, mains = self.suivi.lire()
        nouvelle = numero != self._numero_image
        if nouvelle:
            self._numero_image = numero
            self._instant_image = instant

        if nouvelle:
            self._noter_regard(instant, mesure)

        if self.suivi.erreur:
            self._signaler_camera()
        elif self._ecran is not None:
            self._suivre_calibrage(maintenant, mesure if nouvelle else None)
        elif self._point is not None:
            self._suivre_recentrage(maintenant, mesure if nouvelle else None)
        else:
            self._defiler(maintenant, duree, mesure, mains, nouvelle)
        self._montrer_fenetre()
        self.racine.after(PERIODE_MS, self._tic)

    def _signaler_camera(self) -> None:
        """La fenêtre explique le problème et permet de réessayer ou de changer de caméra."""
        if self._ecran is not None:
            self._fermer_calibrage()
            self.fenetre.ouvrir()
        self._abandonner_recentrage()
        self._arreter_defilement()
        self._afficher("Caméra indisponible", ALERTE, None, self.en_pause)

    def _afficher(self, texte: str, couleur: str, position: float | None, en_pause: bool) -> None:
        self.bandeau.afficher(texte, couleur, position, en_pause)
        self.fenetre.montrer_etat(texte, couleur, en_pause)

    def _noter_regard(self, instant: float, mesure: Mesure | None) -> None:
        point = self.calibrage.point_regarde(mesure) if self.calibrage is not None else None
        if point is not None:
            self._regards.append((instant, *point))
        # Un clignement garde le dernier point, une absence plus longue l'efface.
        duree = FENETRE_LISSAGE if point is not None else ABSENCE_TOLEREE
        while self._regards and instant - self._regards[0][0] > duree:
            self._regards.popleft()

    def _montrer_fenetre(self) -> None:
        visible = self.fenetre.visible and self._ecran is None
        self.suivi.montrer(self.fenetre.taille_camera if visible else None)
        if not visible:
            return
        self.fenetre.montrer_camera(self.suivi.lire_apercu(), self.suivi.erreur, self.pince.tenue_par)
        point, message = None, ""
        if not self.reglages.yeux_actifs:
            message = "Suivi des yeux désactivé"
        elif self.calibrage is None:
            message = "Calibrage nécessaire"
        elif self._regards and not self.suivi.erreur:
            point = median(r[1] for r in self._regards), median(r[2] for r in self._regards)
        else:
            message = "Je ne vois pas tes yeux"
        self.fenetre.montrer_regard(point, message)
        self.fenetre.montrer_maj(self.maj.texte, self.maj.bouton, not self.maj.occupe, self.maj.alerte)

    def _executer_raccourci(self, lettre: str) -> None:
        if lettre == "Q":
            self.quitter()
        elif lettre == "C":
            self.demander_calibrage()
        elif self._ecran is None:
            if lettre == "P":
                self.basculer_pause()
            elif lettre == "Y":
                self.basculer_yeux()
            elif lettre == "M":
                self.basculer_mains()
            elif lettre == "R":
                self.recentrer()

    def _defiler(
        self, maintenant: float, duree: float, mesure: Mesure | None, mains: list[Main], nouvelle: bool
    ) -> None:
        if self._numero_image == 0:
            self._afficher("Démarrage de la caméra...", DISCRET, None, self.en_pause)
            return
        if nouvelle:
            if self.reglages.mains_actives:
                self._suivre_mains(mains)
            if self.reglages.yeux_actifs and self.calibrage is not None:
                self._suivre_yeux(mesure)
        elif maintenant - self._instant_image > IMAGE_PERIMEE:
            self._arreter_defilement()

        texte, couleur = self._etat()
        position = self.defileur.position
        if position == HORS_ECRAN:
            position = None
        if self.en_pause:
            self._deplacement = 0.0
            self._afficher("En pause", ALERTE, position, True)
            return

        main_defile = self.pince.tenue or self.balayage.actif
        if main_defile:
            elan = self._sens_main * self.balayage.avancer(duree) * self.reglages.vitesse_balayage
            unites = self.molette.ajouter(self._deplacement + elan)
        else:
            unites = self.molette.avancer(self.vitesse, duree)
        self._deplacement = 0.0
        if (self.vitesse or main_defile) and not self.systeme.souris_sur_fenetre_active():
            self.molette.vider()
            texte, couleur = "Pose la souris sur ton document", ALERTE
        elif unites:
            self.systeme.defiler(unites)
        self._afficher(texte, couleur, position, False)

    @property
    def _sens_main(self) -> int:
        # Main vers le haut (négatif) : la page monte avec elle, donc on descend dans le document.
        return 1 if self.reglages.main_inversee else -1

    def _suivre_mains(self, mains: list[Main]) -> None:
        tenait = self.pince.tenue
        self._deplacement += self._sens_main * self.pince.mettre_a_jour(self._instant_image, mains) * self.reglages.vitesse_main
        if self.pince.tenue:
            self._fin_pince = self._instant_image
        if self.pince.tenue != tenait:
            self.molette.vider()
        self._suivre_balayage(mains)

    def _suivre_balayage(self, mains: list[Main]) -> None:
        # Pincer arrête l'élan ; ensuite, la main qui se replace ne doit pas passer pour un balayage.
        if not self.reglages.balayage_actif or self._instant_image - self._fin_pince < REPOS_YEUX:
            self.balayage.reinitialiser()
            return
        balayait = self.balayage.actif
        avance = self.balayage.mettre_a_jour(self._instant_image, mains)
        self._deplacement += self._sens_main * avance * self.reglages.vitesse_balayage
        if self.balayage.actif:
            self._fin_balayage = self._instant_image
            if not balayait:
                self.molette.vider()

    def _suivre_yeux(self, mesure: Mesure | None) -> None:
        # La main passe avant les yeux, sinon les deux se contrediraient.
        self._yeux_en_repos = self._instant_image - max(self._fin_pince, self._fin_balayage) < REPOS_YEUX
        if self._yeux_en_repos:
            self.vitesse = 0.0
            self.defileur.reinitialiser()
            return
        regard = self.calibrage.position(mesure, self.reglages.marge_ecran)
        self.vitesse = self.defileur.mettre_a_jour(self._instant_image, regard)

    def _etat(self) -> tuple[str, str]:
        """Texte et couleur qui disent ce que fait le programme."""
        r = self.reglages
        if self.pince.tenue:
            return "Page tenue : bouge la main", ACTIF
        if self.balayage.actif:
            return "La page suit ton doigt", ACTIF
        if not r.yeux_actifs and not r.mains_actives:
            return "Yeux et mains désactivés", DISCRET
        if self.pince.main_vue and (not r.yeux_actifs or self._yeux_en_repos or self.calibrage is None):
            if self.balayage.doigt_vu:
                return "Doigt vu : balaie pour défiler", TEXTE
            return "Main vue : pince pour défiler", TEXTE
        if not r.yeux_actifs:
            return "Montre ta main à la caméra", DISCRET
        if self.calibrage is None:
            return "Calibrage nécessaire", ALERTE
        if self._yeux_en_repos:
            return "Lecture", TEXTE
        if self.defileur.position == HORS_ECRAN:
            return "Tu regardes ailleurs", DISCRET
        if self.defileur.position is None:
            return "Je ne vois pas tes yeux", ALERTE
        if self.vitesse > 0:
            return "▼ Descend", ACTIF
        if self.vitesse < 0:
            return "▲ Remonte", ACTIF
        return ("Lecture (main vue)" if self.pince.main_vue else "Lecture"), TEXTE

    def _arreter_defilement(self) -> None:
        self.vitesse = 0.0
        self._deplacement = 0.0
        self._yeux_en_repos = False
        self._fin_pince = -REPOS_YEUX
        self._fin_balayage = -REPOS_YEUX
        self.defileur.reinitialiser()
        self.pince.reinitialiser()
        self.balayage.reinitialiser()
        self.molette.vider()

    # --- Calibrage -------------------------------------------------------

    def _commencer_calibrage(self) -> None:
        if self._numero_image == 0:
            return  # la caméra n'est pas encore prête : on attend un nouvel appui
        self._ecran.fenetre.unbind("<space>")
        self._recolte = []
        self._mesures = []
        self._debut_cible = time.monotonic()

    def _suivre_calibrage(self, maintenant: float, mesure: Mesure | None) -> None:
        if self._debut_cible is None:
            return
        cible = CIBLES[len(self._recolte)]
        if not self._mesurer(maintenant, mesure):
            consigne = "Pour cette seconde partie, décale un peu ta tête." if cible.passage == 1 else ""
            ecoule = maintenant - self._debut_cible - DUREE_FIXATION
            self._ecran.montrer_cible(cible, min(max(ecoule / DUREE_MESURE, 0.0), 1.0), consigne)
            return
        self._recolte.append((cible, self._mesures))
        self._mesures = []
        self._debut_cible = maintenant
        if len(self._recolte) == len(CIBLES):
            self._debut_cible = None
            self._terminer_calibrage()

    def _mesurer(self, maintenant: float, mesure: Mesure | None) -> bool:
        """Garde la mesure une fois le regard posé ; renvoie True quand c'est fini."""
        ecoule = maintenant - self._debut_cible - DUREE_FIXATION
        if ecoule >= 0 and mesure is not None:
            self._mesures.append(mesure)
        return ecoule >= DUREE_MESURE

    def _terminer_calibrage(self) -> None:
        try:
            resultat = calibrer(self._recolte)
        except CalibrageImpossible as erreur:
            self._proposer_reprise(f"{erreur}\nVérifie l'éclairage et la position de la caméra.")
            return
        print(f"Erreur moyenne du calibrage : {resultat.erreur:.0%} de la hauteur de l'écran")
        if not resultat.est_fiable:
            self._proposer_reprise(
                f"L'erreur moyenne est de {resultat.erreur:.0%} de la hauteur de l'écran, c'est trop.\n"
                "Éclaire ton visage de face, évite les reflets sur les lunettes\n"
                "et fixe bien chaque point."
            )
            return
        self.calibrage = resultat
        self._enregistrer(self.calibrage, self.chemin_calibrage)
        self._fermer_calibrage()

    def _proposer_reprise(self, explication: str) -> None:
        self._ecran.montrer_message(
            "Le calibrage n'est pas assez précis",
            f"{explication}\n\nÉchap pour abandonner.",
            "Appuie sur Espace pour recommencer",
            self._commencer_calibrage,
        )

    def _fermer_calibrage(self) -> None:
        self._debut_cible = None
        self._ecran.fermer()
        self._ecran = None
        self._arreter_defilement()
        self.bandeau.montrer()

    # --- Recentrage ------------------------------------------------------

    def _suivre_recentrage(self, maintenant: float, mesure: Mesure | None) -> None:
        self._afficher("Fixe le point au centre", TEXTE, None, self.en_pause)
        if not self._mesurer(maintenant, mesure):
            return
        if self.calibrage.recentrer(self._mesures):
            self._enregistrer(self.calibrage, self.chemin_calibrage)
        self._abandonner_recentrage()

    def _abandonner_recentrage(self) -> None:
        if self._point is not None:
            self._point.fermer()
            self._point = None
        self._debut_cible = None
