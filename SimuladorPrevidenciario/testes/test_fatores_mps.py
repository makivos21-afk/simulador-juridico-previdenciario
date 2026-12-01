from datetime import date
from decimal import Decimal
from io import BytesIO

import pytest
from openpyxl import Workbook

from database import Database
from fatores_mps import (
    MPSFactorError,
    latest_mps_factor_url,
    mps_factor_url_for_reference,
    baixar_planilha_mps_referencia,
    parse_mps_factor_xlsx,
    reference_month_from_filename,
    importar_planilha_mps,
)


def _make_workbook():
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "Índices"
    sheet.append(["Tabela de atualização dos salários de contribuição"])
    sheet.append(["Mês", "Remuneração", "Índice"])
    sheet.append(["jul/94", 582.86, 10.004575])
    sheet.append(["ago/94", 582.86, 9.431159])
    sheet.append(["set/94", 582.86, 8.942873])
    sheet.append(["out/94", 582.86, 8.809851])
    output = BytesIO()
    workbook.save(output)
    workbook.close()
    return output.getvalue()


def test_reference_month_from_mps_filename():
    assert reference_month_from_filename("fatores_de_atualizacao_11_2026_art_33.xlsx") == "2026-11"


def test_latest_url_uses_latest_official_file_not_future_reference():
    html = '''
      <a href="/files/fatores_de_atualizacao_10_2026_art_33.xlsx">Outubro</a>
      <a href="/files/fatores_de_atualizacao_11_2026_art_33.xlsx">Novembro</a>
      <a href="https://example.com/fatores_de_atualizacao_12_2026_art_33.xlsx">Não oficial</a>
    '''
    reference, url = latest_mps_factor_url(html, not_after="2026-11")
    assert reference == "2026-11"
    assert url.endswith("fatores_de_atualizacao_11_2026_art_33.xlsx")
    with pytest.raises(MPSFactorError):
        latest_mps_factor_url(html, not_after="2026-09")


def test_parser_extracts_official_index_column_and_months():
    factors = parse_mps_factor_xlsx(_make_workbook(), reference_month="2026-11")
    assert list(factors) == ["1994-07", "1994-08", "1994-09", "1994-10"]
    assert factors["1994-07"] == Decimal("10.004575")
    assert factors["1994-08"] == Decimal("9.431159")


def test_parser_rejects_reference_when_series_has_gap_or_wrong_start():
    workbook = Workbook()
    sheet = workbook.active
    sheet.append(["Mês", "Fator simplificado"])
    sheet.append(["ago/94", 9.431159])
    sheet.append(["out/94", 8.809851])
    output = BytesIO()
    workbook.save(output)
    workbook.close()
    with pytest.raises(MPSFactorError, match="começa em"):
        parse_mps_factor_xlsx(output.getvalue(), reference_month="2026-11")


def test_parser_rejects_factor_after_reference_month():
    workbook = Workbook()
    sheet = workbook.active
    sheet.append(["Mês", "Fator simplificado"])
    sheet.append(["jul/94", 10.004575])
    sheet.append(["dez/26", 1.001000])
    output = BytesIO()
    workbook.save(output)
    workbook.close()
    with pytest.raises(MPSFactorError, match="posterior"):
        parse_mps_factor_xlsx(output.getvalue(), reference_month="2026-11")


def test_parser_rejeita_lacuna_mensal_apos_inicio_correto():
    workbook = Workbook()
    sheet = workbook.active
    sheet.append(["Mês", "Índice"])
    sheet.append(["jul/94", 10.004575])
    sheet.append(["set/94", 8.942873])
    output = BytesIO()
    workbook.save(output)
    workbook.close()
    with pytest.raises(MPSFactorError, match="lacunas mensais"):
        parse_mps_factor_xlsx(output.getvalue(), reference_month="2026-11")


def test_importacao_grava_fatores_por_mes_de_referencia_e_e_idempotente(tmp_path):
    database = Database(tmp_path / "data" / "simulador.sqlite3")
    database.initialize(seed=False)
    payload = _make_workbook()
    kwargs = {
        "reference_month": "2026-11",
        "source_url": "https://www.gov.br/previdencia/pt-br/assuntos/previdencia-social/arquivos/fatores_de_atualizacao_11_2026_art_33.xlsx",
        "original_filename": "fatores_de_atualizacao_11_2026_art_33.xlsx",
    }

    first = importar_planilha_mps(database, payload, **kwargs)
    assert first["ja_estava_importado"] is False
    assert first["fatores_importados"] == 4

    with database.connection() as conn:
        rows = conn.execute(
            "SELECT competencia, data_referencia, fator_correcao "
            "FROM fatores_correcao_salarios ORDER BY competencia"
        ).fetchall()
    assert len(rows) == 4
    assert rows[0]["competencia"] == "1994-07"
    assert rows[0]["data_referencia"] == "2026-11"
    assert rows[0]["fator_correcao"] == "10.004575"

    second = importar_planilha_mps(database, payload, **kwargs)
    assert second["ja_estava_importado"] is True


def test_localiza_exatamente_a_referencia_solicitada_inclusive_download_endpoint():
    html = '''
      <a href="/files/fatores_de_atualizacao_10_2026_art_33.xlsx/@@download/file">Outubro</a>
      <a href="/files/fatores_de_atualizacao_11_2026_art_33.xlsx">Novembro</a>
    '''
    url = mps_factor_url_for_reference(html, "2026-10")
    assert "fatores_de_atualizacao_10_2026_art_33.xlsx" in url
    assert url.endswith("@@download/file")
    with pytest.raises(MPSFactorError, match="não apresenta"):
        mps_factor_url_for_reference(html, "2026-09")


def test_download_por_referencia_exata_nao_usa_mes_vizinho():
    html = (
        '<a href="/arquivos/fatores_de_atualizacao_11_2026_art_33.xlsx">Novembro</a>'
    )
    calls = []

    def page_fetch(_url):
        return html

    def file_fetch(url):
        calls.append(url)
        return b"PK-workbook"

    url, payload = baixar_planilha_mps_referencia(
        "2026-11", page_fetch=page_fetch, file_fetch=file_fetch
    )
    assert url.endswith("fatores_de_atualizacao_11_2026_art_33.xlsx")
    assert payload == b"PK-workbook"
    assert len(calls) == 1
