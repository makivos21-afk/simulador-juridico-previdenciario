from __future__ import annotations

from pathlib import Path
import sqlite3

from database import Database
from integracao_calculos import analisar_cliente


def test_competencias_sem_salario_nao_entram_na_carencia_mesmo_revisadas(tmp_path: Path) -> None:
    db = Database(tmp_path / "integracao-cnis.sqlite3")
    db.initialize(seed=False)
    client_id = db.add_client(
        nome="Segurado Teste",
        cpf="12345678901",
        data_nascimento="1965-04-23",
        sexo="M",
        der="2010-12-01",
    )
    now = "2026-12-01T12:00:00-03:00"
    with db.connection() as conn:
        cursor = conn.execute(
            """INSERT INTO vinculos
               (cliente_id, categoria, tipo_filiado, data_inicio, data_fim,
                incluir_calculo, status_revisao, criado_em, atualizado_em)
               VALUES (?, 'COMUM', 'EMPREGADO', '2000-01-01', '2015-12-31',
                       1, 'REVISADO', ?, ?)""",
            (client_id, now, now),
        )
        link_id = int(cursor.lastrowid)

    rows = [
        # Competência válida e revisada: entra na carência.
        ("2010-01", 150000, "REVISADO", 0),
        # Ausência registrada: não entra nem após marcação como REVISADO.
        ("2010-02", 0, "REVISADO", 1),
        # Ausência ainda pendente: aparece nos dois indicadores, mas não entra.
        ("2010-03", 0, "PENDENTE_CONFERENCIA", 1),
        # Salário legível, mas ainda pendente: também não entra.
        ("2010-04", 150000, "PENDENTE_CONFERENCIA", 0),
    ]

    with db.connection() as conn:
        for competencia, valor, status, ausente in rows:
            conn.execute(
                """
                INSERT INTO remuneracoes
                    (cliente_id, vinculo_id, competencia, valor_centavos,
                     status_validacao, descartar, salario_contribuicao_ausente,
                     criado_em, atualizado_em)
                VALUES (?, ?, ?, ?, ?, 0, ?, ?, ?)
                """,
                (client_id, link_id, competencia, valor, status, ausente, now, now),
            )

    result = analisar_cliente(db, client_id, data_referencia="2010-12-01")

    assert result["carencia_meses"] == 1
    assert result["remuneracoes_revisadas"] == 1
    assert result["competencias_sem_salario_identificado"] == 2
    assert result["competencias_pendentes_revisao"] == 2
    assert result["competencias_excluidas"] == 0
    assert any("2 competência(s) sem salário de contribuição identificado" in warning
               for warning in result["avisos"])
    assert any("2 competência(s) não revisada(s)" in warning
               for warning in result["avisos"])


def test_vinculo_mais_antigo_pendente_impede_confirmar_primeira_filiacao_posterior(tmp_path: Path) -> None:
    db = Database(tmp_path / "primeira-filiacao-pendente.sqlite3")
    db.initialize(seed=False)
    client_id = db.add_client(
        nome="Segurado Teste",
        cpf="12345678901",
        data_nascimento="1960-01-01",
        sexo="M",
        der="2026-12-01",
    )
    now = "2026-12-02T12:00:00-03:00"

    with db.connection() as conn:
        conn.execute(
            """
            INSERT INTO vinculos
                (cliente_id, categoria, data_inicio, data_fim, incluir_calculo,
                 status_revisao, criado_em, atualizado_em)
            VALUES (?, 'COMUM', '1980-01-01', '1990-12-31', 1,
                    'PENDENTE_CONFERENCIA', ?, ?)
            """,
            (client_id, now, now),
        )
        reviewed = conn.execute(
            """
            INSERT INTO vinculos
                (cliente_id, categoria, data_inicio, data_fim, incluir_calculo,
                 status_revisao, criado_em, atualizado_em)
            VALUES (?, 'COMUM', '2020-01-01', '2026-12-01', 1,
                    'REVISADO', ?, ?)
            """,
            (client_id, now, now),
        )
        reviewed_link_id = int(reviewed.lastrowid)
        conn.execute(
            """
            INSERT INTO remuneracoes
                (cliente_id, vinculo_id, competencia, valor_centavos,
                 status_validacao, descartar, salario_contribuicao_ausente,
                 criado_em, atualizado_em)
            VALUES (?, ?, '2020-01', 200000, 'REVISADO', 0, 0, ?, ?)
            """,
            (client_id, reviewed_link_id, now, now),
        )

    result = analisar_cliente(db, client_id, data_referencia="2026-12-01")

    assert result["primeira_filiacao"] == "1980-01-01"
    assert result["primeira_filiacao_confirmada"] is None
    assert any(
        "vínculo mais antigo não revisado" in warning
        and "Salários ou competências isoladas" in warning
        for warning in result["avisos"]
    )
    permanent = next(
        item for item in result["regras"]
        if item.regra == "Regra permanente — aposentadoria urbana por idade (art. 19)"
    )
    assert any(
        "primeira filiação ao RGPS após 12/11/2019" in warning
        for warning in permanent.observacoes
    )
    assert any(
        "tempo mínimo: 20 anos" in warning
        for warning in permanent.observacoes
    )


def test_competencia_salarial_sozinha_nao_confirma_primeira_filiacao(tmp_path: Path) -> None:
    db = Database(tmp_path / "primeira-filiacao-salario.sqlite3")
    db.initialize(seed=False)
    client_id = db.add_client(
        nome="Segurado Teste",
        cpf="12345678901",
        data_nascimento="1960-01-01",
        sexo="M",
        der="2026-12-01",
    )
    now = "2026-12-02T12:00:00-03:00"
    with db.connection() as conn:
        conn.execute(
            """
            INSERT INTO remuneracoes
                (cliente_id, vinculo_id, competencia, valor_centavos,
                 status_validacao, descartar, salario_contribuicao_ausente,
                 criado_em, atualizado_em)
            VALUES (?, NULL, '2020-01', 200000, 'REVISADO', 0, 0, ?, ?)
            """,
            (client_id, now, now),
        )

    result = analisar_cliente(db, client_id, data_referencia="2026-12-01")

    assert result["primeira_filiacao"] is None
    assert result["primeira_filiacao_confirmada"] is None
    assert any(
        "competência salarial isolada não comprova" in warning
        for warning in result["avisos"]
    )


def test_competencia_antes_do_primeiro_vinculo_impede_confirmar_filiacao_posterior(tmp_path: Path) -> None:
    db = Database(tmp_path / "filiacao-competencia-anterior.sqlite3")
    db.initialize(seed=False)
    client_id = db.add_client(
        nome="Segurado Teste",
        cpf="12345678901",
        data_nascimento="1960-01-01",
        sexo="M",
        der="2026-12-01",
    )
    now = "2026-12-02T12:00:00-03:00"

    with db.connection() as conn:
        conn.execute(
            """
            INSERT INTO vinculos
                (cliente_id, categoria, data_inicio, data_fim, incluir_calculo,
                 status_revisao, criado_em, atualizado_em)
            VALUES (?, 'COMUM', '2020-01-01', '2026-12-01', 1,
                    'REVISADO', ?, ?)
            """,
            (client_id, now, now),
        )
        conn.execute(
            """
            INSERT INTO remuneracoes
                (cliente_id, vinculo_id, competencia, valor_centavos,
                 status_validacao, descartar, salario_contribuicao_ausente,
                 criado_em, atualizado_em)
            VALUES (?, NULL, '2018-12', 150000, 'REVISADO', 0, 0, ?, ?)
            """,
            (client_id, now, now),
        )

    result = analisar_cliente(db, client_id, data_referencia="2026-12-01")

    assert result["primeira_filiacao"] == "2020-01-01"
    assert result["primeira_filiacao_confirmada"] is None
    assert any(
        "antecedem o primeiro vínculo registrado" in warning
        for warning in result["avisos"]
    )
    assert not any(
        "Primeira filiação confirmada por vínculo revisado" in warning
        for warning in result["avisos"]
    )



