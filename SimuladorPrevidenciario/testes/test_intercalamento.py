from integracao_calculos import (
    resumir_periodos_nao_urbanos,
    triagem_beneficios_incapacidade,
)


def _benefit(species="31", start="2018-01-01", end="2019-12-31", **overrides):
    row = {
        "id": 90,
        "categoria": "BENEFICIO",
        "especie_beneficio": species,
        "situacao_beneficio": "CESSADO",
        "data_inicio": start,
        "data_fim": end,
        "incluir_calculo": 1,
        "status_revisao": "REVISADO",
        "tipo_filiado": None,
    }
    row.update(overrides)
    return row


def _employment(start, end, **overrides):
    row = {
        "id": 1,
        "categoria": "COMUM",
        "tipo_filiado": "EMPREGADO",
        "data_inicio": start,
        "data_fim": end,
        "incluir_calculo": 1,
        "status_revisao": "REVISADO",
    }
    row.update(overrides)
    return row


def test_identifica_candidato_intercalado_sem_reconhecer_automaticamente():
    rows = [
        _employment("2010-01-01", "2017-12-31"),
        _benefit("31"),
        _employment("2020-01-01", "2024-12-31"),
    ]
    finding = triagem_beneficios_incapacidade(rows, "2026-12-01")[0]
    assert finding["status_triagem"] == "CANDIDATO_A_INTERCALAMENTO"
    assert finding["candidato_tempo_contribuicao"] is True
    assert finding["candidato_carencia_tema_1125"] is True
    assert finding["reconhecimento_automatico"] is False


def test_facultativo_isolado_nao_e_tratado_como_atividade_laborativa():
    rows = [
        _benefit("31"),
        _employment("2020-01-01", "2024-12-31", tipo_filiado="FACULTATIVO"),
    ]
    finding = triagem_beneficios_incapacidade(rows, "2026-12-01")[0]
    assert finding["status_triagem"] == "SEM_ATIVIDADE_LABORATIVA_IDENTIFICADA"
    assert finding["candidato_carencia_tema_1125"] is False


def test_periodo_concomitante_exige_analise_e_nao_vira_intercalamento():
    rows = [
        _employment("2017-01-01", "2020-12-31"),
        _benefit("91"),
    ]
    finding = triagem_beneficios_incapacidade(rows, "2026-12-01")[0]
    assert finding["status_triagem"] == "CONCOMITANCIA_REQUER_ANALISE"
    assert finding["periodo_concomitante"] is True
    assert finding["reconhecimento_automatico"] is False


def test_especie_32_tem_triagem_de_tempo_mas_nao_carencia_tema_1125():
    rows = [
        _employment("2010-01-01", "2017-12-31"),
        _benefit("32"),
        _employment("2020-01-01", "2024-12-31"),
    ]
    finding = triagem_beneficios_incapacidade(rows, "2026-12-01")[0]
    assert finding["candidato_tempo_contribuicao"] is True
    assert finding["candidato_carencia_tema_1125"] is False


def test_beneficio_pendente_nao_gera_candidato():
    rows = [
        _employment("2010-01-01", "2017-12-31"),
        _benefit("31", status_revisao="PENDENTE_CONFERENCIA"),
        _employment("2020-01-01", "2024-12-31"),
    ]
    finding = triagem_beneficios_incapacidade(rows, "2026-12-01")[0]
    assert finding["status_triagem"] == "PENDENTE_REVISAO"
    assert finding["candidato_tempo_contribuicao"] is False


def test_lista_periodos_especiais_e_sinalizadores_sem_soma_automatica():
    rows = [
        {
            "id": 1, "categoria": "ESPECIAL", "especial_grau": 25,
            "data_inicio": "2010-01-01", "data_fim": "2015-12-31",
            "status_revisao": "REVISADO", "incluir_calculo": 1,
            "rural": 0, "magisterio": 1, "pcd": 0,
        },
        {
            "id": 2, "categoria": "RURAL", "especial_grau": None,
            "data_inicio": "1990-01-01", "data_fim": "1999-12-31",
            "status_revisao": "REVISADO", "incluir_calculo": 1,
            "rural": 1, "magisterio": 0, "pcd": 1,
        },
    ]
    result = resumir_periodos_nao_urbanos(rows)
    assert len(result) == 2
    assert result[0]["classificacoes"] == ["ESPECIAL", "MAGISTERIO"]
    assert result[1]["classificacoes"] == ["RURAL", "PCD"]



