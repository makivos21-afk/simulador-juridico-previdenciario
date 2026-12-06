from __future__ import annotations
from decimal import Decimal
from motor_calculo import Periodo, Salario, Segurado, avaliar_regras
from diagnostico_regras import diagnosticar_requisitos_regras


def _salaries(year: int, month: int, count: int):
    rows = []
    for _ in range(count):
        rows.append(Salario(f"{year:04d}-{month:02d}", 200_000))
        month += 1
        if month == 13:
            year, month = year + 1, 1
    return rows


def _minimums(rows):
    return {x.competencia: 150_000 for x in rows if x.competencia >= "2019-11"}


def _diag(result, name):
    return next(x for x in result["regras"] if x["regra"] == name)


def _req(diag, code):
    return next(x for x in diag["requisitos"] if x["codigo"] == code)


def test_calcula_tempo_pontos_e_carencia_faltantes_2026():
    person = Segurado("1970-01-01", "F", "2001-01-01")
    periods = [Periodo("2001-01-01", "2026-12-01")]
    salaries = _salaries(2012, 1, 120)
    minimums = _minimums(salaries)
    rules = avaliar_regras(person, periods, salaries, "2026-12-01", salario_minimo_por_competencia=minimums)
    result = diagnosticar_requisitos_regras(person, periods, salaries, "2026-12-01", minimums, None, rules)
    points = _diag(result, "Transição — pontos (2026)")
    assert Decimal(_req(points, "TEMPO_CONTRIBUICAO")["faltante"].split()[0]) > 4
    assert _req(points, "PONTUACAO")["exigido"] == "93.0000 pontos"
    assert Decimal(_req(points, "PONTUACAO")["faltante"].split()[0]) > 0
    assert _req(points, "CARENCIA")["apurado"] == "120 competências"
    assert _req(points, "CARENCIA")["faltante"] == "60 competências"
    assert points["quantidade_pendencias"] == 3


def test_data_exata_em_que_completa_idade_progressiva():
    person = Segurado("1967-06-02", "F", "1990-01-01")
    periods = [Periodo("1990-01-01", "2026-12-01")]
    salaries = _salaries(2011, 1, 180)
    minimums = _minimums(salaries)
    rules = avaliar_regras(person, periods, salaries, "2026-12-01", salario_minimo_por_competencia=minimums)
    result = diagnosticar_requisitos_regras(person, periods, salaries, "2026-12-01", minimums, None, rules)
    age = _req(_diag(result, "Transição — idade mínima progressiva (2026)"), "IDADE_MINIMA")
    assert age["data_alvo"] == "2026-12-02"
    assert age["faltante"] == "1 dias até a idade mínima"


def test_art18_com_requisitos_atendidos():
    person = Segurado("1960-01-01", "F", "1980-01-01")
    periods = [Periodo("1980-01-01", "1995-01-01")]
    salaries = _salaries(1980, 1, 180)
    rules = avaliar_regras(person, periods, salaries, "2026-12-01")
    result = diagnosticar_requisitos_regras(person, periods, salaries, "2026-12-01", {}, None, rules)
    art18 = _diag(result, "Transição — aposentadoria por idade (art. 18, 2026)")
    assert art18["elegivel"] is True
    assert art18["status"] == "REQUISITOS_ATENDIDOS"
    assert art18["quantidade_pendencias"] == 0


def test_pedagio50_mostra_janela_e_tempo_com_adicional():
    person = Segurado("1960-01-01", "M", "1986-01-01")
    periods = [Periodo("1986-01-01", "2026-12-01")]
    salaries = _salaries(1986, 1, 240) + _salaries(2019, 11, 86)
    minimums = _minimums(salaries)
    rules = avaliar_regras(
        person, periods, salaries, "2026-12-01",
        salario_minimo_por_competencia=minimums,
    )
    result = diagnosticar_requisitos_regras(
        person, periods, salaries, "2026-12-01", minimums, None, rules
    )
    ped50 = _diag(result, "Transição — pedágio de 50%")
    assert _req(ped50, "JANELA_PEDAGIO_50")["status"] == "ATENDIDO"
    assert _req(ped50, "TEMPO_CONTRIBUICAO")["status"] == "ATENDIDO"
    assert ped50["elegivel"] is True


def test_art19_exige_e_reconhece_filiacao_posterior_a_reforma():
    person = Segurado("1950-01-01", "M", "2020-01-01")
    # Com o padrão RGPS de 30 dias por competência e 365 dias por ano,
    # 240 competências equivalem a 7.200 dias; o cenário usa 244 meses
    # válidos para ultrapassar 20 anos equivalentes sem arredondamento otimista.
    periods = [Periodo("2020-01-01", "2040-04-30")]
    salaries = _salaries(2020, 1, 244)
    minimums = _minimums(salaries)
    rules = avaliar_regras(person, periods, salaries, "2070-01-01", salario_minimo_por_competencia=minimums)
    result = diagnosticar_requisitos_regras(person, periods, salaries, "2070-01-01", minimums, None, rules)
    permanent = _diag(result, "Regra permanente — aposentadoria urbana por idade (art. 19)")
    assert permanent["elegivel"] is True
    assert _req(permanent, "PRIMEIRA_FILIACAO")["status"] == "ATENDIDO"
    assert permanent["quantidade_pendencias"] == 0


