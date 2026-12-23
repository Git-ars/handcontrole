"""Fenêtre principale : image de la caméra, point regardé, réglages et mises à jour."""

from __future__ import annotations

import math
import tkinter as tk
from collections.abc import Callable
from dataclasses import dataclass

from .calibrage import HAUTEUR_CAMERA
from .interface import ACCENT, ACTIF, ALERTE, DISCRET, FOND, POLICE, TEXTE, echelle
from .mains import INDEX, POUCE
from .reglages import VITESSES_BALAYAGE_POSSIBLES, VITESSES_MAIN_POSSIBLES, VITESSES_POSSIBLES, Reglages
from .webcam import Apercu

TITRE = "HandControle"
PANNEAU = "#1d232d"
CREUX = "#0d1015"
RAIL = "#3a4353"
ZONE_ACTIVE = "#1c3b2d"

# Os de la main, entre les 21 repères de MediaPipe.
OS = (
    (0, 1, 2, 3, 4), (0, 5, 6, 7, 8), (9, 10, 11, 12), (13, 14, 15, 16), (0, 17, 18, 19, 20), (5, 9, 13, 17),
)


def _pourcent(v: float) -> str:
    return f"{v * 100:.0f} %"


def _secondes(v: float) -> str:
    return f"{v:.2f} s".replace(".", ",")


def _nombre(v: float) -> str:
    return f"{v:.0f}"


def _ecart(v: float) -> str:
    return f"{v:.2f}".replace(".", ",")


@dataclass(frozen=True)
class Choix:
    """Un réglage que l'on change avec un curseur."""

    nom: str
    libelle: str
    mini: float
    maxi: float
    format: Callable[[float], str]
    # Pour les vitesses : chaque déplacement du curseur multiplie au lieu d'ajouter.
    logarithmique: bool = False

    def fraction(self, valeur: float) -> float:
        valeur = min(max(valeur, self.mini), self.maxi)
        if self.logarithmique:
            return math.log(valeur / self.mini) / math.log(self.maxi / self.mini)
        return (valeur - self.mini) / (self.maxi - self.mini)

    def valeur(self, fraction: float) -> float:
        fraction = min(max(fraction, 0.0), 1.0)
        if self.logarithmique:
            return round(self.mini * (self.maxi / self.mini) ** fraction, 1)
        return round(self.mini + fraction * (self.maxi - self.mini), 3)


# Les deux seuils ne peuvent pas se croiser, même avec la marge de sortie des zones.
CHOIX_YEUX = (
    Choix("seuil_bas", "Descendre quand je regarde sous", 0.45, 0.95, _pourcent),
    Choix("seuil_haut", "Remonter quand je regarde au-dessus de", -0.10, 0.30, _pourcent),
    Choix("delai_bas", "Attente avant de descendre", 0.0, 2.0, _secondes),
    Choix("delai_haut", "Attente avant de remonter", 0.0, 2.0, _secondes),
    Choix("vitesse_max", "Vitesse maximale", *VITESSES_POSSIBLES, _nombre, True),
    Choix("vitesse_min", "Vitesse au bord de la zone", 1.0, 1000.0, _nombre, True),
    Choix("marge_ecran", "Tolérance autour de l'écran", 0.0, 0.5, _pourcent),
)
CHOIX_MAINS = (
    Choix("vitesse_main", "Vitesse en pinçant", *VITESSES_MAIN_POSSIBLES, _nombre, True),
    Choix("seuil_pince", "Écart des doigts pour pincer", 0.15, 0.70, _ecart),
    Choix("vitesse_balayage", "Vitesse en balayant", *VITESSES_BALAYAGE_POSSIBLES, _nombre, True),
)
REGLAGES_AJUSTABLES = tuple(c.nom for c in CHOIX_YEUX + CHOIX_MAINS) + (
    "balayage_actif", "main_inversee", "pas_molette",
)
NOMBRE_CAMERAS = 5


