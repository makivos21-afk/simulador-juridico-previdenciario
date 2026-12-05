from __future__ import annotations

import json
import sqlite3

import pytest

from database import Database, SCHEMA_VERSION
from integracao_calculos import analisar_cliente


def make_database(tmp_path):
    db = Database(tmp_path / "estudos.sqlite3")
    db.initialize(seed=False)
    return db


def make_client(db: Database) -> int:
    return db.add_client(
        nome="Segurado de Teste",
        cpf="52998224725",
        data_nascimento="1965-04-23",
        sexo="F",
        der="2026-12-05",
    )


def test_schema_13_creates_studies_table_and_is_idempotent(tmp_path):
    db = make_database(tmp_path)
    db.initialize(seed=False)

    with db.connection() as conn:
        tables = {
            row["name"]
            for row in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")
        }
        version = conn.execute(
            "SELECT valor FROM app_meta WHERE chave='schema_version'"
        ).fetchone()["valor"]
        columns = {
            row["name"] for row in conn.execute("PRAGMA table_info(estudos_calculo)")
        }

    assert "estudos_calculo" in tables
    assert {
        "cliente_id", "titulo", "tipo_calculo", "status", "data_referencia",
        "der", "versao_motor", "parametros_json", "snapshot_json",
        "resultado_json", "snapshot_sha256",
    } <= columns
    assert version == str(SCHEMA_VERSION)
    assert SCHEMA_VERSION == 13


def test_create_and_read_standalone_study_without_client(tmp_path):
    db = make_database(tmp_path)
    snapshot = {
        "formato_snapshot": 1,
        "origem": "ESTUDO_AVULSO",
        "cliente_id": None,
        "segurado": {
            "data_nascimento": "1965-04-23",
            "sexo": "F",
            "der": None,
        },
        "vinculos": [],
        "remuneracoes": [],
        "documentos_atividade_especial": [],
    }
    params = {"regra_base": "EC103", "pbc_marco": "DER"}

    study_id = db.create_calculation_study(
        titulo="Estudo sem cadastro",
        data_referencia="2026-12-05",
        versao_motor="0.5.0",
        parametros=params,
        snapshot=snapshot,
        tipo_calculo="ESTUDO_AVULSO",
    )
    study = db.get_calculation_study(study_id)

    assert study["cliente_id"] is None
    assert study["titulo"] == "Estudo sem cadastro"
    assert study["status"] == "RASCUNHO"
    assert study["parametros"] == params
    assert study["snapshot"] == snapshot
    assert study["resultado"] is None
    assert study["snapshot_integrity_ok"] is True


def test_capture_snapshot_is_independent_from_later_client_edits(tmp_path):
    db = make_database(tmp_path)
    client_id = make_client(db)
    now = db._now()
    with db.connection() as conn:
        cursor = conn.execute(
            """INSERT INTO vinculos
               (cliente_id, categoria, empregador, data_inicio, data_fim,
                incluir_calculo, status_revisao, criado_em, atualizado_em)
               VALUES (?, 'COMUM', 'EMPRESA EXEMPLO', '1990-01-01', '2000-12-31',
                       1, 'REVISADO', ?, ?)""",
            (client_id, now, now),
        )
        link_id = int(cursor.lastrowid)
        conn.execute(
            """INSERT INTO remuneracoes
               (cliente_id, vinculo_id, competencia, valor_centavos, origem,
                status_validacao, criado_em, atualizado_em)
               VALUES (?, ?, '1995-01', 150000, 'MANUAL', 'REVISADO', ?, ?)""",
            (client_id, link_id, now, now),
        )

    snapshot = db.capture_calculation_snapshot(client_id)
    study_id = db.create_calculation_study(
        titulo="Concessão inicial",
        cliente_id=client_id,
        data_referencia="2026-12-05",
        der="2026-12-05",
        versao_motor="0.5.0",
        parametros={"modo": "AUTOMATICO"},
        snapshot=snapshot,
    )

    with db.connection() as conn:
        conn.execute(
            "UPDATE remuneracoes SET valor_centavos=250000 WHERE cliente_id=?",
            (client_id,),
        )

    saved = db.get_calculation_study(study_id)
    assert saved["snapshot"]["vinculos"][0]["id"] == link_id
    assert saved["snapshot"]["remuneracoes"][0]["valor_centavos"] == 150000
    assert saved["snapshot_integrity_ok"] is True
    # A fotografia não copia CPF nem nome completo do cadastro para o estudo.
    assert "cpf" not in saved["snapshot"]["segurado"]
    assert "nome" not in saved["snapshot"]["segurado"]