def test_especie_ja_importada_no_json_antigo_pode_ser_revisada():
    import json

    rows = [
        _employment("2010-01-01", "2017-12-31"),
        {
            **_benefit(None),
            "especie_beneficio": None,
            "observacoes": json.dumps({"especie_beneficio": "31 - AUXILIO DOENCA"}),
        },
        _employment("2020-01-01", "2024-12-31"),
    ]
    finding = triagem_beneficios_incapacidade(rows, "2026-12-01")[0]
    assert finding["especie"] == "31"
    assert finding["candidato_carencia_tema_1125"] is True


def _facultative(start, end, **overrides):
    return _employment(
        start, end, tipo_filiado="FACULTATIVO",
        categoria="RECOLHIMENTO", **overrides
    )


def test_facultativo_concomitante_ao_beneficio_fica_destacado_sem_contagem():
    rows = [
        _benefit("31"),
        _facultative("2018-06-01", "2019-02-28"),
    ]
    finding = triagem_beneficios_incapacidade(rows, "2026-12-01")[0]
    assert finding["status_triagem"] == "CONTRIBUICAO_FACULTATIVA_CONCOMITANTE_REQUER_ANALISE"
    assert finding["facultativo_concomitante"] is True
    assert len(finding["vinculos_facultativos_concomitantes"]) == 1
    assert finding["candidato_tempo_contribuicao"] is False
    assert finding["candidato_carencia_tema_1125"] is False
    assert finding["reconhecimento_automatico"] is False
    assert "não foi tratado como atividade laborativa" in finding["observacao"]


def test_facultativo_concomitante_nao_apaga_intercalamento_com_atividade_real():
    rows = [
        _employment("2010-01-01", "2017-12-31"),
        _benefit("91"),
        _employment("2020-01-01", "2024-12-31"),
        _facultative("2018-06-01", "2018-12-31"),
    ]
    finding = triagem_beneficios_incapacidade(rows, "2026-12-01")[0]
    assert finding["status_triagem"] == "CANDIDATO_A_INTERCALAMENTO"
    assert finding["facultativo_concomitante"] is True
    assert finding["candidato_tempo_contribuicao"] is True
    assert finding["candidato_carencia_tema_1125"] is True
    assert finding["carencia_requer_conferencia_data_requerimento"] is True


def test_especies_31_e_91_sao_apenas_candidatas_a_carencia_tema_1125():
    for species in ("31", "91"):
        rows = [
            _employment("2010-01-01", "2017-12-31"),
            _benefit(species),
            _employment("2020-01-01", "2024-12-31"),
        ]
        finding = triagem_beneficios_incapacidade(rows, "2026-12-01")[0]
        assert finding["candidato_carencia_tema_1125"] is True


def test_especie_92_tem_candidato_a_tempo_mas_nao_e_rotulada_tema_1125():
    rows = [
        _employment("2010-01-01", "2017-12-31"),
        _benefit("92"),
        _employment("2020-01-01", "2024-12-31"),
    ]
    finding = triagem_beneficios_incapacidade(rows, "2026-12-01")[0]
    assert finding["candidato_tempo_contribuicao"] is True
    assert finding["candidato_carencia_tema_1125"] is False


def test_facultativo_pendente_ou_excluido_nao_e_sinalizado_como_concomitante():
    rows = [
        _benefit("31"),
        _facultative("2018-06-01", "2019-02-28", status_revisao="PENDENTE_CONFERENCIA"),
        _facultative("2018-03-01", "2018-04-30", incluir_calculo=0),
    ]
    finding = triagem_beneficios_incapacidade(rows, "2026-12-01")[0]
    assert finding["facultativo_concomitante"] is False
    assert finding["vinculos_facultativos_concomitantes"] == []
    assert finding["candidato_tempo_contribuicao"] is False
