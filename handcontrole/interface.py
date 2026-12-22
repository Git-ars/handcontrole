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
    """Petite barre toujours visible : jauge du regard, état et boutons."""

    LARGEUR, HAUTEUR = 390, 64
    JAUGE_HAUT, JAUGE_BAS = 6, 58

    def __init__(
        self,
        racine: tk.Tk,
        reglages: Reglages,
        pause: Callable[[], None],
        recentrer: Callable[[], None],
        calibrer: Callable[[], None],
        quitter: Callable[[], None],
        changer_vitesse: Callable[[float], None],
    ):
        self.fenetre = tk.Toplevel(racine, bg=FOND)
        self.fenetre.overrideredirect(True)
        self.fenetre.attributes("-topmost", True)
        self.echelle = e = echelle(racine)
        largeur, hauteur = round(self.LARGEUR * e), round(self.HAUTEUR * e)
        x = racine.winfo_screenwidth() - largeur - round(24 * e)
        y = racine.winfo_screenheight() - hauteur - round(72 * e)
        self.fenetre.geometry(f"{largeur}x{hauteur}+{x}+{y}")

        self.jauge = tk.Canvas(self.fenetre, width=26 * e, height=hauteur, bg=FOND, highlightthickness=0)
        self.jauge.pack(side="left", padx=(6, 0))
        self.jauge.create_line(13 * e, self.JAUGE_HAUT * e, 13 * e, self.JAUGE_BAS * e, fill=DISCRET, width=2)
        for seuil in (reglages.seuil_haut, reglages.seuil_bas):
            trait = self._y_jauge(seuil)
            self.jauge.create_line(6 * e, trait, 20 * e, trait, fill=DISCRET)
        self.curseur = self.jauge.create_oval(0, 0, 0, 0, fill=ACCENT, width=0, state="hidden")

        colonne = tk.Frame(self.fenetre, bg=FOND)
        colonne.pack(side="left", fill="both", expand=True, padx=6, pady=6)
        ligne = tk.Frame(colonne, bg=FOND)
        ligne.pack(fill="x")
        reglage = tk.Frame(ligne, bg=FOND)
        reglage.pack(side="right")
        self._bouton(reglage, " − ", lambda: changer_vitesse(0.8), espace=0)
        self.vitesse = tk.Label(reglage, bg=FOND, fg=DISCRET, font=(POLICE, 10))
        self.vitesse.pack(side="left")
        self._bouton(reglage, " + ", lambda: changer_vitesse(1.25), espace=0)
        self.montrer_vitesse(reglages)
        self.etat = tk.Label(ligne, bg=FOND, fg=TEXTE, font=(POLICE, 11, "bold"), anchor="w")
        self.etat.pack(side="left")
        boutons = tk.Frame(colonne, bg=FOND)
        boutons.pack(fill="x")
        self.bouton_pause = self._bouton(boutons, "Pause", pause)
        self._bouton(boutons, "Recentrer", recentrer)
        self._bouton(boutons, "Calibrer", calibrer)
        self._bouton(boutons, "Quitter", quitter)

    def _bouton(self, parent: tk.Widget, texte: str, action: Callable[[], None], espace: int = 14) -> tk.Label:
        bouton = tk.Label(parent, text=texte, bg=FOND, fg=ACCENT, font=(POLICE, 10), cursor="hand2")
        bouton.pack(side="left", padx=(0, espace))
        bouton.bind("<Button-1>", lambda _: action())
        return bouton

    def montrer_vitesse(self, reglages: Reglages) -> None:
        self.vitesse.config(text=f"Vitesse {reglages.vitesse_max:.0f}")

    def _y_jauge(self, position: float) -> float:
        limitee = min(max(position, HAUTEUR_CAMERA), 1.0)
        fraction = (limitee - HAUTEUR_CAMERA) / (1.0 - HAUTEUR_CAMERA)
        return (self.JAUGE_HAUT + fraction * (self.JAUGE_BAS - self.JAUGE_HAUT)) * self.echelle

    def afficher(self, texte: str, couleur: str, position: float | None, en_pause: bool) -> None:
        self.etat.config(text=texte, fg=couleur)
        self.bouton_pause.config(text="Reprendre" if en_pause else "Pause")
        if position is None:
            self.jauge.itemconfig(self.curseur, state="hidden")
        else:
            y, e = self._y_jauge(position), self.echelle
            self.jauge.coords(self.curseur, 8 * e, y - 5 * e, 18 * e, y + 5 * e)
            self.jauge.itemconfig(self.curseur, state="normal")

    def cacher(self) -> None:
        self.fenetre.withdraw()

    def montrer(self) -> None:
        self.fenetre.deiconify()
        self.fenetre.attributes("-topmost", True)