def test_diagnostico_concorda_com_elegibilidade_do_motor():
    person = Segurado("1965-07-15", "F", "1990-01-01")
    periods = [Periodo("1990-01-01", "2026-12-01")]
    salaries = _salaries(2011, 1, 180)
    minimums = _minimums(salaries)
    rules = avaliar_regras(person, periods, salaries, "2026-12-01", salario_minimo_por_competencia=minimums)
    result = diagnosticar_requisitos_regras(person, periods, salaries, "2026-12-01", minimums, None, rules)
    by_name = {x["regra"]: x for x in result["regras"]}
    assert set(by_name) == {x.regra for x in rules}
    for rule in rules:
        assert by_name[rule.regra]["elegivel"] == rule.elegivel
        if rule.elegivel:
            assert by_name[rule.regra]["quantidade_pendencias"] == 0


def test_diagnostico_nao_projeta_recolhimentos_futuros():
    person = Segurado("1970-01-01", "F", "2001-01-01")
    periods = [Periodo("2001-01-01", "2026-12-01")]
    salaries = _salaries(2012, 1, 120)
    minimums = _minimums(salaries)
    rules = avaliar_regras(person, periods, salaries, "2026-12-01", salario_minimo_por_competencia=minimums)
    result = diagnosticar_requisitos_regras(person, periods, salaries, "2026-12-01", minimums, None, rules)
    assert result["resumo"]["carencia_conservadora_meses"] == 120
    assert "Não projeta contribuições futuras" in result["observacao"]



def test_auditoria_carencia_lista_competencias_contadas_e_bloqueios():
    person = Segurado("1980-01-01", "M", "1990-01-01")
    periods = [Periodo("1990-01-01", "2026-12-02")]
    salaries = [
        Salario("1999-12", 100_000),
        Salario("2019-11", 100_000),
        Salario("2019-11", 80_000),  # concomitância: soma antes de contar
        Salario("2019-12", 100_000),  # abaixo do mínimo cadastrado
        Salario("2020-01", 200_000),  # sem salário mínimo cadastrado
        Salario("2020-02", 150_000),  # atinge o mínimo
        Salario("2027-01", 200_000),  # posterior à data de referência
        Salario("2020-03", 0),  # não é salário positivo
        Salario("2020-04", 250_000, descartar=True),  # descartado
    ]
    minimums = {
        "2019-11": 150_000,
        "2019-12": 150_000,
        "2020-02": 150_000,
    }
    rules = avaliar_regras(
        person, periods, salaries, "2026-12-02",
        salario_minimo_por_competencia=minimums,
    )
    result = diagnosticar_requisitos_regras(
        person, periods, salaries, "2026-12-02", minimums, None, rules,
    )

    audit = result["auditoria_carencia"]
    assert audit["competencias_contadas"] == ["1999-12", "2019-11", "2020-02"]
    assert audit["competencias_abaixo_minimo"] == ["2019-12"]
    assert audit["competencias_sem_salario_minimo"] == ["2020-01"]
    assert audit["competencias_concomitantes"] == ["2019-11"]
    assert audit["quantidade_competencias_contadas"] == result["resumo"]["carencia_conservadora_meses"]
    assert result["auditoria_carencia_direito_adquirido"]["competencias_contadas"] == ["1999-12"]
    assert "não são tratadas como ausência de contribuição" in audit["observacao"]


def test_diagnostico_aplica_carencia_progressiva_art142_e_mostra_ano():
    person = Segurado("1935-01-01", "M", "1980-01-01")
    periods = []
    salaries = _salaries(1990, 1, 114)
    rules = avaliar_regras(person, periods, salaries, "2019-11-12")
    result = diagnosticar_requisitos_regras(
        person, periods, salaries, "2019-11-12", {}, None, rules
    )
    acquired = _diag(result, "Direito adquirido — aposentadoria por idade")
    requirement = _req(acquired, "CARENCIA")

    assert acquired["elegivel"] is True
    assert requirement["exigido"] == "114 competências"
    assert requirement["apurado"] == "114 competências"
    assert requirement["ano_requisitos_cumpridos"] == 2000
    assert result["resumo"]["carencia_direito_adquirido_idade"]["art142_aplicavel"] is True


