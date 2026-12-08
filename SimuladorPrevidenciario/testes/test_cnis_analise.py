from cnis_analise import analisar_cnis


def _link(link_id=1, category="EMPREGADO", employer="Empresa A", **extra):
    return {
        "id": link_id,
        "sequencia_cnis": link_id,
        "empregador": employer,
        "tipo_filiado": category,
        "data_inicio": "2020-01-01",
        "data_fim": None,
        "indicador_cnis": None,
        "observacoes": "{}",
        **extra,
    }


def _salary(competence, cents, link_id=1, **extra):
    return {
        "id": 1,
        "vinculo_id": link_id,
        "sequencia_cnis": link_id,
        "competencia": competence,
        "valor_centavos": cents,
        "valor_contribuicao_centavos": None,
        "salario_contribuicao_ausente": cents is None,
        "indicador_cnis": None,
        "tipo_lancamento": "REMUNERACAO",
        "observacoes": "{}",
        **extra,
    }


def test_empregado_acima_minimo_nao_tem_complemento_estimado():
    result = analisar_cnis(
        [_link()],
        [_salary("2020-03", 120000)],
        {"2020-03": 104500},
    )

    row = result["abaixo_minimo"][0]
    assert row["total_salario_centavos"] == 120000
    assert row["diferenca_base_centavos"] == 0
    assert row["status"] == "ACIMA_DO_MINIMO"


def test_empregado_abaixo_minimo_calcula_diferenca_e_complemento():
    result = analisar_cnis(
        [_link()],
        [_salary("2020-03", 90000)],
        {"2020-03": 104500},
    )

    row = result["abaixo_minimo"][0]
    assert row["diferenca_base_centavos"] == 14500
    assert row["aliquota_complementacao_percentual"] == "7.5"
    assert row["complementacao_estimada_centavos"] == 1088
    assert row["status"] == "ESTIMATIVA_POR_CATEGORIA"
    assert "não inclui juros/multa" in row["explicacao"].casefold()


def test_empregado_2019_11_ate_2020_02_usa_oito_porcento():
    result = analisar_cnis(
        [_link()],
        [_salary("2019-11", 90000)],
        {"2019-11": 99800},
    )

    row = result["abaixo_minimo"][0]
    assert row["aliquota_complementacao_percentual"] == "8"
    assert row["complementacao_estimada_centavos"] == 784


def test_contribuinte_individual_sem_plano_nao_recebe_estimativa_inventada():
    result = analisar_cnis(
        [_link(category="CONTRIBUINTE_INDIVIDUAL")],
        [_salary("2021-01", 90000)],
        {"2021-01": 110000},
    )

    row = result["abaixo_minimo"][0]
    assert row["status"] == "CONFIRMAR_PLANO_CI"
    assert row["complementacao_estimada_centavos"] is None


def test_facultativo_e_mei_exigem_regularizacao_especifica():
    for category in ("FACULTATIVO", "MEI"):
        result = analisar_cnis(
            [_link(category=category)],
            [_salary("2021-01", 90000)],
            {"2021-01": 110000},
        )
        row = result["abaixo_minimo"][0]
        assert row["status"] == "REGULARIZACAO_ESPECIFICA"
        assert row["complementacao_estimada_centavos"] is None


def test_competencia_anterior_reforma_nao_usa_formula_ec103():
    result = analisar_cnis(
        [_link()],
        [_salary("2018-10", 90000)],
        {"2018-10": 95400},
    )

    row = result["abaixo_minimo"][0]
    assert row["status"] == "REVISAR_REGRA_ANTERIOR"
    assert row["complementacao_estimada_centavos"] is None


def test_concomitancia_consolida_remuneracoes_do_mes():
    result = analisar_cnis(
        [
            _link(1, "EMPREGADO", "Empresa A"),
            _link(2, "EMPREGADO", "Empresa B"),
        ],
        [
            _salary("2020-03", 60000, 1),
            _salary("2020-03", 45000, 2),
        ],
        {"2020-03": 104500},
    )

    row = result["abaixo_minimo"][0]
    assert row["total_salario_centavos"] == 105000
    assert row["status"] == "ACIMA_DO_MINIMO"