def test_triagem_modalidades_nao_reconhece_tempo_e_exibe_checklists():
    from integracao_calculos import resumir_periodos_nao_urbanos

    rows = [
        {
            "id": 1, "categoria": "ESPECIAL", "especial_grau": 25,
            "data_inicio": "2000-01-01", "data_fim": "2020-12-31",
            "status_revisao": "REVISADO", "incluir_calculo": 1,
        },
        {
            "id": 2, "categoria": "RURAL", "rural": 1, "tipo_filiado": "SEGURADO_ESPECIAL",
            "data_inicio": "1990-01-01", "data_fim": "2000-12-31",
            "status_revisao": "REVISADO", "incluir_calculo": 1,
        },
        {
            "id": 3, "categoria": "COMUM", "magisterio": 1,
            "data_inicio": "2005-01-01", "data_fim": "2025-12-31",
            "status_revisao": "REVISADO", "incluir_calculo": 1,
        },
        {
            "id": 4, "categoria": "COMUM", "pcd": 1,
            "data_inicio": "2007-01-01", "data_fim": None,
            "status_revisao": "REVISADO", "incluir_calculo": 1,
        },
    ]

    result = resumir_periodos_nao_urbanos(rows)
    assert len(result) == 4
    by_id = {item["vinculo_id"]: item for item in result}

    expected = {
        1: ("ESPECIAL", "PPP", "LTCAT"),
        2: ("RURAL", "autodeclaração", "cadastro"),
        3: ("MAGISTERIO", "funções", "educação infantil"),
        4: ("PCD", "início da deficiência", "avaliação"),
    }
    for link_id, (modality, *markers) in expected.items():
        item = by_id[link_id]
        triage = item["triagens_modalidade"][0]
        assert triage["modalidade"] == modality
        assert triage["status"] == "NAO_HOMOLOGADO_DOCUMENTACAO_NAO_ESTRUTURADA"
        assert triage["pode_somar_tempo_automaticamente"] is False
        assert triage["pode_concluir_direito"] is False
        checklist = " ".join(triage["dados_a_conferir"] + triage["documentos_para_conferir"]).casefold()
        for marker in markers:
            assert marker.casefold() in checklist
        assert item["tempo_reconhecido_dias"] == 0
        assert item["tempo_reconhecido_meses"] == 0


def test_triagem_modalidades_respeita_exclusao_revisao_e_datas_invalidas():
    from integracao_calculos import resumir_periodos_nao_urbanos

    rows = [
        {
            "id": 1, "categoria": "ESPECIAL", "especial_grau": 25,
            "data_inicio": "2000-01-01", "data_fim": "2020-01-01",
            "status_revisao": "REVISADO", "incluir_calculo": 0,
        },
        {
            "id": 2, "categoria": "RURAL", "rural": 1,
            "data_inicio": "1990-01-01", "data_fim": "2000-01-01",
            "status_revisao": "PENDENTE_CONFERENCIA", "incluir_calculo": 1,
        },
        {
            "id": 3, "categoria": "COMUM", "pcd": 1,
            "data_inicio": "data inválida", "data_fim": None,
            "status_revisao": "REVISADO", "incluir_calculo": 1,
        },
    ]
    result = resumir_periodos_nao_urbanos(rows)
    by_id = {item["vinculo_id"]: item for item in result}
    assert by_id[1]["status_triagem"] == "EXCLUIDO_DA_SIMULACAO"
    assert by_id[2]["status_triagem"] == "PENDENTE_REVISAO_DO_VINCULO"
    assert by_id[3]["status_triagem"] == "DATAS_INVALIDAS"
    assert by_id[3]["erros_datas"] == ["data inicial ausente ou inválida"]
    assert all(
        triage["pode_somar_tempo_automaticamente"] is False
        for item in result for triage in item["triagens_modalidade"]
    )



def test_previa_automatica_usa_cnis_com_confianca_media_sem_alterar_status(tmp_path: Path) -> None:
    db = Database(tmp_path / "previsao-automatica-cnis.sqlite3")
    db.initialize(seed=True)
    client_id = db.add_client(
        nome="Cliente fictício automático",
        cpf="12345678901",
        data_nascimento="1960-01-01",
        sexo="F",
        der="2026-12-01",
    )
    now = Database._now()
    with db.connection() as conn:
        link_cursor = conn.execute(
            """INSERT INTO vinculos
               (cliente_id, categoria, empregador, data_inicio, data_fim,
                tipo_filiado, sequencia_cnis, confianca_extracao, indicador_cnis,
                incluir_calculo, status_revisao, observacoes, criado_em, atualizado_em)
               VALUES (?, 'COMUM', 'Empresa fictícia', '2024-01-01', '2025-12-31',
                       'EMPREGADO', 1, 'MEDIA', NULL, 0, 'PENDENTE_CONFERENCIA',
                       ?, ?, ?)""",
            (client_id, '{"documento_cnis_id":7,"confianca_extracao":"MEDIA","indicadores":[]}', now, now),
        )
        link_id = int(link_cursor.lastrowid)
        conn.execute(
            """INSERT INTO remuneracoes
               (cliente_id, vinculo_id, competencia, valor_centavos, indicador_cnis,
                origem, status_validacao, descartar, salario_contribuicao_ausente,
                observacoes, criado_em, atualizado_em, tipo_lancamento)
               VALUES (?, ?, '2024-01', 150000, NULL, 'CNIS_PDF_OCR',
                       'PENDENTE_CONFERENCIA', 0, 0, ?, ?, ?, 'REMUNERACAO')""",
            (
                client_id, link_id,
                '{"documento_cnis_id":7,"confianca_extracao":"MEDIA","indicadores":[],"codigos_alerta_validacao":[]}',
                now, now,
            ),
        )

    standard = analisar_cliente(db, client_id, data_referencia="2026-12-01")
    automatic = analisar_cliente(
        db, client_id, data_referencia="2026-12-01", modo_automatico=True,
    )

    assert standard["vinculos_selecionados"] == 0
    assert automatic["vinculos_selecionados"] == 1
    assert automatic["vinculos_cnis_automaticos"] == 1
    assert automatic["remuneracoes_cnis_automaticas"] == 1
    assert automatic["modo_analise"] == "AUTOMATICO_PRELIMINAR"
    assert automatic["rmi_disponivel"] is False
    with db.connection() as conn:
        link = conn.execute(
            "SELECT incluir_calculo, status_revisao FROM vinculos WHERE id=?",
            (link_id,),
        ).fetchone()
        salary = conn.execute(
            "SELECT status_validacao FROM remuneracoes WHERE cliente_id=?",
            (client_id,),
        ).fetchone()
    assert tuple(link) == (0, "PENDENTE_CONFERENCIA")
    assert salary["status_validacao"] == "PENDENTE_CONFERENCIA"


