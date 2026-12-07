from __future__ import annotations

import json
from pathlib import Path
from tempfile import mkdtemp

from database import Database
from auditoria_cnis import (
    auditar_cnis_cliente, auditar_registros_cnis,
    exportar_auditoria_cnis_csv, exportar_auditoria_cnis_xlsx,
    interpretar_indicador_cnis,
)
from integracao_calculos import (
    _auto_cnis_indicators_allow_preview,
    _auto_cnis_record_allowed,
    _audit_finding_blocks_preview,
    _summarize_cnis_indicator_impact,
)
from integracao_calculos import (
    analisar_cliente,
    analisar_cobertura_documental_atividade_especial,
)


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



def test_auditoria_nao_confunde_data_fim_invalida_com_inicio_ausente():
    links = [{
        "id": 41, "categoria": "COMUM",
        "data_inicio": "2010-05-10", "data_fim": "31/12/2020",
        "sequencia_cnis": 41,
    }]
    findings = auditar_registros_cnis(links, [])
    codes = {item["codigo"] for item in findings}
    assert "DATA_FIM_VINCULO_INVALIDA" in codes
    assert "VINCULO_SEM_DATA_INICIO" not in codes
    assert "PERIODO_VINCULO_INVERTIDO" not in codes


def test_auditoria_detecta_remuneracao_orfa_e_sequencia_divergente():
    links = [{
        "id": 1, "categoria": "COMUM",
        "data_inicio": "2020-01-01", "data_fim": "2022-12-31",
        "sequencia_cnis": 10,
    }]
    salaries = [
        {
            "id": 1, "vinculo_id": 999, "sequencia_cnis": 99,
            "competencia": "2021-01", "valor_centavos": 150000,
        },
        {
            "id": 2, "vinculo_id": 1, "sequencia_cnis": 20,
            "competencia": "2021-02", "valor_centavos": 160000,
        },
    ]
    findings = auditar_registros_cnis(links, salaries)
    by_code = {item["codigo"] for item in findings}
    assert "REMUNERACAO_VINCULO_NAO_ENCONTRADO" in by_code
    assert "SEQUENCIA_REMUNERACAO_DIVERGENTE" in by_code


def test_auditoria_nao_cria_conflito_entre_sequencias_sem_vinculo_id():
    salaries = [
        {
            "id": 11, "vinculo_id": None, "sequencia_cnis": 1,
            "competencia": "2021-01", "valor_centavos": 100000,
        },
        {
            "id": 12, "vinculo_id": None, "sequencia_cnis": 2,
            "competencia": "2021-01", "valor_centavos": 200000,
        },
    ]
    findings = auditar_registros_cnis([], salaries)
    assert not any(
        item["codigo"] == "SALARIOS_CONFLITANTES_NA_COMPETENCIA"
        for item in findings
    )
    assert not any(
        item["codigo"] == "POSSIVEL_REMUNERACAO_DUPLICADA"
        for item in findings
    )


def test_auditoria_sinaliza_sequencia_sem_vinculo_sem_associar_por_aproximacao():
    salaries = [{
        "id": 21, "vinculo_id": None, "sequencia_cnis": 77,
        "competencia": "2022-03", "valor_centavos": 180000,
    }]
    findings = auditar_registros_cnis([], salaries)
    finding = next(
        item for item in findings
        if item["codigo"] == "SEQUENCIA_REMUNERACAO_SEM_VINCULO"
    )
    assert finding["severidade"] == "CONFERIR"
    assert finding["remuneracao_id"] == 21



def test_auditoria_anexa_arquivo_e_trecho_de_origem_sem_inventar_pagina(tmp_path):
    import json

    db = Database(tmp_path / "auditoria-origem.sqlite3")
    db.initialize(seed=False)
    client_id = db.add_client(
        nome="Cliente fictício origem",
        cpf="12345678901",
        data_nascimento="1968-02-03",
        sexo="F",
        der="2026-12-01",
    )
    now = Database._now()
    with db.connection() as conn:
        cur = conn.execute(
            """INSERT INTO documentos_cnis
               (cliente_id, nome_arquivo, caminho_arquivo, sha256, importado_em,
                status_leitura, dados_extraidos_json)
               VALUES (?, 'CNIS-origem-teste.pdf', 'local', 'hash-teste', ?,
                       'EXTRAIDO_PENDENTE_REVISAO', '{}')""",
            (client_id, now),
        )
        document_id = int(cur.lastrowid)
        conn.execute(
            """INSERT INTO remuneracoes
               (cliente_id, vinculo_id, sequencia_cnis, competencia, valor_centavos,
                origem, status_validacao, descartar, salario_contribuicao_ausente,
                observacoes, criado_em, atualizado_em)
               VALUES (?, NULL, 7, '2019-04', 0, 'CNIS_PDF',
                       'PENDENTE_CONFERENCIA', 0, 1, ?, ?, ?)""",
            (client_id, json.dumps({
                "documento_cnis_id": document_id,
                "sequencia_cnis": 7,
                "texto_original": "04/2019 — salário de contribuição não legível",
            }), now, now),
        )

    findings = auditar_cnis_cliente(db, client_id)
    missing = next(
        item for item in findings
        if item["codigo"] == "SALARIO_CONTRIBUICAO_AUSENTE"
    )
    assert missing["arquivo_origem"] == "CNIS-origem-teste.pdf"
    assert missing["trecho_origem"] == "04/2019 — salário de contribuição não legível"
    assert "paginas_origem" not in missing


def test_auditoria_ocr_informa_paginas_e_trecho_recusado(tmp_path):
    import json

    db = Database(tmp_path / "auditoria-pagina-ocr.sqlite3")
    db.initialize(seed=False)
    client_id = db.add_client(
        nome="Cliente fictício OCR",
        cpf="10987654321",
        data_nascimento="1970-06-07",
        sexo="M",
        der="2026-12-01",
    )
    now = Database._now()
    with db.connection() as conn:
        conn.execute(
            """INSERT INTO documentos_cnis
               (cliente_id, nome_arquivo, caminho_arquivo, sha256, importado_em,
                status_leitura, dados_extraidos_json)
               VALUES (?, 'CNIS-ocr-teste.pdf', 'local', 'hash-teste-ocr', ?,
                       'EXTRAIDO_PENDENTE_REVISAO', ?)""",
            (client_id, now, json.dumps({
                "inconsistencias": [],
                "linhas_ocr_rejeitadas": [
                    {"pagina": 3, "texto": "01/2004 1.23? ,00"},
                    {"pagina": 5, "texto": "02/2004 9.8?0,00"},
                ],
                "paginas_ocr_solicitadas": [3, 5],
                "paginas_ocr": [3, 5],
            })),
        )

    findings = auditar_cnis_cliente(db, client_id)
    rejected = next(
        item for item in findings if item["codigo"] == "OCR_LINHAS_REJEITADAS"
    )
    assert rejected["arquivo_origem"] == "CNIS-ocr-teste.pdf"
    assert rejected["paginas_origem"] == [3, 5]
    assert "01/2004 1.23?" in rejected["trecho_origem"]



