from datetime import date
import hashlib
import json
import zipfile

import pytest

from bases_oficiais import (
    build_ceiling_series,
    ensure_contiguous,
    months_between,
    parse_bcb_minimum_wage,
    parse_sidra_series,
)


def test_months_between_cobre_meses_inclusive():
    assert months_between("2026-10", "2026-12") == ["2026-10", "2026-11", "2026-12"]


def test_sidra_parser_usa_codigo_do_periodo_e_valor_decimal():
    payload = [
        {"D1N": "Brasil", "D2N": "Variável", "D3N": "Mês", "V": "Valor"},
        {"D1C": "1", "D2C": "2289", "D3C": "202610", "V": "8000.12"},
        {"D1C": "1", "D2C": "2289", "D3C": "202609", "V": "7990.10"},
    ]
    values = parse_sidra_series(payload)
    assert values["2026-10"].as_tuple().exponent == -2
    assert list(values) == ["2026-09", "2026-10"]


def test_sidra_rejeita_competencia_duplicada():
    payload = [
        {"D1N": "Brasil", "V": "Valor"},
        {"D3C": "202610", "V": "8000.12"},
        {"D3C": "202610", "V": "8000.12"},
    ]
    with pytest.raises(ValueError, match="duplicada"):
        parse_sidra_series(payload)


def test_bcb_parser_converte_valor_brasileiro_em_centavos():
    payload = [
        {"data": "01/10/2026", "valor": "1.621,00"},
        {"data": "01/11/2026", "valor": "1.621,00"},
    ]
    assert parse_bcb_minimum_wage(payload) == {"2026-10": 162100, "2026-11": 162100}


def test_ensure_contiguous_aponta_lacuna():
    with pytest.raises(ValueError, match="lacunas mensais"):
        ensure_contiguous({"2026-01": 1, "2026-03": 3}, "2026-01", "teste")


def test_teto_gera_serie_continua_e_conserva_mudancas_intranuais():
    values = build_ceiling_series("2026-11")
    assert len(values) == len(months_between("1994-07", "2026-11"))
    assert values["1994-07"] == 58286
    assert values["1995-05"] == 83266
    assert values["2006-08"] == 280182
    assert values["2011-02"] == 368966
    assert values["2011-03"] == 369174
    assert values["2018-01"] == 564580
    assert values["2025-12"] == 815741
    assert values["2026-11"] == 847555


def test_teto_rejeita_fim_sem_cobertura():
    with pytest.raises(ValueError, match="não está documentado"):
        build_ceiling_series("2027-01")
