import sys
import pytest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from motor_calculo import *

def test_concomitancia_nao_duplica():
    p=[Periodo('2000-01-01','2000-12-31'),Periodo('2000-06-01','2001-05-31')]
    assert dias_contribuicao(p,'2001-05-31')==517

def test_conversao_especial_so_ate_reforma():
    p=[Periodo('2010-01-01','2020-01-01','ESPECIAL',25, especial_conversao_confirmada=True)]
    d=dias_contribuicao(p,'2020-01-01',True,'M')
    esperado=int(((date(2019,11,13)-date(2010,1,1)).days+1)*1.4)+(date(2020,1,1)-date(2019,11,14)).days+1
    assert d==esperado

def test_media_80_porcento():
    s=[Salario(f'2020-{m:02d}',v) for m,v in enumerate([10000,20000,30000,40000,50000],1)]
    assert media_beneficio(s,'2020-12-31','80')==35000

def test_coeficiente_ec103():
    assert coeficiente_ec103(20*365,'M')==Decimal('0.60')
    assert coeficiente_ec103(25*365,'M').quantize(Decimal('0.01'))==Decimal('0.70')

def test_regras_retorna_cenarios():
    r=avaliar_regras(Segurado('1960-01-01','M','1980-01-01'),[Periodo('1980-01-01','2026-12-01')],[], '2026-12-01')
    assert len(r)>=6


def test_tabelas_de_transicao_sao_dinamicas_ate_2027():
    from motor_calculo import _points_requirement, _progressive_age, _age_transition_art18
    assert _points_requirement('F', 2026) == Decimal('93')
    assert _points_requirement('M', 2026) == Decimal('103')
    assert _points_requirement('F', 2027) == Decimal('94')
    assert _points_requirement('M', 2027) == Decimal('104')
    assert _progressive_age('F', 2026) == Decimal('59.5')
    assert _progressive_age('M', 2026) == Decimal('64.5')
    assert _progressive_age('F', 2027) == Decimal('60.0')
    assert _progressive_age('M', 2027) == Decimal('65')
    assert _age_transition_art18('F', 2020) == Decimal('60.5')
    assert _age_transition_art18('F', 2021) == Decimal('61.0')
    assert _age_transition_art18('F', 2022) == Decimal('61.5')
    assert _age_transition_art18('F', 2023) == Decimal('62')
    assert _age_transition_art18('F', 2026) == Decimal('62')
    assert _age_transition_art18('M', 2026) == Decimal('65')


def test_pontos_consideram_fracao_de_idade_e_rmi_nao_sai_sem_indice():
    pessoa = Segurado('1966-06-01', 'F', '2000-01-01')
    periodos = [Periodo('2000-01-01', '2026-12-01')]
    salarios = []
    minimos = {}
    ano, mes = 2019, 11
    for _ in range(86):  # 11/2019 a 12/2026, todas as competências documentadas.
        competencia = f"{ano:04d}-{mes:02d}"
        salarios.append(Salario(competencia, 200_000))
        minimos[competencia] = 150_000
        mes += 1
        if mes == 13:
            ano, mes = ano + 1, 1
    resultados = avaliar_regras(
        pessoa, periodos, salarios, '2026-12-01',
        salario_minimo_por_competencia=minimos,
    )
    points_rule = next(r for r in resultados if r.regra == 'Transição — pontos (2026)')
    assert points_rule.pontos > Decimal('86')
    assert points_rule.media_centavos is None
    assert points_rule.rmi_centavos is None


def test_direito_adquirido_por_idade_e_avaliado_na_reforma():
    from datetime import date
    pessoa = Segurado('1960-01-01', 'F', '2004-10-01')
    periodos = [Periodo('2004-10-01', '2019-10-31')]
    salarios = []
    year, month = 2004, 11
    for _ in range(180):
        salarios.append(Salario(f'{year:04d}-{month:02d}', 150000))
        month += 1
        if month == 13:
            month = 1
            year += 1
    resultados = avaliar_regras(pessoa, periodos, salarios, '2026-12-01')
    age_rule = next(r for r in resultados if r.regra == 'Direito adquirido — aposentadoria por idade')
    assert not age_rule.elegivel


def test_idade_minima_progressiva_usa_data_de_aniversario_exata():
    from motor_calculo import _meets_minimum_age

    # 59 anos e 6 meses completos na data da DER.
    assert _meets_minimum_age('1967-06-01', '2026-12-01', Decimal('59.5'))
    # Um dia antes do aniversário semestral ainda não atingiu a idade.
    assert not _meets_minimum_age('1967-06-02', '2026-12-01', Decimal('59.5'))
    # No dia seguinte, passa a cumprir a idade mínima.
    assert _meets_minimum_age('1967-06-02', '2026-12-02', Decimal('59.5'))


def test_idade_em_anos_meses_dias_nao_duplica_dias_desde_aniversario():
    assert idade_em('1965-04-23', '2027-01-01') == (61, 8, 9)
    assert idade_em('2000-01-31', '2000-03-30') == (0, 1, 30)
    assert idade_em('2000-01-31', '2000-03-31') == (0, 2, 0)

def _salarios_historicos():
    salarios = []
    year, month = 2000, 1
    for _ in range(240):
        salarios.append(Salario(f"{year:04d}-{month:02d}", 150000))
        month += 1
        if month == 13:
            year += 1
            month = 1
    return salarios


def test_regras_transitorias_nao_concedem_elegibilidade_sem_primeira_filiacao_confirmada():
    pessoa = Segurado("1960-01-01", "M", None)
    periodos = [Periodo("1980-01-01", "2026-12-01")]
    resultados = avaliar_regras(pessoa, periodos, _salarios_historicos(), "2026-12-01")

    nomes_transitorios = {
        "Direito adquirido — tempo de contribuição",
        "Direito adquirido — aposentadoria por idade",
        "Transição — pontos (2026)",
        "Transição — idade mínima progressiva (2026)",
        "Transição — aposentadoria por idade (art. 18, 2026)",
        "Transição — pedágio de 50%",
        "Transição — pedágio de 100%",
    }
    selecionadas = [r for r in resultados if r.regra in nomes_transitorios]
    assert len(selecionadas) == len(nomes_transitorios)
    assert all(not r.elegivel for r in selecionadas)
    assert all(any("Não foi confirmada filiação" in aviso for aviso in r.observacoes) for r in selecionadas)


def test_regras_transitorias_bloqueadas_para_primeira_filiacao_pos_reforma():
    pessoa = Segurado("1960-01-01", "M", "2020-01-01")
    periodos = [Periodo("1980-01-01", "2026-12-01")]
    resultados = avaliar_regras(pessoa, periodos, _salarios_historicos(), "2026-12-01")

    selecionadas = [
        r for r in resultados
        if r.regra.startswith("Transição —") or r.regra.startswith("Direito adquirido —")
    ]
    assert selecionadas
    assert all(not r.elegivel for r in selecionadas)


def test_filiacao_pre_reforma_mantem_avaliacao_das_transicoes():
    pessoa = Segurado("1960-01-01", "M", "1980-01-01")
    periodos = [Periodo("1980-01-01", "2026-12-01")]
    resultados = avaliar_regras(pessoa, periodos, _salarios_historicos(), "2026-12-01")

    pontos = next(r for r in resultados if r.regra == "Transição — pontos (2026)")
    progressiva = next(r for r in resultados if r.regra == "Transição — idade mínima progressiva (2026)")
    art18 = next(r for r in resultados if "aposentadoria por idade (art. 18" in r.regra)
    permanente = next(r for r in resultados if "art. 19" in r.regra)
    assert pontos.elegivel
    assert progressiva.elegivel
    assert art18.elegivel
    assert not permanente.elegivel


def test_art18_concede_transicao_por_idade_a_filiado_pre_reforma_com_15_anos():
    pessoa = Segurado("1960-01-01", "M", "1980-01-01")
    periodos = [Periodo("1980-01-01", "1995-01-01")]
    salarios = []
    year, month = 1980, 1
    for _ in range(180):
        salarios.append(Salario(f"{year:04d}-{month:02d}", 150000))
        month += 1
        if month == 13:
            month = 1
            year += 1

    resultados = avaliar_regras(
        pessoa,
        periodos,
        salarios,
        "2026-12-01",
    )
    art18 = next(r for r in resultados if "aposentadoria por idade (art. 18" in r.regra)
    permanente = next(r for r in resultados if "art. 19" in r.regra)

    assert art18.elegivel
    assert art18.tempo_dias >= 15 * 365
    assert not permanente.elegivel
    assert art18.rmi_centavos is None  # Sem fatores oficiais, a RMI permanece bloqueada.


def test_regra_permanente_art19_exige_filiacao_confirmada_posterior_a_reforma():
    pessoa = Segurado("2000-01-01", "M", "2020-01-01")
    periodos = [Periodo("2020-01-01", "2066-12-01")]
    salarios = _serie_mensal_salarios(2020, 1, 563, 200_000)
    minimos = {item.competencia: 150_000 for item in salarios}
    tetos_historicos = {item.competencia: 500_000 for item in salarios}

    resultados = avaliar_regras(
        pessoa,
        periodos,
        salarios,
        "2066-12-01",
        salario_minimo_por_competencia=minimos,
        teto_por_competencia=tetos_historicos,
        piso_beneficio_centavos=100_000,
        teto_beneficio_centavos=800_000,
    )
    permanente = next(r for r in resultados if "art. 19" in r.regra)
    art18 = next(r for r in resultados if "aposentadoria por idade (art. 18" in r.regra)
    assert permanente.elegivel
    assert not art18.elegivel


