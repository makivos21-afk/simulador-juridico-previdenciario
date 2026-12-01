from dados_historicos_oficiais import (
    MINIMO_EVENTOS,
    TETO_EVENTOS,
    expandir_eventos_mensais,
)
from database import Database


def test_serie_teto_tem_todas_as_competencias_de_julho_1994_a_dezembro_2026():
    rows = expandir_eventos_mensais(TETO_EVENTOS, "1994-07", "2026-12")
    assert len(rows) == 390
    indexed = {row["competencia"]: row for row in rows}
    assert indexed["1994-07"]["valor_centavos"] == 58286
    assert indexed["2004-02"]["valor_centavos"] == 240000
    assert indexed["2004-05"]["valor_centavos"] == 250872
    assert indexed["2006-08"]["valor_centavos"] == 280182
    assert indexed["2011-03"]["valor_centavos"] == 369174
    assert indexed["2017-12"]["valor_centavos"] == 553131
    assert indexed["2018-01"]["valor_centavos"] == 564580
    assert indexed["2026-12"]["valor_centavos"] == 847555


def test_serie_salario_minimo_cobre_intervalo_pos_ec103_sem_lacunas():
    rows = expandir_eventos_mensais(MINIMO_EVENTOS, "2019-11", "2026-12")
    assert len(rows) == 86
    indexed = {row["competencia"]: row for row in rows}
    assert indexed["2019-11"]["valor_centavos"] == 99800
    assert indexed["2020-01"]["valor_centavos"] == 103900
    assert indexed["2020-02"]["valor_centavos"] == 104500
    assert indexed["2021-01"]["valor_centavos"] == 110000
    assert indexed["2023-04"]["valor_centavos"] == 130200
    assert indexed["2023-05"]["valor_centavos"] == 132000
    assert indexed["2024-01"]["valor_centavos"] == 141200
    assert indexed["2025-01"]["valor_centavos"] == 151800
    assert indexed["2026-12"]["valor_centavos"] == 162100


def test_expansao_rejeita_ausencia_de_evento_no_inicio_e_eventos_duplicados():
    import pytest

    with pytest.raises(ValueError, match="Não existe evento"):
        expandir_eventos_mensais(
            (("2020-02", 100000, "FONTE", "Norma"),),
            "2020-01",
            "2020-03",
        )
    with pytest.raises(ValueError, match="duas vigências"):
        expandir_eventos_mensais(
            (
                ("2020-01", 100000, "FONTE", "Norma A"),
                ("2020-01", 110000, "FONTE", "Norma B"),
            ),
            "2020-01",
            "2020-03",
        )


def test_database_semeia_series_historicas_completas_e_atualiza_amostras(tmp_path):
    database = Database(tmp_path / "historico.sqlite3")
    database.initialize(seed=True)

    with database.connection() as conn:
        teto_count = conn.execute(
            "SELECT COUNT(*) FROM teto_rgps WHERE competencia BETWEEN '1994-07' AND '2026-12'"
        ).fetchone()[0]
        minimum_count = conn.execute(
            "SELECT COUNT(*) FROM salario_minimo WHERE competencia BETWEEN '2019-11' AND '2026-12'"
        ).fetchone()[0]
        values = {
            "teto_1994_07": conn.execute(
                "SELECT valor_centavos FROM teto_rgps WHERE competencia='1994-07'"
            ).fetchone()[0],
            "teto_2026_12": conn.execute(
                "SELECT valor_centavos FROM teto_rgps WHERE competencia='2026-12'"
            ).fetchone()[0],
            "min_2020_01": conn.execute(
                "SELECT valor_centavos FROM salario_minimo WHERE competencia='2020-01'"
            ).fetchone()[0],
            "min_2020_02": conn.execute(
                "SELECT valor_centavos FROM salario_minimo WHERE competencia='2020-02'"
            ).fetchone()[0],
            "min_2023_04": conn.execute(
                "SELECT valor_centavos FROM salario_minimo WHERE competencia='2023-04'"
            ).fetchone()[0],
            "min_2023_05": conn.execute(
                "SELECT valor_centavos FROM salario_minimo WHERE competencia='2023-05'"
            ).fetchone()[0],
            "min_2026_12": conn.execute(
                "SELECT valor_centavos FROM salario_minimo WHERE competencia='2026-12'"
            ).fetchone()[0],
        }
        complete_sets = conn.execute(
            """SELECT COUNT(*) FROM conjuntos_referencia
               WHERE tipo IN ('TETO_RGPS', 'SALARIO_MINIMO')
                 AND status='COMPLETO_NO_PERIODO_DECLARADO'"""
        ).fetchone()[0]
        old_samples = conn.execute(
            """SELECT COUNT(*) FROM conjuntos_referencia
               WHERE codigo IN ('TETO_RGPS', 'SALARIO_MINIMO_BR')
                 AND status='SUBSTITUIDO_POR_SERIE_MENSAL_HISTORICA'"""
        ).fetchone()[0]

    assert teto_count == 390
    assert minimum_count == 86
    assert values == {
        "teto_1994_07": 58286,
        "teto_2026_12": 847555,
        "min_2020_01": 103900,
        "min_2020_02": 104500,
        "min_2023_04": 130200,
        "min_2023_05": 132000,
        "min_2026_12": 162100,
    }
    assert complete_sets >= 10
    assert old_samples == 2


def test_semeadura_historica_e_idempotente(tmp_path):
    database = Database(tmp_path / "historico_idempotente.sqlite3")
    database.initialize(seed=True)
    with database.connection() as conn:
        initial_teto_sets = conn.execute(
            "SELECT COUNT(*) FROM conjuntos_referencia WHERE codigo LIKE 'TETO_RGPS_%'"
        ).fetchone()[0]
        initial_min_sets = conn.execute(
            "SELECT COUNT(*) FROM conjuntos_referencia WHERE codigo LIKE 'SALARIO_MINIMO_%'"
        ).fetchone()[0]

    database.initialize(seed=True)

    with database.connection() as conn:
        assert conn.execute(
            "SELECT COUNT(*) FROM teto_rgps WHERE competencia BETWEEN '1994-07' AND '2026-12'"
        ).fetchone()[0] == 390
        assert conn.execute(
            "SELECT COUNT(*) FROM salario_minimo WHERE competencia BETWEEN '2019-11' AND '2026-12'"
        ).fetchone()[0] == 86
        assert conn.execute(
            "SELECT COUNT(*) FROM conjuntos_referencia WHERE codigo LIKE 'TETO_RGPS_%'"
        ).fetchone()[0] == initial_teto_sets
        assert conn.execute(
            "SELECT COUNT(*) FROM conjuntos_referencia WHERE codigo LIKE 'SALARIO_MINIMO_%'"
        ).fetchone()[0] == initial_min_sets
