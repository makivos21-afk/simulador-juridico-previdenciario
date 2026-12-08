from __future__ import annotations

from pathlib import Path

import pytest

from auditoria_cnis import _indicator_tokens
from cenarios_acerto_cnis import (
    aplicar_cenario_acerto,
    capturar_snapshot_cnis,
    criar_cenario_acerto,
)
from database import Database
from integracao_calculos import analisar_cliente


NOW = "2026-12-03T12:00:00-03:00"


def _db_with_client(tmp_path: Path) -> tuple[Database, int, int, int, int]:
    db = Database(tmp_path / "cenario-acerto.sqlite3")
    db.initialize(seed=False)
    client_id = db.add_client(
        nome="Segurado Teste",
        cpf="12345678901",
        data_nascimento="1965-04-23",
        sexo="M",
        der="2026-12-01",
    )
    with db.connection() as conn:
        cur = conn.execute(
            """
            INSERT INTO vinculos
                (cliente_id, categoria, data_inicio, data_fim, incluir_calculo,
                 status_revisao, indicador_cnis, observacoes, criado_em, atualizado_em)
            VALUES (?, 'COMUM', '2010-01-01', '2014-12-31', 1,
                    'REVISADO', NULL, '', ?, ?)
            """,
            (client_id, NOW, NOW),
        )
        link_id = int(cur.lastrowid)
        cur = conn.execute(
            """
            INSERT INTO vinculos
                (cliente_id, categoria, data_inicio, data_fim, incluir_calculo,
                 status_revisao, indicador_cnis, observacoes, criado_em, atualizado_em)
            VALUES (?, 'COMUM', '2015-01-01', '2019-12-31', 1,
                    'REVISADO', NULL, '', ?, ?)
            """,
            (client_id, NOW, NOW),
        )
        second_link_id = int(cur.lastrowid)
        cur = conn.execute(
            """
            INSERT INTO remuneracoes
                (cliente_id, vinculo_id, competencia, valor_centavos,
                 status_validacao, descartar, salario_contribuicao_ausente,
                 observacoes, criado_em, atualizado_em)
            VALUES (?, ?, '2010-01', 100000, 'REVISADO', 0, 0, '', ?, ?)
            """,
            (client_id, link_id, NOW, NOW),
        )
        salary_id = int(cur.lastrowid)
    return db, client_id, link_id, second_link_id, salary_id


def _op(action: str, target: str, target_id: int | None, value=None):
    return {
        "acao": action,
        "alvo_tipo": target,
        "alvo_id": target_id,
        "valor": value,
        "justificativa": "Hipótese de trabalho documentada para comparar o efeito no cálculo.",
        "fundamento_normativo": "Lei 8.213/1991 e norma administrativa aplicável ao caso.",
        "documento_prova": "CTPS física, página 12, documento juntado ao dossiê.",
    }


def test_excluir_vinculo_e_remuneracoes_no_cenario_nao_altera_cnis_original(tmp_path: Path):
    db, client_id, link_id, _second_link_id, _salary_id = _db_with_client(tmp_path)
    original = analisar_cliente(db, client_id, data_referencia="2026-12-01", modo_automatico=True)
    snapshot = capturar_snapshot_cnis(db, client_id)
    scenario = criar_cenario_acerto(
        snapshot,
        nome="Excluir vínculo questionado",
        responsavel="Advogado responsável",
        operacoes=[_op("EXCLUIR_VINCULO_DO_CENARIO", "VINCULO", link_id)],
    )
    hypothetical = aplicar_cenario_acerto(snapshot, scenario)

    assert all(int(row["id"]) != link_id for row in hypothetical["vinculos"])
    assert all(row.get("vinculo_id") != link_id for row in hypothetical["remuneracoes"])
    assert hypothetical["dados_gravados"] is False
    assert hypothetical["base_original_preservada"] is True

    simulated = analisar_cliente(
        db, client_id, data_referencia="2026-12-01",
        modo_automatico=True, snapshot_cnis=hypothetical,
    )
    assert simulated["tempo_dias"] < original["tempo_dias"]
    assert simulated["cenario_acerto"]["cnis_original_alterado"] is False
    assert any("CENÁRIO HIPOTÉTICO DO ADVOGADO" in item for item in simulated["avisos"])

    with db.connection() as conn:
        persisted = conn.execute(
            "SELECT data_inicio, data_fim, incluir_calculo FROM vinculos WHERE id=?",
            (link_id,),
        ).fetchone()
    assert tuple(persisted) == ("2010-01-01", "2014-12-31", 1)