def test_valor_invalido_na_auditoria_bloqueia_estimativa():
    result = analisar_cnis(
        [_link()],
        [_salary("2020-03", 90000)],
        {"2020-03": 104500},
        achados_auditoria=[{
            "codigo": "SALARIOS_CONFLITANTES_NA_COMPETENCIA",
            "competencia": "2020-03",
            "titulo": "Salários conflitantes",
        }],
    )

    row = result["abaixo_minimo"][0]
    assert row["status"] == "CONFERENCIA_OBRIGATORIA"
    assert row["complementacao_estimada_centavos"] is None


def test_indicadores_sao_exibidos_por_vinculo_e_competencia():
    link = _link()
    link["indicador_cnis"] = "PEXT"
    salary = _salary("2020-03", 120000)
    salary["indicador_cnis"] = "IREM-INDPEND"

    result = analisar_cnis(
        [link],
        [salary],
        {"2020-03": 104500},
    )

    assert {row["indicador"] for row in result["indicadores"]} == {"PEXT", "IREM-INDPEND"}
    assert result["resumo"]["quantidade_indicadores"] == 2


def test_base_historica_ausente_nao_presume_salario_minimo():
    result = analisar_cnis(
        [_link()],
        [_salary("2020-03", 90000)],
        {},
    )

    row = result["abaixo_minimo"][0]
    assert row["status"] == "BASE_OFICIAL_AUSENTE"
    assert row["diferenca_base_centavos"] is None
    assert row["complementacao_estimada_centavos"] is None


def test_mei_e_identificado_separadamente_de_contribuinte_individual():
    from leitor_cnis import _filiado_category_signals

    assert _filiado_category_signals("Microempreendedor Individual — MEI") == ["MEI"]
    assert _filiado_category_signals("Contribuinte Individual") == ["CONTRIBUINTE_INDIVIDUAL"]


def test_mei_extraido_nao_recebe_formula_padrao_de_contribuinte_individual():
    result = analisar_cnis(
        [_link(category="MEI")],
        [_salary("2021-01", 90000)],
        {"2021-01": 110000},
    )

    row = result["abaixo_minimo"][0]
    assert row["status"] == "REGULARIZACAO_ESPECIFICA"
    assert row["complementacao_estimada_centavos"] is None


def test_salario_descartado_da_media_continua_na_consolidacao_do_minimo():
    result = analisar_cnis(
        [_link()],
        [_salary("2020-03", 90000, descartar=1)],
        {"2020-03": 104500},
    )

    row = result["abaixo_minimo"][0]
    assert row["total_salario_centavos"] == 90000
    assert row["diferenca_base_centavos"] == 14500
    assert row["status"] == "ESTIMATIVA_POR_CATEGORIA"


def test_salario_ausente_nao_presume_falta_da_competencia_inteira():
    result = analisar_cnis(
        [_link()],
        [_salary("2020-03", None)],
        {"2020-03": 104500},
    )

    row = result["abaixo_minimo"][0]
    assert row["status"] == "SALARIO_NAO_IDENTIFICADO"
    assert row["diferenca_base_centavos"] is None
    assert row["complementacao_estimada_centavos"] is None


def test_registro_sem_salario_concomitante_bloqueia_estimativa_do_mes():
    result = analisar_cnis(
        [_link(1, "EMPREGADO", "Empresa A"), _link(2, "EMPREGADO", "Empresa B")],
        [
            _salary("2020-03", 60000, 1),
            _salary("2020-03", None, 2),
        ],
        {"2020-03": 104500},
    )

    row = result["abaixo_minimo"][0]
    assert row["status"] == "CONFERENCIA_OBRIGATORIA"
    assert row["diferenca_base_centavos"] is None
    assert row["complementacao_estimada_centavos"] is None


