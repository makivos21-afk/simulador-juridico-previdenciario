from decimal import Decimal
from urllib.request import Request

import pytest
from openpyxl import Workbook

import importador_tabua_ibge
from database import Database
from importador_tabua_ibge import (
    EXPECTED_AGES,
    IBGE_TABUA_2025_URL,
    baixar_e_importar_tabua_ibge_rgps,
    importar_tabua_mortalidade_rgps_xlsx,
)


def _make_workbook(path, *, missing_age=None, duplicate_age=None):
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "Ambos os sexos"
    sheet["A1"] = "Tábuas completas de mortalidade — Brasil — 2025"
    sheet["A3"] = "Idades Exatas (x)"
    sheet["B3"] = "Expectativa de Vida à Idade x (ex)"
    row_number = 4
    for age in EXPECTED_AGES:
        if age == missing_age:
            continue
        sheet.cell(row_number, 1, age)
        sheet.cell(row_number, 2, float(Decimal("80") - Decimal(age) * Decimal("0.3")))
        row_number += 1
    if duplicate_age is not None:
        sheet.cell(row_number, 1, duplicate_age)
        sheet.cell(
            row_number, 2,
            float(Decimal("80") - Decimal(duplicate_age) * Decimal("0.3")),
        )
    workbook.save(path)
    workbook.close()
    return path


def _database(tmp_path):
    db = Database(tmp_path / "tabua-ibge.sqlite3")
    db.initialize(seed=False)
    return db


class _MockResponse:
    def __init__(self, payload, url=IBGE_TABUA_2025_URL):
        self.payload = payload
        self.url = url
        self.headers = {"Content-Length": str(len(payload))}

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return False

    def geturl(self):
        return self.url

    def read(self, size=-1):
        return self.payload if size < 0 else self.payload[:size]


def test_importacao_manual_registra_fonte_pendente_e_nao_serve_ao_fator(tmp_path):
    db = _database(tmp_path)
    path = _make_workbook(tmp_path / "ambos_os_sexos.xlsx")

    result = importar_tabua_mortalidade_rgps_xlsx(db, path)

    assert result["registros_importados"] == 81
    assert result["status"] == "FONTE_PENDENTE_VERIFICACAO"
    assert result["fonte_verificada"] is False
    assert len(result["sha256"]) == 64
    assert db.get_expectativa_sobrevida_rgps(2025, 60) is None
    with db.connection() as conn:
        dataset = conn.execute(
            "SELECT completo, status FROM conjuntos_referencia WHERE id=?",
            (result["conjunto_id"],),
        ).fetchone()
    assert dataset["completo"] == 0
    assert dataset["status"] == "FONTE_PENDENTE_VERIFICACAO"


def test_download_oficial_importa_81_idades_e_disponibiliza_consulta_sem_sexo(tmp_path, monkeypatch):
    db = _database(tmp_path)
    workbook_path = _make_workbook(tmp_path / "ambos_os_sexos.xlsx")
    payload = workbook_path.read_bytes()
    seen = {}

    def fake_urlopen(request, timeout):
        assert isinstance(request, Request)
        assert request.full_url == IBGE_TABUA_2025_URL
        assert timeout == 5
        seen["called"] = True
        return _MockResponse(payload)

    monkeypatch.setattr(importador_tabua_ibge, "urlopen", fake_urlopen)

    result = baixar_e_importar_tabua_ibge_rgps(db, timeout=5)

    assert seen["called"]
    assert result["registros_importados"] == 81
    assert result["status"] == "COMPLETO_NO_PERIODO_DECLARADO"
    assert result["fonte_verificada"] is True
    assert db.get_expectativa_sobrevida_rgps(2025, 60) == Decimal("62.0")
    assert db.get_expectativa_sobrevida_rgps(2025, 0) == Decimal("80.0")
    assert db.get_expectativa_sobrevida_rgps(2025, 80) == Decimal("56.0")
    with db.connection() as conn:
        count = conn.execute(
            "SELECT COUNT(*) FROM tabua_mortalidade_rgps WHERE ano_tabu=2025"
        ).fetchone()[0]
        source = conn.execute(
            """SELECT f.url FROM fontes_dados f
               JOIN conjuntos_referencia c ON c.fonte_id=f.id
               WHERE c.id=?""",
            (result["conjunto_id"],),
        ).fetchone()
    assert count == 81
    assert source["url"] == IBGE_TABUA_2025_URL