def test_correcoes_de_datas_e_salario_sao_aplicadas_somente_na_copia(tmp_path: Path):
    db, client_id, link_id, _second_link_id, salary_id = _db_with_client(tmp_path)
    snapshot = capturar_snapshot_cnis(db, client_id)
    scenario = criar_cenario_acerto(
        snapshot,
        nome="Corrigir CTPS e remuneração",
        responsavel="Advogado responsável",
        operacoes=[
            _op("CORRIGIR_DATA_INICIO_VINCULO", "VINCULO", link_id, "2009-06-01"),
            _op("CORRIGIR_VALOR_REMUNERACAO", "REMUNERACAO", salary_id, 185000),
        ],
    )
    hypothetical = aplicar_cenario_acerto(snapshot, scenario)
    link = next(row for row in hypothetical["vinculos"] if row["id"] == link_id)
    salary = next(row for row in hypothetical["remuneracoes"] if row["id"] == salary_id)

    assert link["data_inicio"] == "2009-06-01"
    assert salary["valor_centavos"] == 185000
    assert salary["status_validacao"] == "REVISADO"
    assert next(row for row in snapshot["vinculos"] if row["id"] == link_id)["data_inicio"] == "2010-01-01"
    assert next(row for row in snapshot["remuneracoes"] if row["id"] == salary_id)["valor_centavos"] == 100000


def test_substituir_indicador_no_cenario_preserva_payload_original_e_outros_indicadores(tmp_path: Path):
    db, client_id, link_id, _second_link_id, _salary_id = _db_with_client(tmp_path)
    with db.connection() as conn:
        conn.execute(
            "UPDATE vinculos SET indicador_cnis=?, observacoes=? WHERE id=?",
            (
                "PREC-FBR (FBR-AUT-FACULTCONC), IREM-INDPEND",
                '{"indicadores":["PREC-FBR (FBR-AUT-FACULTCONC)","IREM-INDPEND"]}',
                link_id,
            ),
        )
    snapshot = capturar_snapshot_cnis(db, client_id)
    scenario = criar_cenario_acerto(
        snapshot,
        nome="Analisar concomitância",
        responsavel="Advogado responsável",
        operacoes=[
            _op(
                "REMOVER_INDICADOR_CNIS",
                "VINCULO",
                link_id,
                "PREC-FBR (FBR-AUT-FACULTCONC)",
            )
        ],
    )
    hypothetical = aplicar_cenario_acerto(snapshot, scenario)
    row = next(item for item in hypothetical["vinculos"] if item["id"] == link_id)

    assert _indicator_tokens(row) == ["IREM-INDPEND"]
    assert "FBR-AUT-FACULTCONC" in row["observacoes"]
    assert _indicator_tokens(next(item for item in snapshot["vinculos"] if item["id"] == link_id)) == [
        "PREC-FBR (FBR-AUT-FACULTCONC)", "IREM-INDPEND"
    ]


def test_vinculo_e_salario_hipoteticos_recebem_ids_negativos_sem_serem_salvos(tmp_path: Path):
    db, client_id, _link_id, _second_link_id, _salary_id = _db_with_client(tmp_path)
    snapshot = capturar_snapshot_cnis(db, client_id)
    scenario = criar_cenario_acerto(
        snapshot,
        nome="Incluir período e salário da CTPS",
        responsavel="Advogado responsável",
        operacoes=[
            _op(
                "INCLUIR_VINCULO_HIPOTETICO", "NOVO", None,
                {"categoria": "COMUM", "data_inicio": "2008-01-01", "data_fim": "2009-12-31"},
            ),
            _op(
                "INCLUIR_REMUNERACAO_HIPOTETICA", "NOVO", None,
                {"competencia": "2008-01", "valor_centavos": 120000, "vinculo_id": -1},
            ),
        ],
    )
    hypothetical = aplicar_cenario_acerto(snapshot, scenario)
    manual_link = next(row for row in hypothetical["vinculos"] if row.get("origem_cenario"))
    manual_salary = next(row for row in hypothetical["remuneracoes"] if row.get("origem_cenario"))

    assert manual_link["id"] == -1
    assert manual_link["status_revisao"] == "REVISADO"
    assert manual_salary["id"] == -2
    assert manual_salary["vinculo_id"] == -1
    assert manual_salary["status_validacao"] == "REVISADO"
    with db.connection() as conn:
        assert conn.execute("SELECT COUNT(*) FROM vinculos WHERE cliente_id=?", (client_id,)).fetchone()[0] == 2
        assert conn.execute("SELECT COUNT(*) FROM remuneracoes WHERE cliente_id=?", (client_id,)).fetchone()[0] == 1


