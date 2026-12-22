"""Mesure les yeux sur une image avec MediaPipe Face Landmarker."""

from __future__ import annotations

import math
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from .modeles import Modele

MODELE_VISAGE = Modele(
    fichier="face_landmarker.task",
    url=(
        "https://storage.googleapis.com/mediapipe-models/face_landmarker/"
        "face_landmarker/float16/1/face_landmarker.task"
    ),
    sha256="64184e229b263107bc2b804c6625db1341ff2bb731874b0bcc2fe6544e0bc9ff",
    description="détection du visage (4 Mo)",
)

# Repères du visage : iris, les deux coins (de gauche à droite dans l'image), paupières.
YEUX = (
    {"iris": 468, "coins": (33, 133), "paupieres": (159, 145)},
    {"iris": 473, "coins": (362, 263), "paupieres": (386, 374)},
)

NOMS_MESURES = (
    "iris", "ouverture", "regard_bas", "regard_haut", "fermeture",
    "inclinaison_tete", "hauteur_tete", "taille_visage",
)
# Plus petite variation jugée significative pour chaque mesure, dans le même ordre.
ECARTS_MINIMAUX = np.array([0.02, 0.03, 0.08, 0.08, 0.08, 0.04, 0.03, 0.02])

# Déplacement de l'iris rapporté à la largeur de l'œil, pour un œil tourné à 90 degrés :
# rayon du globe (12 mm) divisé par la largeur de la fente (30 mm).
ROTATION_OEIL = 0.4
# Angle de l'œil quand MediaPipe donne un regard de côté au maximum (radians).
ROTATION_EXPRESSION = 0.45
ANGLE_MAXIMAL = 1.2  # radians ; au-delà la tangente s'envole


@dataclass(frozen=True)
class Mesure:
    valeurs: np.ndarray
    fermeture: float  # 0 = yeux ouverts, 1 = yeux fermés
    # Point visé dans le plan de la webcam, en cm environ : (côté, bas).
    point: np.ndarray
    # Orientation de la tête, en radians : (côté, bas).
    tete: np.ndarray
    # Centre des iris, de 0 à 1 dans l'image, pour les montrer dans la fenêtre.
    iris: tuple[tuple[float, float], ...] = ()


def extraire_mesure(reperes, expressions, matrice, largeur: int, hauteur: int) -> Mesure:
    """Résume un visage détecté en quelques nombres liés à la hauteur du regard."""

    def point(indice: int) -> np.ndarray:
        return np.array([reperes[indice].x * largeur, reperes[indice].y * hauteur])

    iris, iris_cote, ouvertures, centres = [], [], [], []
    for oeil in YEUX:
        gauche, droite = (point(i) for i in oeil["coins"])
        axe = droite - gauche
        longueur = float(np.hypot(*axe)) or 1.0
        # Perpendiculaire à l'œil, vers le bas : insensible à une tête penchée.
        bas = np.array([-axe[1], axe[0]]) / longueur
        milieu = (gauche + droite) / 2
        superieure, inferieure = (point(i) for i in oeil["paupieres"])
        ecart = point(oeil["iris"]) - milieu
        iris.append(ecart @ bas / longueur)
        iris_cote.append(ecart @ axe / longueur**2)
        ouvertures.append((inferieure - superieure) @ bas / longueur)
        centres.append(milieu)

    scores = {e.category_name: e.score for e in expressions}

    def moyenne(nom: str) -> float:
        return (scores[f"{nom}Left"] + scores[f"{nom}Right"]) / 2

    # Repère de la matrice : x vers la droite de l'image, y vers le haut, z vers la webcam.
    tete = np.array([
        math.atan2(matrice[0][2], matrice[2][2]),
        math.atan2(matrice[2][1], matrice[2][2]),
    ])
    yeux = np.arcsin(np.clip(np.array([np.mean(iris_cote), np.mean(iris)]) / ROTATION_OEIL, -1, 1))
    # Sur les côtés, l'iris seul est mal mesuré quand il touche le coin de l'œil.
    # La gauche de la personne est à droite dans l'image.
    vers_sa_gauche = scores["eyeLookOutLeft"] + scores["eyeLookInRight"]
    vers_sa_droite = scores["eyeLookInLeft"] + scores["eyeLookOutRight"]
    yeux[0] = (yeux[0] + ROTATION_EXPRESSION * (vers_sa_gauche - vers_sa_droite) / 2) / 2
    direction = np.clip(tete + yeux, -ANGLE_MAXIMAL, ANGLE_MAXIMAL)
    depart = np.array([matrice[0][3], -matrice[1][3]])
    cible = depart + abs(matrice[2][3]) * np.tan(direction)

    fermeture = moyenne("eyeBlink")
    valeurs = np.array([
        np.mean(iris),
        np.mean(ouvertures),
        moyenne("eyeLookDown"),
        moyenne("eyeLookUp"),
        fermeture,
        tete[1],
        (centres[0][1] + centres[1][1]) / 2 / hauteur,
        float(np.hypot(*(centres[1] - centres[0]))) / largeur,
    ])
    centres_iris = tuple((reperes[o["iris"]].x, reperes[o["iris"]].y) for o in YEUX)
    return Mesure(valeurs=valeurs, fermeture=fermeture, point=cible, tete=tete, iris=centres_iris)


class Analyseur:
    """Transforme les images successives d'une vidéo en mesures."""

    def __init__(self, modele: Path):
        import mediapipe
        from mediapipe.tasks.python import BaseOptions, vision

        self._mp = mediapipe
        # Le contenu plutôt que le chemin : évite les soucis de dossiers accentués.
        self._detecteur = vision.FaceLandmarker.create_from_options(
            vision.FaceLandmarkerOptions(
                base_options=BaseOptions(model_asset_buffer=modele.read_bytes()),
                running_mode=vision.RunningMode.VIDEO,
                output_face_blendshapes=True,
                output_facial_transformation_matrixes=True,
            )
        )
        self._dernier_ms = -1

    def analyser(self, image_rgb: np.ndarray, instant: float) -> Mesure | None:
        # MediaPipe exige des instants strictement croissants.
        self._dernier_ms = max(self._dernier_ms + 1, int(instant * 1000))
        image = self._mp.Image(image_format=self._mp.ImageFormat.SRGB, data=image_rgb)
        resultat = self._detecteur.detect_for_video(image, self._dernier_ms)
        if not resultat.face_landmarks:
            return None
        hauteur, largeur = image_rgb.shape[:2]
        return extraire_mesure(
            resultat.face_landmarks[0],
            resultat.face_blendshapes[0],
            resultat.facial_transformation_matrixes[0],
            largeur,
            hauteur,
        )

    def close(self) -> None:
        self._detecteur.close()
