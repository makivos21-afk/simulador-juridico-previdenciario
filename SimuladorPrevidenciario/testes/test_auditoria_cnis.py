from __future__ import annotations

from database import Database
from auditoria_cnis import auditar_cnis_cliente, auditar_registros_cnis


def test_auditoria_separa_indicadores_oficiais_pendencia_e_alerta():
    links = [{
        "id": 1, "cliente_id": 1, "categoria": "COMUM",
        "data_inicio": "2000-01-01", "data_fim": "2020-12-31",
        "sequencia_cnis": 1, "confianca_extracao": "ALTA",
        "indicador_cnis": "IEAN, PRPPS",
        "observacoes": '{"indicadores":["IEAN","PRPPS"]}',
    }]
    findings = auditar_registros_cnis(links, [])
    by_code = {item["indicador"]: item for item in findings if item.get("indicador")}
    assert by_code["IEAN"]["severidade"] == "INFORMATIVO"
    assert by_code["PRPPS"]["severidade"] == "PENDENCIA_OFICIAL"
    assert "Não converte tempo" in by_code["IEAN"]["descricao"]


def test_auditoria_detecta_concomitancia_sem_chamar_de_erro():
    links = [
        {"id": 1, "categoria": "COMUM", "data_inicio": "2010-01-01", "data_fim": "2015-12-31", "sequencia_cnis": 1},
        {"id": 2, "categoria": "COMUM", "data_inicio": "2013-01-01", "data_fim": "2018-12-31", "sequencia_cnis": 2},
    ]
    findings = auditar_registros_cnis(links, [])
    overlap = next(item for item in findings if item["codigo"] == "VINCULOS_CONCOMITANTES")
    assert overlap["severidade"] == "INFORMATIVO"
    assert "pode ser legítima" in overlap["descricao"]


def test_auditoria_detecta_remuneracao_fora_vinculo_e_salario_ausente():
    links = [{
        "id": 9, "categoria": "COMUM", "data_inicio": "2015-02-01",
        "data_fim": "2019-11-30", "sequencia_cnis": 3,
    }]
    salaries = [{
        "id": 20, "vinculo_id": 9, "competencia": "2014-12",
        "valor_centavos": 0, "salario_contribuicao_ausente": 1,
        "observacoes": '{"confianca_extracao":"BAIXA"}',
    }]
    findings = auditar_registros_cnis(links, salaries)
    codes = {item["codigo"] for item in findings}
    assert "COMPETENCIA_FORA_DO_PERIODO_DO_VINCULO" in codes
    assert "SALARIO_CONTRIBUICAO_AUSENTE" in codes
    assert "REMUNERACAO_BAIXA_CONFIANCA" in codes


def test_auditoria_identifica_competencia_agregada_abaixo_do_minimo():
    links = [
        {"id": 1, "categoria": "COMUM", "data_inicio": "2020-01-01", "data_fim": None, "sequencia_cnis": 1},
        {"id": 2, "categoria": "COMUM", "data_inicio": "2020-01-01", "data_fim": None, "sequencia_cnis": 2},
    ]
    salaries = [
        {"id": 1, "vinculo_id": 1, "competencia": "2020-01", "valor_centavos": 40000},
        {"id": 2, "vinculo_id": 2, "competencia": "2020-01", "valor_centavos": 50000},
    ]
    findings = auditar_registros_cnis(
        links, salaries,
        salario_minimo={"2020-01": 103900},
        teto_rgps={"2020-01": 610600},
    )
    assert any(item["codigo"] == "COMPETENCIA_AGREGADA_ABAIXO_MINIMO" for item in findings)


def test_auditoria_cliente_recupera_falhas_do_ocr_e_indicadores(tmp_path):
    db = Database(tmp_path / "auditoria-cnis.sqlite3")
    db.initialize(seed=False)
    client_id = db.add_client(
        nome="Cliente fictício de auditoria",
        cpf="12345678901",
        data_nascimento="1965-04-23",
        sexo="F",
        der="2026-12-01",
    )
    now = Database._now()
    with db.connection() as conn:
        conn.execute(
            """INSERT INTO vinculos
               (cliente_id, categoria, empregador, data_inicio, data_fim,
                sequencia_cnis, confianca_extracao, indicador_cnis, observacoes,
                incluir_calculo, status_revisao, criado_em, atualizado_em)
               VALUES (?, 'COMUM', 'Empresa fictícia', '2000-01-01', '2010-12-31',
                       1, 'MEDIA', 'IREM-INDPEND', ?, 0, 'PENDENTE_CONFERENCIA', ?, ?)""",
            (client_id, '{"documento_cnis_id":1,"indicadores":["IREM-INDPEND"]}', now, now),
        )
        conn.execute(
            """INSERT INTO documentos_cnis
               (cliente_id, nome_arquivo, caminho_arquivo, sha256, importado_em,
                status_leitura, dados_extraidos_json)
               VALUES (?, 'CNIS fictício.pdf', 'local', 'hash-ficticio', ?,
                       'EXTRAIDO_PENDENTE_REVISAO', ?)""",
            (client_id, now,
             '{"inconsistencias":[],"linhas_ocr_rejeitadas":[{"pagina":2,"texto":"linha"}],"paginas_ocr_solicitadas":[2],"paginas_ocr":[]}'),
        )
    findings = auditar_cnis_cliente(db, client_id)
    codes = {item["codigo"] for item in findings}
    assert "INDICADOR_CNIS_IREM_INDPEND" in codes
    assert "OCR_LINHAS_REJEITADAS" in codes
    assert "OCR_PAGINAS_NAO_PROCESSADAS" in codes