def test_previa_automatica_bloqueia_baixa_confianca_e_indicador_pendencia(tmp_path: Path) -> None:
    db = Database(tmp_path / "previsao-automatica-bloqueios.sqlite3")
    db.initialize(seed=True)
    client_id = db.add_client(
        nome="Cliente fictício bloqueios",
        cpf="10987654321",
        data_nascimento="1960-01-01",
        sexo="M",
        der="2026-12-01",
    )
    now = Database._now()
    with db.connection() as conn:
        conn.execute(
            """INSERT INTO vinculos
               (cliente_id, categoria, empregador, data_inicio, data_fim, sequencia_cnis,
                confianca_extracao, incluir_calculo, status_revisao, observacoes,
                criado_em, atualizado_em)
               VALUES (?, 'COMUM', 'Empresa baixa confiança', '2020-01-01', '2021-12-31',
                       1, 'BAIXA', 0, 'PENDENTE_CONFERENCIA', ?, ?, ?)""",
            (client_id, '{"documento_cnis_id":8,"confianca_extracao":"BAIXA"}', now, now),
        )
        conn.execute(
            """INSERT INTO vinculos
               (cliente_id, categoria, empregador, data_inicio, data_fim, sequencia_cnis,
                confianca_extracao, indicador_cnis, incluir_calculo, status_revisao,
                observacoes, criado_em, atualizado_em)
               VALUES (?, 'COMUM', 'Empresa PEXT', '2022-01-01', '2024-12-31',
                       2, 'ALTA', 'PEXT', 0, 'PENDENTE_CONFERENCIA', ?, ?, ?)""",
            (client_id, '{"documento_cnis_id":8,"confianca_extracao":"ALTA","indicadores":["PEXT"]}', now, now),
        )

    result = analisar_cliente(db, client_id, data_referencia="2026-12-01", modo_automatico=True)
    assert result["vinculos_cnis_automaticos"] == 0
    assert result["vinculos_cnis_bloqueados"] == 2
    assert result["vinculos_selecionados"] == 0



def test_previa_automatica_bloqueia_sequencia_cnis_repetida(tmp_path: Path) -> None:
    db = Database(tmp_path / "previsao-sequencia-repetida.sqlite3")
    db.initialize(seed=True)
    client_id = db.add_client(
        nome="Cliente fictício sequência repetida",
        cpf="12345678901",
        data_nascimento="1960-01-01",
        sexo="F",
        der="2026-12-01",
    )
    now = Database._now()
    with db.connection() as conn:
        ids = []
        for start, end in [("2020-01-01", "2021-12-31"), ("2022-01-01", "2023-12-31")]:
            cur = conn.execute(
                """INSERT INTO vinculos
                   (cliente_id, categoria, empregador, data_inicio, data_fim,
                    sequencia_cnis, confianca_extracao, incluir_calculo,
                    status_revisao, observacoes, criado_em, atualizado_em)
                   VALUES (?, 'COMUM', 'Empregador sintético', ?, ?, 44,
                           'ALTA', 0, 'PENDENTE_CONFERENCIA', ?, ?, ?)""",
                (client_id, start, end,
                 '{"documento_cnis_id":31,"confianca_extracao":"ALTA","indicadores":[]}',
                 now, now),
            )
            ids.append(int(cur.lastrowid))
        conn.execute(
            """INSERT INTO remuneracoes
               (cliente_id, vinculo_id, sequencia_cnis, competencia, valor_centavos,
                origem, status_validacao, descartar, salario_contribuicao_ausente,
                observacoes, criado_em, atualizado_em, tipo_lancamento)
               VALUES (?, ?, 44, '2020-02', 180000, 'CNIS_PDF',
                       'PENDENTE_CONFERENCIA', 0, 0, ?, ?, ?, 'REMUNERACAO')""",
            (client_id, ids[0],
             '{"documento_cnis_id":31,"sequencia_cnis":44,"confianca_extracao":"ALTA","indicadores":[],"codigos_alerta_validacao":[]}',
             now, now),
        )

    result = analisar_cliente(
        db, client_id, data_referencia="2026-12-01", modo_automatico=True,
    )

    assert result["vinculos_selecionados"] == 0
    assert result["vinculos_cnis_automaticos"] == 0
    assert result["remuneracoes_cnis_automaticas"] == 0
    assert any("bloqueados" in warning for warning in result["avisos"])
    with db.connection() as conn:
        rows = conn.execute(
            "SELECT incluir_calculo, status_revisao FROM vinculos WHERE cliente_id=?",
            (client_id,),
        ).fetchall()
        salary = conn.execute(
            "SELECT sequencia_cnis, status_validacao FROM remuneracoes WHERE cliente_id=?",
            (client_id,),
        ).fetchone()
    assert all(tuple(row) == (0, "PENDENTE_CONFERENCIA") for row in rows)
    assert tuple(salary) == (44, "PENDENTE_CONFERENCIA")


def test_previa_automatica_bloqueia_salario_com_sequencia_divergente(tmp_path: Path) -> None:
    db = Database(tmp_path / "previsao-sequencia-divergente.sqlite3")
    db.initialize(seed=True)
    client_id = db.add_client(
        nome="Cliente fictício sequência divergente",
        cpf="10987654321",
        data_nascimento="1960-01-01",
        sexo="M",
        der="2026-12-01",
    )
    now = Database._now()
    with db.connection() as conn:
        cur = conn.execute(
            """INSERT INTO vinculos
               (cliente_id, categoria, empregador, data_inicio, data_fim,
                sequencia_cnis, confianca_extracao, incluir_calculo,
                status_revisao, observacoes, criado_em, atualizado_em)
               VALUES (?, 'COMUM', 'Empregador sintético', '2020-01-01', '2022-12-31',
                       10, 'ALTA', 0, 'PENDENTE_CONFERENCIA', ?, ?, ?)""",
            (client_id,
             '{"documento_cnis_id":32,"confianca_extracao":"ALTA","indicadores":[]}',
             now, now),
        )
        link_id = int(cur.lastrowid)
        conn.execute(
            """INSERT INTO remuneracoes
               (cliente_id, vinculo_id, sequencia_cnis, competencia, valor_centavos,
                origem, status_validacao, descartar, salario_contribuicao_ausente,
                observacoes, criado_em, atualizado_em, tipo_lancamento)
               VALUES (?, ?, 99, '2020-02', 180000, 'CNIS_PDF',
                       'PENDENTE_CONFERENCIA', 0, 0, ?, ?, ?, 'REMUNERACAO')""",
            (client_id, link_id,
             '{"documento_cnis_id":32,"sequencia_cnis":99,"confianca_extracao":"ALTA","indicadores":[],"codigos_alerta_validacao":[]}',
             now, now),
        )

    result = analisar_cliente(
        db, client_id, data_referencia="2026-12-01", modo_automatico=True,
    )

    assert result["vinculos_cnis_automaticos"] == 1
    assert result["remuneracoes_cnis_automaticas"] == 0
    with db.connection() as conn:
        row = conn.execute(
            "SELECT sequencia_cnis, status_validacao FROM remuneracoes WHERE cliente_id=?",
            (client_id,),
        ).fetchone()
    assert tuple(row) == (99, "PENDENTE_CONFERENCIA")



