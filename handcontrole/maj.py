"""Cherche une nouvelle version sur GitHub et l'installe à la place de celle-ci."""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import threading
import traceback
import urllib.error
import urllib.request
import zipfile
from dataclasses import dataclass
from io import BytesIO
from pathlib import Path, PurePosixPath

DERNIERE_VERSION = "https://api.github.com/repos/Git-ars/handcontrole/releases/latest"
FICHIER = "handcontrole.zip"
PREFIXE = "handcontrole"  # dossier qui contient tout dans le zip
INDISPENSABLES = {"lancer.bat", "requirements.txt", "handcontrole/__main__.py"}
TAILLE_MAXIMALE = 50_000_000


class MiseAJourImpossible(Exception):
    """La mise à jour n'a pas pu être trouvée ou installée ; rien n'a changé."""


@dataclass(frozen=True)
class Version:
    numero: str
    url: str
    sha256: str


def chercher(actuelle: str) -> Version | None:
    """Renvoie la dernière version publiée si elle est plus récente que `actuelle`."""
    try:
        publiee = json.loads(_telecharger(DERNIERE_VERSION))
    except urllib.error.HTTPError as erreur:
        if erreur.code == 404:
            raise MiseAJourImpossible("Aucune version publiée, ou dépôt GitHub privé.") from erreur
        if erreur.code in (403, 429):
            raise MiseAJourImpossible("GitHub limite les demandes. Réessaie dans une heure.") from erreur
        raise MiseAJourImpossible(f"GitHub répond par une erreur ({erreur.code}).") from erreur
    except OSError as erreur:
        raise MiseAJourImpossible("GitHub est injoignable. Vérifie ta connexion.") from erreur
    try:
        numero = publiee["tag_name"].removeprefix("v")
        if _comparable(numero) <= _comparable(actuelle):
            return None
        fichier = next(f for f in publiee["assets"] if f["name"] == FICHIER)
        methode, empreinte = fichier["digest"].split(":")
        if methode != "sha256":
            raise ValueError(methode)
        return Version(numero, fichier["browser_download_url"], empreinte)
    except (KeyError, StopIteration, ValueError, AttributeError, TypeError) as erreur:
        raise MiseAJourImpossible("La dernière version publiée est incomplète.") from erreur


def installer(version: Version, racine: Path) -> None:
    """Remplace les fichiers du programme dans `racine`. En cas d'échec, remet les anciens."""
    if (racine / ".git").exists():
        raise MiseAJourImpossible("Ce dossier est géré par Git : utilise « git pull ».")
    try:
        contenu = _telecharger(version.url)
    except OSError as erreur:
        raise MiseAJourImpossible("Le téléchargement a échoué. Réessaie plus tard.") from erreur
    if hashlib.sha256(contenu).hexdigest() != version.sha256:
        raise MiseAJourImpossible("Le fichier téléchargé est abîmé. Réessaie plus tard.")
    try:
        _remplacer(_lire_zip(contenu), racine)
    except (OSError, zipfile.BadZipFile) as erreur:
        raise MiseAJourImpossible(f"Installation impossible : {erreur}") from erreur


def _telecharger(url: str) -> bytes:
    demande = urllib.request.Request(url, headers={"User-Agent": "handcontrole"})
    with urllib.request.urlopen(demande, timeout=20) as reponse:
        contenu = reponse.read(TAILLE_MAXIMALE + 1)
    if len(contenu) > TAILLE_MAXIMALE:
        raise OSError("fichier trop gros")
    return contenu


def _comparable(numero: str) -> tuple[int, ...]:
    return tuple(int(partie) for partie in numero.split("."))


def _lire_zip(contenu: bytes) -> dict[str, bytes]:
    fichiers = {}
    with zipfile.ZipFile(BytesIO(contenu)) as archive:
        for info in archive.infolist():
            if info.is_dir():
                continue
            chemin = PurePosixPath(info.filename)
            # Rien ne doit pouvoir s'écrire hors du dossier du programme.
            if chemin.parts[0] != PREFIXE or ".." in chemin.parts or set(info.filename) & set('\\:'):
                raise MiseAJourImpossible("La mise à jour contient un fichier inattendu.")
            fichiers["/".join(chemin.parts[1:])] = archive.read(info)
    if not INDISPENSABLES <= fichiers.keys():
        raise MiseAJourImpossible("La mise à jour est incomplète.")
    return fichiers


def _remplacer(nouveaux: dict[str, bytes], racine: Path) -> None:
    # Les modules disparus de la nouvelle version ne doivent pas rester.
    modules = {f"{PREFIXE}/{c.name}" for c in (racine / PREFIXE).glob("*.py")}
    anciens = {
        nom: (racine / nom).read_bytes() if (racine / nom).exists() else None for nom in modules | nouveaux.keys()
    }
    attente = racine / ".maj"
    shutil.rmtree(attente, ignore_errors=True)
    try:
        # Tout écrire à côté d'abord : un disque plein ne casse rien.
        for nom, contenu in nouveaux.items():
            _ecrire(attente / nom, contenu)
        try:
            for nom in nouveaux:
                (racine / nom).parent.mkdir(parents=True, exist_ok=True)
                os.replace(attente / nom, racine / nom)
            for nom in modules - nouveaux.keys():
                (racine / nom).unlink()
        except OSError:
            for nom, contenu in anciens.items():
                if contenu is None:
                    (racine / nom).unlink(missing_ok=True)
                elif not (racine / nom).exists() or (racine / nom).read_bytes() != contenu:
                    _ecrire(racine / nom, contenu)
            raise
    finally:
        shutil.rmtree(attente, ignore_errors=True)


def _ecrire(chemin: Path, contenu: bytes) -> None:
    chemin.parent.mkdir(parents=True, exist_ok=True)
    chemin.write_bytes(contenu)


class MisesAJour:
    """Cherche et installe en arrière-plan ; la fenêtre lit l'état régulièrement."""

    def __init__(self, actuelle: str, racine: Path):
        self._actuelle = actuelle
        self._racine = racine
        self._fil: threading.Thread | None = None
        self._disponible: Version | None = None
        self.installee = False
        self.texte = ""
        self.alerte = False

    @property
    def occupe(self) -> bool:
        return self._fil is not None and self._fil.is_alive()

    @property
    def bouton(self) -> str:
        return "Installer et redémarrer" if self._disponible else "Rechercher une mise à jour"

    def chercher(self) -> None:
        self._lancer(self._chercher, "Recherche en cours...")

    def continuer(self) -> None:
        """Ce que fait le bouton : chercher, puis installer ce qui a été trouvé."""
        if self._disponible is None:
            self.chercher()
        else:
            self._lancer(self._installer, "Installation en cours...")

    def _lancer(self, action, texte: str) -> None:
        if self.occupe:
            return
        self.texte, self.alerte = texte, False
        self._fil = threading.Thread(target=self._proteger, args=(action,), daemon=True)
        self._fil.start()

    def _proteger(self, action) -> None:
        try:
            action()
        except MiseAJourImpossible as erreur:
            self.texte, self.alerte = str(erreur), True
        except Exception as erreur:  # un fil ne doit jamais s'arrêter en silence
            traceback.print_exc()
            self.texte, self.alerte = f"Mise à jour impossible : {erreur}", True

    def _chercher(self) -> None:
        self._disponible = chercher(self._actuelle)
        if self._disponible is None:
            self.texte = "Tu as la dernière version."
        else:
            self.texte, self.alerte = f"La version {self._disponible.numero} est disponible.", True

    def _installer(self) -> None:
        installer(self._disponible, self._racine)
        self.installee = True