def test_carencia_soma_salarios_concomitantes_e_conta_competencia_unica():
    salarios = [
        Salario("2020-01", 70000),
        Salario("2020-01", 60000),
        Salario("2020-02", 50000),
        Salario("2020-02", 40000),
        Salario("2019-10", 10000),
    ]
    minimos = {
        "2020-01": 100000,
        "2020-02": 100000,
    }
    assert carencia_meses(salarios, minimos, "2020-12-31") == 2


def test_carencia_soma_concomitantes_atinge_minimo_mensal_pos_reforma():
    salarios = [
        Salario("2020-02", 60000),
        Salario("2020-02", 40000),
    ]
    assert carencia_meses(
        salarios, {"2020-02": 100000}, "2020-02-29"
    ) == 1


def test_carencia_empregado_domestico_e_avulso_pre_reforma_abaixo_minimo_contam():
    for categoria in ("EMPREGADO", "EMPREGADO_DOMESTICO", "TRABALHADOR_AVULSO"):
        salario = Salario(
            "2010-01", 50000,
            tipo_filiado=categoria,
            inicio_vinculo="2000-02-01",
        )
        assert carencia_meses(
            [salario], {"2010-01": 100000}, "2010-01-31"
        ) == 1


def test_carencia_ci_abaixo_do_minimo_nao_conta_nem_com_validacao():
    salario = Salario(
        "2010-01", 90000,
        tipo_filiado="CONTRIBUINTE_INDIVIDUAL",
        carencia_confirmada=True,
    )
    assert carencia_meses([salario], {"2010-01": 100000}, "2010-01-31") == 0


def test_carencia_ci_minimo_exige_confirmacao_separada_e_nao_confunde_salario_revisado():
    salario = Salario(
        "2010-01", 150000,
        indice_correcao=Decimal("1"),
        tipo_filiado="CONTRIBUINTE_INDIVIDUAL",
        carencia_confirmada=False,
    )
    assert carencia_meses([salario], {"2010-01": 100000}, "2010-01-31") == 0
    assert media_beneficio([salario], "2010-01-31") == 150000
    salario.carencia_confirmada = True
    assert carencia_meses([salario], {"2010-01": 100000}, "2010-01-31") == 1


def test_carencia_empregado_pos_reforma_conta_com_salario_minimo_sem_checkbox_ci():
    salario = Salario(
        "2020-01", 162100,
        tipo_filiado="EMPREGADO",
        inicio_vinculo="2000-01-01",
        carencia_confirmada=False,
    )
    assert carencia_meses([salario], {"2020-01": 162100}, "2020-01-31") == 1


def test_carencia_empregado_pos_reforma_abaixo_do_minimo_nao_conta():
    salario = Salario(
        "2020-01", 90000,
        tipo_filiado="EMPREGADO",
        inicio_vinculo="2000-01-01",
    )
    assert carencia_meses([salario], {"2020-01": 162100}, "2020-01-31") == 0


def test_carencia_empregado_iniciado_apos_reforma_exige_minimo():
    salario = Salario(
        "2019-11", 90000,
        tipo_filiado="EMPREGADO",
        inicio_vinculo="2019-11-14",
    )
    assert carencia_meses([salario], {"2019-11": 100000}, "2019-11-30") == 0


def test_carencia_categoria_nao_identificada_fica_pendente_sem_contagem():
    resultado = analisar_carencia_meses(
        [Salario("2010-01", 200000, tipo_filiado="NAO_IDENTIFICADA")],
        {"2010-01": 100000},
        "2010-01-31",
    )
    assert resultado["meses"] == 0
    assert resultado["competencias_pendentes"][0]["competencia"] == "2010-01"


def test_media_agrega_concomitantes_e_aplica_teto_por_competencia():
    salarios = [
        Salario("2020-01", 10000),
        Salario("2020-01", 20000),
        Salario("2020-02", 30000),
    ]
    tetos = {
        "2020-01": 25000,
        "2020-02": 40000,
    }
    assert media_beneficio(
        salarios, "2020-12-31", "100", teto_por_competencia=tetos
    ) == 27500


def test_media_desconsidera_competencias_anteriores_a_julho_de_1994():
    salarios = [
        Salario("1994-06", 900000),
        Salario("1994-07", 120000),
    ]
    assert media_beneficio(salarios, "1994-07-31", "100") == 120000


def test_media_rejeita_fatores_divergentes_na_mesma_competencia():
    salarios = [
        Salario("2020-01", 10000, indice_correcao=Decimal("1.10")),
        Salario("2020-01", 20000, indice_correcao=Decimal("1.20")),
    ]
    import pytest
    with pytest.raises(ValueError, match="Fatores de correção divergentes"):
        media_beneficio(salarios, "2020-12-31")


def test_rmi_fica_bloqueada_sem_teto_historico_mesmo_com_fator_inpc():
    pessoa = Segurado("1960-01-01", "M", "1980-01-01")
    periodos = [Periodo("1980-01-01", "2026-12-01")]
    salarios = [
        Salario("2020-01", 200000, indice_correcao=Decimal("1.10")),
        Salario("2020-02", 200000, indice_correcao=Decimal("1.12")),
    ]
    results = avaliar_regras(
        pessoa, periodos, salarios, "2026-12-01",
        teto_por_competencia={"2020-01": 500000},
    )
    assert all(result.media_centavos is None for result in results)
    assert all(result.rmi_centavos is None for result in results)


def test_rmi_nao_e_exibida_em_regra_sem_elegibilidade():
    pessoa = Segurado("1960-01-01", "M", "1980-01-01")
    salarios = [
        Salario(f"2020-{month:02d}", 200000, indice_correcao=Decimal("1.00"))
        for month in range(1, 5)
    ]
    tetos = {f"2020-{month:02d}": 700000 for month in range(1, 5)}
    results = avaliar_regras(
        pessoa, [Periodo("1980-01-01", "2026-12-01")],
        salarios, "2026-12-01",
        salario_minimo_por_competencia={f"2020-{month:02d}": 104500 for month in range(1, 5)},
        teto_por_competencia=tetos,
    )
    assert any(result.media_centavos is not None for result in results)
    assert all(
        result.rmi_centavos is None
        for result in results if not result.elegivel
    )


def test_rmi_bloqueada_quando_salario_concomitante_somado_fica_abaixo_do_minimo():
    pessoa = Segurado("1960-01-01", "M", "1980-01-01")
    salarios = [
        Salario("2020-01", 40000, indice_correcao=Decimal("1.10")),
        Salario("2020-01", 50000, indice_correcao=Decimal("1.10")),
    ]
    results = avaliar_regras(
        pessoa,
        [Periodo("1980-01-01", "2026-12-01")],
        salarios,
        "2026-12-01",
        salario_minimo_por_competencia={"2020-01": 100000},
        teto_por_competencia={"2020-01": 500000},
    )
    assert all(result.media_centavos is None for result in results)
    assert all(result.rmi_centavos is None for result in results)
    assert all(
        any("complementação, agrupamento" in warning for warning in result.observacoes)
        for result in results
    )


def test_fim_mes_anterior_usa_limite_de_calendario():
    assert fim_mes_anterior("2026-12-01") == "2026-11-30"
    assert fim_mes_anterior("2024-03-15") == "2024-02-29"
    assert fim_mes_anterior("2025-01-31") == "2024-12-31"


def test_media_e_validacao_pbc_excluem_competencia_do_mes_da_der():
    pessoa = Segurado("1950-01-01", "M", "1980-01-01")
    salarios = [
        Salario("2020-01", 150000, indice_correcao=Decimal("1.00")),
        Salario("2026-11", 200000, indice_correcao=Decimal("1.00")),
        # Competência do mês da DER: fora do PBC geral e sem fator cadastrado.
        Salario("2026-12", 900000, indice_correcao=None),
    ]
    minimos = {"2020-01": 103900, "2026-11": 162100}
    tetos = {"2020-01": 10000000, "2026-11": 10000000}
    results = avaliar_regras(
        pessoa,
        [Periodo("1980-01-01", "2026-12-15")],
        salarios,
        "2026-12-15",
        salario_minimo_por_competencia=minimos,
        teto_por_competencia=tetos,
    )
    assert any(result.media_centavos == 175000 for result in results)
    assert all(
        "2026-12" not in " ".join(result.observacoes)
        for result in results
    )