def test_exportacao_auditoria_csv_excel_preserva_rastreabilidade_e_nao_altera_achados(tmp_path):
    import csv
    import io
    import json

    findings = [{
        "severidade": "BLOQUEIA_PREVIA",
        "codigo": "OCR_LINHAS_REJEITADAS",
        "titulo": "=HYPERLINK(\"https://exemplo.invalid\",\"abrir\")",
        "descricao": "Primeira linha; com separador\ne segunda linha",
        "vinculo_id": 12,
        "remuneracao_id": 34,
        "sequencia_cnis": 5,
        "competencia": "2020-03",
        "indicador": "PEXT",
        "classe_anexo_v": "CsPendencia",
        "grupo_anexo_v": "VÍNCULOS E REMUNERAÇÕES",
        "descricao_oficial_indicador": "Vínculo extemporâneo",
        "pagina_anexo_v": 27,
        "efeito_preliminar": "VÍNCULO PENDENTE DE PROVA",
        "bloqueia_previa": True,
        "bloqueia_ajustes_ec103": False,
        "catalogo_contexto_ambiguo": False,
        "ocorrencias_catalogo_resumo": "",
        "origem": "documento_cnis:9",
        "documento_id": 9,
        "arquivo_origem": "CNIS fictício.pdf",
        "paginas_origem": [2, 5],
        "trecho_origem": 'Trecho com ; ponto e vírgula e "aspas"',
    }]
    before = json.loads(json.dumps(findings, ensure_ascii=False))
    destination = tmp_path / "auditoria_cnis.csv"

    result = exportar_auditoria_cnis_csv(findings, destination)

    assert result == destination
    raw = destination.read_bytes()
    assert raw.startswith(b"\xef\xbb\xbf")
    rows = list(csv.DictReader(
        io.StringIO(raw.decode("utf-8-sig"), newline=""),
        delimiter=";",
    ))
    assert len(rows) == 1
    row = rows[0]
    assert row["Gravidade"] == "BLOQUEIA_PREVIA"
    assert row["Código"] == "OCR_LINHAS_REJEITADAS"
    assert row["Ocorrência"].startswith("'=HYPERLINK(")
    assert row["Descrição"] == "Primeira linha; com separador\ne segunda linha"
    assert row["ID do vínculo"] == "12"
    assert row["Competência"] == "2020-03"
    assert row["Classe no Anexo V"] == "CsPendencia"
    assert row["Grupo no Anexo V"] == "VÍNCULOS E REMUNERAÇÕES"
    assert row["Página do Anexo V"] == "27"
    assert row["Bloqueia prévia automática"] == "True"
    assert row["Contexto ambíguo"] == "False"
    assert row["Arquivo de origem"] == "CNIS fictício.pdf"
    assert row["Página(s) de origem"] == "2, 5"
    assert row["Trecho de origem"] == 'Trecho com ; ponto e vírgula e "aspas"'
    assert findings == before


def test_exportacao_auditoria_csv_vazia_gera_somente_cabecalho(tmp_path):
    import csv

    destination = tmp_path / "auditoria_vazia.csv"
    exportar_auditoria_cnis_csv([], destination)

    with destination.open("r", encoding="utf-8-sig", newline="") as handle:
        rows = list(csv.reader(handle, delimiter=";"))
    assert len(rows) == 1
    assert "Gravidade" in rows[0]
    assert "Classe no Anexo V" in rows[0]
    assert "Página do Anexo V" in rows[0]
    assert "Ocorrências possíveis" in rows[0]
    assert "Trecho de origem" in rows[0]


def test_exportacao_auditoria_csv_rejeita_estrutura_invalida(tmp_path):
    import pytest

    destination = tmp_path / "nao-criar.csv"
    with pytest.raises(TypeError):
        exportar_auditoria_cnis_csv([None], destination)
    assert not destination.exists()



def test_exportacao_auditoria_xlsx_cria_resumo_filtros_e_destaque(tmp_path):
    from openpyxl import load_workbook

    findings = [
        {
            "severidade": "BLOQUEIA_PREVIA",
            "codigo": "SALARIO_CONTRIBUICAO_AUSENTE",
            "titulo": "Salário ausente",
            "descricao": "Conferir documento original",
            "vinculo_id": 4,
            "competencia": "2020-03",
            "arquivo_origem": "CNIS fictício.pdf",
            "paginas_origem": [2, 5],
            "trecho_origem": "=HYPERLINK(\"https://exemplo.invalid\",\"abrir\")",
            "classe_anexo_v": "CsPendencia",
            "grupo_anexo_v": "VÍNCULOS E REMUNERAÇÕES",
            "descricao_oficial_indicador": "Vínculo extemporâneo",
            "pagina_anexo_v": 27,
            "efeito_preliminar": "VÍNCULO PENDENTE DE PROVA",
            "bloqueia_previa": True,
            "catalogo_contexto_ambiguo": False,
        },
        {
            "severidade": "INFORMATIVO",
            "codigo": "VINCULOS_CONCOMITANTES",
            "titulo": "Vínculos concomitantes",
            "descricao": "A concomitância pode ser legítima.",
        },
    ]
    before = [dict(item) for item in findings]
    destination = tmp_path / "auditoria.xlsx"

    result = exportar_auditoria_cnis_xlsx(findings, destination)

    assert result == destination
    workbook = load_workbook(destination, data_only=False)
    assert workbook.sheetnames == ["Resumo", "Auditoria CNIS"]
    summary = workbook["Resumo"]
    assert summary["B4"].value == 2
    assert summary["B7"].value == 1
    assert summary["B11"].value == 1
    sheet = workbook["Auditoria CNIS"]
    assert sheet.freeze_panes == "A2"
    assert "TabelaAuditoriaCNIS" in sheet.tables
    assert sheet.auto_filter.ref == "A1:Z3"
    assert sheet["A2"].value == "BLOQUEIA_PREVIA"
    assert sheet["A2"].fill.fgColor.rgb.endswith("FCE4D6")
    assert sheet["J2"].value == "CsPendencia"
    assert sheet["K2"].value == "VÍNCULOS E REMUNERAÇÕES"
    assert sheet["M2"].value == 27
    assert sheet["O2"].value == "True"
    assert sheet["Q2"].value == "False"
    assert sheet["Z2"].value.startswith("'=HYPERLINK(")
    assert sheet["Z2"].data_type in {"s", "inlineStr"}
    assert sheet["Z2"].data_type != "f"
    assert findings == before
    workbook.close()


def test_exportacao_auditoria_xlsx_vazia_cria_resumo_sem_tabela(tmp_path):
    from openpyxl import load_workbook

    destination = tmp_path / "auditoria_sem_achados.xlsx"
    exportar_auditoria_cnis_xlsx([], destination)

    workbook = load_workbook(destination, data_only=False)
    assert workbook["Resumo"]["B4"].value == 0
    sheet = workbook["Auditoria CNIS"]
    assert "TabelaAuditoriaCNIS" not in sheet.tables
    assert "Nenhum achado" in sheet["A2"].value
    workbook.close()


def test_exportacao_auditoria_xlsx_rejeita_estrutura_invalida(tmp_path):
    import pytest

    destination = tmp_path / "auditoria_invalida.xlsx"
    with pytest.raises(TypeError):
        exportar_auditoria_cnis_xlsx([None], destination)
    assert not destination.exists()



