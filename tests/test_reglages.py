import pytest

from handcontrole.reglages import Reglages


def test_cree_le_fichier_puis_relit_les_changements(tmp_path):
    chemin = tmp_path / "sous" / "reglages.json"
    assert Reglages.charger(chemin) == Reglages()
    chemin.write_text('{"vitesse_max": 300, "inconnu": 1}', encoding="utf-8-sig")
    assert Reglages.charger(chemin) == Reglages(vitesse_max=300.0)


@pytest.mark.parametrize("contenu", ["{", "[]", '{"camera": "x"}', '{"pas_molette": 0}'])
def test_explique_un_fichier_illisible(tmp_path, contenu):
    chemin = tmp_path / "reglages.json"
    chemin.write_text(contenu)
    with pytest.raises(ValueError, match="reglages.json"):
        Reglages.charger(chemin)
