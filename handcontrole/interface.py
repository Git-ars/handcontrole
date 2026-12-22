"""Fenêtres : calibrage en plein écran et petit bandeau d'état."""

from __future__ import annotations

import tkinter as tk
from collections.abc import Callable

from .calibrage import HAUTEUR_CAMERA, Cible
from .reglages import Reglages

FOND = "#14181f"
TEXTE = "#e8ecf1"
DISCRET = "#8a94a3"
ACCENT = "#4cc2ff"
ACTIF = "#5bd68a"
ALERTE = "#ffb454"
POLICE = "Segoe UI"


def echelle(racine: tk.Tk) -> float:
    """Agrandissement choisi dans Windows : 1.5 pour 150 %."""
    return racine.winfo_fpixels("1i") / 96


class EcranCalibrage:
    """Plein écran qui montre où regarder."""

    def __init__(self, racine: tk.Tk, annuler: Callable[[], None]):
        self.fenetre = tk.Toplevel(racine, bg=FOND)
        self.fenetre.title("Calibrage")
        self.echelle = echelle(racine)
        self.largeur = racine.winfo_screenwidth()
        self.hauteur = racine.winfo_screenheight()
        self.fenetre.geometry(f"{self.largeur}x{self.hauteur}+0+0")
        self.fenetre.attributes("-fullscreen", True)
        self.fenetre.attributes("-topmost", True)
        self.fenetre.bind("<Escape>", lambda _: annuler())
        self.fenetre.protocol("WM_DELETE_WINDOW", annuler)
        self.toile = tk.Canvas(self.fenetre, bg=FOND, highlightthickness=0)
        self.toile.pack(fill="both", expand=True)
        self.fenetre.focus_force()

    def montrer_message(self, titre: str, lignes: str, bouton: str, action: Callable[[], None]) -> None:
        self.toile.delete("all")
        x, y, e = self.largeur / 2, self.hauteur / 2, self.echelle
        self.toile.create_text(x, y - 150 * e, text=titre, fill=TEXTE, font=(POLICE, 28, "bold"))
        self.toile.create_text(x, y, text=lignes, fill=TEXTE, font=(POLICE, 15), justify="center")
        self.toile.create_text(x, y + 160 * e, text=bouton, fill=ACCENT, font=(POLICE, 17, "bold"))
        self.fenetre.bind("<space>", lambda _: action())

    def montrer_cible(self, cible: Cible, avancement: float, consigne: str) -> None:
        """`avancement` va de 0 à 1 ; le cercle se referme pendant la mesure."""
        self.toile.delete("all")
        x, e = cible.x * self.largeur, self.echelle
        if cible.est_camera:
            y = 70 * e
            self.toile.create_line(x, y, x, 12 * e, fill=ACCENT, width=6, arrow="last", arrowshape=(22, 26, 10))
            self.toile.create_text(
                x, y + 24 * e, text="Regarde la caméra, au-dessus de l'écran", fill=TEXTE, font=(POLICE, 17, "bold")
            )
            gauche, barre = x - 80 * e, y + 50 * e
            self.toile.create_rectangle(
                gauche, barre, gauche + 160 * e * avancement, barre + 4 * e, fill=ACCENT, width=0
            )
        else:
            y = cible.y * self.hauteur
            rayon = (10 + 26 * (1 - avancement)) * e
            self.toile.create_oval(x - rayon, y - rayon, x + rayon, y + rayon, outline=ACCENT, width=3)
            self.toile.create_oval(x - 6 * e, y - 6 * e, x + 6 * e, y + 6 * e, fill=TEXTE, width=0)
        if consigne:
            # Loin du point regardé, pour ne pas attirer les yeux.
            y_consigne = self.hauteur * (0.85 if cible.y < 0.5 else 0.15)
            self.toile.create_text(
                self.largeur / 2, y_consigne, text=consigne, fill=DISCRET, font=(POLICE, 14), justify="center"
            )

    def fermer(self) -> None:
        self.fenetre.destroy()


class PointCentral:
    """Point affiché au centre pendant le recentrage."""

    TAILLE = 60

    def __init__(self, racine: tk.Tk):
        self.fenetre = tk.Toplevel(racine, bg=FOND)
        self.fenetre.title("Recentrage")
        self.fenetre.overrideredirect(True)
        self.fenetre.attributes("-topmost", True)
        t = round(self.TAILLE * echelle(racine))
        x = (racine.winfo_screenwidth() - t) // 2
        y = (racine.winfo_screenheight() - t) // 2
        self.fenetre.geometry(f"{t}x{t}+{x}+{y}")
        toile = tk.Canvas(self.fenetre, bg=FOND, highlightthickness=0)
        toile.pack(fill="both", expand=True)
        toile.create_oval(t / 6, t / 6, t * 5 / 6, t * 5 / 6, outline=ACCENT, width=3)
        toile.create_oval(t * 0.4, t * 0.4, t * 0.6, t * 0.6, fill=TEXTE, width=0)

    def fermer(self) -> None:
        self.fenetre.destroy()