def test_auditoria_identifica_registros_extraidos_que_importador_ignorou(tmp_path):
    import json

    db = Database(tmp_path / "auditoria-registros-ignorados.sqlite3")
    db.initialize(seed=False)
    client_id = db.add_client(
        nome="Cliente fictício de registros ignorados",
        cpf="32165498700",
        data_nascimento="1969-05-12",
        sexo="F",
        der="2026-12-01",
    )
    now = Database._now()
    extracted = {
        "vinculos": [
            {
                "sequencia": 17,
                "natureza_registro": "VINCULO",
                "data_inicio": None,
                "data_fim": "2018-12-31",
                "texto_original": "EMPRESA EXEMPLO 01/2010 a 12/2018",
            },
            {
                "sequencia": 18,
                "natureza_registro": "VINCULO",
                "data_inicio": "2019-01-01",
                "data_fim": "2020-12-31",
                "texto_original": "Vínculo com início reconhecido",
            },
        ],
        "remuneracoes": [
            {
                "sequencia_vinculo": 17,
                "competencia": "2018-10",
                "salario_contribuicao_centavos": -12500,
                "texto_original": "10/2018 ajuste negativo -R$ 125,00",
            },
            {
                "sequencia_vinculo": 18,
                "competencia": "2020-01",
                "salario_contribuicao_centavos": 150000,
                "texto_original": "01/2020 R$ 1.500,00",
            },
        ],
        "inconsistencias": [],
        "linhas_ocr_rejeitadas": [],
        "paginas_ocr_solicitadas": [],
        "paginas_ocr": [],
    }
    with db.connection() as conn:
        conn.execute(
            """INSERT INTO documentos_cnis
               (cliente_id, nome_arquivo, caminho_arquivo, sha256, importado_em,
                status_leitura, dados_extraidos_json)
               VALUES (?, 'CNIS-registros-ignorados.pdf', 'local', 'hash-ignorados', ?,
                       'EXTRAIDO_PENDENTE_REVISAO', ?)""",
            (client_id, now, json.dumps(extracted, ensure_ascii=False)),
        )

    findings = auditar_cnis_cliente(db, client_id)
    skipped_link = next(
        item for item in findings
        if item["codigo"] == "VINCULO_IGNORADO_SEM_DATA_INICIO"
    )
    skipped_salary = next(
        item for item in findings
        if item["codigo"] == "REMUNERACAO_IGNORADA_VALOR_NEGATIVO"
    )
    assert skipped_link["severidade"] == "BLOQUEIA_PREVIA"
    assert skipped_link["sequencia_cnis"] == 17
    assert skipped_link["arquivo_origem"] == "CNIS-registros-ignorados.pdf"
    assert skipped_link["trecho_origem"] == "EMPRESA EXEMPLO 01/2010 a 12/2018"
    assert "paginas_origem" not in skipped_link
    assert skipped_salary["severidade"] == "BLOQUEIA_PREVIA"
    assert skipped_salary["sequencia_cnis"] == 17
    assert skipped_salary["competencia"] == "2018-10"
    assert skipped_salary["arquivo_origem"] == "CNIS-registros-ignorados.pdf"
    assert skipped_salary["trecho_origem"] == "10/2018 ajuste negativo -R$ 125,00"
    assert not any(
        item["codigo"] in {
            "VINCULO_IGNORADO_SEM_DATA_INICIO",
            "REMUNERACAO_IGNORADA_VALOR_NEGATIVO",
        } and item.get("sequencia_cnis") == 18
        for item in findings
    )



def test_auditoria_identifica_remuneracao_sem_associacao_e_data_pagamento_invalida():
    salaries = [
        {
            "id": 501,
            "vinculo_id": None,
            "sequencia_cnis": None,
            "competencia": "2022-07",
            "data_pagamento": "31/08/2022",
            "valor_centavos": 180000,
        },
        {
            "id": 502,
            "vinculo_id": None,
            "sequencia_cnis": 15,
            "competencia": "2022-08",
            "data_pagamento": "2022-09-15",
            "valor_centavos": 190000,
        },
        {
            "id": 503,
            "vinculo_id": None,
            "sequencia_cnis": 22,
            "competencia": "2022-09",
            "data_pagamento": "2022-02-30",
            "valor_centavos": 200000,
        },
    ]
    findings = auditar_registros_cnis([], salaries)
    no_association = next(
        item for item in findings
        if item["codigo"] == "REMUNERACAO_SEM_VINCULO_OU_SEQUENCIA"
    )
    invalid_payments = [
        item for item in findings if item["codigo"] == "DATA_PAGAMENTO_INVALIDA"
    ]
    assert no_association["severidade"] == "BLOQUEIA_PREVIA"
    assert no_association["remuneracao_id"] == 501
    assert no_association["competencia"] == "2022-07"
    assert {item["remuneracao_id"] for item in invalid_payments} == {501, 503}
    assert all(item["severidade"] == "REVISAO_OBRIGATORIA" for item in invalid_payments)
    assert not any(
        item["codigo"] == "REMUNERACAO_SEM_VINCULO_OU_SEQUENCIA"
        and item["remuneracao_id"] in {502, 503}
        for item in findings
    )



def test_auditoria_sinaliza_lacuna_entre_competencias_do_mesmo_vinculo():
    links = [{
        "id": 70, "categoria": "COMUM",
        "data_inicio": "2020-01-01", "data_fim": "2020-12-31",
        "sequencia_cnis": 70,
    }]
    salaries = [
        {"id": 1, "vinculo_id": 70, "competencia": "2020-01", "valor_centavos": 120000},
        {"id": 2, "vinculo_id": 70, "competencia": "2020-04", "valor_centavos": 140000},
    ]

    findings = auditar_registros_cnis(links, salaries)
    gaps = [
        item for item in findings
        if item["codigo"] == "LACUNA_COMPETENCIAS_REMUNERACAO"
    ]

    assert len(gaps) == 1
    assert gaps[0]["severidade"] == "CONFERIR"
    assert gaps[0]["vinculo_id"] == 70
    assert gaps[0]["competencia"] == "2020-02"
    assert "2020-02 a 2020-03" in gaps[0]["descricao"]
    assert "não comprova ausência" in gaps[0]["descricao"]


def test_auditoria_nao_cria_lacuna_quando_mes_tem_registro_sem_salario_legivel():
    links = [{
        "id": 71, "categoria": "COMUM",
        "data_inicio": "2020-01-01", "data_fim": "2020-12-31",
        "sequencia_cnis": 71,
    }]
    salaries = [
        {"id": 1, "vinculo_id": 71, "competencia": "2020-01", "valor_centavos": 120000},
        {
            "id": 2, "vinculo_id": 71, "competencia": "2020-02",
            "valor_centavos": 0, "salario_contribuicao_ausente": 1,
        },
        {"id": 3, "vinculo_id": 71, "competencia": "2020-03", "valor_centavos": 130000},
    ]

    findings = auditar_registros_cnis(links, salaries)

    assert any(item["codigo"] == "SALARIO_CONTRIBUICAO_AUSENTE" for item in findings)
    assert not any(item["codigo"] == "LACUNA_COMPETENCIAS_REMUNERACAO" for item in findings)


