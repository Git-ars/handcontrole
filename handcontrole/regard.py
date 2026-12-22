"""Lit la webcam et mesure les yeux avec MediaPipe Face Landmarker."""

from __future__ import annotations

import hashlib
import math
import sys
import threading
import time
import urllib.request
from dataclasses import dataclass
from pathlib import Path

import numpy as np

URL_MODELE = (
    "https://storage.googleapis.com/mediapipe-models/face_landmarker/"
    "face_landmarker/float16/1/face_landmarker.task"
)
SHA256_MODELE = "64184e229b263107bc2b804c6625db1341ff2bb731874b0bcc2fe6544e0bc9ff"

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


class ErreurCamera(Exception):
    """La webcam ne peut pas être utilisée."""


@dataclass(frozen=True)
class Mesure:
    valeurs: np.ndarray
    fermeture: float  # 0 = yeux ouverts, 1 = yeux fermés
    # Point visé dans le plan de la webcam, en cm environ : (côté, bas).
    point: np.ndarray
    # Orientation de la tête, en radians : (côté, bas).
    tete: np.ndarray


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
    return Mesure(valeurs=valeurs, fermeture=fermeture, point=cible, tete=tete)


def obtenir_modele(dossier: Path) -> Path:
    """Télécharge le modèle de Google au premier lancement, puis réutilise le fichier."""
    chemin = dossier / "face_landmarker.task"
    if chemin.exists() and _empreinte(chemin.read_bytes()) == SHA256_MODELE:
        return chemin
    print("Téléchargement du modèle de détection du visage (4 Mo)...")
    with urllib.request.urlopen(URL_MODELE, timeout=60) as reponse:
        contenu = reponse.read()
    if _empreinte(contenu) != SHA256_MODELE:
        raise OSError("Le modèle téléchargé n'est pas celui attendu.")
    dossier.mkdir(parents=True, exist_ok=True)
    chemin.write_bytes(contenu)
    return chemin


def _empreinte(contenu: bytes) -> str:
    return hashlib.sha256(contenu).hexdigest()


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

    def fermer(self) -> None:
        self._detecteur.close()


class SuiviWebcam:
    """Analyse la webcam en arrière-plan et garde la dernière mesure."""

    def __init__(self, modele: Path, camera: int):
        self._modele = modele
        self._camera = camera
        self._arret = threading.Event()
        self._verrou = threading.Lock()
        self._derniere: tuple[int, float, Mesure | None] = (0, 0.0, None)
        self.erreur: str | None = None
        self._fil = threading.Thread(target=self._boucle, daemon=True)

    def demarrer(self) -> None:
        self._fil.start()

    def arreter(self) -> None:
        self._arret.set()
        self._fil.join(timeout=3)

    def lire(self) -> tuple[int, float, Mesure | None]:
        """Renvoie (numéro de l'image, instant, mesure). Numéro 0 : pas encore d'image."""
        with self._verrou:
            return self._derniere

    def _boucle(self) -> None:
        capture = analyseur = None
        try:
            analyseur = Analyseur(self._modele)
            capture = self._ouvrir()
            self._analyser_en_continu(capture, analyseur)
        except ErreurCamera as erreur:
            self.erreur = str(erreur)
        except Exception as erreur:  # le fil ne doit jamais s'arrêter en silence
            self.erreur = f"Le suivi des yeux s'est arrêté : {erreur}"
        finally:
            if capture is not None:
                capture.release()
            if analyseur is not None:
                analyseur.fermer()

    def _ouvrir(self):
        import cv2

        api = cv2.CAP_DSHOW if sys.platform == "win32" else cv2.CAP_ANY
        capture = cv2.VideoCapture(self._camera, api)
        if not capture.isOpened():
            capture.release()
            raise ErreurCamera(
                "La webcam ne s'ouvre pas. Ferme les logiciels qui l'utilisent et vérifie "
                "que Windows autorise les applications de bureau à accéder à la caméra."
            )
        capture.set(cv2.CAP_PROP_FOURCC, cv2.VideoWriter_fourcc(*"MJPG"))
        capture.set(cv2.CAP_PROP_FRAME_WIDTH, 1280)
        capture.set(cv2.CAP_PROP_FRAME_HEIGHT, 720)
        capture.set(cv2.CAP_PROP_BUFFERSIZE, 1)
        return capture

    def _analyser_en_continu(self, capture, analyseur: Analyseur) -> None:
        import cv2

        numero = 0
        derniere_image = time.monotonic()
        while not self._arret.is_set():
            reussi, image = capture.read()
            instant = time.monotonic()
            if not reussi:
                if instant - derniere_image > 3:
                    raise ErreurCamera("La webcam n'envoie plus d'images.")
                time.sleep(0.05)
                continue
            derniere_image = instant
            mesure = analyseur.analyser(cv2.cvtColor(image, cv2.COLOR_BGR2RGB), instant)
            numero += 1
            with self._verrou:
                self._derniere = (numero, instant, mesure)
