"""Cherche et installe une mise à jour depuis un faux GitHub local."""

import hashlib
import io
import json
import threading
import time
import zipfile
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

from handcontrole import maj
from handcontrole.maj import MiseAJourImpossible, MisesAJour

NOUVEAU = {
    "handcontrole/lancer.bat": b"nouveau",
    "handcontrole/requirements.txt": b"outil==2",
    "handcontrole/handcontrole/__main__.py": b"nouveau",
    "handcontrole/handcontrole/ajout.py": b"nouveau",
}


def zipper(fichiers):
    tampon = io.BytesIO()
    with zipfile.ZipFile(tampon, "w") as archive:
        for nom, contenu in fichiers.items():
            archive.writestr(nom, contenu)
    return tampon.getvalue()


@pytest.fixture
def github(monkeypatch):
    pages = {}

    class Reponse(BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(200 if self.path in pages else 404)
            self.end_headers()
            self.wfile.write(pages.get(self.path, b""))

        def log_message(self, *_): ...

    serveur = HTTPServer(("127.0.0.1", 0), Reponse)
    threading.Thread(target=serveur.serve_forever, daemon=True).start()
    adresse = f"http://127.0.0.1:{serveur.server_port}"
    monkeypatch.setattr(maj, "DERNIERE_VERSION", adresse + "/derniere")

    def publier(numero, fichiers=NOUVEAU, empreinte=None):
        contenu = zipper(fichiers)
        empreinte = empreinte or hashlib.sha256(contenu).hexdigest()
        pages["/zip"] = contenu
        pages["/derniere"] = json.dumps({
            "tag_name": f"v{numero}",
            "assets": [{
                "name": "handcontrole.zip", "browser_download_url": adresse + "/zip", "digest": f"sha256:{empreinte}",
            }],
        }).encode()

    yield publier
    serveur.shutdown()
    serveur.server_close()


@pytest.fixture
def programme(tmp_path):
    racine = tmp_path / "Téléchargé ici"
    (racine / "handcontrole").mkdir(parents=True)
    for nom in ("lancer.bat", "requirements.txt", "handcontrole/__main__.py", "handcontrole/disparu.py", "mes notes.txt"):
        (racine / nom).write_bytes(b"ancien")
    return racine


def contenu(racine):
    return {f.relative_to(racine).as_posix(): f.read_bytes() for f in racine.rglob("*") if f.is_file()}


def attendre(mises_a_jour):
    fin = time.monotonic() + 10
    while mises_a_jour.occupe and time.monotonic() < fin:
        time.sleep(0.01)


def test_trouve_puis_installe(github, programme):
    github("1.10.0")
    mises_a_jour = MisesAJour("1.9.2", programme)
    mises_a_jour.continuer()
    attendre(mises_a_jour)
    assert "1.10.0" in mises_a_jour.texte and mises_a_jour.bouton == "Installer et redémarrer"
    assert not mises_a_jour.installee
    mises_a_jour.continuer()
    attendre(mises_a_jour)
    assert mises_a_jour.installee
    assert contenu(programme) == {
        "lancer.bat": b"nouveau", "requirements.txt": b"outil==2", "mes notes.txt": b"ancien",
        "handcontrole/__main__.py": b"nouveau", "handcontrole/ajout.py": b"nouveau",
    }


@pytest.mark.parametrize("publiee", ["1.0.0", "0.9"])
def test_rien_de_plus_recent(github, programme, publiee):
    github(publiee)
    mises_a_jour = MisesAJour("1.0.0", programme)
    mises_a_jour.chercher()
    attendre(mises_a_jour)
    assert mises_a_jour.texte == "Tu as la dernière version." and not mises_a_jour.alerte


def test_aucune_version_publiee(github):
    with pytest.raises(MiseAJourImpossible, match="Aucune version"):
        maj.chercher("1.0.0")


@pytest.mark.parametrize("fichiers, empreinte", [
    (NOUVEAU, "0" * 64),
    ({"handcontrole/lancer.bat": b"seul"}, None),
    ({**NOUVEAU, "handcontrole/../../piege.py": b""}, None),
    ({**NOUVEAU, "ailleurs/piege.py": b""}, None),
    ({**NOUVEAU, "handcontrole/C:/piege.py": b""}, None),
])
def test_un_mauvais_fichier_ne_change_rien(github, programme, fichiers, empreinte):
    github("2.0", fichiers, empreinte)
    avant = contenu(programme.parent)
    with pytest.raises(MiseAJourImpossible):
        maj.installer(maj.chercher("1.0.0"), programme)
    assert contenu(programme.parent) == avant


def test_un_echec_en_route_remet_les_anciens_fichiers(github, programme, monkeypatch):
    github("2.0")
    avant = contenu(programme)
    vrai, appels = maj.os.replace, []

    def remplacer(source, cible):
        appels.append(cible)
        if len(appels) == 4:
            raise PermissionError("fichier ouvert ailleurs")
        vrai(source, cible)

    monkeypatch.setattr(maj.os, "replace", remplacer)
    with pytest.raises(MiseAJourImpossible, match="fichier ouvert"):
        maj.installer(maj.chercher("1.0.0"), programme)
    assert contenu(programme) == avant


def test_un_dossier_git_n_est_pas_ecrase(github, programme):
    github("2.0")
    (programme / ".git").mkdir()
    with pytest.raises(MiseAJourImpossible, match="git pull"):
        maj.installer(maj.chercher("1.0.0"), programme)
