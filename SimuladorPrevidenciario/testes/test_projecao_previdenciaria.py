from __future__ import annotations

from decimal import Decimal

import pytest

from projecao_previdenciaria import projetar_aposentadoria_cliente, simular_projecao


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
            "tipo_filiado": "EMPREGADO",
            "inicio_vinculo": "2000-01-01",
        })
        factors[competence] = Decimal("1")
        if competence >= "2019-11":
            minimums[competence] = 162100
        ceilings[competence] = 847555
    minimums["2026-12"] = 162100
    ceilings["2026-12"] = 847555
    return salary_rows, factors, minimums, ceilings


def _projection_args():
    salaries, factors, minimums, ceilings = _projection_base()
    return {
        "nascimento": "1965-01-01",
        "sexo": "M",
        "primeira_filiacao_confirmada": "2000-01-01",
        "periodos_historicos": [{
            "inicio": "2000-01-01",
            "fim": None,
            "categoria": "COMUM",
            "especial_grau": None,
            "contar": True,
            "especial_conversao_confirmada": False,
        }],
        "salarios_historicos": salaries,
        "fatores_correcao_atuais": factors,
        "salario_minimo_historico": minimums,
        "teto_historico": ceilings,
        "data_referencia": "2026-12-03",
        "salario_contribuicao_centavos": 400000,
        "horizonte_anos": 1,
        "modalidade": "FACULTATIVO_20",
    }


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
        simular_projecao(**common, modalidade="MEI_10")
    with pytest.raises(ValueError, match="Horizonte"):
        simular_projecao(**common, modalidade="FACULTATIVO_20", horizonte_anos=51)



def test_planos_reduzidos_exigem_declaracao_de_enquadramento():
    import pytest

    salaries, factors, minimums, ceilings = _projection_base()
    common = dict(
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
        salario_contribuicao_centavos=162100,
        horizonte_anos=10,
    )
    for modality in (
        "CONTRIBUINTE_INDIVIDUAL_11",
        "FACULTATIVO_11",
        "FACULTATIVO_BAIXA_RENDA_5",
        "MEI_5",
    ):
        with pytest.raises(ValueError, match="confirme expressamente o enquadramento"):
            simular_projecao(**common, modalidade=modality)


def test_mei_5_usa_minimo_restringe_regras_por_idade_e_calcula_custo_previdenciario():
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
        salario_contribuicao_centavos=162100,
        horizonte_anos=10,
        modalidade="MEI_5",
        crescimento_real_anual_percentual=10,
        declaracao_enquadramento=True,
    )

    assert result["modalidade"] == "MEI_5"
    assert result["aliquota_percentual"] == "5"
    assert result["declaracao_enquadramento_confirmada"] is True
    assert result["regras_limitadas_a_aposentadoria_por_idade"] is True
    assert result["salario_contribuicao_inicial_centavos"] == 162100
    assert result["custo_total_contribuicoes_futuras_centavos_no_horizonte"] == 120 * 8105
    assert result["alternativas"]
    assert all("aposentadoria por idade" in item["regra"].casefold() for item in result["alternativas"])
    assert any("não inclui icms/iss" in warning.casefold() for warning in result["avisos"])
    assert result["contribuicoes_futuras_persistidas"] is False
    assert result["rmi_homologada"] is False


def test_facultativo_baixa_renda_5_exige_base_no_salario_minimo():
    import pytest

    salaries, factors, minimums, ceilings = _projection_base()
    with pytest.raises(ValueError, match="utiliza exclusivamente o salário mínimo"):
        simular_projecao(
            nascimento="1965-01-01",
            sexo="M",
            primeira_filiacao_confirmada="2000-01-01",
            periodos_historicos=[],
            salarios_historicos=salaries,
            fatores_correcao_atuais=factors,
            salario_minimo_historico=minimums,
            teto_historico=ceilings,
            data_referencia="2026-12-03",
            salario_contribuicao_centavos=200000,
            horizonte_anos=1,
            modalidade="FACULTATIVO_BAIXA_RENDA_5",
            declaracao_enquadramento=True,
        )


def test_facultativo_11_calcula_11_por_cento_e_limita_a_aposentadoria_por_idade():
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
        salario_contribuicao_centavos=162100,
        horizonte_anos=10,
        modalidade="FACULTATIVO_11",
        declaracao_enquadramento=True,
    )

    assert result["aliquota_percentual"] == "11"
    assert result["custo_total_contribuicoes_futuras_centavos_no_horizonte"] == 120 * 17831
    assert all("aposentadoria por idade" in item["regra"].casefold() for item in result["alternativas"])
    assert any("plano simplificado de 11%" in item for item in result["premissas"])


