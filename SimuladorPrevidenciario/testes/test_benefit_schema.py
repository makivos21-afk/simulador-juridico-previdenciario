from database import Database, SCHEMA_VERSION


def test_schema_tem_campos_proprios_de_especie_de_beneficio(tmp_path):
    database = Database(tmp_path / "cliente.sqlite3")
    database.initialize(seed=False)

    with database.connection() as conn:
        columns = {row["name"] for row in conn.execute("PRAGMA table_info(vinculos)")}
        version = conn.execute(
            "SELECT valor FROM app_meta WHERE chave='schema_version'"
        ).fetchone()["valor"]

    assert {"especie_beneficio", "situacao_beneficio", "sequencia_cnis", "confianca_extracao"} <= columns
    assert version == str(SCHEMA_VERSION)
    assert SCHEMA_VERSION >= 5


def test_migracao_de_campos_de_beneficio_e_idempotente(tmp_path):
    database = Database(tmp_path / "cliente.sqlite3")
    database.initialize(seed=False)
    database.initialize(seed=False)

    with database.connection() as conn:
        columns = [row["name"] for row in conn.execute("PRAGMA table_info(vinculos)")]

    assert columns.count("especie_beneficio") == 1
    assert columns.count("situacao_beneficio") == 1



def test_schema_registra_aliquota_categoria_e_plano_contributivo(tmp_path):
    database = Database(tmp_path / "cliente.sqlite3")
    database.initialize(seed=False)
    database.initialize(seed=False)

    with database.connection() as conn:
        columns = {row["name"] for row in conn.execute("PRAGMA table_info(remuneracoes)")}
        version = conn.execute(
            "SELECT valor FROM app_meta WHERE chave='schema_version'"
        ).fetchone()["valor"]

    assert {"aliquota_bps", "categoria_contribuicao", "plano_contribuicao"} <= columns
    assert version == str(SCHEMA_VERSION)
    assert SCHEMA_VERSION >= 6



def test_schema_cria_tabela_de_fatores_de_correcao_por_referencia(tmp_path):
    database = Database(tmp_path / "cliente.sqlite3")
    database.initialize(seed=False)

    with database.connection() as conn:
        tables = {
            row["name"] for row in conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table'"
            )
        }
        version = conn.execute(
            "SELECT valor FROM app_meta WHERE chave='schema_version'"
        ).fetchone()["valor"]

    assert "fatores_correcao_salarios" in tables
    assert version == str(SCHEMA_VERSION)
    assert SCHEMA_VERSION >= 7
