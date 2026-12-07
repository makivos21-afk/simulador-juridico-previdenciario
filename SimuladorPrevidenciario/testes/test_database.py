from __future__ import annotations

import sqlite3

import pytest

from database import Database


def _insert_official_value(db: Database, table: str, competence: str, value) -> None:
    connection = sqlite3.connect(str(db.db_path))
    try:
        connection.execute(
            f"INSERT INTO {table} (competencia, valor_centavos, conjunto_id, fonte_id) "
            "VALUES (?, ?, 1, 1)",
            (competence, value),
        )
        connection.commit()
    finally:
        connection.close()


@pytest.mark.parametrize("table,method,label", [
    ("salario_minimo", "get_salario_minimo", "salário mínimo"),
    ("teto_rgps", "get_teto_rgps", "teto RGPS"),
])
@pytest.mark.parametrize(
    "invalid_value",
    [103900.5, "103900.5", "NaN", "Infinity", "texto inválido"],
)
def test_getters_de_bases_oficiais_rejeitam_centavos_invalidos(
    tmp_path, table, method, label, invalid_value
):
    safe_suffix = str(invalid_value).replace(".", "_").replace("/", "_")
    db = Database(tmp_path / f"{table}-{safe_suffix}.sqlite3")
    db.initialize(seed=False)
    _insert_official_value(db, table, "2020-01", invalid_value)

    with pytest.raises(ValueError, match=label):
        getattr(db, method)("2020-01")


@pytest.mark.parametrize("table,method", [
    ("salario_minimo", "get_salario_minimo"),
    ("teto_rgps", "get_teto_rgps"),
])
def test_getters_de_bases_oficiais_preservam_inteiros_validos(tmp_path, table, method):
    db = Database(tmp_path / f"{table}-valid.sqlite3")
    db.initialize(seed=False)
    _insert_official_value(db, table, "2020-01", 103900)

    assert getattr(db, method)("2020-01") == 103900
    assert getattr(db, method)("2020-02") is None
