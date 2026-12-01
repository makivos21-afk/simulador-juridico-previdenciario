import pytest

from app import estimate_completion_to_20, percentage_to_basis_points


def test_converte_alquotas_para_pontos_base():
    assert percentage_to_basis_points("5") == 500
    assert percentage_to_basis_points("11,00") == 1100
    assert percentage_to_basis_points("20.0") == 2000
    assert percentage_to_basis_points("") is None


def test_rejeita_alíquota_fora_do_intervalo():
    with pytest.raises(ValueError, match="entre 0% e 100%"):
        percentage_to_basis_points("105")


def test_complemento_nominal_de_11_para_20_por_cento():
    # R$ 1.500,00 x 9% = R$ 135,00 (sem juros ou multa).
    assert estimate_completion_to_20(150000, 1100) == 13500


def test_complemento_nominal_de_5_para_20_por_cento():
    # R$ 1.500,00 x 15% = R$ 225,00 (sem juros ou multa).
    assert estimate_completion_to_20(150000, 500) == 22500


def test_plano_de_20_por_cento_nao_gera_diferenca():
    assert estimate_completion_to_20(150000, 2000) == 0


def test_rejeita_salario_ou_aliquota_invalidos():
    with pytest.raises(ValueError, match="salário de contribuição positivo"):
        estimate_completion_to_20(0, 1100)
    with pytest.raises(ValueError, match="alíquotas até 20%"):
        estimate_completion_to_20(150000, 2500)
