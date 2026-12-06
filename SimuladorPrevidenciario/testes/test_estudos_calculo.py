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


def test_schema_14_creates_studies_and_version_tables_idempotently(tmp_path):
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
        version_columns = {
            row["name"] for row in conn.execute("PRAGMA table_info(estudos_calculo_versoes)")
        }

    assert {"estudos_calculo", "estudos_calculo_versoes"} <= tables
    assert {
        "cliente_id", "titulo", "tipo_calculo", "status", "data_referencia",
        "der", "versao_motor", "parametros_json", "snapshot_json",
        "resultado_json", "snapshot_sha256",
    } <= columns
    assert {
        "estudo_id", "numero_versao", "motivo", "parametros_json",
        "snapshot_json", "snapshot_sha256", "criado_em",
    } <= version_columns
    assert version == str(SCHEMA_VERSION)
    assert SCHEMA_VERSION == 17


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



def test_new_study_starts_with_immutable_version_one(tmp_path):
    db = make_database(tmp_path)
    snapshot = {
        "formato_snapshot": 1, "origem": "ESTUDO_AVULSO", "cliente_id": None,
        "segurado": {"data_nascimento": "1970-01-01", "sexo": "M"},
        "vinculos": [], "remuneracoes": [],
    }
    study_id = db.create_calculation_study(
        titulo="Primeira versão",
        data_referencia="2026-12-05",
        versao_motor="0.5.0",
        parametros={"modo": "AUTOMATICO"},
        snapshot=snapshot,
        tipo_calculo="ESTUDO_AVULSO",
    )
    versions = db.list_calculation_study_versions(study_id)
    assert len(versions) == 1
    assert versions[0]["numero_versao"] == 1
    assert versions[0]["motivo"] == "CRIACAO_ESTUDO"
    assert versions[0]["snapshot"] == snapshot
    assert versions[0]["integridade_ok"] is True


def test_editing_study_snapshot_creates_version_and_never_updates_original_client_data(tmp_path):
    db = make_database(tmp_path)
    client_id = make_client(db)
    now = db._now()
    with db.connection() as conn:
        cursor = conn.execute(
            """INSERT INTO vinculos
               (cliente_id, categoria, empregador, data_inicio, data_fim,
                incluir_calculo, status_revisao, criado_em, atualizado_em)
               VALUES (?, 'COMUM', 'EMPREGADOR ORIGINAL', '1990-01-01', '2000-12-31',
                       1, 'REVISADO', ?, ?)""",
            (client_id, now, now),
        )
        link_id = int(cursor.lastrowid)
        salary_cursor = conn.execute(
            """INSERT INTO remuneracoes
               (cliente_id, vinculo_id, competencia, valor_centavos, origem,
                status_validacao, criado_em, atualizado_em)
               VALUES (?, ?, '1995-01', 150000, 'CNIS', 'REVISADO', ?, ?)""",
            (client_id, link_id, now, now),
        )
        salary_id = int(salary_cursor.lastrowid)
    snapshot = db.capture_calculation_snapshot(client_id)
    study_id = db.create_calculation_study(
        titulo="Edição isolada",
        cliente_id=client_id,
        data_referencia="2026-12-05",
        versao_motor="0.5.0",
        parametros={"modo": "AUTOMATICO"},
        snapshot=snapshot,
    )
    study = db.get_calculation_study(study_id)
    db.save_calculation_study_result(
        study_id, {"status_calculo": "PRELIMINAR"}, status="EM_ANALISE"
    )

    changed = json.loads(json.dumps(study["snapshot"]))
    changed["vinculos"][0]["empregador"] = "EMPREGADOR HIPOTÉTICO"
    changed["remuneracoes"][0]["valor_centavos"] = 275000
    changed["remuneracoes"][0]["carencia_confirmada"] = 1
    new_hash = db.update_calculation_study_inputs(
        study_id, changed, expected_sha256=study["snapshot_sha256"],
        motivo="Hipótese de acerto de vínculo e salário",
    )

    saved = db.get_calculation_study(study_id)
    versions = db.list_calculation_study_versions(study_id)
    by_number = {item["numero_versao"]: item for item in versions}
    assert saved["snapshot_integrity_ok"] is True
    assert saved["snapshot_sha256"] == new_hash
    assert saved["snapshot"]["vinculos"][0]["empregador"] == "EMPREGADOR HIPOTÉTICO"
    assert saved["snapshot"]["remuneracoes"][0]["valor_centavos"] == 275000
    assert saved["snapshot"]["remuneracoes"][0]["carencia_confirmada"] == 1
    assert saved["resultado"] is None
    assert saved["status"] == "RASCUNHO"
    assert by_number[1]["snapshot"]["remuneracoes"][0]["valor_centavos"] == 150000
    assert by_number[1]["snapshot"]["vinculos"][0]["empregador"] == "EMPREGADOR ORIGINAL"
    assert by_number[2]["snapshot_sha256"] == new_hash
    assert by_number[1]["integridade_ok"] and by_number[2]["integridade_ok"]
    with db.connection() as conn:
        original_link = conn.execute(
            "SELECT empregador FROM vinculos WHERE id=?", (link_id,)
        ).fetchone()["empregador"]
        original_salary = conn.execute(
            "SELECT valor_centavos FROM remuneracoes WHERE id=?", (salary_id,)
        ).fetchone()["valor_centavos"]
    assert original_link == "EMPREGADOR ORIGINAL"
    assert original_salary == 150000


