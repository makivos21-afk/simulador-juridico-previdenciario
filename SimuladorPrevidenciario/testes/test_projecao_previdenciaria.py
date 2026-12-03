from __future__ import annotations

from decimal import Decimal

from projecao_previdenciaria import simular_projecao


def _month_sequence(start_year: int, start_month: int, end_year: int, end_month: int):
    year, month = start_year, start_month
    while (year, month) <= (end_year, end_month):
        yield f"{year:04d}-{month:02d}"
        month += 1
        if month > 12:
            month = 1
            year += 1


def _projection_base():
    salary_rows = []
    factors = {}
    minimums = {}
    ceilings = {}
    for competence in _month_sequence(2000, 1, 2026, 11):
        salary_rows.append({
            "competencia": competence,
            "valor_centavos": 400000,
            "descartar": False,
            "valido": True,
        })
        factors[competence] = Decimal("1")
        if competence >= "2019-11":
            minimums[competence] = 162100
        ceilings[competence] = 847555
    minimums["2026-12"] = 162100
    ceilings["2026-12"] = 847555
    return salary_rows, factors, minimums, ceilings


def test_projecao_compara_primeira_data_e_maior_rmi_sem_gravar_contribuicoes():
    salaries, factors, minimums, ceilings = _projection_base()
    result = simular_projecao(
        nascimento="1965-01-01",
        sexo="M",
        primeira_filiacao_confirmada="2000-01-01",
        periodos_historicos=[{
            "inicio": "2000-01-01", "fim": None, "categoria": "COMUM",
            "especial_grau": None, "contar": True,
        }],
        salarios_historicos=salaries,
        fatores_correcao_atuais=factors,
        salario_minimo_historico=minimums,
        teto_historico=ceilings,
        data_referencia="2026-12-03",
        salario_contribuicao_centavos=400000,
        crescimento_real_anual_percentual=0,
        horizonte_anos=20,
        modalidade="FACULTATIVO_20",
    )
    assert result["contribuicoes_futuras_persistidas"] is False
    assert result["rmi_homologada"] is False
    assert result["competencias_futuras_simuladas"] == 240
    assert result["custo_total_contribuicoes_futuras_centavos_no_horizonte"] == 240 * 80000
    assert result["mais_rapida"] is not None
    assert result["maior_rmi"] is not None
    assert result["mais_rapida"]["data_dib_estimada"] <= result["maior_rmi"]["data_dib_estimada"]
    assert result["mais_rapida"]["rmi_estimada_centavos_valores_atuais"] is not None
    assert result["mais_rapida"]["recuperacao_simples_meses_de_beneficio"] is not None
    assert any(item["tipo_alternativa"] == "MAIOR_RMI_NO_HORIZONTE" for item in result["alternativas"])


def test_projecao_respeita_teto_salarial_e_preserva_premissas_em_reais_atuais():
    salaries, factors, minimums, ceilings = _projection_base()
    result = simular_projecao(
        nascimento="1965-01-01",
        sexo="M",
        primeira_filiacao_confirmada="2000-01-01",
        periodos_historicos=[{
            "inicio": "2000-01-01", "fim": None, "categoria": "COMUM",
            "especial_grau": None, "contar": True,
        }],
        salarios_historicos=salaries,
        fatores_correcao_atuais=factors,
        salario_minimo_historico=minimums,
        teto_historico=ceilings,
        data_referencia="2026-12-03",
        salario_contribuicao_centavos=990000,
        crescimento_real_anual_percentual=3,
        horizonte_anos=5,
        modalidade="CONTRIBUINTE_INDIVIDUAL_20",
    )
    assert result["salario_contribuicao_inicial_centavos"] == 847555
    assert any("limitado ao teto" in warning for warning in result["avisos"])
    assert "inflação nominal futura não é prevista" in " ".join(result["premissas"])


def test_projecao_rejeita_aliquotas_nao_integradas_e_horizonte_invalido():
    import pytest

    salaries, factors, minimums, ceilings = _projection_base()
    common = dict(
        nascimento="1965-01-01",
        sexo="M",
        primeira_filiacao_confirmada="2000-01-01",
        periodos_historicos=[],
        salarios_historicos=salaries,
        fatores_correcao_atuais=factors,
        salario_minimo_historico=minimums,
        teto_historico=ceilings,
        data_referencia="2026-12-03",
        salario_contribuicao_centavos=400000,
    )
    with pytest.raises(ValueError, match="Modalidade"):
        simular_projecao(**common, modalidade="MEI_5")
    with pytest.raises(ValueError, match="Horizonte"):
        simular_projecao(**common, modalidade="FACULTATIVO_20", horizonte_anos=51)
