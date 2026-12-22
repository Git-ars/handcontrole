"""Relie la webcam, le calibrage, le défilement et les fenêtres."""

from __future__ import annotations

import time
import tkinter as tk
from pathlib import Path
from tkinter import messagebox

from .calibrage import CIBLES, HORS_ECRAN, Calibrage, CalibrageImpossible, Cible, calibrer
from .defilement import Defileur, Molette
from .interface import ACTIF, ALERTE, DISCRET, TEXTE, Bandeau, EcranCalibrage, PointCentral
from .regard import Mesure
from .reglages import Reglages

PERIODE_MS = 15
IMAGE_PERIMEE = 0.5  # secondes sans nouvelle image avant d'arrêter de défiler
DUREE_FIXATION = 0.9  # temps laissé aux yeux pour rejoindre le point
DUREE_MESURE = 1.1

RACCOURCIS = "PRCQ"


class Application:
    def __init__(self, suivi, systeme, reglages: Reglages, dossier: Path):
        self.suivi = suivi
        self.systeme = systeme
        self.reglages = reglages
        self.chemin_reglages = dossier / "reglages.json"
        self.chemin_calibrage = dossier / "calibrage.json"
        self.calibrage = Calibrage.charger(self.chemin_calibrage)
        self.defileur = Defileur(reglages)
        self.molette = Molette(reglages.pas_molette)

        self.en_pause = False
        self.vitesse = 0.0
        self._numero_image = 0
        self._instant_image = 0.0
        self._dernier_pas = time.monotonic()
        self._ecran: EcranCalibrage | None = None
        self._point: PointCentral | None = None
        # Étape en cours d'un calibrage ou d'un recentrage.
        self._recolte: list[tuple[Cible, list[Mesure]]] = []
        self._mesures: list[Mesure] = []
        self._debut_cible: float | None = None

        self.racine = tk.Tk()
        self.racine.withdraw()
        self.bandeau = Bandeau(
            self.racine,
            reglages,
            self.systeme.zone_de_travail(),
            pause=self.basculer_pause,
            recentrer=self.recentrer,
            calibrer=self.demander_calibrage,
            quitter=self.quitter,
            changer_vitesse=self.changer_vitesse,
            enregistrer_place=self._enregistrer_reglages,
        )
        self.racine.update()
        self.systeme.ne_jamais_activer(self.bandeau.fenetre.winfo_id())
        self._appuis, refuses = self.systeme.ecouter_raccourcis(RACCOURCIS)
        if refuses:
            touches = ", ".join(f"Ctrl+Alt+{lettre}" for lettre in refuses)
            print(f"Déjà pris par un autre logiciel : {touches}. Utilise les boutons du bandeau.")

    def lancer(self) -> None:
        self.suivi.demarrer()
        if self.calibrage is None:
            self.demander_calibrage()
        self.racine.after(PERIODE_MS, self._tic)
        try:
            self.racine.mainloop()
        finally:
            self.suivi.arreter()
            self.systeme.fermer()

    def quitter(self) -> None:
        self.racine.quit()

    # --- Commandes -------------------------------------------------------

    def basculer_pause(self) -> None:
        self.en_pause = not self.en_pause
        self._arreter_defilement()

    def changer_vitesse(self, facteur: float) -> None:
        self.reglages.multiplier_vitesse(facteur)
        self._enregistrer_reglages()
        self.bandeau.montrer_vitesse()

    def _enregistrer_reglages(self) -> None:
        self.reglages.enregistrer(self.chemin_reglages)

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

        if self.suivi.erreur:
            self.racine.withdraw()
            messagebox.showerror("handcontrole", self.suivi.erreur)
            self.quitter()
            return

        numero, instant, mesure = self.suivi.lire()
        nouvelle = numero != self._numero_image
        if nouvelle:
            self._numero_image = numero
            self._instant_image = instant

        if self._ecran is not None:
            self._suivre_calibrage(maintenant, mesure if nouvelle else None)
        elif self._point is not None:
            self._suivre_recentrage(maintenant, mesure if nouvelle else None)
        else:
            self._defiler(maintenant, duree, mesure, nouvelle)
        self.racine.after(PERIODE_MS, self._tic)

    def _executer_raccourci(self, lettre: str) -> None:
        if lettre == "Q":
            self.quitter()
        elif lettre == "C":
            self.demander_calibrage()
        elif self._ecran is None:
            if lettre == "P":
                self.basculer_pause()
            elif lettre == "R":
                self.recentrer()

    def _defiler(self, maintenant: float, duree: float, mesure: Mesure | None, nouvelle: bool) -> None:
        if self.calibrage is None:
            self.bandeau.afficher("Calibrage nécessaire", ALERTE, None, self.en_pause)
            return
        if self._numero_image == 0:
            self.bandeau.afficher("Démarrage de la caméra...", DISCRET, None, self.en_pause)
            return
        if nouvelle:
            regard = self.calibrage.position(mesure, self.reglages.marge_ecran)
            self.vitesse = self.defileur.mettre_a_jour(self._instant_image, regard)
        elif maintenant - self._instant_image > IMAGE_PERIMEE:
            self._arreter_defilement()

        position = self.defileur.position
        ailleurs = position == HORS_ECRAN
        if ailleurs:
            position = None
        if self.en_pause:
            self.bandeau.afficher("En pause", ALERTE, position, True)
            return
        if ailleurs:
            self.bandeau.afficher("Tu regardes ailleurs", DISCRET, None, False)
            return
        if position is None:
            self.bandeau.afficher("Je ne vois pas tes yeux", ALERTE, None, False)
            return
        if self.vitesse and not self.systeme.souris_sur_fenetre_active():
            self.molette.avancer(0, 0)
            self.bandeau.afficher("Pose la souris sur ton document", ALERTE, position, False)
            return

        unites = self.molette.avancer(self.vitesse, duree)
        if unites:
            self.systeme.defiler(unites)
        if self.vitesse > 0:
            self.bandeau.afficher("▼ Descend", ACTIF, position, False)
        elif self.vitesse < 0:
            self.bandeau.afficher("▲ Remonte", ACTIF, position, False)
        else:
            self.bandeau.afficher("Lecture", TEXTE, position, False)

    def _arreter_defilement(self) -> None:
        self.vitesse = 0.0
        self.defileur.reinitialiser()
        self.molette.avancer(0, 0)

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
        self.calibrage.enregistrer(self.chemin_calibrage)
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
        self.bandeau.afficher("Fixe le point au centre", TEXTE, None, self.en_pause)
        if not self._mesurer(maintenant, mesure):
            return
        if self.calibrage.recentrer(self._mesures):
            self.calibrage.enregistrer(self.chemin_calibrage)
        self._abandonner_recentrage()

    def _abandonner_recentrage(self) -> None:
        if self._point is not None:
            self._point.fermer()
            self._point = None
        self._debut_cible = None
