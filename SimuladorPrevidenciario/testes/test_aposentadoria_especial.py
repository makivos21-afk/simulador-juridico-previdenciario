from datetime import date
from decimal import Decimal

import pytest

from aposentadoria_especial import (
    DIAS_POR_ANO,
    PeriodoEspecial,
    analisar_aposentadoria_especial,
)


def _period(start, end, grade=25, recognized=True):
    return PeriodoEspecial(start, end, grade, recognized)


def test_uniao_de_periodos_do_mesmo_grau_nao_conta_concomitancia_duas_vezes():
    result = analisar_aposentadoria_especial(
        [
            _period("2000-01-01", "2010-12-31"),
            _period("2005-01-01", "2015-12-31"),
        ],
        nascimento="1970-01-01",
        primeira_filiacao="2000-01-01",
        data_base="2026-12-31",
        tempo_contribuicao_dias=9000,
        carencia_meses=240,
        carencia_ate_reforma_meses=180,
    )
    assert result["tempo_especial"]["dias_brutos"] == (
        date(2015, 12, 31) - date(2000, 1, 1)
    ).days + 1


def test_atividade_preponderante_converte_graus_especiais_pelo_art_66():
    result = analisar_aposentadoria_especial(
        [
            _period("2000-01-01", "2010-01-01", 20),
            _period("2011-01-01", "2015-01-01", 25),
        ],
        nascimento="1970-01-01",
        primeira_filiacao="2000-01-01",
        data_base="2026-12-31",
        tempo_contribuicao_dias=9000,
        carencia_meses=240,
        carencia_ate_reforma_meses=0,
    )
    tempo = result["tempo_especial"]
    assert tempo["grau_preponderante"] == 20
    assert tempo["metodo_apuracao"] == "ART66_ATIVIDADE_PREPONDERANTE"
    assert tempo["fatores_aplicados"]["25"] == "0.80"
    expected = int(
        (
            Decimal(tempo["dias_por_grau"]["20"])
            + Decimal(tempo["dias_por_grau"]["25"]) * Decimal("0.80")
        ).quantize(Decimal("1"), rounding="ROUND_HALF_UP")
    )
    assert tempo["dias_equivalentes"] == expected


def test_sobreposicao_de_graus_diferentes_bloqueia_conversao_automatica():
    result = analisar_aposentadoria_especial(
        [
            _period("2000-01-01", "2010-12-31", 20),
            _period("2005-01-01", "2015-12-31", 25),
        ],
        nascimento="1970-01-01",
        primeira_filiacao="2000-01-01",
        data_base="2026-12-31",
        tempo_contribuicao_dias=9000,
        carencia_meses=240,
        carencia_ate_reforma_meses=180,
    )
    assert result["tempo_especial"]["status"] == "PENDENTE_SOBREPOSICAO_GRAUS_DIFERENTES"
    assert result["regra_transicao_art21"]["elegivel"] is None


def test_empate_na_atividade_preponderante_exige_revisao():
    result = analisar_aposentadoria_especial(
        [
            _period("2001-01-01", "2005-12-31", 15),
            _period("2006-01-01", "2010-12-31", 20),
        ],
        nascimento="1970-01-01",
        primeira_filiacao="2000-01-01",
        data_base="2026-12-31",
        tempo_contribuicao_dias=9000,
        carencia_meses=240,
        carencia_ate_reforma_meses=0,
    )
    assert result["tempo_especial"]["status"] == "PENDENTE_EMPATE_ATIVIDADE_PREPONDERANTE"
    assert result["tempo_especial"]["grau_preponderante"] is None


def test_direito_adquirido_exige_tempo_e_carencia_ate_12_11_2019():
    result = analisar_aposentadoria_especial(
        [_period("1990-01-01", "2015-01-01", 25)],
        nascimento="1965-01-01",
        primeira_filiacao="1990-01-01",
        data_base="2026-12-31",
        tempo_contribuicao_dias=12000,
        carencia_meses=300,
        carencia_ate_reforma_meses=180,
    )
    assert result["direito_adquirido"]["elegivel"] is True
    assert result["direito_adquirido"]["status"] == "DIREITO_ADQUIRIDO"


