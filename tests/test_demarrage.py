"""Vérifie que les pannes au démarrage se voient, avec un faux Windows."""

import sys
import types

import pytest

from handcontrole import __main__ as demarrage


@pytest.fixture
def windows(monkeypatch, tmp_path):
    faux = types.ModuleType("handcontrole.windows")
    faux.erreurs = []
    faux.montrees = []

    class Instance:
        deja_lancee = False

        def montrer_l_autre(self, titre):
            faux.montrees.append(titre)

        def liberer(self): ...

    class Systeme:
        def preparer(self): ...

    faux.InstanceUnique, faux.SystemeWindows = Instance, Systeme
    faux.montrer_erreur = lambda titre, texte: faux.erreurs.append(texte)
    monkeypatch.setitem(sys.modules, "handcontrole.windows", faux)
    monkeypatch.setattr("handcontrole.installation.outils_a_jour", lambda: True)
    monkeypatch.setattr(sys, "platform", "win32")
    monkeypatch.setattr(sys, "argv", ["handcontrole"])
    monkeypatch.setenv("APPDATA", str(tmp_path))
    return faux


def lancer(monkeypatch, erreur=None):
    """Lance le programme sans terminal, comme le raccourci du Bureau."""

    def ouvrir(systeme, dossier):
        if erreur is not None:
            raise erreur
        return False

    with monkeypatch.context() as m:
        m.setattr(demarrage, "_lancer", ouvrir)
        m.setattr(sys, "stdout", None)
        m.setattr(sys, "stderr", None)
        try:
            return demarrage.main()
        finally:
            if sys.stdout is not None:
                sys.stdout.close()


@pytest.mark.parametrize("erreur", [OSError("pas de réseau"), ImportError("outil manquant"), RuntimeError("panne")])
def test_toute_erreur_se_voit_et_reste_dans_le_journal(windows, monkeypatch, tmp_path, erreur):
    assert lancer(monkeypatch, erreur) == 1
    assert len(windows.erreurs) == 1 and str(erreur) in windows.erreurs[0]
    # Les lancements suivants n'effacent rien, même si le programme est déjà ouvert.
    assert lancer(monkeypatch) == 0
    windows.InstanceUnique.deja_lancee = True
    assert lancer(monkeypatch) == 0 and windows.montrees
    journal = (tmp_path / "handcontrole" / "journal.txt").read_text("utf-8")
    assert "Traceback" in journal and str(erreur) in journal and journal.count("--- Lancement") == 2


def test_un_outil_abime_se_voit(windows, monkeypatch):
    for module in ("numpy", "handcontrole.fenetre", "handcontrole.application"):
        monkeypatch.setitem(sys.modules, module, None)  # l'importer échoue
    assert demarrage.main() == 1
    assert "ModuleNotFoundError" in windows.erreurs[0]


def test_un_journal_trop_gros_est_mis_de_cote(windows, monkeypatch, tmp_path):
    dossier = tmp_path / "handcontrole"
    dossier.mkdir()
    (dossier / "journal.txt").write_text("x" * (demarrage.JOURNAL_MAXIMAL + 1))
    assert lancer(monkeypatch) == 0
    assert (dossier / "journal.txt").stat().st_size < 100
    assert (dossier / "journal-precedent.txt").stat().st_size > demarrage.JOURNAL_MAXIMAL