def test_categoria_ci_20_confirmada_permite_estimar_contribuicao_diferencial():
    result = analisar_cnis(
        [_link(category="CONTRIBUINTE_INDIVIDUAL")],
        [_salary(
            "2021-01",
            90000,
            categoria_contribuicao="CONTRIBUINTE_INDIVIDUAL_20",
            plano_contribuicao="CONTRIBUINTE_INDIVIDUAL_20",
        )],
        {"2021-01": 110000},
    )

    row = result["abaixo_minimo"][0]
    assert row["status"] == "ESTIMATIVA_POR_CATEGORIA"
    assert row["aliquota_complementacao_percentual"] == "20"
    assert row["complementacao_estimada_centavos"] == 4000


def test_painel_distingue_salario_ausente_de_valor_invalido():
    invalid = analisar_cnis(
        [_link()],
        [_salary("2020-03", 100000.5)],
        {"2020-03": 104500},
    )["salarios"][0]
    missing = analisar_cnis(
        [_link()],
        [_salary("2020-03", None)],
        {"2020-03": 104500},
    )["salarios"][0]

    assert invalid["salario_valor_invalido"] is True
    assert invalid["salario_ausente"] is False
    assert missing["salario_ausente"] is True
    assert missing["salario_valor_invalido"] is False


def test_painel_identifica_valor_de_contribuicao_invalido():
    row = _salary("2020-03", 100000, valor_contribuicao_centavos=30000.5)
    result = analisar_cnis([_link()], [row], {"2020-03": 104500})

    assert result["salarios"][0]["contribuicao_valor_invalido"] is True



def test_identifica_competencias_sem_lancamento_em_vinculo_encerrado_sem_inventar_valores():
    link = _link()
    link["data_fim"] = "2020-03-31"
    result = analisar_cnis(
        [link],
        [_salary("2020-01", 150000)],
        {"2020-01": 104500},
    )

    gaps = [
        row for row in result["abaixo_minimo"]
        if row["status"] == "SEM_LANCAMENTO_NO_VINCULO"
    ]
    assert [row["competencia"] for row in gaps] == ["2020-02", "2020-03"]
    assert all(row["diferenca_base_centavos"] is None for row in gaps)
    assert all(row["complementacao_estimada_centavos"] is None for row in gaps)
    assert all("lacuna documental" in row["explicacao"].casefold() for row in gaps)
    assert result["resumo"]["quantidade_lacunas_remuneracao"] == 2


def test_lacuna_nao_e_criada_quando_a_competencia_tem_lancamento_associado():
    link = _link()
    link["data_fim"] = "2020-03-31"
    result = analisar_cnis(
        [link],
        [
            _salary("2020-01", 150000),
            _salary("2020-02", None),
            _salary("2020-03", 150000),
        ],
        {"2020-01": 104500, "2020-02": 104500, "2020-03": 104500},
    )

    gaps = [
        row for row in result["abaixo_minimo"]
        if row["status"] == "SEM_LANCAMENTO_NO_VINCULO"
    ]
    assert gaps == []


def test_nao_inventa_lacunas_para_vinculo_em_aberto_sem_data_base():
    link = _link()
    link["data_fim"] = None
    result = analisar_cnis([link], [], {})

    assert result["resumo"]["quantidade_lacunas_remuneracao"] == 0


def test_nao_gera_lacunas_mensais_para_registro_de_beneficio():
    link = _link()
    link["data_fim"] = "2020-03-31"
    link["categoria"] = "BENEFICIO"
    link["natureza_registro"] = "BENEFICIO"
    result = analisar_cnis([link], [], {})

    assert result["resumo"]["quantidade_lacunas_remuneracao"] == 0


def test_associa_lancamento_pela_sequencia_quando_ela_e_unica():
    link = _link()
    link["data_fim"] = "2020-02-29"
    salary = _salary("2020-01", 150000)
    salary["vinculo_id"] = None

    result = analisar_cnis([link], [salary], {"2020-01": 104500})

    gaps = [
        row for row in result["abaixo_minimo"]
        if row["status"] == "SEM_LANCAMENTO_NO_VINCULO"
    ]
    assert [row["competencia"] for row in gaps] == ["2020-02"]