class Fenetre:
    """Remplit la fenêtre `racine`. L'application lui donne quoi montrer."""

    TAILLE = (940, 620)
    CAMERA = (500, 281)
    REGARD = (500, 200)

    def __init__(
        self,
        racine: tk.Tk,
        reglages: Reglages,
        zone: tuple[int, int, int, int],
        version: str,
        pause: Callable[[], None],
        basculer_yeux: Callable[[], None],
        basculer_mains: Callable[[], None],
        recentrer: Callable[[], None],
        calibrer: Callable[[], None],
        quitter: Callable[[], None],
        changer_reglage: Callable[[str, float], None],
        enregistrer: Callable[[], None],
        reglages_par_defaut: Callable[[], None],
        relancer_camera: Callable[[], None],
        mettre_a_jour: Callable[[], None],
    ):
        self.racine = racine
        self.reglages = reglages
        self._changer = changer_reglage
        self._enregistrer = enregistrer
        x0, y0, largeur_zone, hauteur_zone = zone
        # Tout rapetisse sur un petit écran ; la marge laisse la place de la barre de titre.
        self.e = min(
            echelle(racine), (largeur_zone - 20) / self.TAILLE[0], (hauteur_zone - 50) / self.TAILLE[1]
        )
        self.taille_camera = (self._px(self.CAMERA[0]), self._px(self.CAMERA[1]))
        self._camera_affichee: tuple | None = None
        self._regard_affiche: tuple | None = None
        self._photo: tk.PhotoImage | None = None
        self._affiche: dict[tk.Label, dict] = {}

        largeur, hauteur = self._px(self.TAILLE[0]), self._px(self.TAILLE[1])
        racine.title(TITRE)
        racine.configure(bg=FOND)
        racine.geometry(
            f"{largeur}x{hauteur}+{x0 + (largeur_zone - largeur) // 2}"
            f"+{y0 + max(hauteur_zone - hauteur - self._px(40), 0) // 2}"
        )
        racine.resizable(False, False)
        racine.protocol("WM_DELETE_WINDOW", quitter)

        self.contenu = tk.Frame(racine, bg=FOND)
        self.contenu.pack(fill="both", expand=True, padx=self._px(14), pady=self._px(10))

        entete = tk.Frame(self.contenu, bg=FOND)
        entete.pack(fill="x", pady=(0, self._px(8)))
        self.etat = self._texte(entete, "", 18, gras=True)
        self.etat.pack(side="left")
        self._bouton(entete, "Calibrer", calibrer).pack(side="right")
        self._bouton(entete, "Recentrer", recentrer).pack(side="right", padx=self._px(8))
        self.bouton_pause = self._bouton(entete, "Pause", pause)
        self.bouton_pause.config(width=10)
        self.bouton_pause.pack(side="right")

        pied = tk.Frame(self.contenu, bg=FOND)
        pied.pack(side="bottom", fill="x", pady=(self._px(8), 0))
        self._texte(pied, f"Version {version}", 12, DISCRET).pack(side="left")
        self.bouton_maj = self._bouton(pied, "Rechercher une mise à jour", mettre_a_jour)
        # À gauche : le bandeau commence en bas à droite de l'écran et cacherait le bouton.
        self.bouton_maj.pack(side="left", padx=self._px(10))
        self.texte_maj = self._texte(pied, "", 12, DISCRET)
        self.texte_maj.pack(side="left")

        gauche = tk.Frame(self.contenu, bg=FOND)
        gauche.pack(side="left", fill="y")
        self._texte(gauche, "Ce que voit la caméra", 12, DISCRET).pack(anchor="w")
        self.camera = self._toile(gauche, self.CAMERA)
        self.camera.pack(pady=(self._px(3), self._px(8)))
        self.bouton_reessayer = self._bouton(self.camera, "Réessayer", relancer_camera)
        self._texte(gauche, "Où le programme pense que tu regardes", 12, DISCRET).pack(anchor="w")
        self.regard = self._toile(gauche, self.REGARD)
        self.regard.pack(pady=(self._px(3), 0))

        droite = tk.Frame(self.contenu, bg=FOND)
        droite.pack(side="left", fill="both", expand=True, padx=(self._px(14), 0))
        self.curseurs: dict[str, Curseur] = {}
        yeux = self._panneau(droite)
        self.interrupteur_yeux = self._titre_a_cocher(yeux, "Yeux", basculer_yeux)
        self._curseurs(yeux, CHOIX_YEUX)
        mains = self._panneau(droite)
        self.interrupteur_mains = self._titre_a_cocher(mains, "Mains", basculer_mains)
        self._curseurs(mains, CHOIX_MAINS)
        self.case_balayage = self._case(mains, "Balayer avec l'index levé", self._basculer_balayage)
        self.case_sens = self._case(mains, "Inverser le sens de la main", self._inverser_main)
        general = self._panneau(droite)
        ligne = tk.Frame(general, bg=PANNEAU)
        ligne.pack(fill="x")
        self._texte(ligne, "Caméra", 12).pack(side="left")
        self._bouton(ligne, "Réglages par défaut", reglages_par_defaut).pack(side="right")
        self._bouton(ligne, "‹", lambda: self._changer_camera(-1)).pack(side="left", padx=self._px(6))
        self.numero_camera = self._texte(ligne, "", 12)
        self.numero_camera.pack(side="left")
        self._bouton(ligne, "›", lambda: self._changer_camera(1)).pack(side="left", padx=self._px(6))
        self.case_crans = self._case(
            general, "Défiler par crans, si un logiciel ne réagit pas", self._basculer_crans
        )
        self.montrer_reglages()
        self.montrer_camera(None, None, lambda _: None)
        self.montrer_regard(None, "")

    # --- Construction ----------------------------------------------------

    def _px(self, taille: float) -> int:
        return round(taille * self.e)

    def _police(self, taille: float, gras: bool = False) -> tuple:
        # Négatif : en pixels, pour suivre l'échelle de la fenêtre.
        return (POLICE, -self._px(taille), "bold" if gras else "normal")

    def _texte(self, parent, texte: str, taille: float, couleur: str = TEXTE, gras: bool = False) -> tk.Label:
        return tk.Label(
            parent, text=texte, bg=parent["bg"], fg=couleur, font=self._police(taille, gras), bd=0, pady=0
        )

    def _bouton(self, parent, texte: str, action: Callable[[], None]) -> tk.Button:
        return tk.Button(
            parent, text=texte, command=action, font=self._police(12), bg=RAIL, fg=TEXTE,
            activebackground=ACCENT, activeforeground=FOND, disabledforeground=DISCRET,
            relief="flat", bd=0, highlightthickness=0, padx=self._px(10), pady=self._px(3), cursor="hand2",
        )

    def _toile(self, parent, taille: tuple[int, int]) -> tk.Canvas:
        return tk.Canvas(
            parent, width=self._px(taille[0]), height=self._px(taille[1]), bg=CREUX, highlightthickness=0
        )

    def _panneau(self, parent) -> tk.Frame:
        cadre = tk.Frame(parent, bg=PANNEAU, padx=self._px(12), pady=self._px(7))
        cadre.pack(fill="x", pady=(0, self._px(7)))
        return cadre

    def _titre_a_cocher(self, parent, nom: str, basculer: Callable[[], None]) -> tk.Button:
        ligne = tk.Frame(parent, bg=PANNEAU)
        ligne.pack(fill="x", pady=(0, self._px(2)))
        self._texte(ligne, nom, 15, gras=True).pack(side="left")
        interrupteur = self._bouton(ligne, "", basculer)
        interrupteur.config(width=10, pady=self._px(1))
        interrupteur.pack(side="right")
        return interrupteur

    def _curseurs(self, parent, choix: tuple[Choix, ...]) -> None:
        for c in choix:
            curseur = Curseur(self, parent, c, self._changer, self._enregistrer)
            curseur.cadre.pack(fill="x")
            self.curseurs[c.nom] = curseur

    def _case(self, parent, texte: str, action: Callable[[], None]) -> tk.Checkbutton:
        case = tk.Checkbutton(
            parent, text=texte, command=action, font=self._police(12), bg=PANNEAU, fg=TEXTE,
            activebackground=PANNEAU, activeforeground=TEXTE, selectcolor=CREUX, bd=0, highlightthickness=0,
            padx=0, pady=0, cursor="hand2",
        )
        case.variable = tk.BooleanVar(parent)
        case.config(variable=case.variable)
        case.pack(anchor="w", pady=(self._px(4), 0))
        return case

    # --- Actions ---------------------------------------------------------

    def _basculer_balayage(self) -> None:
        self._changer("balayage_actif", self.case_balayage.variable.get())
        self._enregistrer()

    def _inverser_main(self) -> None:
        self._changer("main_inversee", self.case_sens.variable.get())
        self._enregistrer()

    def _basculer_crans(self) -> None:
        self._changer("pas_molette", 120 if self.case_crans.variable.get() else Reglages.pas_molette)
        self._enregistrer()

    def _changer_camera(self, sens: int) -> None:
        self._changer("camera", (self.reglages.camera + sens) % NOMBRE_CAMERAS)
        self._enregistrer()

    # --- Affichage -------------------------------------------------------

    @property
    def visible(self) -> bool:
        return self.racine.state() == "normal"

    def ouvrir(self) -> None:
        self.racine.deiconify()
        self.racine.lift()
        self.racine.focus_force()

    def _configurer(self, etiquette, **options) -> None:
        """Ne redessine que ce qui change : appelé à chaque passage de la boucle."""
        if self._affiche.get(etiquette) != options:
            self._affiche[etiquette] = options
            etiquette.config(**options)

    def montrer_reglages(self) -> None:
        r = self.reglages
        for nom, curseur in self.curseurs.items():
            curseur.montrer(getattr(r, nom))
        for bouton, actif in ((self.interrupteur_yeux, r.yeux_actifs), (self.interrupteur_mains, r.mains_actives)):
            bouton.config(text="Activé" if actif else "Désactivé", fg=ACTIF if actif else DISCRET)
        self.case_balayage.variable.set(r.balayage_actif)
        self.case_sens.variable.set(r.main_inversee)
        self.case_crans.variable.set(r.pas_molette >= 120)
        self.numero_camera.config(text=str(r.camera + 1))

    def montrer_etat(self, texte: str, couleur: str, en_pause: bool) -> None:
        self._configurer(self.etat, text=texte, fg=couleur)
        self._configurer(self.bouton_pause, text="Reprendre" if en_pause else "Pause")

    def montrer_maj(self, texte: str, bouton: str, possible: bool, alerte: bool) -> None:
        self._configurer(self.texte_maj, text=texte, fg=ALERTE if alerte else DISCRET)
        self._configurer(self.bouton_maj, text=bouton, state="normal" if possible else "disabled")

    def montrer_camera(self, apercu: Apercu | None, erreur: str | None, tenue_par: Callable) -> None:
        """Dessine l'image et ce que le programme y a trouvé."""
        cle = (erreur, apercu.numero if apercu else None)
        if cle == self._camera_affichee:
            return
        self._camera_affichee = cle
        toile, (largeur, hauteur) = self.camera, self.taille_camera
        toile.delete("all")
        if erreur is not None or apercu is None:
            toile.create_text(
                largeur / 2, hauteur * 0.42, text=erreur or "Démarrage de la caméra...",
                fill=ALERTE if erreur else DISCRET, font=self._police(14), width=largeur * 0.85, justify="center",
            )
            if erreur:
                toile.create_window(largeur / 2, hauteur * 0.75, window=self.bouton_reessayer)
            return
        self._photo = tk.PhotoImage(master=toile, data=apercu.ppm, format="ppm")
        toile.create_image(largeur / 2, hauteur / 2, image=self._photo)

        def place(point: tuple[float, float]) -> tuple[float, float]:
            # L'image est en miroir, pas les repères.
            return (
                (largeur - apercu.largeur) / 2 + (1 - point[0]) * apercu.largeur,
                (hauteur - apercu.hauteur) / 2 + point[1] * apercu.hauteur,
            )

        if apercu.mesure is not None:
            for iris in apercu.mesure.iris:
                self._rond(toile, *place(iris), 5, outline=ACCENT, width=self._px(2))
        tenue = tenue_par(apercu.mains)
        for main in apercu.mains:
            self._dessiner_main(main, place, main is tenue)

    def _dessiner_main(self, main, place, tenue: bool) -> None:
        if not main.points:
            return
        toile = self.camera
        points = [place(p) for p in main.points]
        couleur = ACTIF if tenue else TEXTE
        for doigt in OS:
            toile.create_line(*[c for i in doigt for c in points[i]], fill=couleur, width=self._px(2))
        for x, y in points:
            self._rond(toile, x, y, 3, fill=couleur, width=0)
        pince = tenue or main.ecart < self.reglages.seuil_pince
        toile.create_line(
            *points[POUCE], *points[INDEX], fill=ACTIF if pince else ALERTE, width=self._px(3), dash=(4, 3)
        )
        doigt = not tenue and self.reglages.balayage_actif and main.pointe(self.reglages.seuil_pince)
        if doigt:
            toile.create_line(*[c for i in OS[1][1:] for c in points[i]], fill=ACTIF, width=self._px(4))
        x = min(max(points[0][0], self._px(70)), self.taille_camera[0] - self._px(70))
        y = min(points[0][1] + self._px(14), self.taille_camera[1] - self._px(10))
        if tenue:
            texte = "Page tenue"
        elif doigt:
            texte = "Prêt à balayer"
        else:
            texte = f"Écart des doigts : {_ecart(main.ecart)}"
        toile.create_text(x, y, text=texte, fill=couleur, font=self._police(12, True))

    def _rond(self, toile: tk.Canvas, x: float, y: float, rayon: float, **options) -> None:
        r = rayon * self.e
        toile.create_oval(x - r, y - r, x + r, y + r, **options)

    def montrer_regard(self, point: tuple[float, float] | None, message: str) -> None:
        """Un petit écran avec ses zones et le point regardé (côté, hauteur)."""
        r = self.reglages
        cle = (point, message, r.seuil_bas, r.seuil_haut, r.marge_ecran)
        if cle == self._regard_affiche:
            return
        self._regard_affiche = cle
        toile = self.regard
        toile.delete("all")
        largeur, hauteur = self._px(self.REGARD[0]), self._px(self.REGARD[1])
        # L'écran occupe le milieu, avec de la place autour pour un regard qui en sort.
        h = hauteur * 0.66
        l = h * 16 / 9
        gauche, haut = (largeur - l) / 2, hauteur * 0.17

        def cadre(x1: float, y1: float, x2: float, y2: float, **options) -> None:
            toile.create_rectangle(gauche + x1 * l, haut + y1 * h, gauche + x2 * l, haut + y2 * h, **options)

        cadre(0, 0, 1, 1, fill=PANNEAU, width=0)
        cadre(0, HAUTEUR_CAMERA, 1, r.seuil_haut, fill=ZONE_ACTIVE, width=0)
        cadre(0, r.seuil_bas, 1, 1, fill=ZONE_ACTIVE, width=0)
        cadre(0, 0, 1, 1, outline=DISCRET, width=self._px(1))
        cadre(-2 * r.marge_ecran, HAUTEUR_CAMERA, 1 + 2 * r.marge_ecran, 1 + r.marge_ecran, outline=RAIL, dash=(4, 4))
        milieu, petit = gauche + l / 2, self._police(11)
        toile.create_text(
            milieu, haut + (HAUTEUR_CAMERA + r.seuil_haut) / 2 * h, text="▲ remonte", fill=ACTIF, font=petit
        )
        toile.create_text(milieu, haut + (r.seuil_bas + 1) / 2 * h, text="▼ descend", fill=ACTIF, font=petit)
        if message:
            toile.create_text(
                milieu, haut + (r.seuil_haut + r.seuil_bas) / 2 * h, text=message, fill=DISCRET, font=self._police(12)
            )
        if point is not None:
            bord = self._px(8)
            x = min(max(gauche + point[0] * l, bord), largeur - bord)
            y = min(max(haut + point[1] * h, bord), hauteur - bord)
            self._rond(toile, x, y, 7, fill=ACCENT, outline=TEXTE, width=self._px(2))