def test_auditoria_nao_inventa_lacuna_com_uma_so_competencia_ou_em_beneficio():
    one_month_link = [{
        "id": 72, "categoria": "COMUM",
        "data_inicio": "2020-01-01", "data_fim": "2020-12-31",
        "sequencia_cnis": 72,
    }]
    benefit_link = [{
        "id": 73, "categoria": "BENEFICIO",
        "data_inicio": "2020-01-01", "data_fim": "2020-12-31",
        "sequencia_cnis": 73,
    }]
    one_salary = [
        {"id": 1, "vinculo_id": 72, "competencia": "2020-01", "valor_centavos": 120000},
    ]
    benefit_salaries = [
        {"id": 2, "vinculo_id": 73, "competencia": "2020-01", "valor_centavos": 120000},
        {"id": 3, "vinculo_id": 73, "competencia": "2020-04", "valor_centavos": 140000},
    ]

    assert not any(
        item["codigo"] == "LACUNA_COMPETENCIAS_REMUNERACAO"
        for item in auditar_registros_cnis(one_month_link, one_salary)
    )
    assert not any(
        item["codigo"] == "LACUNA_COMPETENCIAS_REMUNERACAO"
        for item in auditar_registros_cnis(benefit_link, benefit_salaries)
    )


def test_auditoria_considera_lancamento_negativo_preservado_no_json_bruto(tmp_path):
    import json

    db = Database(tmp_path / "auditoria-lacuna-json-bruto.sqlite3")
    db.initialize(seed=False)
    client_id = db.add_client(
        nome="Cliente fictício de lacuna documental",
        cpf="32165498701",
        data_nascimento="1971-03-14",
        sexo="M",
        der="2026-12-01",
    )
    now = Database._now()
    with db.connection() as conn:
        link_cursor = conn.execute(
            """INSERT INTO vinculos
               (cliente_id, categoria, empregador, data_inicio, data_fim,
                sequencia_cnis, confianca_extracao, incluir_calculo,
                status_revisao, criado_em, atualizado_em)
               VALUES (?, 'COMUM', 'Empresa fictícia', '2020-01-01', '2020-04-30',
                       17, 'ALTA', 0, 'PENDENTE_CONFERENCIA', ?, ?)""",
            (client_id, now, now),
        )
        link_id = int(link_cursor.lastrowid)
        for competence, amount in (("2020-01", 120000), ("2020-04", 140000)):
            conn.execute(
                """INSERT INTO remuneracoes
                   (cliente_id, vinculo_id, competencia, valor_centavos,
                    origem, status_validacao, descartar, salario_contribuicao_ausente,
                    observacoes, criado_em, atualizado_em)
                   VALUES (?, ?, ?, ?, 'CNIS_PDF', 'PENDENTE_CONFERENCIA',
                           0, 0, '{}', ?, ?)""",
                (client_id, link_id, competence, amount, now, now),
            )
        extracted = {
            "remuneracoes": [{
                "sequencia_vinculo": 17,
                "competencia": "2020-02",
                "salario_contribuicao_centavos": -3500,
                "texto_original": "02/2020 ajuste negativo",
            }],
            "inconsistencias": [],
        }
        conn.execute(
            """INSERT INTO documentos_cnis
               (cliente_id, nome_arquivo, caminho_arquivo, sha256, importado_em,
                status_leitura, dados_extraidos_json)
               VALUES (?, 'CNIS-lacuna-ficticio.pdf', 'local', 'hash-lacuna', ?,
                       'EXTRAIDO_PENDENTE_REVISAO', ?)""",
            (client_id, now, json.dumps(extracted, ensure_ascii=False)),
        )

    findings = auditar_cnis_cliente(db, client_id)

    assert any(
        item["codigo"] == "REMUNERACAO_IGNORADA_VALOR_NEGATIVO"
        for item in findings
    )
    gaps = [
        item for item in findings
        if item["codigo"] == "LACUNA_COMPETENCIAS_REMUNERACAO"
    ]
    # Fevereiro está documentado no JSON bruto, embora o lançamento negativo
    # não tenha sido importado. Março continua sem registro e deve ser apontado.
    assert len(gaps) == 1
    assert gaps[0]["competencia"] == "2020-03"
    assert "2020-03" in gaps[0]["descricao"]
    assert "2020-02" not in gaps[0]["descricao"]



def test_auditoria_nao_usa_competencia_com_sequencia_divergente_para_cobrir_lacuna():
    links = [{
        "id": 74, "categoria": "COMUM",
        "data_inicio": "2020-01-01", "data_fim": "2020-04-30",
        "sequencia_cnis": 74,
    }]
    salaries = [
        {"id": 1, "vinculo_id": 74, "competencia": "2020-01", "valor_centavos": 120000},
        {
            "id": 2, "vinculo_id": 74, "sequencia_cnis": 99,
            "competencia": "2020-02", "valor_centavos": 125000,
        },
        {"id": 3, "vinculo_id": 74, "competencia": "2020-04", "valor_centavos": 140000},
    ]

    findings = auditar_registros_cnis(links, salaries)
    gap = next(
        item for item in findings
        if item["codigo"] == "LACUNA_COMPETENCIAS_REMUNERACAO"
    )

    assert any(item["codigo"] == "SEQUENCIA_REMUNERACAO_DIVERGENTE" for item in findings)
    assert gap["competencia"] == "2020-02"
    assert "2020-02 a 2020-03" in gap["descricao"]



def test_auditoria_identifica_json_estrutura_secoes_e_registros_invalidos_no_documento(tmp_path):
    import json

    db = Database(tmp_path / "auditoria-estrutura-json.sqlite3")
    db.initialize(seed=False)
    client_id = db.add_client(
        nome="Cliente fictício estrutura JSON",
        cpf="32165498702",
        data_nascimento="1974-07-19",
        sexo="F",
        der="2026-12-01",
    )
    now = Database._now()
    documents = [
        ("CNIS-json-corrompido.pdf", "conteúdo que não é JSON"),
        ("CNIS-raiz-lista.pdf", json.dumps(["não", "é", "objeto"])),
        (
            "CNIS-secoes-invalidas.pdf",
            json.dumps({
                "inconsistencias": "texto",
                "vinculos": [{"data_inicio": "2020-01-01"}, None],
                "remuneracoes": 9,
            }),
        ),
    ]
    with db.connection() as conn:
        for file_name, payload in documents:
            conn.execute(
                """INSERT INTO documentos_cnis
                   (cliente_id, nome_arquivo, caminho_arquivo, sha256, importado_em,
                    status_leitura, dados_extraidos_json)
                   VALUES (?, ?, 'local', ?, ?, 'EXTRAIDO_PENDENTE_REVISAO', ?)""",
                (client_id, file_name, "hash-" + file_name, now, payload),
            )

    findings = auditar_cnis_cliente(db, client_id)
    findings_by_code = {
        code: [item for item in findings if item["codigo"] == code]
        for code in {
            "DOCUMENTO_CNIS_JSON_INVALIDO",
            "DOCUMENTO_CNIS_ESTRUTURA_INVALIDA",
            "DOCUMENTO_CNIS_SECAO_INVALIDA",
            "DOCUMENTO_CNIS_REGISTRO_INVALIDO",
        }
    }

    assert findings_by_code["DOCUMENTO_CNIS_JSON_INVALIDO"][0]["arquivo_origem"] == "CNIS-json-corrompido.pdf"
    assert findings_by_code["DOCUMENTO_CNIS_ESTRUTURA_INVALIDA"][0]["arquivo_origem"] == "CNIS-raiz-lista.pdf"
    invalid_sections = {
        item["secao_origem"]
        for item in findings_by_code["DOCUMENTO_CNIS_SECAO_INVALIDA"]
    }
    assert invalid_sections == {"inconsistencias", "remuneracoes"}
    assert all(
        item["arquivo_origem"] == "CNIS-secoes-invalidas.pdf"
        for item in findings_by_code["DOCUMENTO_CNIS_SECAO_INVALIDA"]
    )
    invalid_rows = findings_by_code["DOCUMENTO_CNIS_REGISTRO_INVALIDO"]
    assert len(invalid_rows) == 1
    assert invalid_rows[0]["secao_origem"] == "vinculos"
    assert invalid_rows[0]["indice_registro"] == 1
    assert all(
        item["severidade"] == "BLOQUEIA_PREVIA"
        for item in findings
        if item["codigo"].startswith("DOCUMENTO_CNIS_")
    )



