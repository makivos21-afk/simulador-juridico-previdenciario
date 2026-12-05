from __future__ import annotations

import pytest
import pymupdf

from gerador_pdf import gerar_relatorio_auditoria_cnis


def _pdf_text(path):
    with pymupdf.open(path) as document:
        return " ".join(" ".join(page.get_text().split()) for page in document)


def test_relatorio_pdf_auditoria_cnis_contem_resumo_detalhes_e_rastreabilidade(tmp_path):
    findings = [{
        "severidade": "BLOQUEIA_PREVIA",
        "codigo": "INDICADOR_CNIS_PREM_FVIN",
        "titulo": "Remuneração posterior ao fim do vínculo",
        "descricao": "A competência está fora do período cadastrado do vínculo.",
        "vinculo_id": 17,
        "remuneracao_id": 29,
        "sequencia_cnis": 4,
        "competencia": "2018-07",
        "indicador": "PREM-FVIN",
        "classe_anexo_v": "CsPendencia",
        "grupo_anexo_v": "VÍNCULOS E REMUNERAÇÕES",
        "pagina_anexo_v": 33,
        "bloqueia_previa": True,
        "bloqueia_ajustes_ec103": False,
        "arquivo_origem": "CNIS original teste.pdf",
        "paginas_origem": [2, 4],
        "trecho_origem": "07/2018 remuneração informada após o desligamento",
        "fundamento": "Portaria DIRBEN/INSS nº 990/2022, Anexo V.",
        "fonte_oficial": "https://portalin.inss.gov.br/assets/anexos/pt990/AnexoV.pdf",
    }]
    before = [dict(item) for item in findings]
    destination = tmp_path / "auditoria-cnis.pdf"

    result = gerar_relatorio_auditoria_cnis(
        findings,
        destination,
        nome_cliente="Cliente de teste",
    )

    assert result == destination
    assert destination.read_bytes().startswith(b"%PDF-")
    output = _pdf_text(destination)
    assert "Relatório de auditoria do CNIS" in output
    assert "Cliente de teste" in output
    assert "Bloqueia prévia automática" in output
    assert "PREM-FVIN" in output
    assert "Remuneração posterior ao fim do vínculo" in output
    assert "CNIS original teste.pdf" in output
    assert "Página do Anexo V" in output
    assert "07/2018 remuneração informada após o desligamento" in output
    assert "Portaria DIRBEN/INSS nº 990/2022" in output
    assert "não altera o cnis" in output.lower()
    assert findings == before


def test_relatorio_pdf_auditoria_cnis_sem_achados_nao_atesta_regularidade(tmp_path):
    destination = tmp_path / "auditoria-vazia.pdf"

    gerar_relatorio_auditoria_cnis([], destination)

    output = _pdf_text(destination)
    assert "TOTAL DE ACHADOS" in output
    assert "Nenhum achado foi catalogado" in output
    assert "não comprova que o CNIS esteja completo ou correto" in output


def test_relatorio_pdf_auditoria_cnis_rejeita_estrutura_invalida(tmp_path):
    destination = tmp_path / "invalido.pdf"

    with pytest.raises(TypeError):
        gerar_relatorio_auditoria_cnis([None], destination)

    assert not destination.exists()