def test_reassociar_remuneracao_permite_excluir_vinculo_anterior(tmp_path: Path):
    db, client_id, link_id, second_link_id, salary_id = _db_with_client(tmp_path)
    snapshot = capturar_snapshot_cnis(db, client_id)
    scenario = criar_cenario_acerto(
        snapshot,
        nome="Reassociar remuneração e excluir vínculo",
        responsavel="Advogado responsável",
        operacoes=[
            _op("REASSOCIAR_REMUNERACAO", "REMUNERACAO", salary_id, second_link_id),
            _op("EXCLUIR_VINCULO_DO_CENARIO", "VINCULO", link_id),
        ],
    )
    hypothetical = aplicar_cenario_acerto(snapshot, scenario)
    assert all(row["id"] != link_id for row in hypothetical["vinculos"])
    assert len(hypothetical["remuneracoes"]) == 1
    assert hypothetical["remuneracoes"][0]["vinculo_id"] == second_link_id


def test_snapshot_desatualizado_nao_aplica_cenario_antigo(tmp_path: Path):
    db, client_id, link_id, _second_link_id, _salary_id = _db_with_client(tmp_path)
    snapshot = capturar_snapshot_cnis(db, client_id)
    scenario = criar_cenario_acerto(
        snapshot,
        nome="Hipótese antiga",
        responsavel="Advogado responsável",
        operacoes=[_op("EXCLUIR_VINCULO_DO_CENARIO", "VINCULO", link_id)],
    )
    changed = dict(snapshot)
    changed["vinculos"] = [dict(row) for row in snapshot["vinculos"]]
    changed["vinculos"][0]["data_inicio"] = "2011-01-01"
    with pytest.raises(ValueError, match="mudou desde a criação"):
        aplicar_cenario_acerto(changed, scenario)


def test_hipotese_sem_prova_fica_pendente_de_comprovacao(tmp_path: Path):
    db, client_id, link_id, _second_link_id, _salary_id = _db_with_client(tmp_path)
    snapshot = capturar_snapshot_cnis(db, client_id)
    operation = _op("EXCLUIR_VINCULO_DO_CENARIO", "VINCULO", link_id)
    operation["documento_prova"] = ""
    scenario = criar_cenario_acerto(
        snapshot,
        nome="Hipótese sem documento",
        responsavel="Advogado responsável",
        operacoes=[operation],
    )
    hypothetical = aplicar_cenario_acerto(snapshot, scenario)
    assert hypothetical["alteracoes"][0]["situacao_prova"] == "SEM_DOCUMENTO_ANEXADO"
    assert "Não anexado" in hypothetical["alteracoes"][0]["documento_prova"]


def test_valores_e_datas_invalidos_sao_bloqueados(tmp_path: Path):
    db, client_id, link_id, _second_link_id, salary_id = _db_with_client(tmp_path)
    snapshot = capturar_snapshot_cnis(db, client_id)
    with pytest.raises(ValueError, match="Data inválida"):
        criar_cenario_acerto(
            snapshot, nome="Data inválida", responsavel="Advogado responsável",
            operacoes=[_op("CORRIGIR_DATA_INICIO_VINCULO", "VINCULO", link_id, "31/12/2020")],
        )
    with pytest.raises(ValueError, match="centavos"):
        criar_cenario_acerto(
            snapshot, nome="Salário inválido", responsavel="Advogado responsável",
            operacoes=[_op("CORRIGIR_VALOR_REMUNERACAO", "REMUNERACAO", salary_id, -10)],
        )


def test_revisao_e_hipotese_de_correcao_de_indicador_sao_acoes_separadas(tmp_path: Path):
    db, client_id, link_id, _second_link_id, _salary_id = _db_with_client(tmp_path)
    snapshot = capturar_snapshot_cnis(db, client_id)
    scenario = criar_cenario_acerto(
        snapshot,
        nome="Revisão com hipótese explícita",
        responsavel="Advogado responsável",
        operacoes=[
            _op("REVISAR_VINCULO", "VINCULO", link_id),
            _op("CORRIGIR_CATEGORIA_VINCULO", "VINCULO", link_id, "RECOLHIMENTO"),
        ],
    )
    hypothetical = aplicar_cenario_acerto(snapshot, scenario)
    row = next(item for item in hypothetical["vinculos"] if item["id"] == link_id)
    assert row["status_revisao"] == "REVISADO"
    assert row["incluir_calculo"] == 1
    assert row["categoria"] == "RECOLHIMENTO"