def test_20_por_cento_preserva_regras_urbanas_gerais_sem_declaracao_adicional():
    salaries, factors, minimums, ceilings = _projection_base()
    result = simular_projecao(
        nascimento="1965-01-01",
        sexo="M",
        primeira_filiacao_confirmada="1985-01-01",
        periodos_historicos=[{
            "inicio": "1985-01-01", "fim": None, "categoria": "COMUM",
            "especial_grau": None, "contar": True,
        }],
        salarios_historicos=salaries,
        fatores_correcao_atuais=factors,
        salario_minimo_historico=minimums,
        teto_historico=ceilings,
        data_referencia="2026-12-03",
        salario_contribuicao_centavos=400000,
        horizonte_anos=5,
        modalidade="FACULTATIVO_20",
    )

    assert result["declaracao_enquadramento_confirmada"] is False
    assert result["regras_limitadas_a_aposentadoria_por_idade"] is False
    assert any("Transição — pontos" in item["regra"] for item in result["alternativas"])
    assert result["modalidade"] == "FACULTATIVO_20"

def test_projecao_preserva_e_expoe_conversao_especial_historica_confirmada():
    salaries, factors, minimums, ceilings = _projection_base()
    result = simular_projecao(
        nascimento="1965-01-01",
        sexo="M",
        primeira_filiacao_confirmada="2000-01-01",
        periodos_historicos=[{
            "inicio": "2000-01-01",
            "fim": "2000-12-31",
            "categoria": "ESPECIAL",
            "especial_grau": 20,
            "especial_conversao_confirmada": True,
            "contar": True,
        }],
        salarios_historicos=salaries,
        fatores_correcao_atuais=factors,
        salario_minimo_historico=minimums,
        teto_historico=ceilings,
        data_referencia="2026-12-03",
        salario_contribuicao_centavos=400000,
        crescimento_real_anual_percentual=0,
        horizonte_anos=1,
        modalidade="FACULTATIVO_20",
    )

    assert result["tempo_historico_sem_conversao_especial_dias"] == 366
    assert result["tempo_historico_com_conversao_especial_dias"] == 640
    assert result["dias_acrescidos_conversao_especial_historica"] == 274
    assert result["vinculos_especiais_com_conversao_confirmada"] == 1
    assert any("não aumenta carência" in item.casefold() for item in result["premissas"])


def test_projecao_nao_aplica_conversao_especial_sem_confirmacao():
    salaries, factors, minimums, ceilings = _projection_base()
    result = simular_projecao(
        nascimento="1965-01-01",
        sexo="M",
        primeira_filiacao_confirmada="2000-01-01",
        periodos_historicos=[{
            "inicio": "2000-01-01",
            "fim": "2000-12-31",
            "categoria": "ESPECIAL",
            "especial_grau": 20,
            "especial_conversao_confirmada": False,
            "contar": True,
        }],
        salarios_historicos=salaries,
        fatores_correcao_atuais=factors,
        salario_minimo_historico=minimums,
        teto_historico=ceilings,
        data_referencia="2026-12-03",
        salario_contribuicao_centavos=400000,
        horizonte_anos=1,
        modalidade="FACULTATIVO_20",
    )

    assert result["tempo_historico_sem_conversao_especial_dias"] == 366
    assert result["tempo_historico_com_conversao_especial_dias"] == 366
    assert result["dias_acrescidos_conversao_especial_historica"] == 0
    assert result["vinculos_especiais_com_conversao_confirmada"] == 0



def test_projecao_mantem_carencia_pendente_e_expoe_bloqueio():
    salaries, factors, minimums, ceilings = _projection_base()
    # Mantém apenas 120 competências históricas revisadas; a integração
    # informa que há outros salários/competências do CNIS ainda pendentes.
    salaries = salaries[-120:]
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
        horizonte_anos=5,
        modalidade="FACULTATIVO_20",
        carencia_tem_pendencias=True,
    )
    assert result["carencia_tem_pendencias"] is True
    assert any("Carência pendente de conferência documental" in aviso for aviso in result["avisos"])
    assert result["contribuicoes_futuras_persistidas"] is False
    # O status pendente não deve virar uma negativa definitiva apenas porque
    # a projeção começou com 120 competências aceitas no CNIS.
    assert result["alternativas"]
    assert all(item["data_dib_estimada"] >= "2031-01-01" for item in result["alternativas"])



def test_projecao_preserva_pendencia_documental_de_tempo_em_todos_os_cenarios():
    salaries, factors, minimums, ceilings = _projection_base()
    result = simular_projecao(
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
        horizonte_anos=2,
        tempo_tem_pendencias_documentais=True,
    )

    assert result["tempo_tem_pendencias_documentais"] is True
    assert any("Tempo histórico pendente de conferência documental" in warning
               for warning in result["avisos"])


