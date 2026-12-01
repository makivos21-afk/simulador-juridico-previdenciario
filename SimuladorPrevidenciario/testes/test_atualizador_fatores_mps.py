from contextlib import contextmanager
from datetime import datetime
from decimal import Decimal
from io import BytesIO
import sqlite3

import pytest
from openpyxl import Workbook

from atualizador_fatores_mps import (
    importar_fatores_mps,
    listar_planilhas_mps,
    parsear_planilha_fatores,
)


def _xlsx(rows, headers=("Competência", "Fator de atualização")):
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "Fatores"
    sheet.append(list(headers))
    for row in rows:
        sheet.append(list(row))
    buffer = BytesIO()
    workbook.save(buffer)
    return buffer.getvalue()


def _full_mps_rows(reference, first_factor=1.234567):
    """Gera uma série sintética até o mês anterior à referência."""
    year, month = map(int, reference.split("-"))
    month -= 1
    if month == 0:
        year -= 1
        month = 12
    end = year * 12 + month - 1
    start = 1994 * 12 + 6
    rows = []
    for ordinal in range(start, end + 1):
        y, month_zero_based = divmod(ordinal, 12)
        month_number = month_zero_based + 1
        factor = first_factor if ordinal == start else 1.0 + (ordinal - start) / 10000
        rows.append((f"{month_number:02d}/{y:04d}", factor))
    return rows


class _Database:
    def __init__(self, path):
        self.path = path
        with sqlite3.connect(path) as conn:
            conn.executescript("""
                CREATE TABLE fontes_dados (
                    id INTEGER PRIMARY KEY AUTOINCREMENT, codigo TEXT UNIQUE,
                    orgao TEXT, titulo TEXT, url TEXT, data_publicacao TEXT,
                    data_consulta TEXT, oficial INTEGER, observacoes TEXT
                );
                CREATE TABLE conjuntos_referencia (
                    id INTEGER PRIMARY KEY AUTOINCREMENT, codigo TEXT, versao TEXT,
                    descricao TEXT, tipo TEXT, periodo_inicio TEXT, periodo_fim TEXT,
                    completo INTEGER, status TEXT, fonte_id INTEGER, importado_em TEXT,
                    checksum TEXT, observacoes TEXT, UNIQUE(codigo, versao)
                );
                CREATE TABLE fatores_correcao_salarios (
                    id INTEGER PRIMARY KEY AUTOINCREMENT, competencia TEXT,
                    data_referencia TEXT, fator_correcao TEXT, conjunto_id INTEGER,
                    fonte_id INTEGER, observacoes TEXT, UNIQUE(competencia, data_referencia)
                );
            """)

    @contextmanager
    def connection(self):
        conn = sqlite3.connect(self.path)
        conn.row_factory = sqlite3.Row
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()


def test_parseia_planilha_com_cabecalho_portugues_e_competencia_mm_aaaa():
    data = _xlsx([("07/1994", 1.234567), ("08/1994", 1.220001), ("09/1994", 1.210009)])
    parsed = parsear_planilha_fatores(data)
    assert parsed == [
        {"competencia": "1994-07", "fator_correcao": Decimal("1.234567")},
        {"competencia": "1994-08", "fator_correcao": Decimal("1.220001")},
        {"competencia": "1994-09", "fator_correcao": Decimal("1.210009")},
    ]


def test_parseia_competencia_em_data_excel_e_cabecalho_com_indice():
    data = _xlsx(
        [(datetime(1994, 7, 1), 1.2345), (datetime(1994, 8, 1), 1.2200)],
        headers=("Mês/Ano", "Índice de atualização"),
    )
    assert [r["competencia"] for r in parsear_planilha_fatores(data)] == ["1994-07", "1994-08"]


def test_fallback_sem_cabecalho_e_conservador():
    workbook = Workbook()
    sheet = workbook.active
    sheet.append(["Jul/1994", 1.2345])
    sheet.append(["Ago/1994", 1.2200])
    buffer = BytesIO()
    workbook.save(buffer)
    assert [r["competencia"] for r in parsear_planilha_fatores(buffer.getvalue())] == ["1994-07", "1994-08"]


def test_rejeita_planilha_sem_colunas_identificaveis():
    workbook = Workbook()
    workbook.active.append(["Texto", "Valor"])
    workbook.active.append(["sem competência", "sem fator"])
    buffer = BytesIO()
    workbook.save(buffer)
    with pytest.raises(ValueError, match="Não foi possível identificar"):
        parsear_planilha_fatores(buffer.getvalue())


def test_rejeita_fatores_divergentes_para_mes_repetido():
    data = _xlsx([("07/1994", 1.2345), ("07/1994", 1.2346)])
    with pytest.raises(ValueError, match="fatores divergentes"):
        parsear_planilha_fatores(data)


def test_encontra_links_mps_por_mes_e_rejeita_dominio_externo():
    html = '''
      <a href="/previdencia/arquivos/fatores_de_atualizacao_11_2026_art_33.xlsx">Novembro</a>
      <a href="https://www.gov.br/previdencia/arquivos/fatores_de_atualizacao_10_2026_art_33.xlsx">Outubro</a>
      <a href="https://example.com/fatores_de_atualizacao_12_2026_art_33.xlsx">Externo</a>
    '''
    found = listar_planilhas_mps(html)
    assert list(found) == ["2026-10", "2026-11"]
    assert found["2026-11"].startswith("https://www.gov.br/")