def test_previa_calcula_periodos_e_salarios_hipoteticos_sem_persistir(tmp_path: Path):
    db, client_id, _link_id, _second_link_id, _salary_id = _db_with_client(tmp_path)
    snapshot = capturar_snapshot_cnis(db, client_id)
    scenario = criar_cenario_acerto(
        snapshot,
        nome="Acrescentar período de CTPS",
        responsavel="Advogado responsável",
        operacoes=[
            _op(
                "INCLUIR_VINCULO_HIPOTETICO", "NOVO", None,
                {"categoria": "COMUM", "data_inicio": "2005-01-01", "data_fim": "2009-12-31"},
            ),
            _op(
                "INCLUIR_REMUNERACAO_HIPOTETICA", "NOVO", None,
                {"competencia": "2005-01", "valor_centavos": 150000, "vinculo_id": -1},
            ),
        ],
    )
    hypothetical = aplicar_cenario_acerto(snapshot, scenario)
    result = analisar_cliente(
        db, client_id, data_referencia="2026-12-01",
        modo_automatico=True, snapshot_cnis=hypothetical,
    )

    assert result["vinculos_selecionados"] == 3
    assert result["remuneracoes_revisadas"] == 2
    assert result["cenario_acerto"]["quantidade_hipoteses"] == 2
    with db.connection() as conn:
        assert conn.execute("SELECT COUNT(*) FROM vinculos WHERE cliente_id=?", (client_id,)).fetchone()[0] == 2
        assert conn.execute("SELECT COUNT(*) FROM remuneracoes WHERE cliente_id=?", (client_id,)).fetchone()[0] == 1



def test_grau_especial_nao_pode_ser_corrigido_em_vinculo_comum(tmp_path: Path):
    db, client_id, link_id, _second_link_id, _salary_id = _db_with_client(tmp_path)
    snapshot = capturar_snapshot_cnis(db, client_id)
    scenario = criar_cenario_acerto(
        snapshot,
        nome="Grau especial incompatível",
        responsavel="Advogado responsável",
        operacoes=[
            _op("CORRIGIR_GRAU_ESPECIAL", "VINCULO", link_id, 25),
        ],
    )
    with pytest.raises(ValueError, match="só pode ser corrigido em vínculo classificado como ESPECIAL"):
        aplicar_cenario_acerto(snapshot, scenario)


def test_cenario_cnis_avulso_permide_correcao_sem_cliente_e_sem_documento_anexado(tmp_path: Path):
    from cenarios_acerto_cnis import desvincular_snapshot_cnis

    db, _client_id, link_id, _second_link_id, _salary_id = _db_with_client(tmp_path)
    captured = capturar_snapshot_cnis(db, _client_id)
    snapshot = desvincular_snapshot_cnis(captured)

    assert snapshot["cliente_id"] is None
    assert all(row["cliente_id"] is None for row in snapshot["vinculos"])
    assert all(row["cliente_id"] is None for row in snapshot["remuneracoes"])

    scenario = criar_cenario_acerto(
        snapshot,
        nome="Prévia CNIS sem cadastro",
        responsavel="Advogado responsável",
        operacoes=[{
            "acao": "CORRIGIR_DATA_INICIO_VINCULO",
            "alvo_tipo": "VINCULO",
            "alvo_id": link_id,
            "valor": "2009-06-01",
            "justificativa": "Simular data inicial conforme hipótese informada pelo segurado.",
            "fundamento_normativo": "",
            "documento_prova": "",
        }],
    )
    hypothetical = aplicar_cenario_acerto(snapshot, scenario)

    assert hypothetical["cliente_id"] is None
    assert hypothetical["dados_gravados"] is False
    assert hypothetical["base_original_preservada"] is True
    assert hypothetical["alteracoes"][0]["situacao_prova"] == "SEM_DOCUMENTO_ANEXADO"
    assert "Não anexado" in hypothetical["alteracoes"][0]["documento_prova"]

    original = analisar_cliente(
        db, None, data_referencia="2026-12-01", modo_automatico=True,
        snapshot_cnis=snapshot,
        snapshot_segurado={"data_nascimento": "1965-04-23", "sexo": "M"},
    )
    corrected = analisar_cliente(
        db, None, data_referencia="2026-12-01", modo_automatico=True,
        snapshot_cnis=hypothetical,
        snapshot_segurado={"data_nascimento": "1965-04-23", "sexo": "M"},
    )

    assert corrected["tempo_dias"] > original["tempo_dias"]
    assert corrected["cenario_acerto"]["cnis_original_alterado"] is False

    with db.connection() as conn:
        unchanged = conn.execute(
            "SELECT data_inicio FROM vinculos WHERE id=?", (link_id,)
        ).fetchone()
    assert unchanged["data_inicio"] == "2010-01-01"


