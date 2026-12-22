import json

import pytest

from handcontrole.reglages import ANCIENS_DEFAUTS, Reglages


def test_cree_le_fichier_puis_relit_les_changements(tmp_path):
    chemin = tmp_path / "sous" / "reglages.json"
    assert Reglages.charger(chemin) == Reglages()
    chemin.write_text('{"version": 3, "vitesse_max": 300, "inconnu": 1}', encoding="utf-8-sig")
    assert Reglages.charger(chemin) == Reglages(vitesse_max=300.0)


@pytest.mark.parametrize("version", [1, 2])
def test_met_a_jour_un_ancien_fichier_sans_perdre_les_choix(tmp_path, version):
    chemin = tmp_path / "reglages.json"
    ancien = {**ANCIENS_DEFAUTS[version], "version": version, "marge_sortie": 0.06, "pas_molette": 30, "camera": 1, "vitesse_max": 450.0}
    chemin.write_text(json.dumps(ancien))
    attendu = Reglages(camera=1, vitesse_max=450.0)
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