def test_media_corrigida_fica_bloqueada_sem_marco_pbc_confirmado():
    pessoa = Segurado("1950-01-01", "M", "1980-01-01")
    salarios = [
        Salario("2020-01", 150000, indice_correcao=Decimal("1.00")),
        Salario("2026-11", 200000, indice_correcao=Decimal("1.00")),
    ]
    results = avaliar_regras(
        pessoa,
        [Periodo("1980-01-01", "2026-12-15")],
        salarios,
        "2026-12-15",
        salario_minimo_por_competencia={"2020-01": 103900, "2026-11": 162100},
        teto_por_competencia={"2020-01": 10000000, "2026-11": 10000000},
        fim_pbc="2026-11-30",
        pbc_media_habilitada=False,
    )
    assert all(result.media_centavos is None for result in results)
    assert all(result.rmi_centavos is None for result in results)
    assert all(
        any("marco selecionado não possui cálculo de média" in warning
            for warning in result.observacoes)
        for result in results
    )


def _serie_mensal_salarios(
    inicio_ano: int,
    inicio_mes: int,
    quantidade: int,
    valor_centavos: int,
) -> list[Salario]:
    salarios = []
    ano, mes = inicio_ano, inicio_mes
    for _ in range(quantidade):
        competencia = f"{ano:04d}-{mes:02d}"
        salarios.append(
            Salario(
                competencia,
                valor_centavos,
                indice_correcao=Decimal("1.00"),
            )
        )
        mes += 1
        if mes == 13:
            mes = 1
            ano += 1
    return salarios


def _tabelas_para_salarios(salarios: list[Salario], teto_historico: int = 2_000_000):
    return {
        item.competencia: teto_historico for item in salarios
    }


def test_coeficiente_ec103_nao_limita_artificialmente_a_100_por_cento():
    # Art. 26, § 2º: 60% + 2 p.p. por ano excedente, sem teto interno de 100%.
    assert coeficiente_ec103(45 * 365, "M") > Decimal("1")
    # Art. 26, § 5º: para a mulher do RGPS, o excedente começa aos 15 anos.
    assert coeficiente_ec103(40 * 365, "F") > Decimal("1")


def test_rmi_aplica_piso_e_teto_da_competencia_da_dib():
    pessoa = Segurado("1950-01-01", "M", "1980-01-01")
    periodos = [Periodo("1980-01-01", "2026-12-01")]

    salarios_abaixo_do_piso = _serie_mensal_salarios(2000, 1, 180, 150_000)
    resultados_piso = avaliar_regras(
        pessoa,
        periodos,
        salarios_abaixo_do_piso,
        "2026-12-01",
        teto_por_competencia=_tabelas_para_salarios(salarios_abaixo_do_piso),
        piso_beneficio_centavos=200_000,
        teto_beneficio_centavos=800_000,
    )
    pontos_piso = next(
        item for item in resultados_piso
        if item.regra == "Transição — pontos (2026)"
    )
    assert pontos_piso.media_centavos == 150_000
    assert pontos_piso.rmi_centavos == 200_000

    salarios_acima_do_teto = _serie_mensal_salarios(2000, 1, 180, 1_200_000)
    resultados_teto = avaliar_regras(
        pessoa,
        periodos,
        salarios_acima_do_teto,
        "2026-12-01",
        teto_por_competencia=_tabelas_para_salarios(salarios_acima_do_teto),
        piso_beneficio_centavos=200_000,
        teto_beneficio_centavos=800_000,
    )
    pontos_teto = next(
        item for item in resultados_teto
        if item.regra == "Transição — pontos (2026)"
    )
    assert pontos_teto.media_centavos == 1_200_000
    assert pontos_teto.rmi_centavos == 800_000


def test_rmi_fica_bloqueada_sem_piso_ou_teto_oficial_da_dib():
    pessoa = Segurado("1950-01-01", "M", "1980-01-01")
    salarios = _serie_mensal_salarios(2000, 1, 180, 150_000)
    resultados = avaliar_regras(
        pessoa,
        [Periodo("1980-01-01", "2026-12-01")],
        salarios,
        "2026-12-01",
        teto_por_competencia=_tabelas_para_salarios(salarios),
        # Ausência de piso ou teto do mês da DIB não pode gerar RMI aparente.
        piso_beneficio_centavos=200_000,
        teto_beneficio_centavos=None,
    )
    pontos = next(
        item for item in resultados
        if item.regra == "Transição — pontos (2026)"
    )
    assert pontos.media_centavos == 150_000
    assert pontos.rmi_centavos is None
    assert any("teto RGPS oficial" in aviso for aviso in pontos.observacoes)


def test_regra_permanente_pos_reforma_pode_exceder_100_por_cento_sem_superar_teto():
    pessoa = Segurado("2000-01-01", "M", "2020-01-01")
    periodos = [Periodo("2020-01-01", "2066-12-01")]
    salarios = _serie_mensal_salarios(2020, 1, 563, 200_000)
    minimos = {item.competencia: 150_000 for item in salarios}
    tetos_historicos = {item.competencia: 500_000 for item in salarios}

    resultados = avaliar_regras(
        pessoa,
        periodos,
        salarios,
        "2066-12-01",
        salario_minimo_por_competencia=minimos,
        teto_por_competencia=tetos_historicos,
        piso_beneficio_centavos=100_000,
        teto_beneficio_centavos=800_000,
    )
    permanente = next(
        item for item in resultados
        if item.regra == "Regra permanente — aposentadoria urbana por idade (art. 19)"
    )
    assert permanente.elegivel
    assert permanente.media_centavos == 200_000
    assert permanente.coeficiente is not None
    assert permanente.coeficiente > Decimal("1")
    assert permanente.rmi_centavos is not None
    assert permanente.rmi_centavos > permanente.media_centavos
    assert permanente.rmi_centavos <= 800_000


def test_transicao_pontos_aplica_coeficiente_acima_de_100_com_teto_rgps_final():
    pessoa = Segurado("1950-01-01", "M", "1980-01-01")
    salarios = _serie_mensal_salarios(2000, 1, 323, 250_000)
    minimos = {
        item.competencia: 150_000
        for item in salarios if item.competencia >= "2019-11"
    }
    tetos_historicos = _tabelas_para_salarios(salarios, teto_historico=2_000_000)

    resultados = avaliar_regras(
        pessoa,
        [Periodo("1980-01-01", "2026-12-01")],
        salarios,
        "2026-12-01",
        salario_minimo_por_competencia=minimos,
        teto_por_competencia=tetos_historicos,
        piso_beneficio_centavos=100_000,
        teto_beneficio_centavos=800_000,
    )
    pontos = next(
        item for item in resultados
        if item.regra == "Transição — pontos (2026)"
    )
    assert pontos.elegivel
    assert pontos.coeficiente is not None
    assert pontos.coeficiente > Decimal("1")
    assert pontos.rmi_centavos is not None
    assert pontos.rmi_centavos > pontos.media_centavos
    assert pontos.rmi_centavos <= 800_000

def test_memoria_media_audita_concomitantes_teto_e_fatores():
    from decimal import Decimal
    from motor_calculo import memoria_media_beneficio

    salarios = [
        Salario("2020-01", 10000, indice_correcao=Decimal("1.10")),
        Salario("2020-01", 20000, indice_correcao=Decimal("1.10")),
        Salario("2020-02", 30000, indice_correcao=Decimal("1.20")),
    ]
    memoria = memoria_media_beneficio(
        salarios,
        "2020-02-29",
        teto_por_competencia={"2020-01": 25000, "2020-02": 40000},
        salario_minimo_por_competencia={"2020-01": 25000, "2020-02": 25000},
    )

    janeiro, fevereiro = memoria["linhas"]
    assert memoria["status"] == "CALCULAVEL_PARA_CONFERENCIA"
    assert janeiro["salarios_concomitantes_centavos"] == 30000
    assert janeiro["salario_limitado_centavos"] == 25000
    assert janeiro["salario_corrigido_centavos"] == 27500
    assert fevereiro["salario_corrigido_centavos"] == 36000
    assert memoria["media_previa_centavos"] == 31750
    assert all(item["incluida_na_media"] for item in memoria["linhas"])


def test_memoria_media_percentil_80_identifica_competencia_descartada():
    from decimal import Decimal
    from motor_calculo import memoria_media_beneficio

    salarios = [
        Salario(f"1999-{mes:02d}", mes * 10000, indice_correcao=Decimal("1.00"))
        for mes in range(1, 6)
    ]
    memoria = memoria_media_beneficio(
        salarios,
        "1999-05-31",
        "80",
        teto_por_competencia={f"1999-{mes:02d}": 100000 for mes in range(1, 6)},
    )

    assert memoria["status"] == "CALCULAVEL_PARA_CONFERENCIA"
    assert memoria["quantidade_competencias"] == 5
    assert memoria["quantidade_selecionadas"] == 4
    assert memoria["media_previa_centavos"] == 35000
    assert memoria["linhas"][0]["incluida_na_media"] is False
    assert all(item["incluida_na_media"] for item in memoria["linhas"][1:])


def test_memoria_media_bloqueia_fator_teto_minimo_e_marco_ausentes():
    from motor_calculo import memoria_media_beneficio

    memoria = memoria_media_beneficio(
        [Salario("2020-01", 50000)],
        "2020-01-31",
        teto_por_competencia={},
        salario_minimo_por_competencia={"2020-01": 60000},
        pbc_habilitado=False,
    )

    assert memoria["status"] == "BLOQUEADA"
    assert memoria["media_previa_centavos"] is None
    row = memoria["linhas"][0]
    assert row["salario_corrigido_centavos"] is None
    assert any("Teto histórico" in item for item in row["pendencias"])
    assert any("Fator oficial MPS" in item for item in row["pendencias"])
    assert any("abaixo do salário mínimo" in item for item in row["pendencias"])
    assert any("Marco do PBC" in item for item in memoria["pendencias"])

