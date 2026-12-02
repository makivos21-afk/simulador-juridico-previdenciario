from decimal import Decimal

import pytest
from openpyxl import Workbook

from database import Database
from importador_tabua_ibge import (
    EXPECTED_AGES,
    importar_tabua_mortalidade_rgps_xlsx,
)


def _make_workbook(path, *, missing_age=None, duplicate_age=None, header_variant=True):
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "Ambos os sexos"
    sheet["A1"] = "Tábuas completas de mortalidade — Brasil — 2025"
    sheet["A3"] = "Idades Exatas (x)" if header_variant else "Idade"
    sheet["B3"] = (
        "Expectativa de Vida à Idade x (ex)"
        if header_variant else "Expectativa de vida"
    )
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


def test_importa_tabua_unissex_ibge_81_idades_checksum_e_consulta_sem_sexo(tmp_path):
    db = _database(tmp_path)
    path = _make_workbook(tmp_path / "ambos_os_sexos.xlsx")

    result = importar_tabua_mortalidade_rgps_xlsx(db, path, ano_tabu=2025)

    assert result["registros_importados"] == 81
    assert result["periodo_inicio"] == 0
    assert result["periodo_fim"] == 80
    assert len(result["sha256"]) == 64
    assert result["status"] == "COMPLETO_NO_PERIODO_DECLARADO"
    assert db.get_expectativa_sobrevida_rgps(2025, 60) == Decimal("62.0")
    assert db.get_expectativa_sobrevida_rgps(2025, 0) == Decimal("80.0")
    assert db.get_expectativa_sobrevida_rgps(2025, 80) == Decimal("56.0")

    with db.connection() as conn:
        rows = conn.execute(
            "SELECT COUNT(*) FROM tabua_mortalidade_rgps WHERE ano_tabu=2025"
        ).fetchone()[0]
        source = conn.execute(
            """SELECT f.url FROM fontes_dados f
               JOIN conjuntos_referencia c ON c.fonte_id=f.id
               WHERE c.id=?""",
            (result["conjunto_id"],),
        ).fetchone()
    assert rows == 81
    assert source["url"] == result["fonte_url"]
    assert "ambos_os_sexos.xlsx" in source["url"]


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
    path = _make_workbook(
        tmp_path / "ambos_os_sexos.xlsx",
        duplicate_age=60,
    )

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