def test_indicadores_genericos_e_facultativo_concomitante_nao_bloqueiam_sozinhos():
    links = [{
        "id": 90, "categoria": "FACULTATIVO",
        "data_inicio": "2020-01-01", "data_fim": None,
        "sequencia_cnis": 90,
        "indicador_cnis": "IREC-INDPEND, PREC-FACULTCONC",
    }]
    findings = auditar_registros_cnis(links, [])
    by_indicator = {item["indicador"]: item for item in findings if item.get("indicador")}
    assert by_indicator["IREC-INDPEND"]["severidade"] == "CONFERIR"
    assert by_indicator["PREC-FACULTCONC"]["severidade"] == "CONFERIR"
    assert "não invalida automaticamente" in by_indicator["PREC-FACULTCONC"]["descricao"].lower()
    assert by_indicator["PREC-FACULTCONC"]["fonte_oficial"].endswith("AnexoV.pdf")
    assert by_indicator["IREC-INDPEND"]["indicador_agregador_com_detalhe"] is True
    assert _audit_finding_blocks_preview(by_indicator["IREC-INDPEND"]) is False

    salary_findings = auditar_registros_cnis(
        [{
            "id": 91, "categoria": "FACULTATIVO",
            "data_inicio": "2020-01-01", "data_fim": None,
            "sequencia_cnis": 91,
        }],
        [{
            "id": 1, "vinculo_id": 91, "sequencia_cnis": 91,
            "competencia": "2020-01", "valor_centavos": 104500,
            "indicador_cnis": "IREM-INDPEND, PREC-FACULTCONC",
        }],
    )
    salary_by_indicator = {
        item["indicador"]: item
        for item in salary_findings
        if item.get("indicador")
    }
    assert salary_by_indicator["IREM-INDPEND"]["indicador_agregador_com_detalhe"] is True
    assert _audit_finding_blocks_preview(salary_by_indicator["IREM-INDPEND"]) is False
    assert _audit_finding_blocks_preview(salary_by_indicator["PREC-FACULTCONC"]) is False


def test_prec_menor_min_tem_interpretacao_temporal_e_nao_confunde_psc():
    old = interpretar_indicador_cnis("PREC-MENOR-MIN", "2018-10", "CONTRIBUINTE INDIVIDUAL")
    new = interpretar_indicador_cnis("PREC-MENOR-MIN", "2020-03", "CONTRIBUINTE INDIVIDUAL")
    psc_old = interpretar_indicador_cnis("PSC-MEN-SM-EC103", "2018-10", "CONTRIBUINTE INDIVIDUAL")
    psc_new = interpretar_indicador_cnis("PSC-MEN-SM-EC103", "2020-03", "CONTRIBUINTE INDIVIDUAL")
    assert "anterior a 11/2019" in old["vigencia_regra"]
    assert "PSC-MEN-SM-EC103" in new["explicacao"]
    assert psc_old["severidade"] == "CONFERIR"
    assert psc_new["severidade"] == "PENDENCIA_OFICIAL"


def test_indicador_facultcon_conhece_variante_de_digitacao():
    parsed = interpretar_indicador_cnis("PREC-FACULT-CONC", "2020-02", "FACULTATIVO")
    assert parsed["codigo_oficial"] == "PREC-FACULTCONC"
    assert parsed["severidade"] == "CONFERIR"


def test_exportacao_auditoria_inclui_fundamento_e_fonte_oficial(tmp_path):
    findings = auditar_registros_cnis(
        [{
            "id": 7, "categoria": "FACULTATIVO", "data_inicio": "2020-01-01",
            "data_fim": None, "sequencia_cnis": 7, "indicador_cnis": "PREC-FACULTCONC",
        }],
        [],
    )
    path = exportar_auditoria_cnis_csv(findings, tmp_path / "indicadores.csv")
    content = path.read_text(encoding="utf-8-sig")
    assert "Fundamento normativo" in content
    assert "Fonte oficial" in content
    assert "Portaria DIRBEN/INSS nº 990/2022" in content



def test_auditoria_preserva_ocorrencias_ambiguas_de_prec_cod1821():
    links = [{
        "id": 901, "cliente_id": 1, "categoria": "COMUM",
        "data_inicio": "1998-02-01", "data_fim": "2004-09-30",
        "sequencia_cnis": 901,
        "indicador_cnis": "PREC-COD1821",
        "observacoes": '{"indicadores":["PREC-COD1821"]}',
    }]
    findings = auditar_registros_cnis(links, [])
    finding = next(
        item for item in findings
        if item.get("indicador") == "PREC-COD1821"
    )

    assert finding["catalogo_contexto_ambiguo"] is True
    assert "CsPendencia / CONTRIBUIÇÕES / p. 3" in finding["ocorrencias_catalogo_resumo"]
    assert "CsPendencia / VÍNCULOS E REMUNERAÇÕES / p. 28" in finding["ocorrencias_catalogo_resumo"]
    assert "complementação" in finding["ocorrencias_catalogo_resumo"].lower()
    assert "valor da contribuição ausente" in finding["ocorrencias_catalogo_resumo"].lower()


def test_auditoria_preserva_duas_interpretacoes_de_prem_empr():
    links = [{
        "id": 902, "cliente_id": 1, "categoria": "COMUM",
        "data_inicio": "2000-01-01", "data_fim": "2004-09-30",
        "sequencia_cnis": 902,
        "indicador_cnis": "PREM-EMPR",
        "observacoes": '{"indicadores":["PREM-EMPR"]}',
    }]
    findings = auditar_registros_cnis(links, [])
    finding = next(item for item in findings if item.get("indicador") == "PREM-EMPR")
    summary = finding["ocorrencias_catalogo_resumo"].lower()

    assert finding["catalogo_contexto_ambiguo"] is True
    assert "após a data de encerramento" in summary
    assert "antes da data de início" in summary


def test_motor_respeita_bloqueia_previa_em_vez_de_usar_severidade_sozinha():
    # ASE-IND exige revisão jurídica do período rural, mas a anotação do Anexo V
    # não bloqueia automaticamente o registro inteiro; a regra rural própria
    # ainda fará a análise do intervalo.
    assert _audit_finding_blocks_preview({
        "codigo": "INDICADOR_CNIS_ASE_IND",
        "indicador": "ASE-IND",
        "severidade": "REVISAO_OBRIGATORIA",
        "bloqueia_previa": False,
    }) is False
    assert _audit_finding_blocks_preview({
        "codigo": "INDICADOR_CNIS_PREM_FVIN",
        "indicador": "PREM-FVIN",
        "severidade": "CONFERIR",
        "bloqueia_previa": True,
    }) is True