def test_analisar_cliente_expoe_base_de_projecao_somente_quando_solicitada(tmp_path: Path) -> None:
    db = Database(tmp_path / "base-projecao.sqlite3")
    db.initialize(seed=False)
    client_id = db.add_client(
        nome="Segurado Teste",
        cpf="12345678901",
        data_nascimento="1965-01-01",
        sexo="M",
        der="2026-12-03",
    )
    now = "2026-12-03T12:00:00-03:00"
    with db.connection() as conn:
        link = conn.execute(
            """
            INSERT INTO vinculos
                (cliente_id, categoria, data_inicio, data_fim, incluir_calculo,
                 status_revisao, criado_em, atualizado_em)
            VALUES (?, 'COMUM', '2000-01-01', NULL, 1, 'REVISADO', ?, ?)
            """,
            (client_id, now, now),
        )
        link_id = int(link.lastrowid)
        conn.execute(
            """
            INSERT INTO remuneracoes
                (cliente_id, vinculo_id, competencia, valor_centavos,
                 status_validacao, descartar, salario_contribuicao_ausente,
                 criado_em, atualizado_em)
            VALUES (?, ?, '2026-11', 300000, 'REVISADO', 0, 0, ?, ?)
            """,
            (client_id, link_id, now, now),
        )

    normal = analisar_cliente(db, client_id, data_referencia="2026-12-03")
    with_base = analisar_cliente(
        db, client_id, data_referencia="2026-12-03",
        modo_automatico=True, incluir_base_projecao=True,
    )
    assert "base_projecao" not in normal
    assert with_base["base_projecao"]["nascimento"] == "1965-01-01"
    assert with_base["base_projecao"]["sexo"] == "M"
    assert with_base["base_projecao"]["periodos"][0]["inicio"] == "2000-01-01"
    assert with_base["base_projecao"]["salarios"][0]["competencia"] == "2026-11"

def test_conversao_especial_exige_confirmacao_manual_e_nao_acrescenta_carencia(tmp_path: Path) -> None:
    db = Database(tmp_path / "conversao-especial-confirmada.sqlite3")
    db.initialize(seed=True)
    client_id = db.add_client(
        nome="Segurado Especial Sintético",
        cpf="12345678901",
        data_nascimento="1960-01-01",
        sexo="M",
        der="2026-12-01",
    )
    now = Database._now()
    with db.connection() as conn:
        conn.execute(
            """INSERT INTO vinculos
               (cliente_id, categoria, empregador, data_inicio, data_fim,
                especial_grau, especial_conversao_confirmada, incluir_calculo,
                status_revisao, criado_em, atualizado_em)
               VALUES (?, 'ESPECIAL', 'Empresa sintética', '2000-01-01', '2000-12-31',
                       20, 1, 1, 'REVISADO', ?, ?)""",
            (client_id, now, now),
        )

    result = analisar_cliente(db, client_id, data_referencia="2026-12-01")

    assert result["tempo_dias_sem_conversao_especial"] == 366
    assert result["tempo_dias"] == 640
    assert result["dias_acrescidos_conversao_especial"] == 274
    assert result["vinculos_especiais_com_conversao_confirmada"] == 1
    assert result["carencia_meses"] == 0
    assert any(
        "não acrescenta carência" in aviso
        for aviso in result["avisos"]
    )


def test_conversao_especial_nao_confirmada_conta_apenas_de_data_a_data(tmp_path: Path) -> None:
    db = Database(tmp_path / "conversao-especial-nao-confirmada.sqlite3")
    db.initialize(seed=True)
    client_id = db.add_client(
        nome="Segurado Especial Sintético",
        cpf="12345678901",
        data_nascimento="1960-01-01",
        sexo="F",
        der="2026-12-01",
    )
    now = Database._now()
    with db.connection() as conn:
        conn.execute(
            """INSERT INTO vinculos
               (cliente_id, categoria, empregador, data_inicio, data_fim,
                especial_grau, especial_conversao_confirmada, incluir_calculo,
                status_revisao, criado_em, atualizado_em)
               VALUES (?, 'ESPECIAL', 'Empresa sintética', '2000-01-01', '2000-12-31',
                       25, 0, 1, 'REVISADO', ?, ?)""",
            (client_id, now, now),
        )

    result = analisar_cliente(db, client_id, data_referencia="2026-12-01")

    assert result["tempo_dias_sem_conversao_especial"] == 366
    assert result["tempo_dias"] == 366
    assert result["dias_acrescidos_conversao_especial"] == 0
    assert result["vinculos_especiais_sem_conversao_confirmada"] == 1

def test_base_projecao_preserva_confirmacao_de_conversao_especial(tmp_path: Path) -> None:
    db = Database(tmp_path / "base-projecao-especial.sqlite3")
    db.initialize(seed=True)
    client_id = db.add_client(
        nome="Segurado de teste",
        cpf="12345678901",
        data_nascimento="1960-01-01",
        sexo="M",
        der="2026-12-01",
    )
    now = Database._now()
    with db.connection() as conn:
        conn.execute(
            """INSERT INTO vinculos
               (cliente_id, categoria, data_inicio, data_fim, especial_grau,
                especial_conversao_confirmada, incluir_calculo, status_revisao,
                criado_em, atualizado_em)
               VALUES (?, 'ESPECIAL', '2000-01-01', '2000-12-31', 20, 1, 1,
                       'REVISADO', ?, ?)""",
            (client_id, now, now),
        )

    result = analisar_cliente(
        db, client_id, data_referencia="2026-12-01",
        modo_automatico=True, incluir_base_projecao=True,
    )

    assert result["base_projecao"]["periodos"][0]["categoria"] == "ESPECIAL"
    assert result["base_projecao"]["periodos"][0]["especial_grau"] == 20
    assert result["base_projecao"]["periodos"][0]["especial_conversao_confirmada"] is True



def test_previa_especial_so_computa_com_confirmacao_profissional_expressa(tmp_path: Path) -> None:
    db = Database(tmp_path / "aposentadoria-especial-reconhecimento.sqlite3")
    db.initialize(seed=False)
    client_id = db.add_client(
        nome="Segurado Teste",
        cpf="12345678901",
        data_nascimento="1960-01-01",
        sexo="M",
        der="2026-12-01",
    )
    now = Database._now()
    with db.connection() as conn:
        cursor = conn.execute(
            """INSERT INTO vinculos
               (cliente_id, categoria, data_inicio, data_fim, especial_grau,
                especial_conversao_confirmada, especial_reconhecimento_confirmado,
                incluir_calculo, status_revisao, criado_em, atualizado_em)
               VALUES (?, 'ESPECIAL', '1990-01-01', '2020-12-31', 25, 0, 0, 1,
                       'REVISADO', ?, ?)""",
            (client_id, now, now),
        )
        link_id = int(cursor.lastrowid)

    pending = analisar_cliente(db, client_id, data_referencia="2026-12-01")
    pending_special = pending["aposentadoria_especial"]
    assert pending_special["tempo_especial"]["status"] == "PENDENTE_REVISAO_ESPECIAL"
    assert pending_special["tempo_especial"]["dias_equivalentes"] == 0
    assert pending_special["tempo_especial"]["dias_pendentes_revisao"] > 0
    assert pending_special["regra_transicao_art21"]["elegivel"] is None

    with db.connection() as conn:
        conn.execute(
            "UPDATE vinculos SET especial_reconhecimento_confirmado=1 WHERE id=?",
            (link_id,),
        )

    reviewed = analisar_cliente(db, client_id, data_referencia="2026-12-01")
    reviewed_special = reviewed["aposentadoria_especial"]
    assert reviewed_special["tempo_especial"]["status"] == "APURADO"
    assert reviewed_special["tempo_especial"]["dias_equivalentes"] > 0
    assert reviewed_special["tempo_especial"]["dias_pendentes_revisao"] == 0
    # Sem extrato de remunerações/carência nesta fixture, o motor não deve
    # declarar carência definitivamente não cumprida: mantém pendência documental.
    assert reviewed_special["direito_adquirido"]["status"] == "PENDENTE_CARENCIA_COM_REGISTROS_NAO_REVISTOS"
    assert reviewed_special["rmi_homologada"] is False


