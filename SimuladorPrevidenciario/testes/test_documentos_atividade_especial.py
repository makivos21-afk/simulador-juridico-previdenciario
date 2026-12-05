from __future__ import annotations

import pytest

from database import Database, SCHEMA_VERSION


def _create_link(db: Database, client_id: int, *, include_in_calculation: int = 0) -> int:
    now = Database._now()
    with db.connection() as conn:
        cursor = conn.execute(
            """INSERT INTO vinculos
               (cliente_id, categoria, empregador, data_inicio, data_fim, especial_grau,
                incluir_calculo, status_revisao, criado_em, atualizado_em)
               VALUES (?, 'ESPECIAL', 'Empresa de teste anonimizada',
                       '2000-01-01', '2010-12-31', 25, ?, 'REVISADO', ?, ?)""",
            (client_id, include_in_calculation, now, now),
        )
        return int(cursor.lastrowid)


def _client(db: Database, name: str) -> int:
    return db.add_client(
        nome=name,
        cpf="12345678901" if name.endswith("A") else "10987654321",
        data_nascimento="1965-04-23",
        sexo="F",
        der="2026-12-01",
    )


def test_migracao_documental_especial_e_idempotente_sem_perder_vinculos(tmp_path):
    db = Database(tmp_path / "especial-docs-migration.sqlite3")
    db.initialize(seed=False)
    client_id = _client(db, "Teste A")
    link_id = _create_link(db, client_id)

    with db.connection() as conn:
        schema = conn.execute("SELECT valor FROM app_meta WHERE chave='schema_version'").fetchone()
        link_before = dict(conn.execute("SELECT * FROM vinculos WHERE id=?", (link_id,)).fetchone())
    assert schema["valor"] == str(SCHEMA_VERSION) == "14"

    db.initialize(seed=False)
    with db.connection() as conn:
        assert conn.execute("SELECT COUNT(*) FROM vinculos WHERE id=?", (link_id,)).fetchone()[0] == 1
        assert dict(conn.execute("SELECT * FROM vinculos WHERE id=?", (link_id,)).fetchone()) == link_before
        assert conn.execute("SELECT COUNT(*) FROM documentos_atividade_especial").fetchone()[0] == 0


def test_documentos_especiais_tem_vinculo_e_auditoria_sem_reconhecer_tempo(tmp_path):
    db = Database(tmp_path / "especial-docs-audit.sqlite3")
    db.initialize(seed=False)
    client_id = _client(db, "Teste A")
    link_id = _create_link(db, client_id, include_in_calculation=0)

    document_id = db.add_special_document(
        client_id, link_id,
        tipo_documento="PPP",
        identificacao="PPP eletrônico — registro fictício 001",
        emissor="Empresa fictícia",
        data_emissao="2024-05-10",
        periodo_inicio="2000-01-01",
        periodo_fim="2010-12-31",
        agente_nocivo="Ruído (informado no documento)",
        criterio_avaliacao="QUANTITATIVO",
        intensidade_concentracao="86,5",
        unidade_medida="dB(A)",
        metodologia="Método descrito no documento",
        exposicao_habitual_permanente="NAO_INFORMADO",
        epi_epc_resumo="Documento informa EPI; eficácia pendente de análise",
        responsavel_tecnico="Responsável técnico fictício",
        registro_profissional="Registro fictício",
        status_conferencia="METADADOS_CONFERIDOS",
    )
    records = db.list_special_documents(client_id, link_id)
    assert len(records) == 1
    assert records[0]["id"] == document_id
    assert records[0]["status_conferencia"] == "METADADOS_CONFERIDOS"

    db.update_special_document(
        client_id, link_id, document_id,
        status_conferencia="DIVERGENCIA",
        observacoes="Diferença entre período declarado e documento de apoio.",
    )
    records = db.list_special_documents(client_id, link_id)
    assert records[0]["status_conferencia"] == "DIVERGENCIA"
    assert "Diferença" in records[0]["observacoes"]

    with db.connection() as conn:
        link = conn.execute(
            "SELECT categoria, especial_grau, incluir_calculo FROM vinculos WHERE id=?",
            (link_id,),
        ).fetchone()
        actions = [
            row["acao"] for row in conn.execute(
                """SELECT acao FROM historico_alteracoes
                   WHERE tabela='documentos_atividade_especial' AND registro_id=?
                   ORDER BY id""",
                (document_id,),
            ).fetchall()
        ]
    assert tuple(link) == ("ESPECIAL", 25, 0)
    assert actions == ["REGISTRO_DOCUMENTAL", "ATUALIZACAO_DOCUMENTAL"]