class Curseur:
    """Libellé, valeur et curseur d'un réglage. Se règle à la souris ou avec les flèches."""

    def __init__(
        self,
        fenetre: Fenetre,
        parent: tk.Widget,
        choix: Choix,
        changer: Callable[[str, float], None],
        terminer: Callable[[], None],
    ):
        self.choix = choix
        self._changer = changer
        self._terminer = terminer
        self._valeur = choix.mini
        px = fenetre._px
        self._rayon = px(6)
        self.cadre = tk.Frame(parent, bg=PANNEAU)
        ligne = tk.Frame(self.cadre, bg=PANNEAU)
        ligne.pack(fill="x")
        fenetre._texte(ligne, choix.libelle, 12).pack(side="left")
        self.valeur = fenetre._texte(ligne, "", 12, ACCENT)
        self.valeur.pack(side="right")
        self.toile = tk.Canvas(
            self.cadre, height=px(16), width=px(100), bg=PANNEAU, highlightthickness=0, cursor="hand2", takefocus=1
        )
        self.toile.pack(fill="x")
        self.toile.bind("<Configure>", lambda _: self._dessiner())
        self.toile.bind("<FocusIn>", lambda _: self._dessiner(True))
        self.toile.bind("<FocusOut>", lambda _: self._dessiner(False))
        self.toile.bind("<Button-1>", self._saisir)
        self.toile.bind("<B1-Motion>", self._glisser)
        self.toile.bind("<ButtonRelease-1>", lambda _: self._terminer())
        self.toile.bind("<Left>", lambda _: self._pousser(-0.02))
        self.toile.bind("<Right>", lambda _: self._pousser(0.02))
        self._actif = False

    def montrer(self, valeur: float) -> None:
        self._valeur = valeur
        self.valeur.config(text=self.choix.format(valeur))
        self._dessiner()

    def _saisir(self, evenement: tk.Event) -> None:
        self.toile.focus_set()
        self._glisser(evenement)

    def _glisser(self, evenement: tk.Event) -> None:
        longueur = max(self.toile.winfo_width() - 2 * self._rayon, 1)
        self._changer(self.choix.nom, self.choix.valeur((evenement.x - self._rayon) / longueur))

    def _pousser(self, pas: float) -> None:
        self._changer(self.choix.nom, self.choix.valeur(self.choix.fraction(self._valeur) + pas))
        self._terminer()

    def _dessiner(self, actif: bool | None = None) -> None:
        if actif is not None:
            self._actif = actif
        toile, r = self.toile, self._rayon
        toile.delete("all")
        y = toile.winfo_height() / 2
        fin = toile.winfo_width() - r
        x = r + self.choix.fraction(self._valeur) * (fin - r)
        toile.create_line(r, y, fin, y, fill=RAIL, width=r / 2, capstyle="round")
        toile.create_line(r, y, x, y, fill=ACCENT, width=r / 2, capstyle="round")
        toile.create_oval(x - r, y - r, x + r, y + r, fill=TEXTE, outline=ACCENT, width=r / 2 if self._actif else 0)