def test_carencia_de_direito_adquirido_e_verificada_no_corte_da_reforma():
    result = analisar_aposentadoria_especial(
        [_period("1980-01-01", "2005-01-01", 25)],
        nascimento="1965-01-01",
        primeira_filiacao="1980-01-01",
        data_base="2026-12-31",
        tempo_contribuicao_dias=12000,
        carencia_meses=300,
        carencia_ate_reforma_meses=179,
        carencia_meses_por_ano={
            "2004": 137, "2005": 143, "2006": 149, "2007": 155,
            "2008": 161, "2009": 167, "2010": 173, "2011": 179,
            "2012": 179, "2013": 179, "2014": 179, "2015": 179,
            "2016": 179, "2017": 179, "2018": 179, "2019": 179
        },
    )
    assert result["direito_adquirido"]["elegivel"] is False
    assert result["direito_adquirido"]["status"] == "CARENCIA_NAO_CUMPRIDA_ATE_REFORMA"
    assert result["direito_adquirido"]["carencia_minima_meses"] == 180


def test_transicao_art21_soma_idade_e_tempo_de_contribuicao_em_dias():
    # Mais de 86 pontos e 25 anos de efetiva exposição, com carência mínima.
    result = analisar_aposentadoria_especial(
        [_period("1995-01-01", "2025-01-01", 25)],
        nascimento="1960-01-01",
        primeira_filiacao="1990-01-01",
        data_base="2026-12-31",
        tempo_contribuicao_dias=8500,
        carencia_meses=300,
        carencia_ate_reforma_meses=0,
    )
    transition = result["regra_transicao_art21"]
    assert transition["pontos"] is not None
    assert Decimal(transition["pontos"]) >= Decimal("86")
    assert transition["elegivel"] is True


def test_filiacao_posterior_usa_leitura_adi_6309_sem_idade_minima_com_ressalva():
    result = analisar_aposentadoria_especial(
        [_period("2020-01-01", "2045-01-01", 25)],
        nascimento="2000-01-01",
        primeira_filiacao="2020-01-01",
        data_base="2045-12-31",
        tempo_contribuicao_dias=9000,
        carencia_meses=300,
    )
    permanent = result["regra_permanente_art19"]
    assert permanent["elegivel"] is True
    assert permanent["status"] == "ELEGIVEL_PRELIMINAR_ADI_6309"
    assert result["adi_6309"]["embargos_pendentes_monitoramento"] is True
    assert result["adi_6309"]["andamento_verificado_em"] == "2026-12-07"
    assert result["adi_6309"]["embargos_sessao_virtual_inicio"] == "2026-12-18"
    assert result["adi_6309"]["embargos_sessao_virtual_fim"] == "2027-02-05"
    assert "portal.stf.jus.br" in result["adi_6309"]["fonte_oficial"]
    assert result["rmi_homologada"] is False


def test_periodo_nao_reconhecido_nao_entra_no_tempo_especial():
    result = analisar_aposentadoria_especial(
        [_period("1990-01-01", "2025-01-01", 25, recognized=False)],
        nascimento="1965-01-01",
        primeira_filiacao="1990-01-01",
        data_base="2026-12-31",
        tempo_contribuicao_dias=12000,
        carencia_meses=300,
        carencia_ate_reforma_meses=200,
    )
    assert result["tempo_especial"]["dias_equivalentes"] == 0
    assert result["tempo_especial"]["dias_pendentes_revisao"] > 0
    assert result["regra_transicao_art21"]["elegivel"] is None


