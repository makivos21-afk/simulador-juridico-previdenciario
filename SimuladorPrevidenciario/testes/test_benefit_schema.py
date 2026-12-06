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

def test_schema16_inclui_flags_especiais_com_padrao_seguro(tmp_path):
    database = Database(tmp_path / "cliente.sqlite3")
    database.initialize(seed=False)

    with database.connection() as conn:
        columns = {
            row["name"]: row
            for row in conn.execute("PRAGMA table_info(vinculos)")
        }

    assert "especial_conversao_confirmada" in columns
    assert str(columns["especial_conversao_confirmada"]["dflt_value"]).strip("()") == "0"
    assert "especial_reconhecimento_confirmado" in columns
    assert str(columns["especial_reconhecimento_confirmado"]["dflt_value"]).strip("()") == "0"


def test_migracao_aditiva_schema16_preserva_vinculo_e_nao_reconhece_atividade(tmp_path):
    database = Database(tmp_path / "legado-v15.sqlite3")
    database.initialize(seed=False)
    now = Database._now()
    client_id = database.add_client(
        nome="Segurado legado",
        cpf="12345678901",
        data_nascimento="1960-01-01",
        sexo="M",
        der="2026-12-01",
    )

    with database.connection() as conn:
        conn.execute("ALTER TABLE vinculos DROP COLUMN especial_reconhecimento_confirmado")
        conn.execute("ALTER TABLE remuneracoes DROP COLUMN carencia_confirmada")
        conn.execute(
            "UPDATE app_meta SET valor='15' WHERE chave='schema_version'"
        )
        cursor = conn.execute(
            """INSERT INTO vinculos
               (cliente_id, categoria, data_inicio, data_fim,
                especial_conversao_confirmada, incluir_calculo, status_revisao,
                criado_em, atualizado_em)
               VALUES (?, 'ESPECIAL', '2000-01-01', '2000-12-31', 1, 1,
                       'REVISADO', ?, ?)""",
            (client_id, now, now),
        )
        link_id = int(cursor.lastrowid)

    database.initialize(seed=False)

    with database.connection() as conn:
        row = conn.execute(
            """SELECT especial_conversao_confirmada, especial_reconhecimento_confirmado
               FROM vinculos WHERE id=?""",
            (link_id,),
        ).fetchone()
        version = conn.execute(
            "SELECT valor FROM app_meta WHERE chave='schema_version'"
        ).fetchone()["valor"]

    assert row["especial_conversao_confirmada"] == 1
    assert row["especial_reconhecimento_confirmado"] == 0
    assert version == "17"
    with database.connection() as conn:
        new_columns = {row["name"] for row in conn.execute("PRAGMA table_info(remuneracoes)")}
    assert "carencia_confirmada" in new_columns



def test_schema17_inclui_confirmacao_especifica_de_carencia_com_padrao_seguro(tmp_path):
    database = Database(tmp_path / "carencia.sqlite3")
    database.initialize(seed=False)

    with database.connection() as conn:
        columns = {
            row["name"]: row
            for row in conn.execute("PRAGMA table_info(remuneracoes)")
        }

    assert "carencia_confirmada" in columns
    assert str(columns["carencia_confirmada"]["dflt_value"]).strip("()") == "0"
    assert SCHEMA_VERSION == 17


def test_migracao_schema16_para17_preserva_remuneracoes_e_deixa_carencia_pendente(tmp_path):
    database = Database(tmp_path / "legado-v16.sqlite3")
    database.initialize(seed=False)
    now = Database._now()
    client_id = database.add_client(
        nome="Segurado legado",
        cpf="12345678901",
        data_nascimento="1960-01-01",
        sexo="M",
        der="2026-12-01",
    )
    with database.connection() as conn:
        conn.execute("ALTER TABLE remuneracoes DROP COLUMN carencia_confirmada")
        conn.execute("UPDATE app_meta SET valor='16' WHERE chave='schema_version'")
        cursor = conn.execute(
            """INSERT INTO remuneracoes
               (cliente_id, competencia, valor_centavos, status_validacao,
                criado_em, atualizado_em)
               VALUES (?, '1995-01', 150000, 'REVISADO', ?, ?)""",
            (client_id, now, now),
        )
        salary_id = int(cursor.lastrowid)

    database.initialize(seed=False)

    with database.connection() as conn:
        row = conn.execute(
            "SELECT valor_centavos, status_validacao, carencia_confirmada FROM remuneracoes WHERE id=?",
            (salary_id,),
        ).fetchone()
        version = conn.execute(
            "SELECT valor FROM app_meta WHERE chave='schema_version'"
        ).fetchone()["valor"]

    assert row["valor_centavos"] == 150000
    assert row["status_validacao"] == "REVISADO"
    assert row["carencia_confirmada"] == 0
    assert version == "17"