def test_study_input_edit_rejects_stale_hash_and_invalid_references(tmp_path):
    db = make_database(tmp_path)
    snapshot = {
        "formato_snapshot": 1, "origem": "ESTUDO_AVULSO", "cliente_id": None,
        "segurado": {"data_nascimento": "1970-01-01", "sexo": "M"},
        "vinculos": [{
            "id": -1, "categoria": "COMUM", "data_inicio": "2000-01-01",
            "data_fim": None, "incluir_calculo": 0,
        }],
        "remuneracoes": [{
            "id": -2, "cliente_id": None, "vinculo_id": -1,
            "competencia": "2001-01", "valor_centavos": 100000,
            "descartar": 0, "salario_contribuicao_ausente": 0,
        }],
    }
    study_id = db.create_calculation_study(
        titulo="Concorrência",
        data_referencia="2026-12-05",
        versao_motor="0.5.0",
        parametros={},
        snapshot=snapshot,
        tipo_calculo="ESTUDO_AVULSO",
    )
    original = db.get_calculation_study(study_id)
    changed = json.loads(json.dumps(snapshot))
    changed["remuneracoes"][0]["valor_centavos"] = 120000
    new_hash = db.update_calculation_study_inputs(
        study_id, changed, expected_sha256=original["snapshot_sha256"]
    )
    with pytest.raises(RuntimeError, match="alterado em outra operação"):
        db.update_calculation_study_inputs(
            study_id, snapshot, expected_sha256=original["snapshot_sha256"]
        )
    latest = db.get_calculation_study(study_id)
    invalid = json.loads(json.dumps(latest["snapshot"]))
    invalid["remuneracoes"][0]["vinculo_id"] = -999
    with pytest.raises(ValueError, match="vínculo associado não existe"):
        db.update_calculation_study_inputs(
            study_id, invalid, expected_sha256=new_hash
        )
    invalid_date = json.loads(json.dumps(latest["snapshot"]))
    invalid_date["vinculos"][0]["data_inicio"] = "31/02/2000"
    with pytest.raises(ValueError, match="data inicial"):
        db.update_calculation_study_inputs(
            study_id, invalid_date, expected_sha256=new_hash
        )
    assert db.get_calculation_study(study_id)["snapshot_sha256"] == new_hash


