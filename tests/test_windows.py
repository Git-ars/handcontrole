"""Vérifie sous Windows que la molette fait vraiment bouger une fenêtre."""

import os
import subprocess
import sys
import time
from pathlib import Path

import pytest

if sys.platform != "win32":
    pytest.skip("seulement sous Windows", allow_module_level=True)

import ctypes
import tkinter as tk
from ctypes import wintypes

from handcontrole.fenetre import TITRE
from handcontrole.windows import SystemeWindows, user32

KEYEVENTF_KEYUP = 2
WM_CLOSE = 0x0010


def actualiser(fenetre, duree=0.4):
    fin = time.monotonic() + duree
    while time.monotonic() < fin:
        fenetre.update()
        time.sleep(0.01)


def test_molette_et_fenetre_visee():
    systeme = SystemeWindows()
    systeme.preparer()
    fenetre = tk.Tk()
    try:
        fenetre.geometry("500x400+100+100")
        fenetre.attributes("-topmost", True)
        texte = tk.Text(fenetre)
        texte.pack(fill="both", expand=True)
        texte.insert("1.0", "\n".join(f"ligne {i}" for i in range(500)))
        fenetre.focus_force()
        actualiser(fenetre)

        user32.SetCursorPos(300, 300)
        actualiser(fenetre)
        assert systeme.souris_sur_fenetre_active()

        for _ in range(8):
            systeme.defiler(30)
        actualiser(fenetre)
        descendu = texte.yview()[0]
        assert descendu > 0
        for _ in range(4):
            systeme.defiler(-30)
        actualiser(fenetre)
        assert texte.yview()[0] < descendu

        user32.SetCursorPos(900, 650)
        actualiser(fenetre)
        assert not systeme.souris_sur_fenetre_active()
    finally:
        fenetre.destroy()


def test_raccourci_clavier():
    systeme = SystemeWindows()
    appuis, refuses = systeme.ecouter_raccourcis("P")
    try:
        assert refuses == []
        for touche in (0x11, 0x12, ord("P")):
            user32.keybd_event(touche, 0, 0, 0)
        for touche in (ord("P"), 0x12, 0x11):
            user32.keybd_event(touche, 0, KEYEVENTF_KEYUP, 0)
        assert appuis.get(timeout=2) == "P"
    finally:
        systeme.fermer()


def test_zone_de_travail():
    x, y, largeur, hauteur = SystemeWindows().zone_de_travail()
    assert 0 < largeur <= user32.GetSystemMetrics(0) - x
    assert 0 < hauteur <= user32.GetSystemMetrics(1) - y


def test_taille_de_la_structure_input():
    from handcontrole.windows import INPUT

    assert ctypes.sizeof(INPUT) == 40


def test_l_application_s_ouvre_sans_terminal(tmp_path):
    """Lance le vrai programme comme le fait le raccourci. Sans webcam, il doit l'expliquer et rester ouvert."""
    racine = Path(__file__).parent.parent
    pythonw = Path(sys.executable).with_name("pythonw.exe")
    commande = [str(pythonw), "-m", "handcontrole"]
    donnees = tmp_path / "handcontrole"
    donnees.mkdir()
    # Sans les yeux, pas de calibrage en plein écran.
    (donnees / "reglages.json").write_text('{"version": 3, "yeux_actifs": false}')
    environnement = {**os.environ, "APPDATA": str(tmp_path)}

    def chercher_fenetre():
        return user32.FindWindowW(None, TITRE)

    processus = subprocess.Popen(commande, cwd=racine, env=environnement)
    try:
        fin = time.monotonic() + 60
        while not chercher_fenetre():
            assert processus.poll() is None, (donnees / "journal.txt").read_text("utf-8")
            assert time.monotonic() < fin
            time.sleep(0.2)
        time.sleep(8)
        assert processus.poll() is None, (donnees / "journal.txt").read_text("utf-8")
        # La fenêtre principale, et non le bandeau.
        cadre = wintypes.RECT()
        user32.GetWindowRect(wintypes.HWND(chercher_fenetre()), ctypes.byref(cadre))
        assert cadre.bottom - cadre.top > 400
        # Un second lancement se contente de montrer la première fenêtre.
        assert subprocess.run(commande, cwd=racine, env=environnement, timeout=30).returncode == 0
        assert processus.poll() is None
        user32.PostMessageW(chercher_fenetre(), WM_CLOSE, 0, 0)
        assert processus.wait(timeout=15) == 0
    finally:
        processus.kill()
    journal = (donnees / "journal.txt").read_text("utf-8")
    assert "Traceback" not in journal, journal


def test_le_raccourci_du_bureau_ouvre_l_application():
    from handcontrole.installation import RACINE, outils_a_jour

    assert outils_a_jour()
    script = (
        "$l = (New-Object -ComObject WScript.Shell).CreateShortcut("
        "(Join-Path ([Environment]::GetFolderPath('Desktop')) 'HandControle.lnk'));"
        "$l.TargetPath; $l.Arguments; $l.WorkingDirectory"
    )
    lignes = subprocess.run(
        ["powershell", "-NoProfile", "-Command", script], capture_output=True, text=True, check=True
    ).stdout.split("\n")
    cible, arguments, dossier = (ligne.strip() for ligne in lignes[:3])
    assert Path(cible).name == "pythonw.exe" and Path(cible).exists()
    assert arguments == "-m handcontrole" and Path(dossier) == RACINE