def test_previa_expoe_carencia_pendente_para_projecao_sem_promover_dados(tmp_path: Path) -> None:
    db = Database(tmp_path / "projecao-carencia-pendente.sqlite3")
    db.initialize(seed=True)
    client_id = db.add_client(
        nome="Segurado com CNIS pendente",
        cpf="12345678901",
        data_nascimento="1965-01-01",
        sexo="M",
        der="2026-12-01",
    )
    now = Database._now()
    with db.connection() as conn:
        link = conn.execute(
            """INSERT INTO vinculos
               (cliente_id, categoria, data_inicio, data_fim, incluir_calculo,
                status_revisao, confianca_extracao, observacoes, criado_em, atualizado_em)
               VALUES (?, 'COMUM', '2000-01-01', NULL, 0, 'PENDENTE_CONFERENCIA',
                       'BAIXA', ?, ?, ?)""",
            (
                client_id,
                '{"documento_cnis_id":77,"confianca_extracao":"BAIXA","indicadores":[]}',
                now, now,
            ),
        )
        link_id = int(link.lastrowid)
        conn.execute(
            """INSERT INTO remuneracoes
               (cliente_id, vinculo_id, competencia, valor_centavos, status_validacao,
                descartar, salario_contribuicao_ausente, observacoes, criado_em, atualizado_em)
               VALUES (?, ?, '2020-01', 200000, 'PENDENTE_CONFERENCIA',
                       0, 0, ?, ?, ?)""",
            (
                client_id, link_id,
                '{"documento_cnis_id":77,"confianca_extracao":"BAIXA","indicadores":[]}',
                now, now,
            ),
        )
    result = analisar_cliente(
        db, client_id, data_referencia="2026-12-01",
        modo_automatico=True, incluir_base_projecao=True,
    )
    assert result["carencia_tem_pendencias"] is True
    assert result["base_projecao"]["carencia_tem_pendencias"] is True
    assert result["vinculos_cnis_bloqueados"] == 1
    with db.connection() as conn:
        link_row = conn.execute(
            "SELECT incluir_calculo, status_revisao FROM vinculos WHERE id=?",
            (link_id,),
        ).fetchone()
        salary_row = conn.execute(
            "SELECT status_validacao FROM remuneracoes WHERE cliente_id=?",
            (client_id,),
        ).fetchone()
    assert tuple(link_row) == (0, "PENDENTE_CONFERENCIA")
    assert salary_row["status_validacao"] == "PENDENTE_CONFERENCIA"

def test_vinculo_cnis_mais_antigo_bloqueado_impede_confirmar_primeira_filiacao(tmp_path: Path) -> None:
    db = Database(tmp_path / "primeira-filiacao-bloqueada.sqlite3")
    db.initialize(seed=False)
    client_id = db.add_client(
        nome="Segurado com vínculo antigo bloqueado",
        cpf="12345678901",
        data_nascimento="1960-01-01",
        sexo="M",
        der="2026-12-01",
    )
    now = "2026-12-02T12:00:00-03:00"
    with db.connection() as conn:
        conn.execute(
            """INSERT INTO vinculos
               (cliente_id, categoria, data_inicio, data_fim, incluir_calculo,
                status_revisao, confianca_extracao, observacoes, criado_em, atualizado_em)
               VALUES (?, 'COMUM', '1980-01-01', '1990-12-31', 0,
                       'PENDENTE_CONFERENCIA', 'BAIXA', ?, ?, ?)""",
            (
                client_id,
                '{"documento_cnis_id":91,"confianca_extracao":"BAIXA","indicadores":[]}',
                now, now,
            ),
        )
        reviewed = conn.execute(
            """INSERT INTO vinculos
               (cliente_id, categoria, data_inicio, data_fim, incluir_calculo,
                status_revisao, criado_em, atualizado_em)
               VALUES (?, 'COMUM', '2020-01-01', '2026-12-01', 1,
                       'REVISADO', ?, ?)""",
            (client_id, now, now),
        )
        reviewed_link_id = int(reviewed.lastrowid)
        conn.execute(
            """INSERT INTO remuneracoes
               (cliente_id, vinculo_id, competencia, valor_centavos,
                status_validacao, descartar, salario_contribuicao_ausente,
                criado_em, atualizado_em)
               VALUES (?, ?, '2020-01', 200000, 'REVISADO', 0, 0, ?, ?)""",
            (client_id, reviewed_link_id, now, now),
        )

    result = analisar_cliente(
        db, client_id, data_referencia="2026-12-01",
        modo_automatico=True,
    )

    assert result["primeira_filiacao"] == "1980-01-01"
    assert result["primeira_filiacao_confirmada"] is None
    assert result["vinculos_cnis_bloqueados"] == 1
    assert any("vínculo CNIS mais antigo" in warning and "bloqueado" in warning
               for warning in result["avisos"])
    transition = next(
        item for item in result["regras"]
        if item.regra == "Transição — pontos (2026)"
    )
    assert transition.elegivel is False
    assert any("Não foi confirmada filiação ao RGPS" in warning
               for warning in transition.observacoes)


def test_tempo_anos_decimal_integracao_usa_365_dias(tmp_path: Path) -> None:
    from decimal import Decimal

    db = Database(tmp_path / "tempo-anos-rgps.sqlite3")
    db.initialize(seed=True)
    client_id = db.add_client(
        nome="Segurado tempo 365",
        cpf="12345678901",
        data_nascimento="1965-01-01",
        sexo="M",
        der="2026-12-01",
    )
    now = Database._now()
    with db.connection() as conn:
        conn.execute(
            """INSERT INTO vinculos
               (cliente_id, categoria, data_inicio, data_fim, incluir_calculo,
                status_revisao, criado_em, atualizado_em)
               VALUES (?, 'COMUM', '2000-01-01', '2000-12-30', 1,
                       'REVISADO', ?, ?)""",
            (client_id, now, now),
        )
    result = analisar_cliente(db, client_id, data_referencia="2026-12-01")
    assert result["tempo_anos_decimal"] == Decimal(result["tempo_dias"]) / Decimal("365")



def test_previa_bloqueia_remuneracoes_duplicadas_sem_bloquear_tempo_do_vinculo(tmp_path: Path) -> None:
    db = Database(tmp_path / "cnis-remuneracao-duplicada.sqlite3")
    db.initialize(seed=False)
    client_id = db.add_client(
        nome="Segurado com remuneração duplicada",
        cpf="12345678901",
        data_nascimento="1965-01-01",
        sexo="M",
        der="2026-12-01",
    )
    now = "2026-12-02T12:00:00-03:00"
    with db.connection() as conn:
        link = conn.execute(
            """INSERT INTO vinculos
               (cliente_id, categoria, data_inicio, data_fim, incluir_calculo,
                status_revisao, criado_em, atualizado_em)
               VALUES (?, 'COMUM', '2010-01-01', '2026-12-01', 1,
                       'REVISADO', ?, ?)""",
            (client_id, now, now),
        )
        link_id = int(link.lastrowid)
        for _ in range(2):
            conn.execute(
                """INSERT INTO remuneracoes
                   (cliente_id, vinculo_id, competencia, valor_centavos,
                    status_validacao, descartar, salario_contribuicao_ausente,
                    observacoes, criado_em, atualizado_em)
                   VALUES (?, ?, '2020-01', 200000, 'PENDENTE_CONFERENCIA',
                           0, 0, ?, ?, ?)""",
                (
                    client_id, link_id,
                    '{"documento_cnis_id":92,"confianca_extracao":"ALTA","indicadores":[]}',
                    now, now,
                ),
            )

    result = analisar_cliente(
        db, client_id, data_referencia="2026-12-01",
        modo_automatico=True,
    )

    assert result["tempo_dias"] > 0
    assert result["remuneracoes_cnis_bloqueadas"] == 2
    assert result["carencia_tem_pendencias"] is True
    assert result["carencia_meses"] == 0


