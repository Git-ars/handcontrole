import json

import pytest

from handcontrole import fichiers
from handcontrole.reglages import ANCIENS_DEFAUTS, Reglages


def test_cree_le_fichier_puis_relit_les_changements(tmp_path):
    chemin = tmp_path / "sous" / "reglages.json"
    assert Reglages.charger(chemin) == Reglages()
    chemin.write_text('{"version": 3, "vitesse_max": 300, "inconnu": 1}', encoding="utf-8-sig")
    assert Reglages.charger(chemin) == Reglages(vitesse_max=300.0)


@pytest.mark.parametrize("version", [1, 2, 3])
def test_met_a_jour_un_ancien_fichier_sans_perdre_les_choix(tmp_path, version):
    chemin = tmp_path / "reglages.json"
    ancien = {**ANCIENS_DEFAUTS[version], "version": version, "marge_sortie": 0.06, "camera": 1, "vitesse_max": 450.0}
    chemin.write_text(json.dumps(ancien))
    attendu = Reglages(camera=1, vitesse_max=450.0)
    assert Reglages.charger(chemin) == attendu
    # « Défiler par crans » est un choix, pas une ancienne valeur par défaut.
    chemin.write_text(json.dumps({**ancien, "pas_molette": 120}))
    assert Reglages.charger(chemin).pas_molette == 120
    chemin.write_text(json.dumps(ancien))
    assert Reglages.charger(chemin) == attendu
    # Une ancienne valeur choisie ensuite est respectée.
    chemin.write_text(json.dumps({**json.loads(chemin.read_text()), "seuil_bas": 0.75}))
    assert Reglages.charger(chemin).seuil_bas == 0.75


@pytest.mark.parametrize("contenu", ["{", "[]", '{"camera": "x"}', '{"pas_molette": 0}'])
def test_explique_un_fichier_illisible(tmp_path, contenu):
    chemin = tmp_path / "reglages.json"
    chemin.write_text(contenu)
    with pytest.raises(ValueError, match="reglages.json"):
        Reglages.charger(chemin)


@pytest.mark.parametrize("contenu", ["", '{"version": 3, "seuil_b', "\0" * 50])
def test_un_fichier_abime_est_mis_de_cote(tmp_path, contenu):
    chemin = tmp_path / "reglages.json"
    chemin.write_text(contenu)
    reglages, message = Reglages.charger_ou_reparer(chemin)
    assert reglages == Reglages() and "reglages-abime.json" in message
    assert (tmp_path / "reglages-abime.json").read_text() == contenu
    # Le lancement suivant est normal.
    assert Reglages.charger_ou_reparer(chemin) == (Reglages(), "")


def test_une_coupure_pendant_l_ecriture_garde_l_ancien_fichier(tmp_path, monkeypatch):
    chemin = tmp_path / "reglages.json"
    Reglages(camera=2).enregistrer(chemin)

    def coupure(*_):
        raise OSError("disque plein")

    monkeypatch.setattr(fichiers.os, "fsync", coupure)
    with pytest.raises(OSError, match="disque plein"):
        Reglages(camera=3).enregistrer(chemin)
    assert Reglages.charger(chemin).camera == 2
    assert [f.name for f in tmp_path.iterdir()] == ["reglages.json"]
    # Au premier lancement, ne pas pouvoir enregistrer n'empêche pas de s'ouvrir.
    assert Reglages.charger(tmp_path / "autre.json") == Reglages()