def test_rejeita_periodo_com_grau_invalido():
    with pytest.raises(ValueError, match="Grau"):
        analisar_aposentadoria_especial(
            [{"inicio": "2000-01-01", "fim": "2001-01-01", "grau": 30, "reconhecido": True}],
            nascimento="1970-01-01",
            primeira_filiacao="2000-01-01",
            data_base="2026-12-31",
            tempo_contribuicao_dias=9000,
            carencia_meses=240,
        )


def test_art66_so_converte_se_ninguem_atingiu_o_minimo_individual():
    result = analisar_aposentadoria_especial(
        [
            _period("1990-01-01", "2011-01-01", 20),
            _period("2012-01-01", "2034-01-01", 25),
        ],
        nascimento="1970-01-01",
        primeira_filiacao="1990-01-01",
        data_base="2040-12-31",
        tempo_contribuicao_dias=15000,
        carencia_meses=300,
        carencia_ate_reforma_meses=0,
    )
    tempo = result["tempo_especial"]
    assert tempo["status"] == "APURADO"
    assert tempo["metodo_apuracao"] == "TEMPO_INDIVIDUAL"
    assert tempo["grau_enquadramento"] == 20
    assert tempo["grau_preponderante"] is None
    assert tempo["graus_individuais_qualificados"] == [20]
    assert tempo["dias_equivalentes"] == tempo["dias_por_grau"]["20"]
    assert "25" not in tempo["fatores_aplicados"]


def test_multiplos_graus_individuais_qualificados_nao_escolhe_um_automaticamente():
    result = analisar_aposentadoria_especial(
        [
            _period("1990-01-01", "2006-01-01", 15),
            _period("2007-01-01", "2033-01-01", 25),
        ],
        nascimento="1970-01-01",
        primeira_filiacao="1990-01-01",
        data_base="2040-12-31",
        tempo_contribuicao_dias=15000,
        carencia_meses=300,
        carencia_ate_reforma_meses=180,
    )
    tempo = result["tempo_especial"]
    assert tempo["status"] == "PENDENTE_MULTIPLOS_GRAUS_INDIVIDUALMENTE_QUALIFICADOS"
    assert tempo["grau_enquadramento"] is None
    assert tempo["graus_individuais_qualificados"] == [15, 25]
    assert [item["grau"] for item in tempo["opcoes_individuais"]] == [15, 25]
    assert result["regra_transicao_art21"]["elegivel"] is None
    # O corte do direito adquirido é apurado separadamente: a atividade de 15
    # anos já havia completado o requisito antes da EC 103.
    assert result["direito_adquirido"]["elegivel"] is True


def test_art142_aplica_carencia_progressiva_no_ano_em_que_completou_os_requisitos():
    result = analisar_aposentadoria_especial(
        [_period("1980-01-01", "2005-01-01", 25)],
        nascimento="1965-01-01",
        primeira_filiacao="1980-01-01",
        data_base="2026-12-31",
        tempo_contribuicao_dias=12000,
        carencia_meses=300,
        carencia_ate_reforma_meses=138,
        carencia_meses_por_ano={"2004": 138},
    )
    acquired = result["direito_adquirido"]
    assert acquired["elegivel"] is True
    assert acquired["status"] == "DIREITO_ADQUIRIDO_ART142"
    assert acquired["carencia_minima_meses"] == 138
    assert acquired["carencia_meses"] == 138
    assert acquired["ano_requisitos_cumpridos"] == 2004


def test_art142_nao_presume_carencia_quando_falta_historico_anual():
    result = analisar_aposentadoria_especial(
        [_period("1980-01-01", "2005-01-01", 25)],
        nascimento="1965-01-01",
        primeira_filiacao="1980-01-01",
        data_base="2026-12-31",
        tempo_contribuicao_dias=12000,
        carencia_meses=300,
        carencia_ate_reforma_meses=179,
        carencia_meses_por_ano={
            "2005": 143, "2006": 149, "2007": 155, "2008": 161,
            "2009": 167, "2010": 173, "2011": 179
        },
    )
    assert result["direito_adquirido"]["elegivel"] is None
    assert result["direito_adquirido"]["status"] == "PENDENTE_HISTORICO_CARENCIA_ART142"