def test_achado_de_indicador_desconhecido_continua_bloqueado_por_seguranca():
    assert _audit_finding_blocks_preview({
        "codigo": "INDICADOR_CNIS_NAO_CATALOGADO",
        "indicador": "CODIGO-AINDA-DESCONHECIDO",
        "severidade": "CONFERIR",
    }) is True


def test_achados_tecnicos_nao_relacionados_a_indicador_preservam_severidade():
    assert _audit_finding_blocks_preview({
        "codigo": "DATA_VINCULO_INVALIDA",
        "severidade": "REVISAO_OBRIGATORIA",
    }) is True
    assert _audit_finding_blocks_preview({
        "codigo": "VINCULOS_CONCOMITANTES",
        "severidade": "INFORMATIVO",
    }) is False


def test_previa_automatica_aceita_indicador_catalogado_nao_bloqueante():
    link = {
        "id": 1,
        "categoria": "COMUM",
        "data_inicio": "2010-01-01",
        "data_fim": "2020-12-31",
        "confianca_extracao": "ALTA",
        "indicador_cnis": "PREC-FACULTCONC",
        "observacoes": '{"documento_cnis_id":"doc-1"}',
    }
    assert _auto_cnis_indicators_allow_preview(link, category="COMUM") is True
    assert _auto_cnis_record_allowed(link, link=True) is True


def test_previa_automatica_aceita_ajuste_ec103_operacionalmente_bloqueado_sem_invalidar_salario():
    salary = {
        "competencia": "2023-04",
        "valor_centavos": 132000,
        "confianca_extracao": "ALTA",
        "indicador_cnis": "PREM-BLOQ-EC103",
        "observacoes": '{"documento_cnis_id":"doc-2"}',
    }
    metadata = interpretar_indicador_cnis("PREM-BLOQ-EC103", "2023-04")
    assert metadata["bloqueia_previa"] is False
    assert metadata["bloqueia_ajustes_ec103"] is True
    assert _auto_cnis_indicators_allow_preview(salary, competence="2023-04") is True
    assert _auto_cnis_record_allowed(salary, link=False) is True


def test_previa_automatica_bloqueia_agregador_sem_detalhe_e_codigo_desconhecido():
    aggregate = {
        "confianca_extracao": "ALTA",
        "indicador_cnis": "IREM-INDPEND",
        "observacoes": '{"documento_cnis_id":"doc-3"}',
    }
    unknown = {
        "confianca_extracao": "ALTA",
        "indicador_cnis": "CODIGO-NAO-CATALOGADO",
        "observacoes": '{"documento_cnis_id":"doc-4"}',
    }
    assert _auto_cnis_indicators_allow_preview(aggregate) is False
    assert _auto_cnis_indicators_allow_preview(unknown) is False
    with_detail = {
        "confianca_extracao": "ALTA",
        "indicador_cnis": "IREC-INDPEND, PREC-FACULTCONC",
        "observacoes": '{"documento_cnis_id":"doc-7"}',
    }
    assert _auto_cnis_indicators_allow_preview(with_detail) is True


def test_previa_automatica_bloqueia_so_a_remuneracao_com_indicador_de_salario():
    salary = {
        "competencia": "2018-07",
        "valor_centavos": 180000,
        "confianca_extracao": "ALTA",
        "indicador_cnis": "PREM-FVIN",
        "observacoes": '{"documento_cnis_id":"doc-5"}',
    }
    assert _auto_cnis_indicators_allow_preview(salary, competence="2018-07") is False
    assert _audit_finding_blocks_preview({
        "codigo": "INDICADOR_CNIS_PREM_FVIN",
        "indicador": "PREM-FVIN",
        "severidade": "PENDENCIA_OFICIAL",
        "bloqueia_previa": True,
        "remuneracao_id": 50,
        "vinculo_id": 10,
    }) is True


def test_previa_automatica_usa_categoria_do_vinculo_ao_validar_remuneracao():
    salary = {
        "competencia": "2023-04",
        "valor_centavos": 132000,
        "confianca_extracao": "ALTA",
        "indicador_cnis": "PREC-FACULTCONC",
        "observacoes": '{"documento_cnis_id":"doc-6"}',
    }
    assert _auto_cnis_record_allowed(
        salary,
        link=False,
        category="COMUM",
    ) is True


def test_resultado_da_previa_expoe_o_escopo_de_cada_indicador_cnis():
    impact = _summarize_cnis_indicator_impact([
        {
            "codigo": "INDICADOR_CNIS_PREM_FVIN",
            "indicador": "PREM-FVIN",
            "titulo": "Remuneração posterior ao fim do vínculo",
            "descricao": "A competência está fora do período do vínculo.",
            "severidade": "PENDENCIA_OFICIAL",
            "bloqueia_previa": True,
            "bloqueia_ajustes_ec103": False,
            "competencia": "2018-07",
            "vinculo_id": 10,
            "remuneracao_id": 50,
            "classe_anexo_v": "CsPendencia",
            "grupo_anexo_v": "VÍNCULOS E REMUNERAÇÕES",
            "pagina_anexo_v": 33,
        },
        {
            "codigo": "INDICADOR_CNIS_ASE_IND",
            "indicador": "ASE-IND",
            "titulo": "Período rural não ratificado",
            "descricao": "Conferir tratamento rural.",
            "severidade": "REVISAO_OBRIGATORIA",
            "bloqueia_previa": False,
            "bloqueia_ajustes_ec103": False,
            "vinculo_id": 20,
            "classe_anexo_v": "CsAcerto",
        },
        {
            "codigo": "INDICADOR_CNIS_PREM_BLOQ_EC103",
            "indicador": "PREM-BLOQ-EC103",
            "titulo": "Remuneração bloqueada para ajustes",
            "descricao": "Bloqueio apenas operacional.",
            "severidade": "CONFERIR",
            "bloqueia_previa": False,
            "bloqueia_ajustes_ec103": True,
            "competencia": "2023-04",
            "remuneracao_id": 70,
        },
        {
            "codigo": "COMPETENCIA_INVALIDA",
            "severidade": "BLOQUEIA_PREVIA",
        },
    ])
    assert len(impact) == 3
    assert impact[0]["bloqueia_previa"] is True
    assert impact[0]["remuneracao_id"] == 50
    assert impact[0]["competencia"] == "2018-07"
    assert impact[1]["bloqueia_previa"] is False
    assert impact[1]["classe_anexo_v"] == "CsAcerto"
    assert impact[2]["bloqueia_previa"] is False
    assert impact[2]["bloqueia_ajustes_ec103"] is True