def test_cn_is_snapshot_do_pdf_pode_ser_calculado_sem_cliente_ou_documento_adicional(tmp_path: Path):
    from leitor_cnis import (
        CNISResult, Remuneracao, Segurado, Vinculo,
        montar_snapshot_calculo_cnis,
    )
    from cenarios_acerto_cnis import desvincular_snapshot_cnis

    db = Database(tmp_path / "cnis-sem-cliente.sqlite3")
    db.initialize(seed=True)
    with db.connection() as conn:
        clients_before = int(conn.execute("SELECT COUNT(*) FROM clientes").fetchone()[0])

    parsed = CNISResult(
        arquivo="cnis-sintetico.pdf",
        sha256="a" * 64,
        paginas=2,
        tipo_extrato=["EXTRATO_PREVIDENCIARIO"],
        segurado=Segurado(
            nome="Segurado Sintético",
            data_nascimento="1965-04-23",
            sexo="M",
        ),
        vinculos=[
            Vinculo(
                sequencia=7,
                empregador="EMPRESA SINTÉTICA",
                tipo_filiado="EMPREGADO",
                data_inicio="2010-01-01",
                data_fim="2014-12-31",
                natureza_registro="VINCULO",
                confianca="ALTA",
            )
        ],
        remuneracoes=[
            Remuneracao(
                sequencia_vinculo=7,
                competencia="2010-01",
                salario_contribuicao_centavos=150000,
                valor_contribuicao_centavos=30000,
                confianca="ALTA",
            )
        ],
    )
    snapshot = desvincular_snapshot_cnis(montar_snapshot_calculo_cnis(parsed))
    profile = {
        "data_nascimento": parsed.segurado.data_nascimento,
        "sexo": parsed.segurado.sexo,
        "der": None,
        "dib": None,
        "pbc_marco": "DER",
        "pbc_data": None,
        "tipo_beneficio": "NAO_INFORMADO",
        "data_fato_gerador": None,
    }

    original = analisar_cliente(
        db, None, data_referencia="2026-12-01", modo_automatico=True,
        snapshot_cnis=snapshot, snapshot_segurado=profile,
    )
    assert original["vinculos_cnis_automaticos"] == 1
    assert original["remuneracoes_cnis_automaticas"] == 1
    assert original["auditoria_cnis"] == []
    assert original["modo_analise"] == "AUTOMATICO_PRELIMINAR"

    link_id = snapshot["vinculos"][0]["id"]
    scenario = criar_cenario_acerto(
        snapshot,
        nome="Corrigir vínculo usando hipótese do advogado",
        responsavel="Advogado responsável",
        operacoes=[{
            "acao": "CORRIGIR_DATA_INICIO_VINCULO",
            "alvo_tipo": "VINCULO",
            "alvo_id": link_id,
            "valor": "2008-01-01",
            "justificativa": "Simular a inclusão de período anterior informado pelo segurado.",
        }],
    )
    hypothetical = aplicar_cenario_acerto(snapshot, scenario)
    corrected = analisar_cliente(
        db, None, data_referencia="2026-12-01", modo_automatico=True,
        snapshot_cnis=hypothetical, snapshot_segurado=profile,
    )

    assert corrected["tempo_dias"] > original["tempo_dias"]
    assert corrected["cenario_acerto"]["cnis_original_alterado"] is False
    assert hypothetical["alteracoes"][0]["situacao_prova"] == "SEM_DOCUMENTO_ANEXADO"
    with db.connection() as conn:
        clients_after = int(conn.execute("SELECT COUNT(*) FROM clientes").fetchone()[0])
    assert clients_after == clients_before