def test_tempo_para_fator_previdenciario_aplica_acrescimos_art29_paragrafo9():
    dias = 30 * 365
    base = Decimal(30)

    assert tempo_para_fator_previdenciario(dias, "M") == base
    assert tempo_para_fator_previdenciario(dias, "F") == base + Decimal("5")
    assert tempo_para_fator_previdenciario(dias, "M", True) == base + Decimal("5")
    # Para professora, o acréscimo legal é de dez anos, não 5 + 10.
    assert tempo_para_fator_previdenciario(dias, "F", True) == base + Decimal("10")


def test_fator_previdenciario_rgps_usa_tempo_ajustado_e_aliquota_legal():
    dias = 30 * 365
    idade = Decimal("58.5")
    expectativa = Decimal("25.0")
    tempo_ajustado = tempo_para_fator_previdenciario(dias, "F")
    esperado = fator_previdenciario(
        tempo_ajustado, idade, expectativa, Decimal("0.31")
    )

    assert fator_previdenciario_rgps(
        dias, idade, expectativa, "F"
    ) == esperado


def test_fator_previdenciario_rgps_exige_dados_validos():
    import pytest
    with pytest.raises(ValueError, match="inteiro não negativo"):
        tempo_para_fator_previdenciario(-1, "M")
    with pytest.raises(ValueError, match="inteiro não negativo"):
        tempo_para_fator_previdenciario(12.5, "M")
    with pytest.raises(ValueError, match="Sexo deve ser M ou F"):
        tempo_para_fator_previdenciario(1000, "X")
    with pytest.raises(ValueError, match="booleana"):
        tempo_para_fator_previdenciario(1000, "F", "sim")
    with pytest.raises(ValueError, match="Expectativa de sobrevida"):
        fator_previdenciario_rgps(
            1000, Decimal("60"), Decimal("0"), "M"
        )

def test_fator_previdenciario_rgps_usa_alicota_legal_fixa_e_decimais_seguros():
    import pytest
    dias = 30 * 365
    fator_float = fator_previdenciario_rgps(
        dias, 58.5, 25.0, "F"
    )
    fator_decimal = fator_previdenciario_rgps(
        dias, Decimal("58.5"), Decimal("25.0"), "F"
    )
    assert fator_float == fator_decimal

    with pytest.raises(ValueError, match="Idade deve ser"):
        fator_previdenciario_rgps(
            dias, Decimal("-1"), Decimal("25"), "M"
        )
    with pytest.raises(ValueError, match="finita"):
        fator_previdenciario_rgps(
            dias, Decimal("60"), Decimal("Infinity"), "M"
        )

def test_divisor_minimo_108_aplica_a_filiado_ate_julho_1994_com_fato_gerador_apos_2022():
    result = avaliar_divisor_minimo_108(
        "1994-07-31", "2022-05-05", "APOSENTADORIA_PROGRAMADA"
    )
    assert result["status"] == "APLICAVEL"
    assert result["aplicavel"] is True
    assert result["divisor_minimo_meses"] == 108


def test_divisor_minimo_108_nao_aplica_a_filiacao_apos_julho_1994():
    result = avaliar_divisor_minimo_108(
        "1994-08-01", "2022-05-05", "APOSENTADORIA_PROGRAMADA"
    )
    assert result["status"] == "NAO_APLICAVEL_FILIAÇÃO_POST_JULHO_1994"
    assert result["divisor_minimo_meses"] is None


def test_divisor_minimo_108_nao_aplica_a_incapacidade_permanente():
    result = avaliar_divisor_minimo_108(
        None, None, "APOSENTADORIA_INCAPACIDADE_PERMANENTE"
    )
    assert result["status"] == "EXCECAO_INCAPACIDADE_PERMANENTE"
    assert result["aplicavel"] is False
    assert result["divisor_minimo_meses"] is None


def test_divisor_minimo_108_respeita_janela_temporal_da_ec103_e_lei14331():
    before_law = avaliar_divisor_minimo_108(
        "1990-01-01", "2022-05-04", "APOSENTADORIA_PROGRAMADA"
    )
    after_law = avaliar_divisor_minimo_108(
        "1990-01-01", "2022-05-05", "APOSENTADORIA_PROGRAMADA"
    )
    acquired_before_reform = avaliar_divisor_minimo_108(
        "1990-01-01", "2019-11-12", "APOSENTADORIA_PROGRAMADA"
    )
    assert before_law["status"] == "PENDENTE_TEMA_1499_STF"
    assert "suspensão nacional dos processos" in before_law["observacao"].lower()
    assert "não equivale a julgamento do mérito" in before_law["observacao"].lower()
    assert before_law["divisor_minimo_meses"] is None
    assert after_law["divisor_minimo_meses"] == 108
    assert acquired_before_reform["status"] == "PENDENTE_ANALISE_DIVISOR_HISTORICO_60"
    assert "60%" in acquired_before_reform["observacao"]


def test_divisor_minimo_108_fica_pendente_sem_especie_data_ou_primeira_filiacao():
    assert avaliar_divisor_minimo_108(
        "1990-01-01", "2022-05-05", None
    )["status"] == "PENDENTE_TIPO_BENEFICIO"
    assert avaliar_divisor_minimo_108(
        None, "2022-05-05", "APOSENTADORIA_PROGRAMADA"
    )["status"] == "PENDENTE_PRIMEIRA_FILIACAO"
    assert avaliar_divisor_minimo_108(
        "1990-01-01", None, "APOSENTADORIA_PROGRAMADA"
    )["status"] == "PENDENTE_FATO_GERADOR"


def test_divisor_minimo_108_rejeita_datas_invalidas_e_fato_antes_da_filiacao():
    import pytest
    with pytest.raises(ValueError, match="formato AAAA-MM-DD"):
        avaliar_divisor_minimo_108(
            "31/07/1994", "2022-05-05", "APOSENTADORIA_PROGRAMADA"
        )
    with pytest.raises(ValueError, match="anterior à primeira filiação"):
        avaliar_divisor_minimo_108(
            "1995-01-01", "1994-12-31", "APOSENTADORIA_PROGRAMADA"
        )


def test_memoria_media_100_usa_divisor_minimo_sem_alterar_media_historica():
    salarios = [
        Salario("2018-01", 200000, Decimal("1")),
        Salario("2018-02", 400000, Decimal("1")),
    ]
    memoria = memoria_media_beneficio(
        salarios,
        "2018-02-28",
        "100",
        teto_por_competencia={"2018-01": 600000, "2018-02": 600000},
        divisor_minimo_meses=108,
    )
    assert memoria["status"] == "CALCULAVEL_PARA_CONFERENCIA"
    assert memoria["divisor_minimo_meses"] == 108
    assert memoria["divisor_base_meses"] == 2
    assert memoria["divisor_utilizado_meses"] == 108
    assert memoria["media_previa_centavos"] == 5556


def test_memoria_media_nao_aplica_divisor_108_a_percentil_80():
    import pytest
    salarios = [Salario("2018-01", 200000, Decimal("1"))]
    with pytest.raises(ValueError, match="não se aplica"):
        memoria_media_beneficio(
            salarios,
            "2018-01-31",
            "80",
            teto_por_competencia={"2018-01": 600000},
            divisor_minimo_meses=108,
        )

def test_divisor_historico_60_exige_filiacao_ate_28_11_1999():
    included = avaliar_divisor_minimo_108(
        "1999-11-28", "2019-11-12", "APOSENTADORIA_PROGRAMADA"
    )
    excluded = avaliar_divisor_minimo_108(
        "1999-11-29", "2019-11-12", "APOSENTADORIA_PROGRAMADA"
    )

    assert included["status"] == "PENDENTE_ANALISE_DIVISOR_HISTORICO_60"
    assert excluded["status"] == (
        "NAO_APLICAVEL_DIVISOR_HISTORICO_60_FILIAÇÃO_POSTERIOR_LEI9876"
    )
    assert excluded["divisor_minimo_meses"] is None
    assert "após 28/11/1999" in excluded["observacao"]


def test_divisor_historico_60_exige_classificacao_da_aposentadoria():
    result = avaliar_divisor_minimo_108(
        "1990-01-01", "2019-11-12", "OUTRA_APOSENTADORIA"
    )
    assert result["status"] == "PENDENTE_TIPO_BENEFICIO_DIVISOR_HISTORICO_60"
    assert result["divisor_minimo_meses"] is None
    assert "idade, por tempo de contribuição ou especial" in result["observacao"]


def test_divisor_historico_60_nao_ultrapassa_janela_antes_da_reforma():
    result = avaliar_divisor_minimo_108(
        "1990-01-01", "2019-11-13", "APOSENTADORIA_PROGRAMADA"
    )
    assert result["status"] == "PENDENTE_TEMA_1499_STF"
    assert result["divisor_minimo_meses"] is None
    assert "Tema 1.499" in result["fundamento"]
    assert result["divisor_minimo_meses"] is None

