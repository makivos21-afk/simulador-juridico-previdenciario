from datetime import date
from decimal import Decimal
from io import BytesIO

import pytest
from openpyxl import Workbook

from fatores_mps import (
    MPSFactorError,
    latest_mps_factor_url,
    parse_mps_factor_xlsx,
    reference_month_from_filename,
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