def test_diagnostico_mostra_pendencia_nao_negativa_quando_art142_tem_cnis_incompleto():
    person = Segurado("1935-01-01", "M", "1980-01-01")
    periods = []
    salaries = _salaries(1990, 1, 113)
    rules = avaliar_regras(
        person, periods, salaries, "2019-11-12",
        carencia_tem_pendencias=True,
    )
    result = diagnosticar_requisitos_regras(
        person, periods, salaries, "2019-11-12", {}, None, rules,
        carencia_tem_pendencias=True,
    )
    acquired = _diag(result, "Direito adquirido — aposentadoria por idade")
    requirement = _req(acquired, "CARENCIA")

    assert acquired["elegivel"] is False
    assert acquired["status"] == "DADOS_INSUFICIENTES"
    assert requirement["status"] == "DADO_NAO_CONFIRMADO"
    assert "não conclua pela negativa" in requirement["descricao"]


def test_importador_ibge_manual_nao_confirma_origem_por_autodeclaracao():
    import ast
    from pathlib import Path

    app_path = Path(__file__).resolve().parents[1] / "app.py"
    module = ast.parse(app_path.read_text(encoding="utf-8"))
    methods = [
        node
        for class_node in module.body if isinstance(class_node, ast.ClassDef)
        for node in class_node.body
        if isinstance(node, ast.FunctionDef)
        and node.name == "_import_ibge_mortality_table_xlsx"
    ]
    assert len(methods) == 1
    manual_calls = [
        node for node in ast.walk(methods[0])
        if isinstance(node, ast.Call)
        and isinstance(node.func, ast.Name)
        and node.func.id == "importar_tabua_mortalidade_rgps_xlsx"
    ]
    assert len(manual_calls) == 1
    assert any(
        keyword.arg == "fonte_verificada"
        and isinstance(keyword.value, ast.Constant)
        and keyword.value.value is False
        for keyword in manual_calls[0].keywords
    )



def test_transicao_com_carencia_pendente_retorna_dados_insuficientes():
    person = Segurado("1955-01-01", "M", "1980-01-01")
    periods = [Periodo("1980-01-01", "2026-12-01", categoria="COMUM")]
    results = avaliar_regras(
        person, periods, [], "2026-12-01",
        carencia_tem_pendencias=True,
    )
    diagnosis = diagnosticar_requisitos_regras(
        person, periods, [], "2026-12-01", {}, None, results,
        carencia_tem_pendencias=True,
    )
    art18 = next(
        item for item in diagnosis["regras"]
        if item["regra"].startswith("Transição — aposentadoria por idade (art. 18")
    )
    assert art18["status"] == "DADOS_INSUFICIENTES"
    carencia = next(
        item for item in art18["requisitos"] if item["codigo"] == "CARENCIA"
    )
    assert carencia["status"] == "DADO_NAO_CONFIRMADO"
    assert "não conclua pela negativa" in carencia["descricao"]


def test_regras_urbanas_com_tempo_pos_reforma_pendente_retorna_dados_insuficientes():
    person = Segurado("1965-01-01", "M", "1980-01-01")
    periods = [Periodo("1980-01-01", "2026-12-01", categoria="COMUM")]
    results = avaliar_regras(
        person, periods, [], "2026-12-01",
        salario_minimo_por_competencia={},
        carencia_tem_pendencias=True,
    )
    diagnosis = diagnosticar_requisitos_regras(
        person, periods, [], "2026-12-01", {}, None, results,
        carencia_tem_pendencias=True,
    )
    points_rule = next(
        item for item in diagnosis["regras"]
        if item["regra"].startswith("Transição — pontos")
    )
    time_req = next(
        item for item in points_rule["requisitos"]
        if item["codigo"] == "TEMPO_CONTRIBUICAO"
    )
    # O tempo já confirmado antes da Reforma excede 35 anos; portanto esse
    # requisito isolado está atendido, mesmo que haja competências posteriores pendentes.
    # A pontuação total, porém, depende do tempo pós-Reforma ainda não comprovado.
    assert time_req["status"] == "ATENDIDO"
    points_req = next(
        item for item in points_rule["requisitos"]
        if item["codigo"] == "PONTUACAO"
    )
    assert points_req["status"] == "DADO_NAO_CONFIRMADO"
    assert points_rule["status"] == "DADOS_INSUFICIENTES"


def test_diagnostico_direito_adquirido_respeita_der_anterior_a_reforma():
    person = Segurado("1965-01-01", "F", "1989-01-01")
    periods = [Periodo("1989-01-01", "2019-11-12")]
    salaries = _salaries(2000, 1, 240)
    rules = avaliar_regras(person, periods, salaries, "2018-12-23")
    result = diagnosticar_requisitos_regras(
        person, periods, salaries, "2018-12-23", {}, None, rules,
    )

    acquired = _diag(result, "Direito adquirido — tempo de contribuição")
    time_requirement = _req(acquired, "TEMPO_CONTRIBUICAO")

    assert result["resumo"]["data_corte_direito_adquirido"] == "2018-12-23"
    assert acquired["elegivel"] is False
    assert time_requirement["apurado"].startswith("29.")
    assert time_requirement["status"] == "PENDENTE"