def test_estudo_avulso_cnis_guarda_versoes_original_hipotetica_e_restaurada(tmp_path: Path):
    from copy import deepcopy
    from app import montar_snapshot_calculo
    from leitor_cnis import CNISResult, Remuneracao, Segurado, Vinculo, montar_snapshot_calculo_cnis
    from cenarios_acerto_cnis import desvincular_snapshot_cnis
    from motor_calculo import VERSAO_MOTOR

    db = Database(tmp_path / "estudo-cnis-avulso.sqlite3")
    db.initialize(seed=True)
    with db.connection() as conn:
        before_clients = conn.execute("SELECT COUNT(*) FROM clientes").fetchone()[0]

    parsed = CNISResult(
        arquivo="cnis-sem-cadastro.pdf",
        sha256="b" * 64,
        paginas=2,
        tipo_extrato=["EXTRATO_PREVIDENCIARIO"],
        segurado=Segurado(nome="Segurado Avulso", data_nascimento="1965-04-23", sexo="M"),
        vinculos=[
            Vinculo(
                sequencia=1,
                empregador="EMPRESA DE TESTE",
                tipo_filiado="EMPREGADO",
                data_inicio="2010-01-01",
                data_fim="2014-12-31",
                natureza_registro="VINCULO",
                confianca="ALTA",
            )
        ],
        remuneracoes=[
            Remuneracao(
                sequencia_vinculo=1,
                competencia="2010-01",
                salario_contribuicao_centavos=150000,
                valor_contribuicao_centavos=30000,
                confianca="ALTA",
            )
        ],
    )
    original_cnis = desvincular_snapshot_cnis(montar_snapshot_calculo_cnis(parsed))
    original_cnis["origem_extracao"] = "CNIS_PREVIA_SEM_CADASTRO"
    profile = {
        "data_nascimento": "1965-04-23",
        "sexo": "M",
        "der": None,
        "dib": None,
        "pbc_marco": "DER",
        "pbc_data": None,
        "tipo_beneficio": "NAO_INFORMADO",
        "data_fato_gerador": None,
    }
    original_result = analisar_cliente(
        db, None, "2026-12-01", modo_automatico=True,
        snapshot_cnis=original_cnis, snapshot_segurado=profile,
    )
    original_study_snapshot = {
        "formato_snapshot": 1,
        "origem": "CNIS_PREVIA_SEM_CADASTRO",
        "origem_extracao": "CNIS_PREVIA_SEM_CADASTRO",
        "cliente_id": None,
        "capturado_em": Database._now(),
        "segurado": deepcopy(profile),
        "vinculos": deepcopy(original_cnis["vinculos"]),
        "remuneracoes": deepcopy(original_cnis["remuneracoes"]),
        "documentos_atividade_especial": [],
        "cnis_origem": {
            "nome_arquivo": "cnis-sem-cadastro.pdf",
            "sha256": parsed.sha256,
            "paginas": parsed.paginas,
        },
    }
    study_id = db.create_calculation_study(
        titulo="Prévia CNIS sem cadastro",
        cliente_id=None,
        tipo_calculo="ESTUDO_AVULSO",
        data_referencia="2026-12-01",
        der=None,
        versao_motor=VERSAO_MOTOR,
        parametros={"origem": "CNIS_PDF", "sem_cadastro_de_cliente": True},
        snapshot=original_study_snapshot,
    )
    current_study = db.get_calculation_study(study_id)
    first_result = montar_snapshot_calculo(original_result)
    first_result["id_estudo"] = study_id
    first_result["hash_fotografia_entrada"] = current_study["snapshot_sha256"]
    db.save_calculation_study_result(study_id, first_result, status="EM_ANALISE")

    link_id = int(original_cnis["vinculos"][0]["id"])
    scenario = criar_cenario_acerto(
        original_cnis,
        nome="Corrigir data inicial",
        responsavel="Advogado responsável",
        operacoes=[{
            "acao": "CORRIGIR_DATA_INICIO_VINCULO",
            "alvo_tipo": "VINCULO",
            "alvo_id": link_id,
            "valor": "2008-01-01",
            "justificativa": "Simular período anterior informado pelo segurado.",
        }],
    )
    hypothetical_cnis = aplicar_cenario_acerto(original_cnis, scenario)
    hypothetical_snapshot = deepcopy(original_study_snapshot)
    hypothetical_snapshot["vinculos"] = deepcopy(hypothetical_cnis["vinculos"])
    hypothetical_snapshot["remuneracoes"] = deepcopy(hypothetical_cnis["remuneracoes"])
    hypothetical_snapshot["cenario"] = deepcopy(hypothetical_cnis["cenario"])
    hypothetical_snapshot["alteracoes"] = deepcopy(hypothetical_cnis["alteracoes"])
    hypothetical_result = analisar_cliente(
        db, None, "2026-12-01", modo_automatico=True,
        snapshot_cnis=hypothetical_snapshot, snapshot_segurado=profile,
    )
    assert hypothetical_result["tempo_dias"] > original_result["tempo_dias"]

    current_study = db.get_calculation_study(study_id)
    hypothetical_hash = db.update_calculation_study_inputs(
        study_id,
        hypothetical_snapshot,
        expected_sha256=current_study["snapshot_sha256"],
        motivo="Hipótese de acerto do CNIS",
    )
    second_result = montar_snapshot_calculo(hypothetical_result)
    second_result["id_estudo"] = study_id
    second_result["hash_fotografia_entrada"] = hypothetical_hash
    db.save_calculation_study_result(study_id, second_result, status="EM_ANALISE")

    current_study = db.get_calculation_study(study_id)
    restored_hash = db.update_calculation_study_inputs(
        study_id,
        deepcopy(original_study_snapshot),
        expected_sha256=current_study["snapshot_sha256"],
        motivo="Retorno à fotografia original do CNIS",
    )
    restored_result = montar_snapshot_calculo(original_result)
    restored_result["id_estudo"] = study_id
    restored_result["hash_fotografia_entrada"] = restored_hash
    db.save_calculation_study_result(study_id, restored_result, status="EM_ANALISE")

    versions = db.list_calculation_study_versions(study_id)
    assert [item["numero_versao"] for item in versions] == [3, 2, 1]
    assert all(item["integridade_ok"] for item in versions)
    assert versions[0]["snapshot"]["vinculos"][0]["data_inicio"] == "2010-01-01"
    assert versions[1]["snapshot"]["vinculos"][0]["data_inicio"] == "2008-01-01"
    assert versions[2]["snapshot"]["vinculos"][0]["data_inicio"] == "2010-01-01"
    final_study = db.get_calculation_study(study_id)
    assert final_study["cliente_id"] is None
    assert final_study["status"] == "EM_ANALISE"
    with db.connection() as conn:
        assert conn.execute("SELECT COUNT(*) FROM clientes").fetchone()[0] == before_clients
        assert conn.execute("SELECT COUNT(*) FROM vinculos").fetchone()[0] == 0
        assert conn.execute("SELECT COUNT(*) FROM remuneracoes").fetchone()[0] == 0