def test_importa_fatores_no_sqlite_com_checksum_e_origem(tmp_path):
    db = _Database(tmp_path / "mps.sqlite3")
    data = _xlsx(_full_mps_rows("2026-11"))
    result = importar_fatores_mps(
        db, "2026-11",
        url_fonte="https://www.gov.br/previdencia/fatores_de_atualizacao_11_2026_art_33.xlsx",
        arquivo_xlsx=data,
    )
    assert result["registros_importados"] == 388
    assert result["periodo_inicio"] == "1994-07"
    assert result["periodo_fim"] == "2026-10"
    assert len(result["sha256"]) == 64
    with db.connection() as conn:
        row = conn.execute(
            "SELECT fator_correcao FROM fatores_correcao_salarios "
            "WHERE competencia='1994-07' AND data_referencia='2026-11'"
        ).fetchone()
        source = conn.execute("SELECT url, oficial FROM fontes_dados").fetchone()
    assert row["fator_correcao"] == "1.234567"
    assert source["oficial"] == 1
    assert "gov.br" in source["url"]


def test_nao_sobrescreve_fatores_existentes_sem_confirmacao(tmp_path):
    db = _Database(tmp_path / "mps-guard.sqlite3")
    data = _xlsx(_full_mps_rows("2026-11"))
    args = dict(
        database=db, data_referencia="2026-11",
        url_fonte="https://www.gov.br/previdencia/fatores_de_atualizacao_11_2026_art_33.xlsx",
        arquivo_xlsx=data,
    )
    importar_fatores_mps(**args)
    with pytest.raises(ValueError, match="substituição exige confirmação"):
        importar_fatores_mps(**args)


def test_rejeita_lacuna_na_serie_e_nao_persiste_nada(tmp_path):
    db = _Database(tmp_path / "mps-gap.sqlite3")
    rows = _full_mps_rows("2026-11")
    rows.pop(1)  # lacuna interna, mantendo o último mês exigido
    data = _xlsx(rows)
    with pytest.raises(ValueError, match="tem lacunas"):
        importar_fatores_mps(
            db, "2026-11",
            url_fonte="https://www.gov.br/previdencia/fatores_de_atualizacao_11_2026_art_33.xlsx",
            arquivo_xlsx=data,
        )
    with db.connection() as conn:
        assert conn.execute("SELECT COUNT(*) FROM fatores_correcao_salarios").fetchone()[0] == 0
        assert conn.execute("SELECT COUNT(*) FROM conjuntos_referencia").fetchone()[0] == 0


def test_substituicao_remove_registros_antigos_que_nao_existam_na_nova_planilha(tmp_path):
    db = _Database(tmp_path / "mps-replace.sqlite3")
    url = "https://www.gov.br/previdencia/fatores_de_atualizacao_11_2026_art_33.xlsx"
    first = _xlsx(_full_mps_rows("2026-11"))
    second = _xlsx(_full_mps_rows("2026-11", first_factor=1.300000))
    importar_fatores_mps(db, "2026-11", url_fonte=url, arquivo_xlsx=first)
    result = importar_fatores_mps(db, "2026-11", url_fonte=url, arquivo_xlsx=second, substituir=True)
    with db.connection() as conn:
        count = conn.execute(
            "SELECT COUNT(*) FROM fatores_correcao_salarios WHERE data_referencia='2026-11'"
        ).fetchone()[0]
        factor = conn.execute(
            "SELECT fator_correcao FROM fatores_correcao_salarios "
            "WHERE data_referencia='2026-11' AND competencia='1994-07'"
        ).fetchone()[0]
    assert count == 388
    assert factor == "1.3"

def test_rejeita_arquivo_continuo_mas_com_fim_anterior_ao_mes_exigido(tmp_path):
    db = _Database(tmp_path / "mps-tail.sqlite3")
    data = _xlsx(_full_mps_rows("2026-11")[:-1])
    with pytest.raises(ValueError, match="mês imediatamente anterior"):
        importar_fatores_mps(
            db, "2026-11",
            url_fonte="https://www.gov.br/previdencia/fatores_de_atualizacao_11_2026_art_33.xlsx",
            arquivo_xlsx=data,
        )
    with db.connection() as conn:
        assert conn.execute("SELECT COUNT(*) FROM fatores_correcao_salarios").fetchone()[0] == 0


def test_rejeita_planilha_de_mes_diferente_da_referencia_solicitada(tmp_path):
    db = _Database(tmp_path / "mps-wrong-reference.sqlite3")
    data = _xlsx(_full_mps_rows("2026-11"))
    with pytest.raises(ValueError, match="URL é da referência 2026-10"):
        importar_fatores_mps(
            db, "2026-11",
            url_fonte="https://www.gov.br/previdencia/fatores_de_atualizacao_10_2026_art_33.xlsx",
            arquivo_xlsx=data,
        )
    with db.connection() as conn:
        assert conn.execute("SELECT COUNT(*) FROM fatores_correcao_salarios").fetchone()[0] == 0