def test_tema_1499_stf_impede_conclusao_definitiva_sobre_divisor_ec103():
    result = avaliar_divisor_minimo_108(
        "1990-01-01", "2021-06-30", "APOSENTADORIA_PROGRAMADA"
    )
    assert result["status"] == "PENDENTE_TEMA_1499_STF"
    assert result["aplicavel"] is False
    assert result["divisor_minimo_meses"] is None
    assert "RE 1.624.991" in result["fundamento"]
    assert "suspensão nacional" in result["observacao"]

def test_divisor_historico_60_usa_dib_separada_da_der_e_do_fato_gerador():
    result = avaliar_divisor_historico_60(
        "1990-01-01",
        "2018-06-10",
        "APOSENTADORIA_POR_IDADE",
        "2020-03-15",
    )
    assert result["status"] == "PENDENTE_VALIDAR_PERIODO_CONTRIBUTIVO"
    assert result["data_fato_gerador"] == "2018-06-10"
    assert result["data_dib"] == "2020-03-15"
    expected_months = (2020 - 1994) * 12 + (3 - 7) + 1
    assert result["periodo_decorrido_meses"] == expected_months
    assert result["piso_teorico_60_porcento_meses"] == str(
        (Decimal(expected_months) * Decimal("0.60")).quantize(Decimal("0.01"))
    )
    assert result["divisor_final_meses"] is None
    assert result["aplicavel"] is False


def test_divisor_historico_60_exige_dib_e_nao_reaproveita_der():
    result = avaliar_divisor_historico_60(
        "1990-01-01",
        "2018-06-10",
        "APOSENTADORIA_ESPECIAL",
        None,
    )
    assert result["status"] == "PENDENTE_DIB"
    assert result["periodo_decorrido_meses"] is None
    assert result["piso_teorico_60_porcento_meses"] is None
    assert "não a DER" in result["observacao"]


def test_divisor_historico_60_exige_especie_historica_explicita():
    result = avaliar_divisor_historico_60(
        "1990-01-01",
        "2018-06-10",
        "APOSENTADORIA_PROGRAMADA",
        "2019-01-01",
    )
    assert result["status"] == "PENDENTE_TIPO_BENEFICIO"
    assert result["divisor_final_meses"] is None


def test_divisor_historico_60_nao_se_aplica_a_filiacao_apos_28_11_1999():
    result = avaliar_divisor_historico_60(
        "1999-11-29",
        "2010-01-01",
        "APOSENTADORIA_POR_IDADE",
        "2018-01-01",
    )
    assert result["status"] == "NAO_APLICAVEL_FILIAÇÃO_POSTERIOR_LEI9876"


def test_divisor_historico_60_mantem_limite_ec103_em_pendencia():
    result = avaliar_divisor_historico_60(
        "1990-01-01",
        "2019-11-13",
        "APOSENTADORIA_POR_IDADE",
        "2020-01-01",
    )
    assert result["status"] == "PENDENTE_LIMITE_EC103"
    assert result["divisor_final_meses"] is None

def test_tempo_especial_concomitante_comum_nao_duplica_dias_convertidos():
    periodos = [
        Periodo("2010-01-01", "2010-01-10", "COMUM"),
        Periodo("2010-01-01", "2010-01-10", "ESPECIAL", 25, especial_conversao_confirmada=True),
    ]
    assert dias_contribuicao(periodos, "2010-01-10", True, "M") == 14


def test_tempo_especial_com_sobreposicao_parcial_converte_so_o_trecho_especial():
    periodos = [
        Periodo("2010-01-01", "2010-01-10", "COMUM"),
        Periodo("2010-01-06", "2010-01-15", "ESPECIAL", 25, especial_conversao_confirmada=True),
    ]
    # Cinco dias comuns exclusivos + dez dias especiais convertidos (1,4).
    assert dias_contribuicao(periodos, "2010-01-15", True, "M") == 19


def test_dois_vinculos_especiais_concomitantes_nao_multiplicam_duas_vezes():
    periodos = [
        Periodo("2010-01-01", "2010-01-10", "ESPECIAL", 25, especial_conversao_confirmada=True),
        Periodo("2010-01-01", "2010-01-10", "ESPECIAL", 25, especial_conversao_confirmada=True),
    ]
    assert dias_contribuicao(periodos, "2010-01-10", True, "F") == 12


def test_conversao_especial_inclui_13_novembro_e_bloqueia_a_partir_de_14():
    periodos = [
        Periodo("2019-11-11", "2019-11-15", "ESPECIAL", 25, especial_conversao_confirmada=True),
        Periodo("2019-11-11", "2019-11-15", "COMUM"),
    ]
    # 11, 12 e 13/11 são convertidos; 14 e 15/11 contam uma vez, sem conversão.
    assert dias_contribuicao(periodos, "2019-11-15", True, "M") == 6


def test_conversao_especial_exige_sexo_valido():
    periodos = [Periodo("2010-01-01", "2010-01-10", "ESPECIAL", 25)]
    import pytest
    with pytest.raises(ValueError, match="Sexo deve ser M ou F"):
        dias_contribuicao(periodos, "2010-01-10", True, "X")

def test_conversao_especial_aplica_fatores_15_20_25_por_sexo():
    fatores = {
        "M": {15: Decimal("2.33"), 20: Decimal("1.75"), 25: Decimal("1.40")},
        "F": {15: Decimal("2.00"), 20: Decimal("1.50"), 25: Decimal("1.20")},
    }
    for sexo, por_grau in fatores.items():
        for grau, fator in por_grau.items():
            periodo = Periodo(
                "2010-01-01", "2010-04-10", "ESPECIAL", grau,
                especial_conversao_confirmada=True,
            )
            assert dias_contribuicao([periodo], "2010-04-10", True, sexo) == int(Decimal(100) * fator)


def test_periodo_especial_sem_confirmacao_nao_recebe_multiplicador():
    periodo = Periodo("2010-01-01", "2010-04-10", "ESPECIAL", 25)
    assert dias_contribuicao([periodo], "2010-04-10", True, "M") == 100


def test_conversao_especial_confirmada_impacta_regras_apenas_quando_habilitada():
    pessoa = Segurado("1965-01-01", "M", "2000-01-01")
    periodo = Periodo(
        "2000-01-01", "2000-04-09", "ESPECIAL", 20,
        especial_conversao_confirmada=True,
    )
    sem = avaliar_regras(pessoa, [periodo], [], "2026-12-01")
    com = avaliar_regras(
        pessoa, [periodo], [], "2026-12-01", converter_especial=True
    )
    assert sem[0].tempo_dias == 100
    assert com[0].tempo_dias == 175



def test_tempo_e_idade_usa_ano_rgps_de_365_dias():
    from datetime import date
    from motor_calculo import _years_days, idade_decimal, DIAS_POR_ANO_RGPS

    assert DIAS_POR_ANO_RGPS == Decimal("365")
    assert _years_days(35 * 365) == Decimal("35")
    assert _years_days(35 * 365 - 1) < Decimal("35")
    elapsed_days = (date(2020, 1, 1) - date(1960, 1, 1)).days
    assert idade_decimal("1960-01-01", "2020-01-01") == Decimal(elapsed_days) / Decimal("365")
    assert tempo_para_fator_previdenciario(30 * 365, "M") == Decimal("30")


def test_direito_adquirido_por_idade_aplica_art142_quando_filiacao_ate_1991():
    pessoa = Segurado("1935-01-01", "M", "1980-01-01")
    salarios = _serie_mensal_salarios(1990, 1, 114, 150_000)
    resultados = avaliar_regras(
        pessoa, [], salarios, "2019-11-12"
    )
    regra = next(
        item for item in resultados
        if item.regra == "Direito adquirido — aposentadoria por idade"
    )
    assert regra.elegivel is True
    assert any("114 competências" in texto and "2000" in texto for texto in regra.observacoes)


def test_direito_adquirido_por_tempo_aplica_art142_no_ano_das_condicoes():
    pessoa = Segurado("1960-01-01", "M", "1970-01-01")
    periodos = [Periodo("1970-01-01", "2019-11-12")]
    salarios = _serie_mensal_salarios(1990, 1, 138, 150_000)
    resultados = avaliar_regras(
        pessoa, periodos, salarios, "2019-11-12"
    )
    regra = next(
        item for item in resultados
        if item.regra == "Direito adquirido — tempo de contribuição"
    )
    assert regra.elegivel is True
    assert any("138 competências" in texto and "2004" in texto for texto in regra.observacoes)


def test_art142_nao_e_aplicado_a_filiacao_apos_24_07_1991():
    pessoa = Segurado("1935-01-01", "M", "1992-01-01")
    salarios = _serie_mensal_salarios(1992, 1, 114, 150_000)
    resultados = avaliar_regras(pessoa, [], salarios, "2019-11-12")
    regra = next(
        item for item in resultados
        if item.regra == "Direito adquirido — aposentadoria por idade"
    )
    assert not regra.elegivel
    assert any("180 competências" in texto for texto in regra.observacoes)


