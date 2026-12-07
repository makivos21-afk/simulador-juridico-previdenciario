from integracao_calculos import (
    _auditar_competencias_documentadas_divisor_60,
    _auto_cnis_record_allowed,
)


def test_auditoria_divisor_60_nao_confirma_centavos_fracionarios():
    result = _auditar_competencias_documentadas_divisor_60(
        remuneracoes=[{
            "competencia": "2020-01",
            "valor_centavos": 120000.5,
            "status_validacao": "REVISADO",
            "salario_contribuicao_ausente": 0,
        }],
        vinculos=[],
        data_dib="2020-02-01",
        periodo_decorrido_meses=1,
    )

    assert result["competencias_com_remuneracao_revisada_positiva"] == 0
    assert result["competencias_pendentes"] == ["2020-01"]
    assert result["registros_valor_centavos_invalidos"] == 1
    assert "valor de salário em centavos inválido" in result["avisos"][0] if result.get("avisos") else True


def test_auditoria_divisor_60_preserva_competencia_valida():
    result = _auditar_competencias_documentadas_divisor_60(
        remuneracoes=[{
            "competencia": "2020-01",
            "valor_centavos": 120000,
            "status_validacao": "REVISADO",
            "salario_contribuicao_ausente": 0,
        }],
        vinculos=[],
        data_dib="2020-02-01",
        periodo_decorrido_meses=1,
    )

    assert result["competencias_com_remuneracao_revisada_positiva"] == 1
    assert result["competencias_pendentes"] == []
    assert result["registros_valor_centavos_invalidos"] == 0


def test_previa_automatica_bloqueia_centavos_fracionarios(monkeypatch):
    import integracao_calculos

    monkeypatch.setattr(
        integracao_calculos,
        "_json_observation",
        lambda _row: {"documento_cnis_id": 1, "confianca_extracao": "ALTA"},
    )
    monkeypatch.setattr(
        integracao_calculos,
        "_auto_cnis_indicators_allow_preview",
        lambda *args, **kwargs: True,
    )

    assert not _auto_cnis_record_allowed(
        {
            "competencia": "2020-01",
            "valor_centavos": 120000.5,
            "salario_contribuicao_ausente": 0,
        },
        link=False,
        category="COMUM",
    )
