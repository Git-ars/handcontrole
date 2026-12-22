"""Vérifie sous Windows que la molette fait vraiment bouger une fenêtre."""

import sys
import time

import pytest

if sys.platform != "win32":
    pytest.skip("seulement sous Windows", allow_module_level=True)

import ctypes
import tkinter as tk

from handcontrole.windows import SystemeWindows, user32

KEYEVENTF_KEYUP = 2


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
