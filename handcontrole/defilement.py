"""Décide quand et à quelle vitesse défiler, à partir de la position du regard."""

from __future__ import annotations

from collections import deque
from statistics import median

from .calibrage import HAUTEUR_CAMERA, HORS_ECRAN
from .reglages import Reglages

FENETRE_LISSAGE = 0.3  # secondes de mesures dont on prend la médiane
ABSENCE_TOLEREE = 0.4  # un clignement est plus court que cela
MONTEE_EN_VITESSE = 0.6  # secondes pour atteindre la vitesse voulue
# Hauteurs où la vitesse est maximale : les points extrêmes du calibrage.
BOUT_BAS, BOUT_HAUT = 0.95, HAUTEUR_CAMERA


class Defileur:
    """Trois zones : tout en haut on remonte, en bas on descend, sinon rien."""

    def __init__(self, reglages: Reglages):
        self.reglages = reglages
        self.reinitialiser()

    def reinitialiser(self) -> None:
        self._mesures: deque[tuple[float, float]] = deque()
        self._zone = 0  # 1 = bas, -1 = haut, 0 = lecture
        self._entree = 0.0
        self._derniere_mesure: float | None = None
        self.position: float | None = None

    def mettre_a_jour(self, instant: float, position: float | None) -> float:
        """Renvoie la vitesse en unités de molette par seconde (positive = descendre).

        `position` vaut None quand les yeux sont fermés ou que le visage n'est pas vu,
        et HORS_ECRAN quand le regard est ailleurs.
        """
        if position is not None:
            self._mesures.append((instant, position))
            self._derniere_mesure = instant
        elif self._derniere_mesure is None:
            return 0.0
        elif instant - self._derniere_mesure > ABSENCE_TOLEREE:
            self.reinitialiser()
            return 0.0

        while len(self._mesures) > 1 and instant - self._mesures[0][0] > FENETRE_LISSAGE:
            self._mesures.popleft()
        self.position = median(p for _, p in self._mesures)

        zone = self._trouver_zone(self.position)
        if zone != self._zone:
            self._zone = zone
            self._entree = instant
        return self._vitesse(instant)

    def _trouver_zone(self, position: float) -> int:
        if position == HORS_ECRAN:
            return 0
        r = self.reglages
        seuil_bas = r.seuil_bas - (r.marge_sortie if self._zone == 1 else 0)
        seuil_haut = r.seuil_haut + (r.marge_sortie if self._zone == -1 else 0)
        if position > seuil_bas:
            return 1
        if position < seuil_haut:
            return -1
        return 0

    def _vitesse(self, instant: float) -> float:
        r = self.reglages
        if self._zone == 0:
            return 0.0
        delai = r.delai_bas if self._zone == 1 else r.delai_haut
        ecoule = instant - self._entree - delai
        if ecoule < 0:
            return 0.0
        if self._zone == 1:
            sortie, bout = r.seuil_bas - r.marge_sortie, BOUT_BAS
        else:
            sortie, bout = r.seuil_haut + r.marge_sortie, BOUT_HAUT
        # Part du chemin entre la sortie de la zone (0) et son bout (1).
        profondeur = (self.position - sortie) / (self._zone * max(abs(bout - sortie), 0.05))
        profondeur = min(max(profondeur, 0.0), 1.0)
        cible = r.vitesse_min + profondeur * (r.vitesse_max - r.vitesse_min)
        return self._zone * cible * min(1.0, 0.2 + ecoule / MONTEE_EN_VITESSE)


class Molette:
    """Transforme une vitesse en envois de molette de taille fixe."""

    def __init__(self, pas: int):
        self.pas = pas
        self._reste = 0.0

    def avancer(self, vitesse: float, duree: float) -> int:
        """Renvoie le nombre d'unités à envoyer maintenant (positif = descendre)."""
        if vitesse == 0 or vitesse * self._reste < 0:
            self._reste = 0.0
        return self.ajouter(vitesse * duree)

    def vider(self) -> None:
        self._reste = 0.0

    def ajouter(self, unites: float) -> int:
        """Ajoute un déplacement et renvoie ce qu'il faut envoyer maintenant."""
        self._reste += unites
        envois = int(self._reste / self.pas)
        self._reste -= envois * self.pas
        return envois * self.pas