def test_art21_nao_nega_carencia_abaixo_de_180_com_registros_pendentes():
    result = analisar_aposentadoria_especial(
        [_period("1990-01-01", "2020-01-01", 25)],
        nascimento="1960-01-01",
        primeira_filiacao="1990-01-01",
        data_base="2026-12-31",
        tempo_contribuicao_dias=14000,
        carencia_meses=150,
        carencia_ate_reforma_meses=0,
        carencia_tem_pendencias=True,
    )
    transition = result["regra_transicao_art21"]
    assert transition["elegivel"] is None
    assert transition["status"] == "PENDENTE_CARENCIA_COM_REGISTROS_NAO_REVISTOS"


def test_art19_nao_nega_carencia_abaixo_de_180_com_registros_pendentes():
    result = analisar_aposentadoria_especial(
        [_period("2020-01-01", "2045-01-01", 25)],
        nascimento="2000-01-01",
        primeira_filiacao="2020-01-01",
        data_base="2045-12-31",
        tempo_contribuicao_dias=9000,
        carencia_meses=150,
        carencia_tem_pendencias=True,
    )
    permanent = result["regra_permanente_art19"]
    assert permanent["elegivel"] is None
    assert permanent["status"] == "PENDENTE_CARENCIA_COM_REGISTROS_NAO_REVISTOS"


def test_art142_nao_nega_direito_com_historico_baixo_se_ha_salarios_pendentes():
    result = analisar_aposentadoria_especial(
        [_period("1980-01-01", "2005-01-01", 25)],
        nascimento="1965-01-01",
        primeira_filiacao="1980-01-01",
        data_base="2026-12-31",
        tempo_contribuicao_dias=12000,
        carencia_meses=150,
        carencia_ate_reforma_meses=150,
        carencia_meses_por_ano={
            "2004": 137, "2005": 143, "2006": 149, "2007": 155,
            "2008": 161, "2009": 167, "2010": 173, "2011": 150,
            "2012": 150, "2013": 150, "2014": 150, "2015": 150,
            "2016": 150, "2017": 150, "2018": 150, "2019": 150,
        },
        carencia_tem_pendencias=True,
    )
    acquired = result["direito_adquirido"]
    assert acquired["elegivel"] is None
    assert acquired["status"] == "PENDENTE_CARENCIA_COM_REGISTROS_NAO_REVISTOS"


def test_periodo_especial_pendente_impede_negativa_quando_tempo_reconhecido_e_insuficiente():
    result = analisar_aposentadoria_especial(
        [
            _period("2010-01-01", "2020-01-01", 25, recognized=True),
            _period("2000-01-01", "2010-01-01", 25, recognized=False),
        ],
        nascimento="1965-01-01",
        primeira_filiacao="1990-01-01",
        data_base="2026-12-31",
        tempo_contribuicao_dias=12000,
        carencia_meses=240,
        carencia_ate_reforma_meses=180,
    )
    assert result["tempo_especial"]["dias_equivalentes"] is not None
    assert result["tempo_especial"]["dias_pendentes_revisao"] > 0
    assert result["direito_adquirido"]["elegivel"] is None
    assert result["direito_adquirido"]["status"] == "PENDENTE_REVISAO_ESPECIAL"
    assert result["regra_transicao_art21"]["elegivel"] is None
    assert result["regra_transicao_art21"]["status"] == "PENDENTE_REVISAO_ESPECIAL"