def test_nao_cria_lacunas_quando_sequencia_repetida_impede_associacao():
    first = _link(1, employer="Empresa A")
    second = _link(2, employer="Empresa B")
    first["sequencia_cnis"] = 7
    second["sequencia_cnis"] = 7
    first["data_fim"] = "2020-02-29"
    second["data_fim"] = "2020-02-29"
    salary = _salary("2020-01", 150000, 1)
    salary["vinculo_id"] = None
    salary["sequencia_cnis"] = 7

    result = analisar_cnis([first, second], [salary], {"2020-01": 104500})

    assert result["resumo"]["quantidade_lacunas_remuneracao"] == 0


def test_identifica_lacuna_em_vinculo_ativo_ate_ultimo_mes_completo():
    link = _link()
    link["data_fim"] = None
    result = analisar_cnis(
        [link],
        [_salary("2020-01", 150000)],
        {"2020-01": 104500},
        data_referencia="2020-03-15",
    )

    gaps = [
        row for row in result["abaixo_minimo"]
        if row["status"] == "SEM_LANCAMENTO_NO_VINCULO_ATIVO"
    ]
    assert [row["competencia"] for row in gaps] == ["2020-02"]
    assert gaps[0]["diferenca_base_centavos"] is None
    assert gaps[0]["complementacao_estimada_centavos"] is None
    assert "último mês completo (02/2020)" in gaps[0]["explicacao"]
    assert "atualização do CNIS" in gaps[0]["explicacao"]
    assert result["resumo"]["quantidade_lacunas_remuneracao"] == 1


def test_nao_gera_lacunas_em_vinculo_ativo_sem_data_referencia():
    link = _link()
    link["data_fim"] = None
    result = analisar_cnis([link], [], {})

    assert result["resumo"]["quantidade_lacunas_remuneracao"] == 0


def test_vinculo_ativo_nao_sinaliza_a_competencia_corrente_incompleta():
    link = _link()
    link["data_inicio"] = "2020-03-01"
    link["data_fim"] = None
    result = analisar_cnis(
        [link],
        [],
        {},
        data_referencia="2020-03-15",
    )

    assert result["resumo"]["quantidade_lacunas_remuneracao"] == 0


def test_data_referencia_invalida_nao_gera_lacunas_para_vinculo_ativo():
    link = _link()
    link["data_fim"] = None
    result = analisar_cnis(
        [link],
        [],
        {},
        data_referencia="15/03/2020",
    )

    assert result["resumo"]["quantidade_lacunas_remuneracao"] == 0


def test_analisar_cnis_integral_plano_anual_de_uso_de_excedente():
    result = analisar_cnis(
        [_link()],
        [
            _salary("2020-01", 125000),
            _salary("2020-02", 85000),
        ],
        {"2020-01": 104500, "2020-02": 104500},
    )

    year = result["planejamento_ajustes_ec103"]["anos"][0]
    transfer = year["uso_excedentes"]["transferencias"][0]
    assert transfer["competencia_origem"] == "2020-01"
    assert transfer["competencia_destino"] == "2020-02"
    assert transfer["valor_transferido_centavos"] == 19500
    assert year["uso_excedentes"]["competencias_totalmente_completadas"] == ["2020-02"]


def test_13_salario_nao_e_somado_ao_salario_mensal_para_ajuste():
    monthly = _salary("2020-12", 60000)
    thirteenth = _salary("2020-12", 500000, tipo_lancamento="13º SALÁRIO")
    result = analisar_cnis(
        [_link()],
        [monthly, thirteenth],
        {"2020-12": 104500},
    )

    row = result["abaixo_minimo"][0]
    assert row["total_salario_centavos"] == 60000
    assert row["diferenca_base_centavos"] == 44500
    assert row["quantidade_salarios_13_salario"] == 1
    assert result["salarios"][1]["decimo_terceiro"] is True