def _insert_automatic_preview_client(db, *, link_indicator=None, salary_rows=None):
    client_id = db.add_client(
        nome="Cliente de teste CNIS",
        cpf="12345678901",
        data_nascimento="1965-04-23",
        sexo="F",
        der="2026-12-01",
        dib="2026-12-01",
    )
    now = "2026-12-03T12:00:00"
    with db.connection() as conn:
        cursor = conn.execute(
            """INSERT INTO vinculos
               (cliente_id, categoria, empregador, data_inicio, data_fim,
                sequencia_cnis, confianca_extracao, indicador_cnis,
                incluir_calculo, status_revisao, observacoes, criado_em, atualizado_em)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                client_id, "COMUM", "Empregador de teste",
                "2000-01-01", "2020-12-31", 77, "ALTA", link_indicator,
                0, "NAO_REVISADO",
                '{"documento_cnis_id":"doc-link","confianca_extracao":"ALTA"}',
                now, now,
            ),
        )
        link_id = int(cursor.lastrowid)
        for index, row in enumerate(salary_rows or [], start=1):
            conn.execute(
                """INSERT INTO remuneracoes
                   (cliente_id, vinculo_id, sequencia_cnis, competencia,
                    valor_centavos, indicador_cnis, origem, status_validacao,
                    descartar, salario_contribuicao_ausente, observacoes,
                    criado_em, atualizado_em)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    client_id, link_id, 77, row["competencia"],
                    int(row.get("valor_centavos", 150000)), row.get("indicador_cnis"),
                    "CNIS", "PENDENTE", 0, 0,
                    json.dumps({
                        "documento_cnis_id": f"doc-salario-{index}",
                        "confianca_extracao": "ALTA",
                    }),
                    now, now,
                ),
            )
    return client_id, link_id


def test_previa_auto_bloqueia_apenas_competencia_com_indicador_de_remuneracao():
    db = Database(Path(mkdtemp()) / "cnis-preview-salary.sqlite3")
    db.initialize(seed=False)
    client_id, link_id = _insert_automatic_preview_client(
        db,
        salary_rows=[
            {"competencia": "2018-07", "indicador_cnis": "PREM-FVIN"},
            {"competencia": "2018-08", "indicador_cnis": "PREC-FACULTCONC"},
            {"competencia": "2018-09", "indicador_cnis": None},
        ],
    )
    result = analisar_cliente(
        db, client_id, "2026-12-03",
        modo_automatico=True,
        incluir_base_projecao=True,
    )

    assert result["vinculos_cnis_automaticos"] == 1
    assert result["remuneracoes_cnis_automaticas"] == 2
    assert result["remuneracoes_cnis_bloqueadas"] == 1
    assert {row["competencia"] for row in result["base_projecao"]["salarios"]} == {
        "2018-08", "2018-09"
    }
    impact = {item["indicador"]: item for item in result["indicadores_cnis_impacto"]}
    assert impact["PREM-FVIN"]["bloqueia_previa"] is True
    assert impact["PREM-FVIN"]["remuneracao_id"] is not None
    assert impact["PREM-FVIN"]["vinculo_id"] == link_id
    assert impact["PREC-FACULTCONC"]["bloqueia_previa"] is False


def test_previa_auto_bloqueia_vinculo_e_suas_remuneracoes_quando_o_indicador_e_do_vinculo():
    db = Database(Path(mkdtemp()) / "cnis-preview-link.sqlite3")
    db.initialize(seed=False)
    client_id, link_id = _insert_automatic_preview_client(
        db,
        link_indicator="PRPPS",
        salary_rows=[
            {"competencia": "2018-07", "indicador_cnis": None},
        ],
    )
    result = analisar_cliente(
        db, client_id, "2026-12-03",
        modo_automatico=True,
        incluir_base_projecao=True,
    )

    assert result["vinculos_cnis_automaticos"] == 0
    assert result["vinculos_cnis_bloqueados"] == 1
    assert result["remuneracoes_cnis_automaticas"] == 0
    assert result["remuneracoes_cnis_bloqueadas"] == 1
    assert result["base_projecao"]["periodos"] == []
    assert result["base_projecao"]["salarios"] == []


def test_cobertura_especial_usa_uniao_de_periodos_e_separa_marco_da_reforma():
    links = [{
        "id": 1,
        "categoria": "ESPECIAL",
        "data_inicio": "2018-01-01",
        "data_fim": "2020-12-31",
        "especial_grau": 25,
    }]
    documents = [
        {
            "id": 10, "vinculo_id": 1, "tipo_documento": "PPP",
            "periodo_inicio": "2018-01-01", "periodo_fim": "2019-12-31",
            "agente_nocivo": "Ruído", "criterio_avaliacao": "QUANTITATIVO",
            "exposicao_habitual_permanente": "SIM",
            "status_conferencia": "METADADOS_CONFERIDOS",
        },
        {
            "id": 11, "vinculo_id": 1, "tipo_documento": "FORMULARIO_ANTIGO",
            "periodo_inicio": "2018-06-01", "periodo_fim": "2019-03-31",
            "agente_nocivo": "Ruído", "criterio_avaliacao": "QUANTITATIVO",
            "exposicao_habitual_permanente": "SIM",
            "status_conferencia": "METADADOS_CONFERIDOS",
        },
        {
            "id": 12, "vinculo_id": 1, "tipo_documento": "LTCAT",
            "periodo_inicio": "2018-01-01", "periodo_fim": "2020-12-31",
            "agente_nocivo": "Ruído", "criterio_avaliacao": "QUANTITATIVO",
            "exposicao_habitual_permanente": "SIM",
            "status_conferencia": "METADADOS_CONFERIDOS",
        },
    ]

    result = analisar_cobertura_documental_atividade_especial(
        links, documents, "2026-12-03"
    )[0]

    assert result["documentos_primarios_com_cobertura"] == 2
    assert result["documentos_de_apoio_nao_contabilizados"] == [12]
    assert result["dias_potencialmente_cobertos_por_documentos"] == 730
    assert result["dias_potencialmente_cobertos_ate_12_11_2019"] == 681
    assert result["dias_potencialmente_cobertos_a_partir_13_11_2019"] == 49
    assert result["pode_somar_tempo_automaticamente"] is False
    assert result["pode_converter_para_comum_automaticamente"] is False
    assert result["status"] == "CANDIDATOS_DOCUMENTAIS_PARA_REVISAO"


def test_cobertura_especial_nao_conta_documento_pendente_divergente_ou_exposicao_nao_confirmada():
    links = [{
        "id": 2, "categoria": "ESPECIAL",
        "data_inicio": "2010-01-01", "data_fim": "2012-12-31",
        "especial_grau": 25,
    }]
    documents = [
        {
            "id": 20, "vinculo_id": 2, "tipo_documento": "PPP",
            "periodo_inicio": "2010-01-01", "periodo_fim": "2010-12-31",
            "agente_nocivo": "Ruído", "criterio_avaliacao": "QUANTITATIVO",
            "exposicao_habitual_permanente": "SIM", "status_conferencia": "PENDENTE",
        },
        {
            "id": 21, "vinculo_id": 2, "tipo_documento": "PPP",
            "periodo_inicio": "2011-01-01", "periodo_fim": "2011-12-31",
            "agente_nocivo": "Ruído", "criterio_avaliacao": "QUANTITATIVO",
            "exposicao_habitual_permanente": "SIM", "status_conferencia": "DIVERGENCIA",
        },
        {
            "id": 22, "vinculo_id": 2, "tipo_documento": "PPP",
            "periodo_inicio": "2012-01-01", "periodo_fim": "2012-12-31",
            "agente_nocivo": "Ruído", "criterio_avaliacao": "QUANTITATIVO",
            "exposicao_habitual_permanente": "NAO",
            "status_conferencia": "METADADOS_CONFERIDOS",
        },
    ]

    result = analisar_cobertura_documental_atividade_especial(
        links, documents, "2026-12-03"
    )[0]

    assert result["dias_potencialmente_cobertos_por_documentos"] == 0
    assert result["documentos_primarios_pendentes"] == [20]
    assert result["documentos_primarios_com_divergencia"] == [21]
    assert result["status"] == "DOCUMENTACAO_INSUFICIENTE_OU_SEM_COBERTURA"