def test_art142_com_competencias_pendentes_nao_produz_negativa_definitiva():
    pessoa = Segurado("1935-01-01", "M", "1980-01-01")
    salarios = _serie_mensal_salarios(1990, 1, 113, 150_000)
    resultados = avaliar_regras(
        pessoa, [], salarios, "2019-11-12",
        carencia_tem_pendencias=True,
    )
    regra = next(
        item for item in resultados
        if item.regra == "Direito adquirido — aposentadoria por idade"
    )
    assert not regra.elegivel
    assert any("Há competências ou salários pendentes" in texto for texto in regra.observacoes)



def _teto_otimizador(salarios):
    return {item.competencia: 2_000_000 for item in salarios}


def test_otimizador_preserva_descartes_manuais_preexistentes():
    manual = Salario("1994-07", 50_000, descartar=True)
    salarios = [
        manual,
        Salario("1994-08", 100_000, indice_correcao=Decimal("1.00")),
        Salario("1994-09", 200_000, indice_correcao=Decimal("1.00")),
        Salario("1994-10", 300_000, indice_correcao=Decimal("1.00")),
        Salario("1994-11", 400_000, indice_correcao=Decimal("1.00")),
    ]
    resultado = otimizar_descarte(
        salarios, "1994-11-30", tempo_dias=40 * 365, tempo_minimo_dias=40 * 365 - 60,
        teto_por_competencia=_teto_otimizador(salarios),
    )
    assert manual.descartar is True
    assert "1994-07" not in resultado["descartes"]
    assert resultado["status"] == "SUGESTAO_PRELIMINAR"
    assert resultado["media_otimizada"] >= resultado["media_original"]


def test_otimizador_nao_descarta_competencia_com_margem_de_apenas_30_dias():
    salarios = [
        Salario("1994-07", 30_000, indice_correcao=Decimal("1.00")),
        Salario("1994-07", 30_000, indice_correcao=Decimal("1.00")),
        Salario("1994-08", 100_000, indice_correcao=Decimal("1.00")),
        Salario("1994-09", 200_000, indice_correcao=Decimal("1.00")),
        Salario("1994-10", 300_000, indice_correcao=Decimal("1.00")),
    ]
    resultado = otimizar_descarte(
        salarios, "1994-10-31", tempo_dias=40 * 365, tempo_minimo_dias=40 * 365 - 30,
        teto_por_competencia=_teto_otimizador(salarios),
    )
    assert resultado["status"] == "SEM_MARGEM_DE_TEMPO"
    assert resultado["descartes"] == []
    assert not any(item.descartar for item in salarios)


def test_otimizador_descarta_concomitantes_em_bloco_com_margem_de_31_dias():
    salarios = [
        Salario("1994-07", 30_000, indice_correcao=Decimal("1.00")),
        Salario("1994-07", 30_000, indice_correcao=Decimal("1.00")),
        Salario("1994-08", 100_000, indice_correcao=Decimal("1.00")),
        Salario("1994-09", 200_000, indice_correcao=Decimal("1.00")),
        Salario("1994-10", 300_000, indice_correcao=Decimal("1.00")),
    ]
    resultado = otimizar_descarte(
        salarios, "1994-10-31", tempo_dias=40 * 365, tempo_minimo_dias=40 * 365 - 31,
        teto_por_competencia=_teto_otimizador(salarios),
    )
    assert len(resultado["descartes"]) <= 1
    if "1994-07" in resultado["descartes"]:
        assert all(item.descartar for item in salarios[:2])
        assert resultado["quantidade_competencias_descartadas"] == 1


def test_otimizador_nao_altera_estado_quando_nao_ha_margem():
    salarios = [
        Salario("1994-07", 50_000, descartar=True),
        Salario("1994-08", 100_000, indice_correcao=Decimal("1.00")),
    ]
    estado = [item.descartar for item in salarios]
    resultado = otimizar_descarte(
        salarios, "1994-08-31", tempo_dias=100, tempo_minimo_dias=100,
        teto_por_competencia=_teto_otimizador(salarios),
    )
    assert [item.descartar for item in salarios] == estado
    assert resultado["descartes"] == []
    assert resultado["status"] == "SEM_MARGEM_DE_TEMPO"


def test_otimizador_bloqueia_quando_faltam_fator_ou_teto_oficiais():
    salarios = [
        Salario("1994-07", 50_000),
        Salario("1994-08", 100_000, indice_correcao=Decimal("1.00")),
    ]
    before = [item.descartar for item in salarios]
    resultado = otimizar_descarte(
        salarios, "1994-08-31", tempo_dias=40 * 365, tempo_minimo_dias=40 * 365 - 30,
        teto_por_competencia={"1994-08": 2_000_000},
    )
    assert resultado["status"] == "BLOQUEADA"
    assert resultado["media_otimizada"] is None
    assert [item.descartar for item in salarios] == before


def test_otimizador_bloqueia_competencia_pos_2019_abaixo_do_minimo():
    salarios = [
        Salario("2020-01", 40_000, indice_correcao=Decimal("1.00")),
        Salario("2020-02", 200_000, indice_correcao=Decimal("1.00")),
    ]
    before = [item.descartar for item in salarios]
    resultado = otimizar_descarte(
        salarios, "2020-02-29", tempo_dias=40 * 365, tempo_minimo_dias=40 * 365 - 30,
        teto_por_competencia=_teto_otimizador(salarios),
        salario_minimo_por_competencia={"2020-01": 104_500, "2020-02": 104_500},
    )
    assert resultado["status"] == "BLOQUEADA"
    assert "2020-01" in " ".join(resultado["pendencias"])
    assert [item.descartar for item in salarios] == before




def test_regras_gerais_explicam_que_carencia_pendente_nao_e_negativa_definitiva():
    pessoa = Segurado("1965-01-01", "M", "2000-01-01")
    periodos = [Periodo("2000-01-01", "2026-12-01", categoria="COMUM")]
    resultado = avaliar_regras(
        pessoa,
        periodos,
        [],
        "2026-12-01",
        carencia_tem_pendencias=True,
    )
    transicao = next(
        item for item in resultado
        if item.regra.startswith("Transição — aposentadoria por idade")
    )
    assert not transicao.elegivel
    assert any(
        "não constitui negativa definitiva" in texto
        for texto in transicao.observacoes
    )



def test_tempo_pos_reforma_conta_mes_integral_de_30_dias_mesmo_parcial():
    period = Periodo("2020-01-20", "2020-01-31", categoria="COMUM")
    salary = Salario("2020-01", 200000)
    result = analisar_tempo_contribuicao(
        [period], [salary], {"2020-01": 104500}, "2020-01-31"
    )
    assert result["dias_pre_reforma"] == 0
    assert result["dias_pos_reforma"] == 30
    assert result["dias"] == 30


def test_tempo_pos_reforma_abaixo_do_minimo_nao_conta_e_fica_pendente():
    period = Periodo("2020-01-01", "2020-01-31", categoria="COMUM")
    salary = Salario("2020-01", 90000)
    result = analisar_tempo_contribuicao(
        [period], [salary], {"2020-01": 104500}, "2020-01-31"
    )
    assert result["dias"] == 0
    assert result["tem_pendencias"] is True
    assert result["competencias_pendentes_pos_reforma"][0]["competencia"] == "2020-01"


def test_tempo_pos_reforma_soma_remuneracoes_concomitantes_e_conta_uma_competencia():
    periods = [
        Periodo("2020-02-01", "2020-02-10", categoria="COMUM"),
        Periodo("2020-02-15", "2020-02-29", categoria="COMUM"),
    ]
    salaries = [Salario("2020-02", 60000), Salario("2020-02", 44500)]
    result = analisar_tempo_contribuicao(
        periods, salaries, {"2020-02": 104500}, "2020-02-29"
    )
    assert result["dias"] == 30
    assert result["competencias_validas_pos_reforma"] == ["2020-02"]


def test_tempo_pos_reforma_sem_salario_ou_minimo_oficial_nao_presume_mes():
    period = Periodo("2020-03-01", "2020-03-31", categoria="COMUM")
    result = analisar_tempo_contribuicao(
        [period], [], {}, "2020-03-31"
    )
    assert result["dias"] == 0
    assert result["tem_pendencias"] is True


def test_tempo_pre_reforma_permanece_data_a_data():
    period = Periodo("2019-11-01", "2019-11-12", categoria="COMUM")
    result = analisar_tempo_contribuicao(
        [period], [], {}, "2019-11-12"
    )
    assert result["dias_pre_reforma"] == 12
    assert result["dias_pos_reforma"] == 0
    assert result["dias"] == 12


def test_tempo_pos_reforma_concomitancia_nao_duplica_competencia():
    periods = [
        Periodo("2020-01-01", "2020-12-31", categoria="COMUM"),
        Periodo("2020-02-01", "2020-11-30", categoria="COMUM"),
    ]
    salaries = [Salario(f"2020-{month:02d}", 200000) for month in range(1, 13)]
    minimums = {f"2020-{month:02d}": 104500 for month in range(1, 13)}
    result = analisar_tempo_contribuicao(
        periods, salaries, minimums, "2020-12-31"
    )
    assert result["dias_pos_reforma"] == 360
    assert len(result["competencias_validas_pos_reforma"]) == 12