def test_integracao_mantem_salario_revisado_mas_bloqueia_carencia_de_ci_sem_validacao(tmp_path: Path) -> None:
    db = Database(tmp_path / "ci-carencia.sqlite3")
    db.initialize(seed=False)
    client_id = db.add_client(
        nome="Contribuinte individual",
        cpf="52998224725",
        data_nascimento="1960-01-01",
        sexo="M",
        der="2026-12-01",
    )
    now = "2026-12-02T12:00:00-03:00"
    with db.connection() as conn:
        link = conn.execute(
            """INSERT INTO vinculos
               (cliente_id, categoria, tipo_filiado, data_inicio, data_fim,
                incluir_calculo, status_revisao, criado_em, atualizado_em)
               VALUES (?, 'RECOLHIMENTO', 'CONTRIBUINTE_INDIVIDUAL',
                       '2000-01-01', '2010-12-31', 1, 'REVISADO', ?, ?)""",
            (client_id, now, now),
        )
        link_id = int(link.lastrowid)
        conn.execute(
            """INSERT INTO remuneracoes
               (cliente_id, vinculo_id, competencia, valor_centavos,
                status_validacao, descartar, salario_contribuicao_ausente,
                categoria_contribuicao, carencia_confirmada,
                criado_em, atualizado_em)
               VALUES (?, ?, '2010-01', 200000, 'REVISADO', 0, 0,
                       'CONTRIBUINTE_INDIVIDUAL', 0, ?, ?)""",
            (client_id, link_id, now, now),
        )

    result = analisar_cliente(db, client_id, data_referencia="2026-12-01")

    assert result["remuneracoes_revisadas"] == 1
    assert result["carencia_meses"] == 0
    assert result["carencia_tem_pendencias"] is True
    assert result["carencia_competencias_pendentes_categoria"][0]["competencia"] == "2010-01"


def test_integracao_bloqueia_salario_fora_do_vinculo_sem_excluir_o_tempo(tmp_path: Path) -> None:
    db = Database(tmp_path / "salario-fora-vinculo.sqlite3")
    db.initialize(seed=False)
    client_id = db.add_client(
        nome="Salário fora do vínculo",
        cpf="52998224725",
        data_nascimento="1960-01-01",
        sexo="M",
        der="2026-12-01",
    )
    now = "2026-12-02T12:00:00-03:00"
    with db.connection() as conn:
        link = conn.execute(
            """INSERT INTO vinculos
               (cliente_id, categoria, tipo_filiado, data_inicio, data_fim,
                incluir_calculo, status_revisao, criado_em, atualizado_em)
               VALUES (?, 'COMUM', 'EMPREGADO', '2000-01-01', '2010-12-31',
                       1, 'REVISADO', ?, ?)""",
            (client_id, now, now),
        )
        link_id = int(link.lastrowid)
        conn.execute(
            """INSERT INTO remuneracoes
               (cliente_id, vinculo_id, competencia, valor_centavos,
                status_validacao, descartar, salario_contribuicao_ausente,
                criado_em, atualizado_em)
               VALUES (?, ?, '2012-01', 200000, 'REVISADO', 0, 0, ?, ?)""",
            (client_id, link_id, now, now),
        )

    result = analisar_cliente(db, client_id, data_referencia="2026-12-01")

    assert result["tempo_dias"] > 0
    assert result["remuneracoes_revisadas"] == 0
    assert result["remuneracoes_fora_do_periodo_vinculo"] == 1
    assert result["carencia_tem_pendencias"] is True
    assert any("competência fora do período do vínculo" in aviso for aviso in result["avisos"])


def test_conflito_de_salarios_bloqueia_apenas_competencia_e_preserva_tempo_e_outros_meses(tmp_path: Path) -> None:
    db = Database(tmp_path / "cnis-salarios-conflitantes.sqlite3")
    db.initialize(seed=False)
    client_id = db.add_client(
        nome="Segurado com salários conflitantes",
        cpf="52998224725",
        data_nascimento="1965-01-01",
        sexo="M",
        der="2026-12-01",
    )
    now = "2026-12-02T12:00:00-03:00"
    with db.connection() as conn:
        link = conn.execute(
            """INSERT INTO vinculos
               (cliente_id, categoria, tipo_filiado, data_inicio, data_fim,
                incluir_calculo, status_revisao, criado_em, atualizado_em)
               VALUES (?, 'COMUM', 'EMPREGADO', '2010-01-01', '2026-12-01',
                       1, 'REVISADO', ?, ?)""",
            (client_id, now, now),
        )
        link_id = int(link.lastrowid)
        for value in (200000, 250000):
            conn.execute(
                """INSERT INTO remuneracoes
                   (cliente_id, vinculo_id, competencia, valor_centavos,
                    status_validacao, descartar, salario_contribuicao_ausente,
                    observacoes, criado_em, atualizado_em)
                   VALUES (?, ?, '2020-01', ?, 'PENDENTE_CONFERENCIA',
                           0, 0, ?, ?, ?)""",
                (
                    client_id, link_id, value,
                    '{"documento_cnis_id":93,"confianca_extracao":"ALTA","indicadores":[]}',
                    now, now,
                ),
            )
        conn.execute(
            """INSERT INTO remuneracoes
               (cliente_id, vinculo_id, competencia, valor_centavos,
                status_validacao, descartar, salario_contribuicao_ausente,
                criado_em, atualizado_em)
               VALUES (?, ?, '2020-02', 200000, 'REVISADO', 0, 0, ?, ?)""",
            (client_id, link_id, now, now),
        )

    result = analisar_cliente(
        db, client_id, data_referencia="2026-12-01",
        modo_automatico=True,
    )

    assert result["tempo_dias"] > 0
    assert result["remuneracoes_cnis_bloqueadas"] == 2
    assert result["remuneracoes_revisadas"] == 1
    assert result["carencia_tem_pendencias"] is True


def test_lacuna_entre_remuneracoes_do_vinculo_mantem_carencia_pendente_sem_inventar_mes(tmp_path: Path) -> None:
    db = Database(tmp_path / "cnis-lacuna-carencia.sqlite3")
    db.initialize(seed=False)
    client_id = db.add_client(
        nome="Segurado com lacuna de remuneração",
        cpf="52998224725",
        data_nascimento="1965-01-01",
        sexo="M",
        der="2026-12-01",
    )
    now = "2026-12-02T12:00:00-03:00"
    with db.connection() as conn:
        source_cursor = conn.execute(
            """INSERT INTO fontes_dados
               (codigo, orgao, titulo, url, data_consulta, oficial, observacoes)
               VALUES ('TESTE_SALARIO_MINIMO_CARENCIA', 'TESTE', 'Fonte de fixture',
                       'https://example.invalid/teste', '2026-12-06', 0,
                       'Fonte sintética usada exclusivamente em testes automatizados')"""
        )
        source_id = int(source_cursor.lastrowid)
        conjunto_id = db._insert_dataset(
            conn,
            code="TESTE_SALARIO_MINIMO_CARENCIA",
            version="2020-fixture-v1",
            description="Salário mínimo sintético para teste de lacuna de carência",
            data_type="SALARIO_MINIMO",
            period_start="2020-01",
            period_end="2020-03",
            source_id=source_id,
            notes="Valores de fixture, não usar como base jurídica.",
        )
        for competence, amount in (("2020-01", 103900), ("2020-03", 104500)):
            conn.execute(
                """INSERT INTO salario_minimo
                   (competencia, valor_centavos, conjunto_id, fonte_id)
                   VALUES (?, ?, ?, ?)""",
                (competence, amount, conjunto_id, source_id),
            )
        link = conn.execute(
            """INSERT INTO vinculos
               (cliente_id, categoria, tipo_filiado, data_inicio, data_fim,
                incluir_calculo, status_revisao, criado_em, atualizado_em)
               VALUES (?, 'COMUM', 'EMPREGADO', '2020-01-01', '2020-12-31',
                       1, 'REVISADO', ?, ?)""",
            (client_id, now, now),
        )
        link_id = int(link.lastrowid)
        for competence in ("2020-01", "2020-03"):
            conn.execute(
                """INSERT INTO remuneracoes
                   (cliente_id, vinculo_id, competencia, valor_centavos,
                    status_validacao, descartar, salario_contribuicao_ausente,
                    criado_em, atualizado_em)
                   VALUES (?, ?, ?, 200000, 'REVISADO', 0, 0, ?, ?)""",
                (client_id, link_id, competence, now, now),
            )

    result = analisar_cliente(db, client_id, data_referencia="2026-12-01")

    assert result["carencia_meses"] == 2
    assert result["carencia_tem_pendencias"] is True
    assert len(result["carencia_lacunas_cnis_pendentes"]) == 1
    assert "2020-02" in result["carencia_lacunas_cnis_pendentes"][0]["descricao"]
    assert any("lacuna(s) de remuneração" in aviso for aviso in result["avisos"])