def test_download_recusa_redirecionamento_para_host_nao_oficial(tmp_path, monkeypatch):
    db = _database(tmp_path)
    path = _make_workbook(tmp_path / "ambos_os_sexos.xlsx")
    payload = path.read_bytes()
    monkeypatch.setattr(
        importador_tabua_ibge, "urlopen",
        lambda *_args, **_kwargs: _MockResponse(payload, "https://example.com/tabela.xlsx"),
    )
    with pytest.raises(ValueError, match="redirecionou"):
        baixar_e_importar_tabua_ibge_rgps(db)
    with db.connection() as conn:
        assert conn.execute("SELECT COUNT(*) FROM conjuntos_referencia").fetchone()[0] == 0


def test_download_recusa_resposta_que_nao_e_xlsx(tmp_path, monkeypatch):
    db = _database(tmp_path)
    monkeypatch.setattr(
        importador_tabua_ibge, "urlopen",
        lambda *_args, **_kwargs: _MockResponse(b"<html>not xlsx</html>"),
    )
    with pytest.raises(ValueError, match="não é um arquivo XLSX"):
        baixar_e_importar_tabua_ibge_rgps(db)


def test_recusa_tabu_unissex_com_idade_ausente_sem_gravar_dataset(tmp_path):
    db = _database(tmp_path)
    path = _make_workbook(tmp_path / "ambos_os_sexos.xlsx", missing_age=37)
    with pytest.raises(ValueError, match="idades exatas de 0 a 80"):
        importar_tabua_mortalidade_rgps_xlsx(db, path)
    with db.connection() as conn:
        assert conn.execute("SELECT COUNT(*) FROM tabua_mortalidade_rgps").fetchone()[0] == 0
        assert conn.execute("SELECT COUNT(*) FROM conjuntos_referencia").fetchone()[0] == 0


def test_recusa_idade_duplicada_na_tabu_unissex(tmp_path):
    db = _database(tmp_path)
    path = _make_workbook(tmp_path / "ambos_os_sexos.xlsx", duplicate_age=60)
    with pytest.raises(ValueError, match="Idade duplicada"):
        importar_tabua_mortalidade_rgps_xlsx(db, path)
    with db.connection() as conn:
        assert conn.execute("SELECT COUNT(*) FROM tabua_mortalidade_rgps").fetchone()[0] == 0


def test_recusa_planilha_por_sexo_individual_mesmo_com_idades_completas(tmp_path):
    db = _database(tmp_path)
    path = _make_workbook(tmp_path / "homens.xlsx")
    with pytest.raises(ValueError, match="ambos_os_sexos"):
        importar_tabua_mortalidade_rgps_xlsx(db, path)
    with db.connection() as conn:
        assert conn.execute("SELECT COUNT(*) FROM tabua_mortalidade_rgps").fetchone()[0] == 0
        assert conn.execute("SELECT COUNT(*) FROM conjuntos_referencia").fetchone()[0] == 0


def test_consulta_tabu_unissex_rejeita_ano_e_idade_nao_inteiros_ou_invalidos(tmp_path):
    db = _database(tmp_path)
    with pytest.raises(ValueError, match="Idade deve ser"):
        db.get_expectativa_sobrevida_rgps(2025, 60.5)
    with pytest.raises(ValueError, match="Idade deve ser"):
        db.get_expectativa_sobrevida_rgps(2025, 81)
    with pytest.raises(ValueError, match="Ano da tábua"):
        db.get_expectativa_sobrevida_rgps(2025.5, 60)