def test_tempo_pos_reforma_nao_usa_remuneracao_com_categoria_nao_confirmada():
    period = Periodo("2020-01-01", "2020-01-31", categoria="COMUM")
    salary = Salario(
        "2020-01", 200000,
        tipo_filiado="NAO_IDENTIFICADA",
    )
    result = analisar_tempo_contribuicao(
        [period], [salary], {"2020-01": 104500}, "2020-01-31"
    )

    assert result["dias"] == 0
    assert result["tem_pendencias"] is True
    pending = result["competencias_pendentes_pos_reforma"][0]
    assert pending["competencia"] == "2020-01"
    assert "categoria previdenciária não confirmada" in pending["motivo"]
    assert pending["categorias_nao_confirmadas"] == ["NAO_IDENTIFICADA"]


def test_tempo_pos_reforma_aceita_categoria_contributiva_identificada():
    period = Periodo("2020-01-01", "2020-01-31", categoria="COMUM")
    salary = Salario("2020-01", 200000, tipo_filiado="EMPREGADO")
    result = analisar_tempo_contribuicao(
        [period], [salary], {"2020-01": 104500}, "2020-01-31"
    )

    assert result["dias"] == 30
    assert result["competencias_validas_pos_reforma"] == ["2020-01"]


def test_direito_adquirido_nao_usa_tempo_posterior_a_der_historica():
    pessoa = Segurado("1965-01-01", "F", "1989-01-01")
    periodos = [Periodo("1989-01-01", "2019-11-12")]
    salarios = _salarios_historicos()

    resultados = avaliar_regras(
        pessoa, periodos, salarios, "2018-12-23",
    )
    regra = next(
        item for item in resultados
        if item.regra == "Direito adquirido — tempo de contribuição"
    )

    assert regra.elegivel is False
    assert any("Tempo apurado até 23/12/2018" in aviso for aviso in regra.observacoes)


def test_conversao_especial_sobreposicao_de_graus_diferentes_nao_escolhe_maior_fator():
    periodos = [
        Periodo(
            "2010-01-01", "2010-01-10", "ESPECIAL", 25,
            especial_conversao_confirmada=True,
        ),
        Periodo(
            "2010-01-06", "2010-01-15", "ESPECIAL", 15,
            especial_conversao_confirmada=True,
        ),
    ]
    result = dias_contribuicao(periodos, "2010-01-15", True, "M")
    esperado = int(
        Decimal(5) * Decimal("1.40")
        + Decimal(5)
        + Decimal(5) * Decimal("2.33")
    )

    assert result == esperado
    overlaps = identificar_sobreposicoes_especial_graus(periodos, "2010-01-15")
    assert overlaps == [{
        "data_inicio": "2010-01-06",
        "data_fim": "2010-01-10",
        "graus": [15, 25],
        "motivo": "sobreposição de períodos especiais confirmados com graus diferentes",
    }]


def test_analisador_de_tempo_informa_pendencia_de_graus_especiais_concomitantes():
    periodos = [
        Periodo(
            "2010-01-01", "2010-01-10", "ESPECIAL", 25,
            especial_conversao_confirmada=True,
        ),
        Periodo(
            "2010-01-06", "2010-01-15", "ESPECIAL", 15,
            especial_conversao_confirmada=True,
        ),
    ]
    result = analisar_tempo_contribuicao(
        periodos, [], {}, "2010-01-15", converter_especial=True, sexo="M"
    )

    assert result["sobreposicoes_especial_graus_pendentes"]
    assert result["dias"] == dias_contribuicao(periodos, "2010-01-15", True, "M")


@pytest.mark.parametrize("invalid_days", [-1, True, False, 1.5, "7300", None])
def test_coeficiente_ec103_rejeita_tempo_invalido(invalid_days):
    with pytest.raises(ValueError, match="inteiro não negativo"):
        coeficiente_ec103(invalid_days, "M")


@pytest.mark.parametrize("invalid_sex", ["", "X", "NAO_INFORMADO", None])
def test_coeficiente_ec103_rejeita_sexo_nao_identificado(invalid_sex):
    with pytest.raises(ValueError, match="Sexo deve ser M ou F"):
        coeficiente_ec103(20 * 365, invalid_sex)


def test_coeficiente_ec103_aceita_sexo_em_minusculas():
    assert coeficiente_ec103(20 * 365, "m") == Decimal("0.60")
    assert coeficiente_ec103(15 * 365, "f") == Decimal("0.60")


def test_transicao_reforma_novembro_2019_conta_dias_anteriores_e_competencia_integral():
    period = Periodo("2019-11-01", "2019-11-30", categoria="COMUM")
    salary = Salario("2019-11", 110000, tipo_filiado="EMPREGADO")
    result = analisar_tempo_contribuicao(
        [period], [salary], {"2019-11": 100000}, "2019-11-30"
    )

    # Até 12/11: data a data (12 dias). A partir de 13/11,
    # a competência 11/2019 é integral, se atingido o mínimo.
    assert result["dias_pre_reforma"] == 12
    assert result["dias_pos_reforma"] == 30
    assert result["dias"] == 42
    assert result["competencias_validas_pos_reforma"] == ["2019-11"]


def test_transicao_reforma_novembro_2019_salario_abaixo_minimo_nao_adiciona_mes():
    period = Periodo("2019-11-01", "2019-11-30", categoria="COMUM")
    salary = Salario("2019-11", 90000, tipo_filiado="EMPREGADO")
    result = analisar_tempo_contribuicao(
        [period], [salary], {"2019-11": 100000}, "2019-11-30"
    )

    # A parcela anterior à Reforma permanece data a data; o mês pós-Reforma
    # fica pendente até ajuste válido do salário de contribuição.
    assert result["dias_pre_reforma"] == 12
    assert result["dias_pos_reforma"] == 0
    assert result["dias"] == 12
    assert result["tem_pendencias"] is True
    assert result["competencias_pendentes_pos_reforma"][0]["competencia"] == "2019-11"


def test_carencia_novembro_2019_empregado_domestico_e_avulso_iniciados_antes_da_reforma_contam_abaixo_minimo():
    for categoria in ("EMPREGADO", "EMPREGADO_DOMESTICO", "TRABALHADOR_AVULSO"):
        salario = Salario(
            "2019-11", 50000,
            tipo_filiado=categoria,
            inicio_vinculo="2019-11-01",
        )
        assert carencia_meses(
            [salario], {"2019-11": 100000}, "2019-11-30"
        ) == 1


def test_carencia_novembro_2019_ci_e_facultativo_abaixo_minimo_nao_recebem_excecao():
    for categoria in ("CONTRIBUINTE_INDIVIDUAL", "FACULTATIVO"):
        salario = Salario(
            "2019-11", 50000,
            tipo_filiado=categoria,
            carencia_confirmada=True,
        )
        assert carencia_meses(
            [salario], {"2019-11": 100000}, "2019-11-30"
        ) == 0


@pytest.mark.parametrize("invalid_value", [0, -1, True, Decimal("100.5"), "NaN", "invalido"])
def test_memoria_media_bloqueia_teto_historico_invalido(invalid_value):
    salario = Salario("2020-01", 200000, indice_correcao=Decimal("1.10"))
    memoria = memoria_media_beneficio(
        [salario],
        "2020-01-31",
        teto_por_competencia={"2020-01": invalid_value},
        salario_minimo_por_competencia={"2020-01": 100000},
    )

    linha = memoria["linhas"][0]
    assert memoria["status"] == "BLOQUEADA"
    assert memoria["media_previa_centavos"] is None
    assert linha["salario_limitado_centavos"] is None
    assert linha["salario_corrigido_centavos"] is None
    assert any("Teto histórico do RGPS inválido" in item for item in linha["pendencias"])


@pytest.mark.parametrize("invalid_value", [0, -1, True, Decimal("100.5"), "Infinity", "invalido"])
def test_memoria_media_bloqueia_salario_minimo_oficial_invalido(invalid_value):
    salario = Salario("2020-01", 200000, indice_correcao=Decimal("1.10"))
    memoria = memoria_media_beneficio(
        [salario],
        "2020-01-31",
        teto_por_competencia={"2020-01": 500000},
        salario_minimo_por_competencia={"2020-01": invalid_value},
    )

    linha = memoria["linhas"][0]
    assert memoria["status"] == "BLOQUEADA"
    assert memoria["media_previa_centavos"] is None
    assert linha["incluida_na_media"] is None
    assert any("Salário mínimo oficial da competência inválido" in item for item in linha["pendencias"])


@pytest.mark.parametrize("invalid_factor", [0, -1, Decimal("NaN"), Decimal("Infinity"), Decimal("1000000001"), "invalido"])
def test_memoria_media_bloqueia_fator_mps_invalido(invalid_factor):
    salario = Salario("2020-01", 200000, indice_correcao=invalid_factor)
    memoria = memoria_media_beneficio(
        [salario],
        "2020-01-31",
        teto_por_competencia={"2020-01": 500000},
        salario_minimo_por_competencia={"2020-01": 100000},
    )

    linha = memoria["linhas"][0]
    assert memoria["status"] == "BLOQUEADA"
    assert memoria["media_previa_centavos"] is None
    assert linha["fator_correcao"] is None
    assert linha["salario_corrigido_centavos"] is None
    assert any("Fator oficial MPS inválido" in item for item in linha["pendencias"])