def test_competencia_com_apenas_13_salario_nao_vira_mes_de_ajuste():
    result = analisar_cnis(
        [_link()],
        [_salary("2020-12", 500000, tipo_lancamento="13º SALÁRIO")],
        {"2020-12": 104500},
    )

    row = result["abaixo_minimo"][0]
    assert row["status"] == "DECIMO_TERCEIRO_FORA_AJUSTE"
    assert row["total_salario_centavos"] is None
    assert row["diferenca_base_centavos"] is None
    assert row["complementacao_estimada_centavos"] is None


def test_planejador_nao_reutiliza_competencia_com_indicador_de_ajuste_existente():
    result = analisar_cnis(
        [_link()],
        [
            _salary("2020-01", 150000, indicador_cnis="IUTILIZ-EXC-EC103"),
            _salary("2020-02", 50000),
        ],
        {"2020-01": 104500, "2020-02": 104500},
    )

    year = result["planejamento_ajustes_ec103"]["anos"][0]
    assert year["uso_excedentes"]["transferencias"] == []
    assert any(
        item["competencia"] == "2020-01"
        and "IUTILIZ-EXC-EC103" in item["motivo"]
        for item in year["competencias_bloqueadas"]
    )

def test_ci_prestador_empresa_ate_outubro_2019_estima_20_por_cento_via_gps():
    profile = "CONTRIBUINTE_INDIVIDUAL_PRESTADOR_EMPRESA"
    result = analisar_cnis(
        [_link(category="CONTRIBUINTE_INDIVIDUAL")],
        [_salary(
            "2018-10",
            90000,
            categoria_contribuicao=profile,
            plano_contribuicao=profile,
        )],
        {"2018-10": 95400},
    )

    row = result["abaixo_minimo"][0]
    assert row["diferenca_base_centavos"] == 5400
    assert row["aliquota_complementacao_percentual"] == "20"
    assert row["complementacao_estimada_centavos"] == 1080
    assert row["status"] == "ESTIMATIVA_POR_CATEGORIA"
    assert "GPS" in row["explicacao"]
    assert "1007" in row["explicacao"]
    assert "juros ou multa" in row["explicacao"]


def test_ci_prestador_empresa_pos_reforma_estima_20_por_cento_quando_exclusivo():
    profile = "CONTRIBUINTE_INDIVIDUAL_PRESTADOR_EMPRESA"
    result = analisar_cnis(
        [_link(category="CONTRIBUINTE_INDIVIDUAL")],
        [_salary(
            "2021-01",
            90000,
            categoria_contribuicao=profile,
            plano_contribuicao=profile,
        )],
        {"2021-01": 110000},
    )

    row = result["abaixo_minimo"][0]
    assert row["diferenca_base_centavos"] == 20000
    assert row["aliquota_complementacao_percentual"] == "20"
    assert row["complementacao_estimada_centavos"] == 4000
    assert row["status"] == "ESTIMATIVA_POR_CATEGORIA"
    assert "EC 103/2019" in row["explicacao"]
    assert "substitui o cálculo oficial" in row["explicacao"].casefold()


def test_ci_prestador_concomitante_com_empregado_usa_aliquota_de_empregado():
    profile = "CONTRIBUINTE_INDIVIDUAL_PRESTADOR_EMPRESA"
    result = analisar_cnis(
        [
            _link(1, category="CONTRIBUINTE_INDIVIDUAL", employer="Empresa prestadora"),
            _link(2, category="EMPREGADO", employer="Empregador"),
        ],
        [
            _salary(
                "2021-01",
                50000,
                link_id=1,
                categoria_contribuicao=profile,
                plano_contribuicao=profile,
            ),
            _salary("2021-01", 40000, link_id=2),
        ],
        {"2021-01": 110000},
    )

    row = result["abaixo_minimo"][0]
    assert row["total_salario_centavos"] == 90000
    assert row["diferenca_base_centavos"] == 20000
    assert row["aliquota_complementacao_percentual"] == "7.5"
    assert row["complementacao_estimada_centavos"] == 1500
    assert "concomitante com empregado" in row["explicacao"]


