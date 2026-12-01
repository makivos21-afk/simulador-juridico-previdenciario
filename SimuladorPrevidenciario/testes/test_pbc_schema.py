import sqlite3

import pytest

from database import Database


def _create_legacy_database(path):
    with sqlite3.connect(path) as conn:
        conn.execute("""
            CREATE TABLE clientes (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                nome TEXT NOT NULL,
                cpf TEXT NOT NULL UNIQUE,
                data_nascimento TEXT NOT NULL,
                sexo TEXT NOT NULL CHECK (sexo IN ('M', 'F', 'NAO_INFORMADO')),
                der TEXT,
                dib TEXT,
                observacoes TEXT,
                criado_em TEXT NOT NULL,
                atualizado_em TEXT NOT NULL
            )
        """)


def test_migracao_adiciona_campos_pbc_sem_apagar_clientes_antigos(tmp_path):
    path = tmp_path / "legado.sqlite3"
    _create_legacy_database(path)
    with sqlite3.connect(path) as conn:
        conn.execute(
            """INSERT INTO clientes
               (nome, cpf, data_nascimento, sexo, der, dib, observacoes, criado_em, atualizado_em)
               VALUES ('Cliente legado', '52998224725', '1960-01-01', 'M',
                       '2026-12-01', NULL, NULL, '2026-12-01', '2026-12-01')"""
        )

    database = Database(path)
    database.initialize(seed=False)

    client = database.get_client(1)
    assert client["nome"] == "Cliente legado"
    assert client["pbc_marco"] == "DER"
    assert client["pbc_data"] is None


def test_novo_cliente_pode_registrar_marco_dat(tmp_path):
    database = Database(tmp_path / "dat.sqlite3")
    database.initialize(seed=False)
    client_id = database.add_client(
        nome="Cliente DAT",
        cpf="529.982.247-25",
        data_nascimento="1960-01-01",
        sexo="M",
        der="2026-12-01",
        pbc_marco="DAT",
        pbc_data="2026-10-15",
    )
    client = database.get_client(client_id)
    assert client["pbc_marco"] == "DAT"
    assert client["pbc_data"] == "2026-10-15"


def test_marco_direito_adquirido_preenche_data_normativa(tmp_path):
    database = Database(tmp_path / "direito.sqlite3")
    database.initialize(seed=False)
    client_id = database.add_client(
        nome="Cliente EC103",
        cpf="111.444.777-35",
        data_nascimento="1960-01-01",
        sexo="F",
        der="2026-12-01",
        pbc_marco="DIREITO_ADQUIRIDO_EC103",
    )
    client = database.get_client(client_id)
    assert client["pbc_data"] == "2019-11-13"


def test_bloqueia_marco_de_pbc_desconhecido(tmp_path):
    database = Database(tmp_path / "invalid.sqlite3")
    database.initialize(seed=False)
    with pytest.raises(ValueError, match="Marco do PBC inválido"):
        database.add_client(
            nome="Cliente inválido",
            cpf="111.444.777-35",
            data_nascimento="1960-01-01",
            sexo="F",
            pbc_marco="DATA_QUALQUER",
        )