class Bandeau:
    """Petite barre toujours visible : jauge du regard, état, suivis et boutons.

    On la déplace en la faisant glisser. Posée contre un côté de l'écran elle devient
    verticale, contre le haut ou le bas elle devient horizontale. Masquée, il n'en reste
    qu'un petit bouton pour la réafficher.
    """

    TAILLE_HORIZONTALE = (490, 90)
    TAILLE_VERTICALE = (124, 424)
    TAILLE_MASQUEE = (34, 30)
    JAUGE_HAUT, JAUGE_BAS = 6, 84
    DISTANCE_BORD = 30  # en dessous, le bandeau se colle au bord
    ECART_BORD = 6
    MOUVEMENT_MINIMAL = 5  # en dessous, un appui est un clic et non un déplacement

    def __init__(
        self,
        racine: tk.Tk,
        reglages: Reglages,
        zone: tuple[int, int, int, int],
        pause: Callable[[], None],
        basculer_yeux: Callable[[], None],
        basculer_mains: Callable[[], None],
        recentrer: Callable[[], None],
        calibrer: Callable[[], None],
        ouvrir: Callable[[], None],
        quitter: Callable[[], None],
        changer_vitesse: Callable[[float], None],
        changer_vitesse_main: Callable[[float], None],
        enregistrer_place: Callable[[], None],
    ):
        self.reglages = reglages
        self.zone = zone  # partie de l'écran sans la barre des tâches : x, y, largeur, hauteur
        self.echelle = echelle(racine)
        self._actions = (
            ("Recentrer", recentrer),
            ("Calibrer", calibrer),
            ("Réglages", ouvrir),
            ("Masquer", lambda: self.masquer(True)),
            ("Quitter", quitter),
        )
        self._pause = pause
        self._suivis = (
            ("Yeux", basculer_yeux, changer_vitesse),
            ("Mains", basculer_mains, changer_vitesse_main),
        )
        self._enregistrer_place = enregistrer_place
        self._saisie: tuple[int, int] | None = None
        self._affiche = ("", TEXTE, None, False)

        self.fenetre = tk.Toplevel(racine, bg=FOND)
        self.fenetre.title("Bandeau")  # sinon il porte le même nom que la fenêtre principale
        self.fenetre.protocol("WM_DELETE_WINDOW", quitter)
        self.fenetre.overrideredirect(True)
        self.fenetre.attributes("-topmost", True)
        self._contenu: tk.Frame | None = None
        self._construire()
        self._replacer()

    # --- Contenu ---------------------------------------------------------

    def _taille(self) -> tuple[int, int]:
        if self.reglages.bandeau_masque:
            taille = self.TAILLE_MASQUEE
        elif self.reglages.bandeau_vertical:
            taille = self.TAILLE_VERTICALE
        else:
            taille = self.TAILLE_HORIZONTALE
        return round(taille[0] * self.echelle), round(taille[1] * self.echelle)

    def _construire(self) -> None:
        """Crée le contenu dans le sens voulu, à la place de l'ancien."""
        if self._contenu is not None:
            self._contenu.destroy()
        self._contenu = tk.Frame(self.fenetre, bg=FOND)
        self._contenu.pack(fill="both", expand=True)
        if self.reglages.bandeau_masque:
            self._construire_masque()
        else:
            self._construire_complet()
        self.afficher(*self._affiche)

    def _construire_masque(self) -> None:
        self.bouton_montrer = tk.Label(
            self._contenu, text="☰", bg=FOND, fg=ACCENT, font=(POLICE, 12), cursor="hand2"
        )
        self.bouton_montrer.pack(fill="both", expand=True)
        self._rendre_deplacable(self.bouton_montrer, clic=lambda: self.masquer(False))

    def _construire_complet(self) -> None:
        vertical = self.reglages.bandeau_vertical
        e = self.echelle
        self.jauge = tk.Canvas(
            self._contenu, width=26 * e, height=self.TAILLE_HORIZONTALE[1] * e, bg=FOND, highlightthickness=0
        )
        self.jauge.pack(side="top" if vertical else "left", padx=0 if vertical else (6, 0))
        self.jauge.create_line(13 * e, self.JAUGE_HAUT * e, 13 * e, self.JAUGE_BAS * e, fill=DISCRET, width=2)
        self.traits = [self.jauge.create_line(0, 0, 0, 0, fill=DISCRET) for _ in range(2)]
        self.curseur = self.jauge.create_oval(0, 0, 0, 0, fill=ACCENT, width=0, state="hidden")

        colonne = tk.Frame(self._contenu, bg=FOND)
        colonne.pack(side="left", fill="both", expand=True, padx=6, pady=(0, 6) if vertical else 6)
        self.etat = tk.Label(colonne, bg=FOND, fg=TEXTE, font=(POLICE, 11, "bold"))
        if vertical:
            # Hauteur fixe, pour que les boutons ne bougent pas quand le texte change.
            self.etat.config(height=3, wraplength=(self.TAILLE_VERTICALE[0] - 14) * e)
            self.etat.pack(fill="x")
        else:
            self.etat.pack(anchor="w")

        # Pour chaque suivi : un bouton marche / arrêt et sa vitesse.
        suivis = tk.Frame(colonne, bg=FOND)
        suivis.pack(fill="x")
        self.interrupteurs: list[tk.Label] = []
        self.vitesses: list[tk.Label] = []
        cadres = []
        for nom, basculer, changer_vitesse in self._suivis:
            suivi = tk.Frame(suivis, bg=FOND)
            suivi.pack(**({"pady": (0, 4)} if vertical else {"side": "left", "padx": (0, 18)}))
            interrupteur = self._bouton(suivi, nom, basculer)
            interrupteur.config(width=9, anchor="center" if vertical else "w")
            interrupteur.pack(side="top" if vertical else "left")
            self._bouton(suivi, " − ", lambda f=changer_vitesse: f(0.8)).pack(side="left")
            vitesse = tk.Label(suivi, bg=FOND, fg=DISCRET, font=(POLICE, 10), width=4)
            vitesse.pack(side="left")
            self._bouton(suivi, " + ", lambda f=changer_vitesse: f(1.25)).pack(side="left")
            self.interrupteurs.append(interrupteur)
            self.vitesses.append(vitesse)
            cadres.append(suivi)

        boutons = tk.Frame(colonne, bg=FOND)
        boutons.pack(fill="x", pady=(4, 0) if vertical else 0)
        disposition = {"pady": 1} if vertical else {"side": "left", "padx": (0, 14)}
        self.bouton_pause = self._bouton(boutons, "Pause", self._pause)
        self.bouton_pause.pack(**disposition)
        for texte, action in self._actions:
            self._bouton(boutons, texte, action).pack(**disposition)

        poignees = (self._contenu, self.jauge, colonne, self.etat, suivis, *cadres, *self.vitesses, boutons)
        for poignee in poignees:
            poignee.config(cursor="fleur")
            self._rendre_deplacable(poignee)
        self.montrer_reglages()

    def _bouton(self, parent: tk.Widget, texte: str, action: Callable[[], None]) -> tk.Label:
        bouton = tk.Label(parent, text=texte, bg=FOND, fg=ACCENT, font=(POLICE, 10), cursor="hand2")
        bouton.bind("<Button-1>", lambda _: action())
        return bouton

    def montrer_reglages(self) -> None:
        """Met à jour les interrupteurs, les vitesses et les limites des zones."""
        r = self.reglages
        if r.bandeau_masque:
            return
        etats = ((r.yeux_actifs, r.vitesse_max), (r.mains_actives, r.vitesse_main))
        for (nom, _, _), interrupteur, etiquette, (actif, vitesse) in zip(
            self._suivis, self.interrupteurs, self.vitesses, etats
        ):
            interrupteur.config(
                text=f"{nom} : {'oui' if actif else 'non'}", fg=ACTIF if actif else DISCRET
            )
            etiquette.config(text=f"{vitesse:.0f}")
        for trait, seuil in zip(self.traits, (r.seuil_haut, r.seuil_bas)):
            y = self._y_jauge(seuil)
            self.jauge.coords(trait, 6 * self.echelle, y, 20 * self.echelle, y)

    def _y_jauge(self, position: float) -> float:
        limitee = min(max(position, HAUTEUR_CAMERA), 1.0)
        fraction = (limitee - HAUTEUR_CAMERA) / (1.0 - HAUTEUR_CAMERA)
        return (self.JAUGE_HAUT + fraction * (self.JAUGE_BAS - self.JAUGE_HAUT)) * self.echelle

    def afficher(self, texte: str, couleur: str, position: float | None, en_pause: bool) -> None:
        self._affiche = (texte, couleur, position, en_pause)
        if self.reglages.bandeau_masque:
            # La couleur suffit à dire si le défilement marche, attend ou est en pause.
            self.bouton_montrer.config(fg=couleur)
            return
        self.etat.config(text=texte, fg=couleur)
        self.bouton_pause.config(text="Reprendre" if en_pause else "Pause")
        if position is None:
            self.jauge.itemconfig(self.curseur, state="hidden")
        else:
            y, e = self._y_jauge(position), self.echelle
            self.jauge.coords(self.curseur, 8 * e, y - 5 * e, 18 * e, y + 5 * e)
            self.jauge.itemconfig(self.curseur, state="normal")

    def masquer(self, masque: bool) -> None:
        # Plus tard : on détruit le bouton dont on traite le clic.
        self.fenetre.after_idle(lambda: self._appliquer_masque(masque))

    def _appliquer_masque(self, masque: bool) -> None:
        if masque == self.reglages.bandeau_masque:
            return
        self.reglages.bandeau_masque = masque
        self._construire()
        self._replacer()
        self._enregistrer_place()

    # --- Déplacement -----------------------------------------------------

    def _rendre_deplacable(self, poignee: tk.Widget, clic: Callable[[], None] | None = None) -> None:
        poignee.bind("<Button-1>", self._saisir)
        poignee.bind("<B1-Motion>", self._glisser)
        poignee.bind("<ButtonRelease-1>", lambda evenement: self._lacher(evenement, clic))

    def _saisir(self, evenement: tk.Event) -> None:
        self._saisie = (
            evenement.x_root - self.fenetre.winfo_x(), evenement.y_root - self.fenetre.winfo_y()
        )
        self._appui = (evenement.x_root, evenement.y_root)
        self._deplace = False

    def _glisser(self, evenement: tk.Event) -> None:
        if self._saisie is None:
            return
        parcours = max(abs(evenement.x_root - self._appui[0]), abs(evenement.y_root - self._appui[1]))
        if parcours >= self.MOUVEMENT_MINIMAL * self.echelle:
            self._deplace = True
        if self._deplace:
            dx, dy = self._saisie
            self.fenetre.geometry(f"+{evenement.x_root - dx}+{evenement.y_root - dy}")

    def _lacher(self, evenement: tk.Event, clic: Callable[[], None] | None) -> None:
        if self._saisie is None:
            return
        dx, dy = self._saisie
        self._saisie = None
        if not self._deplace:
            if clic is not None:
                clic()
            return
        x, y = evenement.x_root - dx, evenement.y_root - dy
        souris = (evenement.x_root, evenement.y_root)
        # Plus tard : _poser peut détruire le widget dont on traite l'événement.
        self.fenetre.after_idle(lambda: self._poser(x, y, souris))

    def _poser(self, x: float, y: float, souris: tuple[int, int]) -> None:
        """Colle le bandeau au bord le plus proche et choisit son sens."""
        largeur, hauteur = self._taille()
        x0, y0, l_zone, h_zone = self.zone
        distances = {
            "gauche": x - x0,
            "droite": x0 + l_zone - (x + largeur),
            "haut": y - y0,
            "bas": y0 + h_zone - (y + hauteur),
        }
        proches = [b for b, d in distances.items() if d <= self.DISTANCE_BORD * self.echelle]
        if proches:
            # Dans un coin, garde le sens actuel.
            cotes = ("gauche", "droite")
            bord = min(proches, key=lambda b: ((b in cotes) != self.reglages.bandeau_vertical, distances[b]))
            vertical = bord in cotes
            if vertical != self.reglages.bandeau_vertical:
                self.reglages.bandeau_vertical = vertical
                self._construire()
                largeur, hauteur = self._taille()
                x, y = souris[0] - largeur / 2, souris[1] - hauteur / 2
            if bord == "gauche":
                x = x0
            elif bord == "droite":
                x = x0 + l_zone
            elif bord == "haut":
                y = y0
            else:
                y = y0 + h_zone
        self._placer(x, y)
        self._enregistrer_place()

    def _replacer(self) -> None:
        """Remet le bandeau à sa place retenue, avec sa taille actuelle."""
        largeur, hauteur = self._taille()
        x0, y0, l_zone, h_zone = self.zone
        self._placer(
            x0 + self.reglages.bandeau_x * (l_zone - largeur),
            y0 + self.reglages.bandeau_y * (h_zone - hauteur),
        )

    def _placer(self, x: float, y: float) -> None:
        """Place le bandeau en le gardant entier à l'écran, et retient sa position."""
        largeur, hauteur = self._taille()
        x0, y0, l_zone, h_zone = self.zone
        ecart = round(self.ECART_BORD * self.echelle)
        x = round(min(max(x, x0 + ecart), x0 + l_zone - largeur - ecart))
        y = round(min(max(y, y0 + ecart), y0 + h_zone - hauteur - ecart))
        self.fenetre.geometry(f"{largeur}x{hauteur}+{x}+{y}")
        # En proportion de la place libre, pour survivre à un changement d'écran.
        self.reglages.bandeau_x = round((x - x0) / (l_zone - largeur), 4)
        self.reglages.bandeau_y = round((y - y0) / (h_zone - hauteur), 4)

    def cacher(self) -> None:
        self.fenetre.withdraw()

    def montrer(self) -> None:
        self.fenetre.deiconify()
        self.fenetre.attributes("-topmost", True)