def test_integracao_usa_competencias_integrais_pos_reforma_com_piso_e_bloqueia_abaixo_minimo(tmp_path: Path) -> None:
    db = Database(tmp_path / "tempo-pos-reforma.sqlite3")
    db.initialize(seed=False)
    client_id = db.add_client(
        nome="Tempo pós-Reforma com remunerações",
        cpf="52998224725",
        data_nascimento="1965-01-01",
        sexo="M",
        der="2020-02-11",
    )
    now = "2026-12-02T12:00:00-03:00"
    with db.connection() as conn:
        source_cursor = conn.execute(
            """INSERT INTO fontes_dados
               (codigo, orgao, titulo, url, data_consulta, oficial, observacoes)
               VALUES ('TESTE_TEMPO_EC103', 'TESTE', 'Fonte de fixture',
                       'https://example.invalid/tempo', '2026-12-06', 0,
                       'Fonte sintética exclusiva para teste automatizado')"""
        )
        source_id = int(source_cursor.lastrowid)
        conjunto_id = db._insert_dataset(
            conn,
            code="TESTE_TEMPO_EC103",
            version="2019-2020-fixture-v1",
            description="Salários mínimos sintéticos para teste de tempo pós EC103",
            data_type="SALARIO_MINIMO",
            period_start="2019-11",
            period_end="2020-02",
            source_id=source_id,
            notes="Dados sintéticos, não usar como base jurídica.",
        )
        for competence, amount in (
            ("2019-11", 99800), ("2019-12", 99800),
            ("2020-01", 104500), ("2020-02", 104500),
        ):
            conn.execute(
                """INSERT INTO salario_minimo
                   (competencia, valor_centavos, conjunto_id, fonte_id)
                   VALUES (?, ?, ?, ?)""",
                (competence, amount, conjunto_id, source_id),
            )
        link = conn.execute(
            """INSERT INTO vinculos
               (cliente_id, categoria, tipo_filiado, data_inicio, data_fim,
                incluir_calculo, status_revisao, criado_em, atualizado_em)
               VALUES (?, 'COMUM', 'EMPREGADO', '2019-11-20', '2020-02-10',
                       1, 'REVISADO', ?, ?)""",
            (client_id, now, now),
        )
        link_id = int(link.lastrowid)
        for competence, amount in (
            ("2019-11", 50000), ("2019-12", 99800),
            ("2020-01", 80000), ("2020-02", 104500),
        ):
            conn.execute(
                """INSERT INTO remuneracoes
                   (cliente_id, vinculo_id, competencia, valor_centavos,
                    status_validacao, descartar, salario_contribuicao_ausente,
                    criado_em, atualizado_em)
                   VALUES (?, ?, ?, ?, 'REVISADO', 0, 0, ?, ?)""",
                (client_id, link_id, competence, amount, now, now),
            )

    result = analisar_cliente(db, client_id, data_referencia="2020-02-11")

    # Novembro e janeiro abaixo do mínimo não contam; dezembro e fevereiro
    # contam 30 dias cada, inclusive competências com atividade parcial.
    assert result["tempo_dias"] == 60
    assert result["tempo_dias_pre_reforma"] == 0
    assert result["tempo_dias_pos_reforma"] == 60
    assert result["tempo_competencias_pos_reforma_validas"] == [
        "2019-12", "2020-02"
    ]
    assert [x["competencia"] for x in result["tempo_competencias_pos_reforma_pendentes"]] == [
        "2019-11", "2020-01"
    ]
    assert result["carencia_tem_pendencias"] is True


def test_carencia_nao_declara_negativa_definitiva_quando_vinculo_revisado_nao_tem_remuneracoes(tmp_path: Path) -> None:
    db = Database(tmp_path / "vinculo-sem-remuneracoes.sqlite3")
    db.initialize(seed=False)
    client_id = db.add_client(
        nome="Segurado com vínculo sem remunerações",
        cpf="52998224725",
        data_nascimento="1965-01-01",
        sexo="M",
        der="2026-12-01",
    )
    now = "2026-12-02T12:00:00-03:00"
    with db.connection() as conn:
        link = conn.execute(
            """INSERT INTO vinculos
               (cliente_id, categoria, tipo_filiado, data_inicio, data_fim,
                incluir_calculo, status_revisao, criado_em, atualizado_em)
               VALUES (?, 'COMUM', 'EMPREGADO', '2000-01-01', '2010-12-31',
                       1, 'REVISADO', ?, ?)""",
            (client_id, now, now),
        )
        link_id = int(link.lastrowid)

    result = analisar_cliente(db, client_id, data_referencia="2026-12-01")

    assert result["carencia_meses"] == 0
    assert result["carencia_tem_pendencias"] is True
    assert result["carencia_vinculos_sem_remuneracoes"] == [{
        "vinculo_id": link_id,
        "data_inicio": "2000-01-01",
        "data_fim": "2010-12-31",
        "tipo_filiado": "EMPREGADO",
        "categoria": "COMUM",
    }]
    assert any("não possuem lançamentos de remuneração associados" in warning
               for warning in result["avisos"])
    points_rule = next(
        rule for rule in result["diagnostico_requisitos"]["regras"]
        if rule["regra"].startswith("Transição — pontos")
    )
    carencia_req = next(
        item for item in points_rule["requisitos"]
        if item["codigo"] == "CARENCIA"
    )
    assert carencia_req["status"] == "DADO_NAO_CONFIRMADO"
    assert points_rule["status"] == "DADOS_INSUFICIENTES"