def test_schema_14_backfills_version_one_for_preexisting_study(tmp_path):
    db = make_database(tmp_path)
    snapshot = {
        "formato_snapshot": 1, "origem": "ESTUDO_AVULSO", "cliente_id": None,
        "segurado": {"data_nascimento": "1970-01-01", "sexo": "M"},
        "vinculos": [], "remuneracoes": [],
    }
    study_id = db.create_calculation_study(
        titulo="Migração",
        data_referencia="2026-12-05",
        versao_motor="0.5.0",
        parametros={},
        snapshot=snapshot,
        tipo_calculo="ESTUDO_AVULSO",
    )
    with db.connection() as conn:
        conn.execute("DELETE FROM estudos_calculo_versoes WHERE estudo_id=?", (study_id,))
    db.initialize(seed=False)
    versions = db.list_calculation_study_versions(study_id)
    assert len(versions) == 1
    assert versions[0]["numero_versao"] == 1
    assert versions[0]["motivo"] == "MIGRACAO_SCHEMA_14"
    assert versions[0]["integridade_ok"] is True


def test_standalone_study_executes_preliminary_analysis_without_creating_a_client(tmp_path):
    db = make_database(tmp_path)
    snapshot = {
        "formato_snapshot": 1,
        "origem": "ESTUDO_AVULSO",
        "cliente_id": None,
        "segurado": {
            "data_nascimento": "1965-04-23",
            "sexo": "F",
            "der": None,
            "dib": None,
            "pbc_marco": "DER",
            "pbc_data": None,
            "tipo_beneficio": "NAO_INFORMADO",
            "data_fato_gerador": None,
        },
        "vinculos": [
            {
                "id": -1,
                "cliente_id": None,
                "categoria": "COMUM",
                "empregador": "EMPRESA DE TESTE",
                "data_inicio": "1990-01-01",
                "data_fim": "2000-12-31",
                "incluir_calculo": 1,
                "status_revisao": "REVISADO",
                "observacoes": "",
            }
        ],
        "remuneracoes": [
            {
                "id": -2,
                "cliente_id": None,
                "vinculo_id": -1,
                "competencia": "1995-01",
                "valor_centavos": 150000,
                "status_validacao": "REVISADO",
                "descartar": 0,
                "salario_contribuicao_ausente": 0,
                "observacoes": "",
            }
        ],
        "documentos_atividade_especial": [],
    }
    study_id = db.create_calculation_study(
        titulo="Prévia avulsa sem cadastro",
        data_referencia="2026-12-05",
        versao_motor="0.5.0",
        parametros={"modo": "AUTOMATICO_PRELIMINAR"},
        snapshot=snapshot,
        tipo_calculo="ESTUDO_AVULSO",
    )
    study = db.get_calculation_study(study_id)
    frozen_cnis = {
        "cliente_id": None,
        "vinculos": study["snapshot"]["vinculos"],
        "remuneracoes": study["snapshot"]["remuneracoes"],
        "documentos_atividade_especial": [],
        "cenario": {
            "origem": "ESTUDO_INDEPENDENTE",
            "id_estudo": study_id,
            "titulo": study["titulo"],
            "snapshot_sha256": study["snapshot_sha256"],
        },
    }

    result = analisar_cliente(
        db,
        None,
        data_referencia="2026-12-05",
        modo_automatico=True,
        snapshot_cnis=frozen_cnis,
        snapshot_segurado=study["snapshot"]["segurado"],
    )

    assert result["idade"][0] == 61
    assert result["vinculos_selecionados"] == 1
    assert result["tempo_dias"] > 0
    assert result["remuneracoes_revisadas"] == 1
    assert any("ESTUDO INDEPENDENTE" in warning for warning in result["avisos"])
    assert any("nenhum cadastro fictício foi criado" in warning for warning in result["avisos"])
    with db.connection() as conn:
        assert conn.execute("SELECT COUNT(*) FROM clientes").fetchone()[0] == 0


def test_standalone_preview_requires_explicit_frozen_inputs(tmp_path):
    db = make_database(tmp_path)
    with pytest.raises(ValueError, match="fotografia explícita"):
        analisar_cliente(db, None, data_referencia="2026-12-05")