@pytest.mark.parametrize("invalid_value", ["false", "0", 0, 1, None])
def test_projecao_rejeita_declaracao_de_enquadramento_nao_booleana(invalid_value):
    with pytest.raises(ValueError, match="declaração de enquadramento.*booleano"):
        simular_projecao(**_projection_args(), declaracao_enquadramento=invalid_value)


@pytest.mark.parametrize("field", ["contar", "especial_conversao_confirmada"])
@pytest.mark.parametrize("invalid_value", ["false", "0", 0, 1, None])
def test_projecao_rejeita_flags_de_periodo_nao_booleanas(field, invalid_value):
    args = _projection_args()
    args["periodos_historicos"][0][field] = invalid_value
    with pytest.raises(ValueError, match=field):
        simular_projecao(**args)


@pytest.mark.parametrize("field", ["descartar", "valido", "carencia_confirmada"])
@pytest.mark.parametrize("invalid_value", ["false", "0", 0, 1, None])
def test_projecao_rejeita_flags_de_salario_nao_booleanas(field, invalid_value):
    args = _projection_args()
    args["salarios_historicos"][0][field] = invalid_value
    with pytest.raises(ValueError, match=field):
        simular_projecao(**args)


@pytest.mark.parametrize("field", ["salario_minimo_historico", "teto_historico"])
@pytest.mark.parametrize("invalid_value", [True, 100.5, "100.5", 0, -1, "NaN"])
def test_projecao_rejeita_tabelas_monetarias_invalidas(field, invalid_value):
    args = _projection_args()
    competence = "2026-11"
    args[field][competence] = invalid_value
    with pytest.raises(ValueError, match="inteiro positivo em centavos"):
        simular_projecao(**args)


@pytest.mark.parametrize("invalid_salary", [True, 100.5, "100.5", 0, -1, "NaN"])
def test_projecao_rejeita_salario_historico_invalido(invalid_salary):
    args = _projection_args()
    args["salarios_historicos"][0]["valor_centavos"] = invalid_salary
    with pytest.raises(ValueError, match="inteiro positivo em centavos"):
        simular_projecao(**args)


@pytest.mark.parametrize("field", ["carencia_tem_pendencias", "tempo_tem_pendencias_documentais"])
@pytest.mark.parametrize("invalid_value", ["false", "0", 0, 1, None])
def test_projecao_rejeita_flags_de_pendencia_nao_booleanas(field, invalid_value):
    args = _projection_args()
    args[field] = invalid_value
    with pytest.raises(ValueError, match="booleano"):
        simular_projecao(**args)


@pytest.mark.parametrize("invalid_client_id", [True, 0, -1, 1.5, "1", None])
def test_wrapper_projecao_rejeita_id_de_cliente_invalido_antes_de_acessar_banco(invalid_client_id):
    with pytest.raises(ValueError, match="ID do cliente.*inteiro positivo"):
        projetar_aposentadoria_cliente(
            None,
            invalid_client_id,
            salario_contribuicao_centavos=400000,
            horizonte_anos=1,
        )


@pytest.mark.parametrize("invalid_horizon", [True, 1.5, "5", 0, 51])
def test_wrapper_projecao_rejeita_horizonte_invalido_antes_de_acessar_banco(invalid_horizon):
    with pytest.raises(ValueError, match="Horizonte"):
        projetar_aposentadoria_cliente(
            None,
            1,
            salario_contribuicao_centavos=400000,
            horizonte_anos=invalid_horizon,
        )


@pytest.mark.parametrize("invalid_salary", [True, 400000.5, "400000.5", 0, -1, "NaN"])
def test_wrapper_projecao_rejeita_salario_inicial_invalido_sem_truncar(invalid_salary):
    with pytest.raises(ValueError, match="inteiro positivo em centavos"):
        projetar_aposentadoria_cliente(
            None,
            1,
            salario_contribuicao_centavos=invalid_salary,
            horizonte_anos=1,
        )


@pytest.mark.parametrize("invalid_declaration", ["false", "0", 0, 1, None])
def test_wrapper_projecao_rejeita_declaracao_nao_booleana_antes_de_acessar_banco(invalid_declaration):
    with pytest.raises(ValueError, match="declaração de enquadramento.*booleano"):
        projetar_aposentadoria_cliente(
            None,
            1,
            salario_contribuicao_centavos=400000,
            horizonte_anos=1,
            declaracao_enquadramento=invalid_declaration,
        )


def test_wrapper_projecao_rejeita_data_de_referencia_nao_canonica():
    with pytest.raises(ValueError, match="Data de referência inválida"):
        projetar_aposentadoria_cliente(
            None,
            1,
            salario_contribuicao_centavos=400000,
            horizonte_anos=1,
            data_referencia="03/12/2026",
        )