def test_corrige_tipo_filiado_e_confirma_carencia_somente_na_hipotese(tmp_path: Path):
    from cenarios_acerto_cnis import desvincular_snapshot_cnis

    db, client_id, link_id, _second_link_id, salary_id = _db_with_client(tmp_path)
    snapshot = desvincular_snapshot_cnis(capturar_snapshot_cnis(db, client_id))
    scenario = criar_cenario_acerto(
        snapshot,
        nome="Categoria e carência hipotéticas",
        responsavel="Advogado responsável",
        operacoes=[
            _op("CORRIGIR_TIPO_FILIADO", "VINCULO", link_id, "FACULTATIVO"),
            _op("CONFIRMAR_CARENCIA_REMUNERACAO", "REMUNERACAO", salary_id, True),
        ],
    )
    hypothetical = aplicar_cenario_acerto(snapshot, scenario)

    assert hypothetical["vinculos"][0]["tipo_filiado"] == "FACULTATIVO"
    salary = next(row for row in hypothetical["remuneracoes"] if row["id"] == salary_id)
    assert salary["carencia_confirmada"] == 1
    assert salary["status_validacao"] == "REVISADO"
    assert all(change["situacao_prova"] == "REFERENCIA_INFORMADA" for change in hypothetical["alteracoes"])
    with db.connection() as conn:
        original_link = conn.execute("SELECT tipo_filiado FROM vinculos WHERE id=?", (link_id,)).fetchone()
        original_salary = conn.execute("SELECT carencia_confirmada FROM remuneracoes WHERE id=?", (salary_id,)).fetchone()
    assert original_link["tipo_filiado"] != "FACULTATIVO"
    assert int(original_salary["carencia_confirmada"]) == 0


def test_tipo_filiado_desconhecido_e_bloqueado_na_hipotese(tmp_path: Path):
    db, client_id, link_id, _second_link_id, _salary_id = _db_with_client(tmp_path)
    snapshot = capturar_snapshot_cnis(db, client_id)
    with pytest.raises(ValueError, match="Tipo de filiado inválido"):
        criar_cenario_acerto(
            snapshot,
            nome="Tipo inválido",
            responsavel="Advogado responsável",
            operacoes=[_op("CORRIGIR_TIPO_FILIADO", "VINCULO", link_id, "CATEGORIA INVENTADA")],
        )


def test_cenario_cumulativo_pode_associar_salario_e_corrigir_vinculo_hipotetico(tmp_path: Path):
    from cenarios_acerto_cnis import desvincular_snapshot_cnis

    db, client_id, _link_id, _second_link_id, _salary_id = _db_with_client(tmp_path)
    snapshot = desvincular_snapshot_cnis(capturar_snapshot_cnis(db, client_id))
    operations = [
        _op(
            "INCLUIR_VINCULO_HIPOTETICO",
            "NOVO",
            None,
            {
                "descricao": "Período alegado pelo segurado",
                "categoria": "COMUM",
                "tipo_filiado": "EMPREGADO",
                "data_inicio": "2008-01-01",
                "data_fim": "2009-12-31",
                "especial_grau": None,
            },
        ),
        _op(
            "INCLUIR_REMUNERACAO_HIPOTETICA",
            "NOVO",
            None,
            {
                "competencia": "2008-01",
                "valor_centavos": 180000,
                "vinculo_id": -1,
            },
        ),
        _op("CORRIGIR_DATA_INICIO_VINCULO", "VINCULO", -1, "2007-12-01"),
        _op("CORRIGIR_VALOR_REMUNERACAO", "REMUNERACAO", -2, 190000),
    ]
    scenario = criar_cenario_acerto(
        snapshot,
        nome="Período e salário hipotéticos",
        responsavel="Advogado responsável",
        operacoes=operations,
    )
    hypothetical = aplicar_cenario_acerto(snapshot, scenario)

    added_link = next(row for row in hypothetical["vinculos"] if row["id"] == -1)
    added_salary = next(row for row in hypothetical["remuneracoes"] if row["id"] == -2)
    assert added_link["data_inicio"] == "2007-12-01"
    assert added_link["tipo_filiado"] == "EMPREGADO"
    assert added_salary["vinculo_id"] == -1
    assert added_salary["competencia"] == "2008-01"
    assert added_salary["valor_centavos"] == 190000
    assert added_salary["origem_cenario"] is True
    # A fotografia de origem continua sem os registros adicionados.
    assert all(row["id"] > 0 for row in snapshot["vinculos"])
    assert all(row["id"] > 0 for row in snapshot["remuneracoes"])