def test_tempo_minimo_especial_usa_ano_rgps_de_365_dias():
    from datetime import timedelta
    from aposentadoria_especial import _apurar_tempo_especial

    assert DIAS_POR_ANO == Decimal("365")
    inicio = date(2000, 1, 1)
    fim_25_anos = inicio + timedelta(days=25 * 365 - 1)
    apurado = _apurar_tempo_especial(
        [_period(inicio.isoformat(), fim_25_anos.isoformat())],
        fim_25_anos,
    )
    assert apurado["dias_equivalentes"] == 25 * 365
    assert apurado["graus_individuais_qualificados"] == [25]

    fim_um_dia_a_menos = inicio + timedelta(days=25 * 365 - 2)
    insuficiente = _apurar_tempo_especial(
        [_period(inicio.isoformat(), fim_um_dia_a_menos.isoformat())],
        fim_um_dia_a_menos,
    )
    assert insuficiente["dias_equivalentes"] == 25 * 365 - 1
    assert insuficiente["graus_individuais_qualificados"] == []


@pytest.mark.parametrize("invalid_value", [True, -1, 12.5, "12.5", "abc", float("inf")])
def test_especial_rejeita_tempo_total_nao_inteiro_ou_invalido(invalid_value):
    with pytest.raises(ValueError, match="inteiro não negativo"):
        analisar_aposentadoria_especial(
            [],
            nascimento="1960-01-01",
            primeira_filiacao="1980-01-01",
            data_base="2026-12-07",
            tempo_contribuicao_dias=invalid_value,
            carencia_meses=180,
        )


@pytest.mark.parametrize("invalid_value", [True, -1, 180.5, "180.5", "abc"])
def test_especial_rejeita_carencia_nao_inteira_ou_invalida(invalid_value):
    with pytest.raises(ValueError, match="inteiro não negativo"):
        analisar_aposentadoria_especial(
            [],
            nascimento="1960-01-01",
            primeira_filiacao="1980-01-01",
            data_base="2026-12-07",
            tempo_contribuicao_dias=30 * 365,
            carencia_meses=invalid_value,
        )


@pytest.mark.parametrize("invalid_grade", [True, 25.5, "25.5", "vinte e cinco"])
def test_especial_rejeita_grau_fracionario_ou_nao_numerico(invalid_grade):
    with pytest.raises(ValueError, match="Grau de atividade especial"):
        analisar_aposentadoria_especial(
            [{"inicio": "2000-01-01", "fim": "2026-12-07", "grau": invalid_grade, "reconhecido": True}],
            nascimento="1960-01-01",
            primeira_filiacao="1980-01-01",
            data_base="2026-12-07",
            tempo_contribuicao_dias=30 * 365,
            carencia_meses=180,
        )


@pytest.mark.parametrize("invalid_history", [
    {"1991": 12.5},
    {"1991": True},
    {"1991": -1},
    {"1991": "abc"},
])
def test_especial_rejeita_historico_anual_de_carencia_invalido(invalid_history):
    with pytest.raises(ValueError):
        analisar_aposentadoria_especial(
            [],
            nascimento="1960-01-01",
            primeira_filiacao="1980-01-01",
            data_base="2026-12-07",
            tempo_contribuicao_dias=30 * 365,
            carencia_meses=180,
            carencia_meses_por_ano=invalid_history,
        )


def test_especial_exige_booleano_para_pendencias_de_carencia():
    with pytest.raises(ValueError, match="deve ser booleano"):
        analisar_aposentadoria_especial(
            [],
            nascimento="1960-01-01",
            primeira_filiacao="1980-01-01",
            data_base="2026-12-07",
            tempo_contribuicao_dias=30 * 365,
            carencia_meses=180,
            carencia_tem_pendencias="false",
        )


@pytest.mark.parametrize("invalid_grade", [True, 25.5, "25.5", "vinte e cinco"])
def test_especial_rejeita_grau_invalido_em_objeto_periodo(invalid_grade):
    with pytest.raises(ValueError, match="Grau de atividade especial"):
        analisar_aposentadoria_especial(
            [PeriodoEspecial("2000-01-01", "2026-12-07", invalid_grade, True)],
            nascimento="1960-01-01",
            primeira_filiacao="1980-01-01",
            data_base="2026-12-07",
            tempo_contribuicao_dias=30 * 365,
            carencia_meses=180,
        )