def test_memoria_media_bloqueia_mes_concomitante_com_fator_ausente_e_outro_presente():
    salarios = [
        Salario("2020-01", 100000, indice_correcao=None),
        Salario("2020-01", 100000, indice_correcao=Decimal("1.10")),
    ]
    memoria = memoria_media_beneficio(
        salarios,
        "2020-01-31",
        teto_por_competencia={"2020-01": 500000},
        salario_minimo_por_competencia={"2020-01": 100000},
    )

    assert memoria["status"] == "BLOQUEADA"
    assert memoria["media_previa_centavos"] is None
    assert any("Fator oficial MPS ausente" in item for item in memoria["linhas"][0]["pendencias"])


@pytest.mark.parametrize("invalid_divisor", [True, 108.5, "108", 0, -1])
def test_memoria_media_rejeita_divisor_minimo_nao_inteiro(invalid_divisor):
    with pytest.raises(ValueError, match="inteiro positivo"):
        memoria_media_beneficio(
            [Salario("2018-01", 200000, Decimal("1"))],
            "2018-01-31",
            teto_por_competencia={"2018-01": 600000},
            divisor_minimo_meses=invalid_divisor,
        )


def test_media_beneficio_bloqueia_fator_e_teto_informados_invalidos():
    salarios_fator = [
        Salario("2020-01", 200000, indice_correcao=Decimal("0"))
    ]
    salarios_teto = [
        Salario("2020-01", 200000, indice_correcao=Decimal("1.10"))
    ]

    assert media_beneficio(salarios_fator, "2020-01-31") is None
    assert media_beneficio(
        salarios_teto, "2020-01-31",
        teto_por_competencia={"2020-01": -1},
    ) is None


def test_media_beneficio_bloqueia_concomitancia_com_fator_ausente():
    salarios = [
        Salario("2020-01", 100000, indice_correcao=None),
        Salario("2020-01", 100000, indice_correcao=Decimal("1.10")),
    ]
    assert media_beneficio(salarios, "2020-01-31") is None


@pytest.mark.parametrize(
    "invalid_value",
    [True, False, -1, 100.5, "100.5", "NaN", "Infinity", "invalido", None],
)
def test_salario_rejeita_valores_invalidos_em_centavos(invalid_value):
    with pytest.raises(ValueError, match="inteiro não negativo em centavos"):
        Salario("2015-01", invalid_value)


def test_salario_normaliza_centavos_inteiros_e_preserva_zero_para_salario_ausente():
    assert Salario("2015-01", "100000").valor_centavos == 100000
    assert Salario("2015-02", 0).valor_centavos == 0


@pytest.mark.parametrize("invalid_minimum", [103900.5, "103900.5", True, "NaN", 0, -1])
def test_tempo_pos_reforma_nao_trunca_salario_minimo_oficial(invalid_minimum):
    result = analisar_tempo_contribuicao(
        [Periodo("2020-01-01", "2020-01-31")],
        [Salario("2020-01", 200000, tipo_filiado="EMPREGADO")],
        {"2020-01": invalid_minimum},
        "2020-01-31",
    )
    assert result["dias_pos_reforma"] == 0
    assert result["tem_pendencias"] is True
    assert "salário mínimo oficial da competência inválido" in result["competencias_pendentes_pos_reforma"][0]["motivo"]


@pytest.mark.parametrize("invalid_minimum", [103900.5, "103900.5", True, "NaN", 0, -1])
def test_carencia_pos_reforma_nao_trunca_salario_minimo_oficial(invalid_minimum):
    result = analisar_carencia_meses(
        [Salario(
            "2020-01", 200000,
            tipo_filiado="EMPREGADO",
            inicio_vinculo="2010-01-01",
        )],
        {"2020-01": invalid_minimum},
        "2020-01-31",
    )
    assert result["meses"] == 0
    assert result["competencias_pendentes"]
    assert any("salário mínimo oficial da competência inválido" in motivo
               for item in result["competencias_pendentes"] for motivo in item["motivos"])


def test_somar_salarios_concomitantes_rejeita_centavos_fracionarios_e_teto_invalido():
    with pytest.raises(ValueError, match="inteiro não negativo em centavos"):
        somar_salarios_concomitantes([("2020-01", 100000.5)])
    with pytest.raises(ValueError, match="inteiro positivo em centavos"):
        somar_salarios_concomitantes(
            [("2020-01", 100000)],
            {"2020-01": 200000.5},
        )


def test_otimizador_bloqueia_teto_e_salario_minimo_oficiais_fracionarios():
    salary = Salario("2020-01", 200000, indice_correcao=Decimal("1.10"))
    result_ceiling = otimizar_descarte(
        [salary], "2020-01-31", 8000, 5000,
        teto_por_competencia={"2020-01": 600000.5},
        salario_minimo_por_competencia={"2020-01": 103900},
    )
    result_minimum = otimizar_descarte(
        [salary], "2020-01-31", 8000, 5000,
        teto_por_competencia={"2020-01": 600000},
        salario_minimo_por_competencia={"2020-01": 103900.5},
    )
    assert result_ceiling["status"] == "BLOQUEADA"
    assert any("teto histórico ausente" in item for item in result_ceiling["pendencias"])
    assert result_minimum["status"] == "BLOQUEADA"
    assert any("salário mínimo ausente" in item for item in result_minimum["pendencias"])


@pytest.mark.parametrize("invalid_value", [103900.5, "103900.5", True, "NaN", 0, -1])
def test_avaliar_regras_rejeita_piso_beneficio_invalido(invalid_value):
    with pytest.raises(ValueError, match="piso do benefício.*inteiro positivo em centavos"):
        avaliar_regras(
            Segurado("1960-01-01", "M"),
            [],
            [],
            "2020-12-01",
            piso_beneficio_centavos=invalid_value,
            teto_beneficio_centavos=610600,
        )


@pytest.mark.parametrize("invalid_value", [610600.5, "610600.5", True, "NaN", 0, -1])
def test_avaliar_regras_rejeita_teto_beneficio_invalido(invalid_value):
    with pytest.raises(ValueError, match="teto do benefício.*inteiro positivo em centavos"):
        avaliar_regras(
            Segurado("1960-01-01", "M"),
            [],
            [],
            "2020-12-01",
            piso_beneficio_centavos=103900,
            teto_beneficio_centavos=invalid_value,
        )


@pytest.mark.parametrize(
    "invalid_minimum",
    [103900.5, "103900.5", True, "NaN", "Infinity", "invalido", 0, -1],
)
def test_avaliar_regras_bloqueia_media_quando_salario_minimo_historico_e_invalido(invalid_minimum):
    pessoa = Segurado("1960-01-01", "M", "2000-01-01")
    periodos = [Periodo("2020-01-01", "2020-01-31")]
    salarios = [
        Salario(
            "2020-01",
            103901,
            indice_correcao=Decimal("1.10"),
            tipo_filiado="EMPREGADO",
            inicio_vinculo="2020-01-01",
        )
    ]

    resultados = avaliar_regras(
        pessoa,
        periodos,
        salarios,
        "2020-02-01",
        salario_minimo_por_competencia={"2020-01": invalid_minimum},
        teto_por_competencia={"2020-01": 500000},
    )

    assert resultados
    assert all(item.media_centavos is None for item in resultados)
    assert all(item.rmi_centavos is None for item in resultados)
    assert all(
        any(
            "salário mínimo válido" in observacao.casefold()
            or "salário mínimo oficial" in observacao.casefold()
            for observacao in item.observacoes
        )
        for item in resultados
    )


def test_avaliar_regras_aceita_salario_minimo_historico_inteiro_em_centavos():
    pessoa = Segurado("1960-01-01", "M", "2000-01-01")
    periodos = [Periodo("2020-01-01", "2020-01-31")]
    salarios = [
        Salario(
            "2020-01",
            150000,
            indice_correcao=Decimal("1.10"),
            tipo_filiado="EMPREGADO",
            inicio_vinculo="2020-01-01",
        )
    ]

    resultados = avaliar_regras(
        pessoa,
        periodos,
        salarios,
        "2020-02-01",
        salario_minimo_por_competencia={"2020-01": "103900"},
        teto_por_competencia={"2020-01": 500000},
    )

    assert any(item.media_centavos is not None for item in resultados)

@pytest.mark.parametrize(
    "categoria",
    [
        "CONTRIBUINTE_INDIVIDUAL_PRESTADOR_EMPRESA",
        "CONTRIBUINTE_INDIVIDUAL_PRESTADOR_COOPERATIVA",
    ],
)
def test_ci_prestador_e_normalizado_como_contribuinte_individual_para_carencia(categoria):
    salario = Salario(
        "2020-01",
        162100,
        tipo_filiado=categoria,
        carencia_confirmada=True,
    )
    resultado = analisar_carencia_meses(
        [salario],
        {"2020-01": 162100},
        "2020-01-31",
    )

    assert resultado["meses"] == 1
    assert resultado["competencias_validas"] == ["2020-01"]
    assert resultado["competencias_pendentes"] == []