def test_studies_can_be_filtered_and_metadata_updated_without_touching_snapshot(tmp_path):
    db = make_database(tmp_path)
    client_id = make_client(db)
    snapshot = db.capture_calculation_snapshot(client_id)
    first = db.create_calculation_study(
        titulo="Planejamento A",
        cliente_id=client_id,
        data_referencia="2026-12-05",
        versao_motor="0.5.0",
        parametros={},
        snapshot=snapshot,
    )
    second = db.create_calculation_study(
        titulo="Planejamento B",
        data_referencia="2026-12-05",
        versao_motor="0.5.0",
        parametros={},
        snapshot={
            "formato_snapshot": 1, "origem": "ESTUDO_AVULSO", "cliente_id": None,
            "segurado": {"data_nascimento": "1965-04-23", "sexo": "F"},
            "vinculos": [], "remuneracoes": [],
        },
        tipo_calculo="ESTUDO_AVULSO",
    )
    before = db.get_calculation_study(first)
    db.update_calculation_study(first, titulo="Planejamento atualizado", status="EM_ANALISE")
    after = db.get_calculation_study(first)

    assert [item["id"] for item in db.list_calculation_studies(client_id)] == [first]
    assert {item["id"] for item in db.list_calculation_studies()} == {first, second}
    assert after["titulo"] == "Planejamento atualizado"
    assert after["status"] == "EM_ANALISE"
    assert after["snapshot"] == before["snapshot"]
    assert after["snapshot_sha256"] == before["snapshot_sha256"]
    assert db.list_calculation_studies(incluir_arquivados=False)


def test_saving_result_does_not_change_original_input_fingerprint(tmp_path):
    db = make_database(tmp_path)
    snapshot = {
        "formato_snapshot": 1, "origem": "ESTUDO_AVULSO", "cliente_id": None,
        "segurado": {"data_nascimento": "1970-01-01", "sexo": "M"},
        "vinculos": [], "remuneracoes": [],
    }
    study_id = db.create_calculation_study(
        titulo="Resultado em rascunho",
        data_referencia="2026-12-05",
        versao_motor="0.5.0",
        parametros={},
        snapshot=snapshot,
    )
    before = db.get_calculation_study(study_id)
    db.save_calculation_study_result(
        study_id,
        {"status_calculo": "PRELIMINAR", "tempo_dias": 0, "avisos": ["sem vínculos"]},
        status="EM_ANALISE",
    )
    after = db.get_calculation_study(study_id)

    assert after["resultado"]["status_calculo"] == "PRELIMINAR"
    assert after["status"] == "EM_ANALISE"
    assert after["snapshot_sha256"] == before["snapshot_sha256"]
    assert after["snapshot_integrity_ok"] is True


def test_deleting_client_preserves_the_independent_study_snapshot(tmp_path):
    db = make_database(tmp_path)
    client_id = make_client(db)
    snapshot = db.capture_calculation_snapshot(client_id)
    study_id = db.create_calculation_study(
        titulo="Estudo preservado",
        cliente_id=client_id,
        data_referencia="2026-12-05",
        versao_motor="0.5.0",
        parametros={},
        snapshot=snapshot,
    )
    with db.connection() as conn:
        conn.execute("DELETE FROM clientes WHERE id=?", (client_id,))

    saved = db.get_calculation_study(study_id)
    assert saved["cliente_id"] is None
    assert saved["snapshot"]["segurado"]["data_nascimento"] == "1965-04-23"
    assert saved["snapshot_integrity_ok"] is True


def test_invalid_study_data_is_rejected(tmp_path):
    db = make_database(tmp_path)
    valid_snapshot = {
        "formato_snapshot": 1, "origem": "ESTUDO_AVULSO", "cliente_id": None,
        "segurado": {"data_nascimento": "1965-04-23", "sexo": "F"},
        "vinculos": [], "remuneracoes": [],
    }
    base = {
        "titulo": "Estudo válido",
        "data_referencia": "2026-12-05",
        "versao_motor": "0.5.0",
        "parametros": {},
        "snapshot": valid_snapshot,
    }

    with pytest.raises(ValueError, match="Data de referência"):
        db.create_calculation_study(**{**base, "data_referencia": "05/12/2026"})
    with pytest.raises(ValueError, match="Parâmetros"):
        db.create_calculation_study(**{**base, "parametros": {"valor": float("nan")}})
    with pytest.raises(ValueError, match="Formato de fotografia"):
        db.create_calculation_study(**{**base, "snapshot": {"formato_snapshot": 2}})
    with pytest.raises(ValueError, match="Tipo de estudo"):
        db.create_calculation_study(**{**base, "tipo_calculo": "NAO_EXISTE"})
    with pytest.raises(LookupError, match="Cliente não encontrado"):
        db.create_calculation_study(**{**base, "cliente_id": 999})