def test_vinculo_selecionado_pendente_bloqueia_conclusao_negativa_de_tempo_mesmo_com_carencia_satisfeita(tmp_path: Path) -> None:
    db = Database(tmp_path / "vinculo-pendente-tempo.sqlite3")
    db.initialize(seed=False)
    client_id = db.add_client(
        nome="Segurado com período pendente",
        cpf="52998224725",
        data_nascimento="1960-01-01",
        sexo="M",
        der="2020-12-01",
    )
    now = "2026-12-02T12:00:00-03:00"
    with db.connection() as conn:
        reviewed = conn.execute(
            """INSERT INTO vinculos
               (cliente_id, categoria, tipo_filiado, data_inicio, data_fim,
                incluir_calculo, status_revisao, criado_em, atualizado_em)
               VALUES (?, 'COMUM', 'EMPREGADO', '2000-01-01', '2014-12-31',
                       1, 'REVISADO', ?, ?)""",
            (client_id, now, now),
        )
        reviewed_link_id = int(reviewed.lastrowid)
        pending = conn.execute(
            """INSERT INTO vinculos
               (cliente_id, categoria, tipo_filiado, data_inicio, data_fim,
                incluir_calculo, status_revisao, criado_em, atualizado_em)
               VALUES (?, 'COMUM', 'EMPREGADO', '2015-01-01', '2020-12-01',
                       1, 'PENDENTE_CONFERENCIA', ?, ?)""",
            (client_id, now, now),
        )
        pending_link_id = int(pending.lastrowid)
        year, month = 2000, 1
        for _ in range(180):
            competence = f"{year:04d}-{month:02d}"
            conn.execute(
                """INSERT INTO remuneracoes
                   (cliente_id, vinculo_id, competencia, valor_centavos,
                    status_validacao, descartar, salario_contribuicao_ausente,
                    categoria_contribuicao, criado_em, atualizado_em)
                   VALUES (?, ?, ?, 150000, 'REVISADO', 0, 0,
                           'EMPREGADO', ?, ?)""",
                (client_id, reviewed_link_id, competence, now, now),
            )
            month += 1
            if month == 13:
                year, month = year + 1, 1

    result = analisar_cliente(db, client_id, data_referencia="2020-12-01")

    assert result["carencia_meses"] == 180
    assert result["tempo_tem_pendencias_documentais"] is True
    assert result["carencia_tem_pendencias"] is True
    points_rule = next(
        item for item in result["diagnostico_requisitos"]["regras"]
        if item["regra"].startswith("Transição — pontos")
    )
    time_requirement = next(
        item for item in points_rule["requisitos"]
        if item["codigo"] == "TEMPO_CONTRIBUICAO"
    )
    carencia_requirement = next(
        item for item in points_rule["requisitos"]
        if item["codigo"] == "CARENCIA"
    )
    assert time_requirement["status"] == "DADO_NAO_CONFIRMADO"
    assert carencia_requirement["status"] == "ATENDIDO"
    assert points_rule["status"] == "DADOS_INSUFICIENTES"


def test_vinculo_com_datas_invalidas_nao_gera_negativa_definitiva_de_carencia(tmp_path: Path) -> None:
    db = Database(tmp_path / "vinculo-datas-invalidas.sqlite3")
    db.initialize(seed=False)
    client_id = db.add_client(
        nome="Segurado com vínculo de data inválida",
        cpf="52998224725",
        data_nascimento="1965-01-01",
        sexo="M",
        der="2026-12-01",
    )
    now = "2026-12-02T12:00:00-03:00"
    with db.connection() as conn:
        conn.execute(
            """INSERT INTO vinculos
               (cliente_id, categoria, tipo_filiado, data_inicio, data_fim,
                incluir_calculo, status_revisao, criado_em, atualizado_em)
               VALUES (?, 'COMUM', 'EMPREGADO', 'DATA-ILEGIVEL', '2010-12-31',
                       1, 'REVISADO', ?, ?)""",
            (client_id, now, now),
        )

    result = analisar_cliente(db, client_id, data_referencia="2026-12-01")

    assert result["carencia_meses"] == 0
    assert result["carencia_tem_pendencias"] is True
    assert result["tempo_tem_pendencias_documentais"] is True
    assert any("datas inválidas" in warning for warning in result["avisos"])


def test_integracao_bloqueia_centavos_fracionarios_sem_bloquear_tempo_do_vinculo(tmp_path: Path) -> None:
    db = Database(tmp_path / "salario-centavos-fracionarios.sqlite3")
    db.initialize(seed=False)
    client_id = db.add_client(
        nome="Segurado com remuneração fracionária",
        cpf="52998224725",
        data_nascimento="1965-01-01",
        sexo="M",
        der="2026-12-01",
    )
    now = "2026-12-02T12:00:00-03:00"
    with db.connection() as conn:
        link = conn.execute(
            """INSERT INTO vinculos
               (cliente_id, categoria, tipo_filiado, data_inicio, data_fim,
                incluir_calculo, status_revisao, criado_em, atualizado_em)
               VALUES (?, 'COMUM', 'EMPREGADO', '2010-01-01', '2026-12-01',
                       1, 'REVISADO', ?, ?)""",
            (client_id, now, now),
        )
        link_id = int(link.lastrowid)
        conn.execute(
            """INSERT INTO remuneracoes
               (cliente_id, vinculo_id, competencia, valor_centavos,
                status_validacao, descartar, salario_contribuicao_ausente,
                criado_em, atualizado_em)
               VALUES (?, ?, '2015-03', 200000.5, 'REVISADO', 0, 0, ?, ?)""",
            (client_id, link_id, now, now),
        )

    result = analisar_cliente(db, client_id, data_referencia="2026-12-01")

    assert result["tempo_dias"] > 0
    assert result["remuneracoes_revisadas"] == 0
    assert result["carencia_meses"] == 0
    assert result["carencia_tem_pendencias"] is True
    assert any("valor inválido em centavos" in aviso for aviso in result["avisos"])


def test_integracao_nao_trunca_salario_minimo_ou_teto_oficial_fracionario(tmp_path: Path) -> None:
    db = Database(tmp_path / "bases-oficiais-centavos-invalidos.sqlite3")
    db.initialize(seed=False)
    client_id = db.add_client(
        nome="Cliente com bases oficiais corrompidas",
        cpf="52998224725",
        data_nascimento="1965-01-01",
        sexo="M",
        der="2020-12-01",
    )
    now = "2026-12-02T12:00:00-03:00"
    with db.connection() as conn:
        link = conn.execute(
            """INSERT INTO vinculos
               (cliente_id, categoria, tipo_filiado, data_inicio, data_fim,
                incluir_calculo, status_revisao, criado_em, atualizado_em)
               VALUES (?, 'COMUM', 'EMPREGADO', '2020-01-01', '2020-12-01',
                       1, 'REVISADO', ?, ?)""",
            (client_id, now, now),
        )
        link_id = int(link.lastrowid)
        for competence in ("2020-01", "2020-12"):
            conn.execute(
                """INSERT INTO remuneracoes
                   (cliente_id, vinculo_id, competencia, valor_centavos,
                    status_validacao, descartar, salario_contribuicao_ausente,
                    criado_em, atualizado_em)
                   VALUES (?, ?, ?, 200000, 'REVISADO', 0, 0, ?, ?)""",
                (client_id, link_id, competence, now, now),
            )

    raw = sqlite3.connect(str(db.db_path))
    try:
        raw.execute("PRAGMA foreign_keys = OFF")
        for competence in ("2020-01", "2020-12"):
            raw.execute(
                """INSERT INTO salario_minimo
                   (competencia, valor_centavos, conjunto_id, fonte_id)
                   VALUES (?, 103900.5, 1, 1)""",
                (competence,),
            )
            raw.execute(
                """INSERT INTO teto_rgps
                   (competencia, valor_centavos, conjunto_id, fonte_id)
                   VALUES (?, 610600.5, 1, 1)""",
                (competence,),
            )
        raw.commit()
    finally:
        raw.close()

    result = analisar_cliente(db, client_id, data_referencia="2020-12-01")

    assert result["salarios_minimos_oficiais_invalidos"] == 2
    assert result["tetos_oficiais_invalidos"] == 2
    assert result["carencia_tem_pendencias"] is True
    assert any("tabela local de salário mínimo" in aviso for aviso in result["avisos"])
    assert any("tabela local de teto RGPS" in aviso for aviso in result["avisos"])
    assert result["memoria_media_100"]["status"] == "BLOQUEADA"