def test_vinculo_hipotetico_bloqueia_tipo_de_filiado_inventado(tmp_path: Path):
    db, client_id, _link_id, _second_link_id, _salary_id = _db_with_client(tmp_path)
    snapshot = capturar_snapshot_cnis(db, client_id)
    with pytest.raises(ValueError, match="Tipo de filiado do vínculo hipotético"):
        criar_cenario_acerto(
            snapshot,
            nome="Tipo de filiado inválido",
            responsavel="Advogado responsável",
            operacoes=[_op(
                "INCLUIR_VINCULO_HIPOTETICO",
                "NOVO",
                None,
                {
                    "descricao": "Período sem categoria confirmada",
                    "categoria": "COMUM",
                    "tipo_filiado": "CATEGORIA INVENTADA",
                    "data_inicio": "2008-01-01",
                    "data_fim": "2009-12-31",
                    "especial_grau": None,
                },
            )],
        )


def test_cenario_classifica_plano_de_contribuicao_sem_alterar_cnis_original(tmp_path: Path):
    db, client_id, _link_id, _second_link_id, salary_id = _db_with_client(tmp_path)
    snapshot = capturar_snapshot_cnis(db, client_id)
    scenario = criar_cenario_acerto(
        snapshot,
        nome="Confirmar plano normal CI",
        responsavel="Advogado responsável",
        operacoes=[
            _op(
                "CORRIGIR_PLANO_CONTRIBUICAO",
                "REMUNERACAO",
                salary_id,
                "CONTRIBUINTE_INDIVIDUAL_20",
            )
        ],
    )
    hypothetical = aplicar_cenario_acerto(snapshot, scenario)

    changed = next(row for row in hypothetical["remuneracoes"] if row["id"] == salary_id)
    assert changed["categoria_contribuicao"] == "CONTRIBUINTE_INDIVIDUAL_20"
    assert changed["plano_contribuicao"] == "CONTRIBUINTE_INDIVIDUAL_20"
    assert snapshot["remuneracoes"][0].get("categoria_contribuicao") is None

    with db.connection() as conn:
        original = conn.execute(
            "SELECT categoria_contribuicao, plano_contribuicao FROM remuneracoes WHERE id=?",
            (salary_id,),
        ).fetchone()
    assert original["categoria_contribuicao"] is None
    assert original["plano_contribuicao"] is None


def test_cenario_bloqueia_plano_de_contribuicao_inventado(tmp_path: Path):
    db, client_id, _link_id, _second_link_id, salary_id = _db_with_client(tmp_path)
    snapshot = capturar_snapshot_cnis(db, client_id)

    with pytest.raises(ValueError, match="Plano/categoria de contribuição"):
        criar_cenario_acerto(
            snapshot,
            nome="Plano inválido",
            responsavel="Advogado responsável",
            operacoes=[
                _op(
                    "CORRIGIR_PLANO_CONTRIBUICAO",
                    "REMUNERACAO",
                    salary_id,
                    "PLANO INVENTADO",
                )
            ],
        )

@pytest.mark.parametrize(
    "profile",
    [
        "CONTRIBUINTE_INDIVIDUAL_PRESTADOR_EMPRESA",
        "CONTRIBUINTE_INDIVIDUAL_PRESTADOR_COOPERATIVA",
    ],
)
def test_classificar_ci_prestador_no_cenario_nao_altera_cnis_original(
    tmp_path: Path, profile: str
):
    db, client_id, _link_id, _second_link_id, salary_id = _db_with_client(tmp_path)
    snapshot = capturar_snapshot_cnis(db, client_id)
    scenario = criar_cenario_acerto(
        snapshot,
        nome="Classificar atividade como CI prestador",
        responsavel="Advogado responsável",
        operacoes=[
            _op("CORRIGIR_PLANO_CONTRIBUICAO", "REMUNERACAO", salary_id, profile)
        ],
    )
    hypothetical = aplicar_cenario_acerto(snapshot, scenario)

    changed = next(
        row for row in hypothetical["remuneracoes"] if row["id"] == salary_id
    )
    assert changed["categoria_contribuicao"] == profile
    assert changed["plano_contribuicao"] == profile
    assert hypothetical["dados_gravados"] is False
    assert hypothetical["base_original_preservada"] is True
    with db.connection() as conn:
        original = conn.execute(
            "SELECT categoria_contribuicao, plano_contribuicao FROM remuneracoes WHERE id=?",
            (salary_id,),
        ).fetchone()
    assert original["categoria_contribuicao"] is None
    assert original["plano_contribuicao"] is None

