import json
import pytest

from base_juridica import (
    ativar_regra_no_motor,
    homologar_regra,
    initialize_base_juridica,
    listar_regras_juridicas,
    listar_jurisprudencia,
)
from database import Database


def _db(tmp_path):
    db = Database(tmp_path / "base.sqlite3")
    db.initialize(seed=False)
    return db


def test_inicializa_catalogo_normativo_idempotente_e_pendente(tmp_path):
    db = _db(tmp_path)
    initialize_base_juridica(db)
    initialize_base_juridica(db)
    rows = listar_regras_juridicas(db)
    assert len(rows) == 14
    assert all(row["status_validacao"] == "PENDENTE_HOMOLOGACAO" for row in rows)
    assert all(row["usar_no_motor"] == 0 for row in rows)
    assert all(row["url_oficial"].startswith("https://www.planalto.gov.br") for row in rows)


def test_regra_pendente_nao_pode_ser_ativada(tmp_path):
    db = _db(tmp_path)
    initialize_base_juridica(db)
    row = listar_regras_juridicas(db)[0]
    with pytest.raises(ValueError, match="Somente regra homologada"):
        ativar_regra_no_motor(db, row["id"], justificativa="teste")


def test_homologacao_e_ativacao_sao_acoes_separadas(tmp_path):
    db = _db(tmp_path)
    initialize_base_juridica(db)
    row = listar_regras_juridicas(db)[0]
    homologar_regra(db, row["id"], revisor="Revisor de teste", observacoes="Conferido contra a norma de teste.", aprovada=True)
    assert next(item for item in listar_regras_juridicas(db) if item["id"] == row["id"])["usar_no_motor"] == 0
    ativar_regra_no_motor(db, row["id"], justificativa="Teste controlado após homologação.")
    active = next(item for item in listar_regras_juridicas(db) if item["id"] == row["id"])
    assert active["usar_no_motor"] == 1
    assert active["status_validacao"] == "HOMOLOGADA"



def test_lei_15371_fica_com_vigencia_futura_e_regra_nao_ativa(tmp_path):
    db = _db(tmp_path)
    initialize_base_juridica(db)
    rule = next(row for row in listar_regras_juridicas(db) if row["codigo"] == "RGPS_SALARIO_PATERNIDADE_LEI15371")
    assert rule["vigencia_inicio"] == "2027-01-01"
    assert rule["status_validacao"] == "PENDENTE_HOMOLOGACAO"
    assert rule["usar_no_motor"] == 0
    params = json.loads(rule["parametros_json"])
    assert params["duracao_dias"]["2027"] == 10



def test_catalogo_jurisprudencial_distingue_tema_vinculante_de_acordao_persuasivo(tmp_path):
    db = _db(tmp_path)
    initialize_base_juridica(db)
    precedents = listar_jurisprudencia(db)
    assert len(precedents) == 4
    stf = next(item for item in precedents if item["identificador"] == "1125")
    stj = next(item for item in precedents if item["tribunal"] == "STJ")
    assert stf["nivel_forca"] == "VINCULANTE_REPERCUSSAO_GERAL"
    assert stf["data_transito"] == "2023-09-20"
    assert "intercalado com atividade laborativa" in stf["tese"]
    assert stj["nivel_forca"] == "PERSUASIVO_CASO_CONCRETO"
    assert "facultativo isolado" in stj["tema"]
    stj_recent = next(item for item in precedents if item["identificador"] == "REsp 2.189.707/RJ")
    assert stj_recent["nivel_forca"] == "PERSUASIVO_CASO_CONCRETO"
    assert stj_recent["data_publicacao"] == "2025-10-28"
    assert "exige exame do CNIS" in stj_recent["observacoes"]



def test_adi6309_registra_inconstitucionalidade_e_embargos_pendentes_sem_ativar_regra(tmp_path):
    db = _db(tmp_path)
    initialize_base_juridica(db)
    precedents = listar_jurisprudencia(db)
    adi = next(item for item in precedents if item["identificador"] == "ADI 6.309")
    assert adi["data_julgamento"] == "2026-06-03"
    assert adi["data_publicacao"] == "2026-10-02"
    assert adi["data_transito"] is None
    assert adi["nivel_forca"] == "CONTROLE_CONCENTRADO_COM_ED_PENDENTES"
    assert "art. 19" in adi["tese"]
    assert "embargos" in adi["situacao"].lower()

    special = next(
        item for item in listar_regras_juridicas(db)
        if item["codigo"] == "RGPS_ESPECIAL_PERMANENTE_ART19_PAR1"
    )
    params = json.loads(special["parametros_json"])
    assert params["idade_minima_status"] == "DECLARADA_INCONSTITUCIONAL_ADI_6309_EMBARGOS_PENDENTES"
    assert special["status_validacao"] == "PENDENTE_HOMOLOGACAO"
    assert special["usar_no_motor"] == 0


def test_regra_de_transicao_especial_art21_permanece_separada_da_adi6309(tmp_path):
    db = _db(tmp_path)
    initialize_base_juridica(db)
    transition = next(
        item for item in listar_regras_juridicas(db)
        if item["codigo"] == "RGPS_ESPECIAL_TRANSICAO_PONTOS_ART21"
    )
    params = json.loads(transition["parametros_json"])
    assert params["pontos_minimos"] == {"15": 66, "20": 76, "25": 86}
    assert transition["status_validacao"] == "PENDENTE_HOMOLOGACAO"
    assert transition["usar_no_motor"] == 0