def test_snapshot_study_keeps_special_flags_across_versions(tmp_path):
    db = make_database(tmp_path)
    client_id = make_client(db)
    now = db._now()
    with db.connection() as conn:
        cur = conn.execute(
            """INSERT INTO vinculos
               (cliente_id, categoria, data_inicio, data_fim, especial_grau,
                especial_conversao_confirmada, especial_reconhecimento_confirmado,
                incluir_calculo, status_revisao, criado_em, atualizado_em)
               VALUES (?, 'ESPECIAL', '2000-01-01', '2000-12-31', 20, 1, 1, 1,
                       'REVISADO', ?, ?)""",
            (client_id, now, now),
        )
    snapshot = db.capture_calculation_snapshot(client_id)
    assert snapshot["vinculos"][0]["especial_conversao_confirmada"] == 1
    assert snapshot["vinculos"][0]["especial_reconhecimento_confirmado"] == 1
    study_id = db.create_calculation_study(
        titulo="Conversao especial",
        cliente_id=client_id,
        data_referencia="2026-12-06",
        versao_motor="0.5.0",
        parametros={"modo": "AUTOMATICO"},
        snapshot=snapshot,
    )
    original = db.get_calculation_study(study_id)
    changed = json.loads(json.dumps(original["snapshot"]))
    changed["vinculos"][0]["especial_conversao_confirmada"] = 0
    changed["vinculos"][0]["especial_reconhecimento_confirmado"] = 0
    db.update_calculation_study_inputs(
        study_id, changed, expected_sha256=original["snapshot_sha256"],
        motivo="Retirar selecao de conversao especial",
    )
    current = db.get_calculation_study(study_id)
    versions = db.list_calculation_study_versions(study_id)
    by_number = {item["numero_versao"]: item for item in versions}
    assert current["snapshot_integrity_ok"] is True
    assert current["snapshot"]["vinculos"][0]["especial_conversao_confirmada"] == 0
    assert current["snapshot"]["vinculos"][0]["especial_reconhecimento_confirmado"] == 0
    assert by_number[1]["snapshot"]["vinculos"][0]["especial_conversao_confirmada"] == 1
    assert by_number[1]["snapshot"]["vinculos"][0]["especial_reconhecimento_confirmado"] == 1
    assert by_number[2]["snapshot"]["vinculos"][0]["especial_conversao_confirmada"] == 0
    assert by_number[2]["snapshot"]["vinculos"][0]["especial_reconhecimento_confirmado"] == 0
    assert all(item["integridade_ok"] for item in versions)



def test_snapshot_rejeita_reconhecimento_especial_sem_categoria_e_grau_validos(tmp_path):
    db = make_database(tmp_path)
    client_id = make_client(db)
    now = db._now()
    with db.connection() as conn:
        conn.execute(
            """INSERT INTO vinculos
               (cliente_id, categoria, data_inicio, data_fim, especial_grau,
                especial_reconhecimento_confirmado, incluir_calculo, status_revisao,
                criado_em, atualizado_em)
               VALUES (?, 'ESPECIAL', '2000-01-01', '2010-12-31', 25, 1, 1,
                       'REVISADO', ?, ?)""",
            (client_id, now, now),
        )
    snapshot = db.capture_calculation_snapshot(client_id)
    study_id = db.create_calculation_study(
        titulo="Validação de reconhecimento especial",
        cliente_id=client_id,
        data_referencia="2026-12-06",
        versao_motor="0.5.0",
        parametros={"modo": "MANUAL"},
        snapshot=snapshot,
    )
    study = db.get_calculation_study(study_id)

    invalid_category = json.loads(json.dumps(study["snapshot"]))
    invalid_category["vinculos"][0]["categoria"] = "COMUM"
    with pytest.raises(ValueError, match="categoria ESPECIAL"):
        db.update_calculation_study_inputs(
            study_id, invalid_category, expected_sha256=study["snapshot_sha256"],
            motivo="Teste de bloqueio de categoria",
        )

    invalid_grade = json.loads(json.dumps(study["snapshot"]))
    invalid_grade["vinculos"][0]["especial_grau"] = 30
    with pytest.raises(ValueError, match="grau especial de 15, 20 ou 25"):
        db.update_calculation_study_inputs(
            study_id, invalid_grade, expected_sha256=study["snapshot_sha256"],
            motivo="Teste de bloqueio de grau",
        )
