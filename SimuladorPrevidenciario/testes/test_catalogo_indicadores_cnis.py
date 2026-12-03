from __future__ import annotations

from catalogo_indicadores_cnis import (
    CATALOGO_COMPLETO,
    CATALOGO_INDICADORES_CNIS,
    extrair_codigo_e_subindicador,
    localizar_ocorrencia_prec_fbr,
)
from auditoria_cnis import interpretar_indicador_cnis, _indicator_tokens


def test_catalogo_prec_fbr_preserva_ocorrencias_distintas_por_subindicador():
    assert len(CATALOGO_INDICADORES_CNIS) == 12
    ids = {item["id"] for item in CATALOGO_INDICADORES_CNIS}
    assert len(ids) == 12
    assert {item["classe"] for item in CATALOGO_INDICADORES_CNIS} == {"CsPendencia"}
    assert {item["codigo"] for item in CATALOGO_INDICADORES_CNIS} == {"PREC-FBR"}
    assert not CATALOGO_COMPLETO


def test_extracao_preserva_subindicador_quando_vem_embutido_no_codigo():
    assert extrair_codigo_e_subindicador(
        "PREC-FBR (FBR-AUT-FACULTCONC)"
    ) == ("PREC-FBR", "FBR-AUT-FACULTCONC")


def test_subindicador_isolado_e_associado_ao_codigo_principal():
    assert extrair_codigo_e_subindicador(
        "FBR-AUT-PENDPROCES"
    ) == ("PREC-FBR", "FBR-AUT-PENDPROCES")


def test_catalogo_nao_substitui_motivo_desconhecido_por_outro():
    assert localizar_ocorrencia_prec_fbr("FBR-AUT-NOVO") is None


def test_interpretacao_distingue_concomitancia_de_pendencia_de_processamento():
    concomitancia = interpretar_indicador_cnis(
        "PREC-FBR (FBR-AUT-FACULTCONC)", "2024-05", "FACULTATIVO"
    )
    processamento = interpretar_indicador_cnis(
        "PREC-FBR (FBR-AUT-PENDPROCES)", "2024-05", "FACULTATIVO"
    )

    assert concomitancia["codigo_oficial"] == "PREC-FBR"
    assert concomitancia["subindicador_oficial"] == "FBR-AUT-FACULTCONC"
    assert "filiação obrigatória" in concomitancia["titulo"].lower()
    assert "data fim" in concomitancia["explicacao"].lower()

    assert processamento["subindicador_oficial"] == "FBR-AUT-PENDPROCES"
    assert "processamento" in processamento["titulo"].lower()
    assert "não consegue obter" in processamento["explicacao"].lower()
    assert concomitancia["ocorrencia_catalogo_id"] != processamento["ocorrencia_catalogo_id"]


def test_prec_fbr_sem_subindicador_continua_com_interpretacao_geral():
    parsed = interpretar_indicador_cnis("PREC-FBR", "2024-05", "FACULTATIVO")
    assert parsed["codigo_oficial"] == "PREC-FBR"
    assert "subindicador_oficial" not in parsed



def test_tokenizacao_mantem_codigo_e_subindicador_na_mesma_ocorrencia():
    raw_tokens = _indicator_tokens({
        "indicador_cnis": "PREC-FBR (FBR-AUT-FACULTCONC)"
    })
    payload_tokens = _indicator_tokens({
        "indicador_cnis": "",
        "observacoes": '{"indicadores":["PREC-FBR","FBR-AUT-FACULTCONC"]}',
    })

    expected = ["PREC-FBR (FBR-AUT-FACULTCONC)"]
    assert raw_tokens == expected
    assert payload_tokens == expected



def test_subindicador_desconhecido_nao_e_associado_por_semelhanca():
    parsed = interpretar_indicador_cnis(
        "PREC-FBR (FBR-AUT-NOVO)", "2024-05", "FACULTATIVO"
    )
    assert parsed["subindicador_oficial"] == "FBR-AUT-NOVO"
    assert parsed["subindicador_catalogado"] is False
    assert parsed["catalogo_ocorrencia_especifica"] is False
    assert "não está reconhecido" in parsed["explicacao"]
    assert "semelhança" in parsed["explicacao"]