def test_snapshot_integrity_detects_manual_storage_tampering(tmp_path):
    db = make_database(tmp_path)
    snapshot = {
        "formato_snapshot": 1, "origem": "ESTUDO_AVULSO", "cliente_id": None,
        "segurado": {"data_nascimento": "1965-04-23", "sexo": "F"},
        "vinculos": [], "remuneracoes": [],
    }
    study_id = db.create_calculation_study(
        titulo="Integridade",
        data_referencia="2026-12-05",
        versao_motor="0.5.0",
        parametros={"pbc_marco": "DER"},
        snapshot=snapshot,
    )
    with db.connection() as conn:
        conn.execute(
            "UPDATE estudos_calculo SET snapshot_json=? WHERE id=?",
            (json.dumps({**snapshot, "remuneracoes": [{"valor_centavos": 123}]}), study_id),
        )
    assert db.get_calculation_study(study_id)["snapshot_integrity_ok"] is False


def test_delete_study_never_deletes_its_client_or_other_studies(tmp_path):
    db = make_database(tmp_path)
    client_id = make_client(db)
    snapshot = db.capture_calculation_snapshot(client_id)

    ids = [
        db.create_calculation_study(
            titulo=f"Estudo {index}",
            cliente_id=client_id,
            data_referencia="2026-12-05",
            versao_motor="0.5.0",
            parametros={},
            snapshot=snapshot,
        )
        for index in range(2)
    ]
    db.delete_calculation_study(ids[0])
    assert [item["id"] for item in db.list_calculation_studies(client_id)] == [ids[1]]
    assert db.get_client(client_id)["nome"] == "Segurado de Teste"
    with pytest.raises(LookupError, match="Estudo de cálculo não encontrado"):
        db.delete_calculation_study(ids[0])


def test_preview_executes_from_frozen_profile_and_cnis_snapshot(tmp_path):
    db = make_database(tmp_path)
    client_id = make_client(db)
    now = db._now()
    with db.connection() as conn:
        conn.execute(
            """INSERT INTO vinculos
               (cliente_id, categoria, empregador, data_inicio, data_fim,
                incluir_calculo, status_revisao, criado_em, atualizado_em)
               VALUES (?, 'COMUM', 'EMPRESA ANTIGA', '1990-01-01', '2000-12-31',
                       1, 'REVISADO', ?, ?)""",
            (client_id, now, now),
        )

    snapshot = db.capture_calculation_snapshot(client_id)
    frozen_profile = snapshot["segurado"]

    # Simula revisão posterior do cadastro: estudo deve conservar o que foi capturado.
    with db.connection() as conn:
        conn.execute(
            "UPDATE clientes SET data_nascimento='1999-01-01' WHERE id=?",
            (client_id,),
        )
        conn.execute("DELETE FROM vinculos WHERE cliente_id=?", (client_id,))

    frozen_cnis = {
        "cliente_id": client_id,
        "vinculos": snapshot["vinculos"],
        "remuneracoes": snapshot["remuneracoes"],
        "documentos_atividade_especial": snapshot["documentos_atividade_especial"],
        "cenario": {"origem": "ESTUDO_INDEPENDENTE"},
    }
    result = analisar_cliente(
        db,
        client_id,
        data_referencia="2026-12-05",
        modo_automatico=True,
        snapshot_cnis=frozen_cnis,
        snapshot_segurado=frozen_profile,
    )

    assert result["idade"][0] == 61
    assert result["vinculos_selecionados"] == 1
    assert result["tempo_dias"] > 0
    assert any("ESTUDO INDEPENDENTE" in warning for warning in result["avisos"])
    assert any("BASES DE REFERÊNCIA" in warning for warning in result["avisos"])
    with db.connection() as conn:
        assert conn.execute(
            "SELECT COUNT(*) FROM vinculos WHERE cliente_id=?", (client_id,)
        ).fetchone()[0] == 0
        assert conn.execute(
            "SELECT data_nascimento FROM clientes WHERE id=?", (client_id,)
        ).fetchone()[0] == "1999-01-01"


def test_preview_rejects_unapproved_fields_in_frozen_insured_profile(tmp_path):
    db = make_database(tmp_path)
    client_id = make_client(db)
    with pytest.raises(ValueError, match="campos não permitidos"):
        analisar_cliente(
            db,
            client_id,
            data_referencia="2026-12-05",
            snapshot_segurado={"data_nascimento": "1965-04-23", "cpf": "12345678901"},
        )