def test_cobertura_especial_exige_periodo_e_campos_minimos_e_limita_ao_vinculo():
    links = [{
        "id": 3, "categoria": "ESPECIAL",
        "data_inicio": "2005-01-01", "data_fim": "2005-12-31",
        "especial_grau": 20,
    }]
    documents = [
        {
            "id": 30, "vinculo_id": 3, "tipo_documento": "PPP",
            "periodo_inicio": "2004-01-01", "periodo_fim": "2006-12-31",
            "agente_nocivo": "Calor", "criterio_avaliacao": "QUANTITATIVO",
            "exposicao_habitual_permanente": "SIM",
            "status_conferencia": "METADADOS_CONFERIDOS",
        },
        {
            "id": 31, "vinculo_id": 3, "tipo_documento": "PPP",
            "periodo_inicio": "2005-01-01", "periodo_fim": None,
            "agente_nocivo": None, "criterio_avaliacao": "NAO_INFORMADO",
            "exposicao_habitual_permanente": "NAO_INFORMADO",
            "status_conferencia": "METADADOS_CONFERIDOS",
        },
    ]

    result = analisar_cobertura_documental_atividade_especial(
        links, documents, "2005-06-30"
    )[0]

    assert result["dias_do_vinculo_no_horizonte"] == 181
    assert result["dias_potencialmente_cobertos_por_documentos"] == 181
    assert result["documentos_primarios_incompletos"][0]["documento_id"] == 31
    assert set(result["documentos_primarios_incompletos"][0]["campos_ausentes"]) == {
        "fim do período", "agente nocivo", "critério de avaliação", "habitualidade/permanência"
    }


def test_analisar_cliente_preserva_documentos_especiais_em_snapshot_hipotetico(tmp_path):
    db = Database(tmp_path / "especial-snapshot.sqlite3")
    db.initialize(seed=False)
    client_id = db.add_client(
        nome="Cliente fictício atividade especial",
        cpf="12345678901",
        data_nascimento="1968-06-10",
        sexo="M",
        der="2026-12-01",
        dib="2026-12-01",
    )
    now = "2026-12-03T12:00:00"
    with db.connection() as conn:
        cursor = conn.execute(
            """INSERT INTO vinculos
               (cliente_id, categoria, data_inicio, data_fim, especial_grau,
                incluir_calculo, status_revisao, observacoes, criado_em, atualizado_em)
               VALUES (?, 'ESPECIAL', '2000-01-01', '2020-12-31', 25,
                       1, 'REVISADO', '{}', ?, ?)""",
            (client_id, now, now),
        )
        link_id = int(cursor.lastrowid)
    db.add_special_document(
        client_id,
        link_id,
        tipo_documento="PPP",
        identificacao="PPP fictício",
        periodo_inicio="2000-01-01",
        periodo_fim="2019-12-31",
        agente_nocivo="Ruído",
        criterio_avaliacao="QUANTITATIVO",
        exposicao_habitual_permanente="SIM",
        status_conferencia="METADADOS_CONFERIDOS",
    )
    snapshot = {
        "cliente_id": client_id,
        "vinculos": [{
            "id": link_id,
            "cliente_id": client_id,
            "categoria": "ESPECIAL",
            "data_inicio": "2000-01-01",
            "data_fim": "2020-12-31",
            "especial_grau": 25,
            "incluir_calculo": 1,
            "status_revisao": "REVISADO",
            "observacoes": "{}",
        }],
        "remuneracoes": [],
        "cenario": {"id": 1, "nome": "Hipótese sem alteração do documento"},
    }

    result = analisar_cliente(
        db,
        client_id,
        "2026-12-03",
        modo_automatico=True,
        snapshot_cnis=snapshot,
    )

    coverage = result["atividade_especial_documental"]
    assert len(coverage) == 1
    assert coverage[0]["vinculo_id"] == link_id
    assert coverage[0]["dias_potencialmente_cobertos_por_documentos"] > 0
    assert coverage[0]["pode_somar_tempo_automaticamente"] is False
    assert result["cenario_acerto"]["cnis_original_alterado"] is False


def test_auditoria_ignora_salario_descartado_nos_duplicados_e_somatorios():
    links = [{
        "id": 1,
        "categoria": "COMUM",
        "data_inicio": "2019-11-01",
        "data_fim": "2019-11-30",
        "sequencia_cnis": 10,
    }]
    salaries = [
        {
            "id": 1, "vinculo_id": 1, "sequencia_cnis": 10,
            "competencia": "2019-11", "valor_centavos": 200000,
            "descartar": False, "tipo_lancamento": "REMUNERACAO",
        },
        {
            "id": 2, "vinculo_id": 1, "sequencia_cnis": 10,
            "competencia": "2019-11", "valor_centavos": 300000,
            "descartar": True, "tipo_lancamento": "REMUNERACAO",
        },
    ]
    findings = auditar_registros_cnis(
        links,
        salaries,
        salario_minimo={"2019-11": 250000},
        teto_rgps={"2019-11": 600000},
    )
    codes = {item["codigo"] for item in findings}
    assert "COMPETENCIA_AGREGADA_ABAIXO_MINIMO" in codes
    assert "POSSIVEL_REMUNERACAO_DUPLICADA" not in codes
    assert "SOMA_CONCOMITANTE_SUPERA_TETO" not in codes


def test_auditoria_bloqueia_valor_de_remuneracao_fracionario_em_centavos():
    links = [{
        "id": 71, "categoria": "COMUM", "data_inicio": "2010-01-01",
        "data_fim": "2020-12-31", "sequencia_cnis": 71,
    }]
    salaries = [{
        "id": 72, "vinculo_id": 71, "competencia": "2015-03",
        "valor_centavos": 200000.5, "salario_contribuicao_ausente": 0,
        "indicador_cnis": "IREM-INDPEND",
        "observacoes": '{"confianca_extracao":"ALTA","indicadores":["IREM-INDPEND"]}',
    }]
    findings = auditar_registros_cnis(links, salaries)
    invalid = next(item for item in findings if item["codigo"] == "REMUNERACAO_VALOR_INVALIDO")
    assert invalid["severidade"] == "BLOQUEIA_PREVIA"
    assert invalid["remuneracao_id"] == 72
    assert invalid["competencia"] == "2015-03"
    assert any(item["codigo"] == "INDICADOR_CNIS_IREM_INDPEND" for item in findings)


def test_auditoria_bloqueia_valor_nao_finito_booleano_ou_negativo():
    links = []
    salaries = [
        {"id": 1, "competencia": "2015-01", "valor_centavos": True},
        {"id": 2, "competencia": "2015-02", "valor_centavos": "NaN"},
        {"id": 3, "competencia": "2015-03", "valor_centavos": -100},
    ]
    findings = auditar_registros_cnis(links, salaries)
    blocked = [item for item in findings if item["codigo"] == "REMUNERACAO_VALOR_INVALIDO"]
    assert {item["remuneracao_id"] for item in blocked} == {1, 2, 3}