def test_documento_especial_rejeita_dados_invalidos_e_vinculo_de_outro_cliente(tmp_path):
    db = Database(tmp_path / "especial-docs-validation.sqlite3")
    db.initialize(seed=False)
    owner_id = _client(db, "Teste A")
    other_id = _client(db, "Teste B")
    link_id = _create_link(db, owner_id)

    with pytest.raises(ValueError, match="fim do período"):
        db.add_special_document(
            owner_id, link_id,
            tipo_documento="LTCAT",
            identificacao="LTCAT fictício",
            periodo_inicio="2010-01-01",
            periodo_fim="2009-12-31",
        )
    with pytest.raises(ValueError, match="formato AAAA-MM-DD"):
        db.add_special_document(
            owner_id, link_id,
            tipo_documento="PPP",
            identificacao="PPP inválido",
            data_emissao="31/12/2020",
        )
    with pytest.raises(LookupError, match="Vínculo não encontrado"):
        db.add_special_document(
            other_id, link_id,
            tipo_documento="PPP",
            identificacao="Tentativa indevida",
        )


def test_excluir_vinculo_remove_registros_documentais_e_preserva_auditoria(tmp_path):
    db = Database(tmp_path / "especial-docs-cascade.sqlite3")
    db.initialize(seed=False)
    client_id = _client(db, "Teste A")
    link_id = _create_link(db, client_id)
    document_id = db.add_special_document(
        client_id, link_id,
        tipo_documento="LTCAT",
        identificacao="LTCAT fictício",
    )
    with db.connection() as conn:
        conn.execute("DELETE FROM vinculos WHERE id=?", (link_id,))
        assert conn.execute(
            "SELECT COUNT(*) FROM documentos_atividade_especial WHERE id=?",
            (document_id,),
        ).fetchone()[0] == 0
        audit = conn.execute(
            """SELECT COUNT(*) FROM historico_alteracoes
               WHERE tabela='documentos_atividade_especial' AND registro_id=?""",
            (document_id,),
        ).fetchone()[0]
    assert audit == 1



def test_pdf_lista_documentos_tecnicos_sem_reconhecer_atividade_especial(tmp_path):
    import pymupdf
    from gerador_pdf import gerar_relatorio_previdenciario

    db = Database(tmp_path / "pdf-documentos-especiais.sqlite3")
    db.initialize(seed=True)
    client_id = _client(db, "Teste A")
    link_id = _create_link(db, client_id, include_in_calculation=0)
    db.add_special_document(
        client_id, link_id,
        tipo_documento="PPP",
        identificacao="PPP eletrônico fictício 2026",
        emissor="Empresa de teste",
        data_emissao="2026-05-10",
        periodo_inicio="2000-01-01",
        periodo_fim="2010-12-31",
        agente_nocivo="Ruído — dado declarado no PPP",
        criterio_avaliacao="QUANTITATIVO",
        intensidade_concentracao="86,5",
        unidade_medida="dB(A)",
        metodologia="Técnica declarada no documento",
        exposicao_habitual_permanente="NAO_INFORMADO",
        epi_epc_resumo="EPI informado; eficácia não analisada",
        responsavel_tecnico="Responsável técnico fictício",
        registro_profissional="Registro fictício",
        status_conferencia="METADADOS_CONFERIDOS",
    )
    registered = db.list_special_documents_for_client(client_id)
    assert len(registered) == 1
    assert registered[0]["identificacao"] == "PPP eletrônico fictício 2026"

    destination = tmp_path / "relatorio-documentos-especiais.pdf"
    gerar_relatorio_previdenciario(db, client_id, destination)

    with pymupdf.open(destination) as document:
        content = "\n".join(page.get_text() for page in document)

    assert "Documentos técnicos registrados" in content
    assert "Auditoria automática do CNIS" in content
    assert "Total de achados catalogados nesta geração do relatório: 0" in content
    assert "PPP eletrônico fictício 2026" in content
    assert "Ruído" in content
    assert "86,5" in content
    assert "Metadados conferidos" in content
    assert "não comprova a exposição" in content
    with db.connection() as conn:
        link = conn.execute(
            "SELECT incluir_calculo, especial_grau FROM vinculos WHERE id=?",
            (link_id,),
        ).fetchone()
    assert tuple(link) == (0, 25)