def test_ci_prestador_concomitante_em_2019_11_usa_oito_por_cento():
    profile = "CONTRIBUINTE_INDIVIDUAL_PRESTADOR_COOPERATIVA"
    result = analisar_cnis(
        [
            _link(1, category="CONTRIBUINTE_INDIVIDUAL", employer="Cooperativa"),
            _link(2, category="EMPREGADO", employer="Empregador"),
        ],
        [
            _salary(
                "2019-11",
                50000,
                link_id=1,
                categoria_contribuicao=profile,
                plano_contribuicao=profile,
            ),
            _salary("2019-11", 40000, link_id=2),
        ],
        {"2019-11": 99800},
    )

    row = result["abaixo_minimo"][0]
    assert row["diferenca_base_centavos"] == 9800
    assert row["aliquota_complementacao_percentual"] == "8"
    assert row["complementacao_estimada_centavos"] == 784


def test_ci_prestador_sem_plano_confirmado_nao_recebe_estimativa():
    profile = "CONTRIBUINTE_INDIVIDUAL_PRESTADOR_EMPRESA"
    result = analisar_cnis(
        [_link(category="CONTRIBUINTE_INDIVIDUAL")],
        [_salary("2021-01", 90000, categoria_contribuicao=profile)],
        {"2021-01": 110000},
    )

    row = result["abaixo_minimo"][0]
    assert row["status"] == "CONFIRMAR_PLANO_CI"
    assert row["aliquota_complementacao_percentual"] is None
    assert row["complementacao_estimada_centavos"] is None


def test_ci_prestador_concomitante_com_categoria_fora_do_fluxo_e_bloqueado():
    profile = "CONTRIBUINTE_INDIVIDUAL_PRESTADOR_EMPRESA"
    result = analisar_cnis(
        [
            _link(1, category="CONTRIBUINTE_INDIVIDUAL"),
            _link(2, category="FACULTATIVO"),
        ],
        [
            _salary(
                "2021-01",
                40000,
                link_id=1,
                categoria_contribuicao=profile,
                plano_contribuicao=profile,
            ),
            _salary("2021-01", 50000, link_id=2),
        ],
        {"2021-01": 110000},
    )

    row = result["abaixo_minimo"][0]
    assert row["status"] == "CONFIRMAR_CONCOMITANCIA"
    assert row["aliquota_complementacao_percentual"] is None
    assert row["complementacao_estimada_centavos"] is None

def test_status_do_minimo_expoe_situacao_legivel_e_providencia():
    result = analisar_cnis(
        [_link(category="CONTRIBUINTE_INDIVIDUAL")],
        [_salary("2021-01", 90000)],
        {"2021-01": 110000},
    )

    row = result["abaixo_minimo"][0]
    assert row["status"] == "CONFIRMAR_PLANO_CI"
    assert row["status_label"] == "Confirmar plano do contribuinte individual"
    assert row["situacao_legivel"] == row["status_label"]
    assert "forma de prestação" in row["providencia_sugerida"]
    assert row["complementacao_estimada_centavos"] is None


def test_estimativa_de_principal_fica_identificada_como_preliminar():
    result = analisar_cnis(
        [_link(category="EMPREGADO")],
        [_salary("2021-01", 90000)],
        {"2021-01": 110000},
    )

    row = result["abaixo_minimo"][0]
    assert row["status"] == "ESTIMATIVA_POR_CATEGORIA"
    assert row["status_label"] == "Estimativa do principal disponível"
    assert "não inclui juros ou multa" in row["providencia_sugerida"]
    assert row["complementacao_estimada_centavos"] == 1500


def test_identificador_de_empregador_fica_disponivel_na_grade_de_vinculos():
    result = analisar_cnis(
        [_link(cnpj="12345678000199")],
        [],
        {},
    )

    row = result["vinculos"][0]
    assert row["tipo_identificador_empregador"] == "CNPJ"
    assert row["identificador_empregador_legivel"] == "CNPJ: 12.345.678/0001-99"

