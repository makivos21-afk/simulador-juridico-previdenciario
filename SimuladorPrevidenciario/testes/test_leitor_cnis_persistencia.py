from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest

import leitor_cnis
from database import Database


def _client(db: Database) -> int:
    db.initialize(seed=False)
    return db.add_client(
        nome="Segurado Sintético",
        cpf="12345678901",
        data_nascimento="1970-05-10",
        sexo="M",
        der="2026-12-01",
    )


def _result(pdf: Path) -> leitor_cnis.CNISResult:
    payload_hash = hashlib.sha256(pdf.read_bytes()).hexdigest()
    return leitor_cnis.CNISResult(
        arquivo=str(pdf),
        sha256=payload_hash,
        paginas=2,
        tipo_extrato=["RELACOES_PREVIDENCIARIAS", "REMUNERACOES_E_CONTRIBUICOES"],
        segurado=leitor_cnis.Segurado(nome="Segurado Sintético"),
        vinculos=[
            leitor_cnis.Vinculo(
                sequencia=4,
                nit="12345678901",
                codigo_empregador="12.345.678/0001-99",
                empregador="EMPRESA SINTÉTICA LTDA",
                tipo_filiado="EMPREGADO",
                data_inicio="2018-01-01",
                data_fim="2020-12-31",
                natureza_registro="VINCULO",
                texto_original="4 EMPRESA SINTÉTICA LTDA 01/01/2018 31/12/2020",
                confianca="MEDIA",
            )
        ],
        remuneracoes=[
            leitor_cnis.Remuneracao(
                sequencia_vinculo=4,
                competencia="2020-01",
                valor_contribuicao_centavos=None,
                salario_contribuicao_centavos=250000,
                tipo_lancamento="REMUNERACAO",
                texto_original="01/2020 2.500,00",
                confianca="MEDIA",
            ),
            leitor_cnis.Remuneracao(
                sequencia_vinculo=4,
                competencia="2020-02",
                valor_contribuicao_centavos=20000,
                salario_contribuicao_centavos=None,
                tipo_lancamento="CONTRIBUICAO",
                texto_original="02/2020 200,00",
                confianca="BAIXA",
            ),
        ],
        avisos=["Importação sintética para teste."],
        texto_extraido="EXTRATO PREVIDENCIARIO CNIS",
        paginas_ocr=[2],
        paginas_ocr_solicitadas=[2],
        linhas_ocr_rejeitadas=[
            {"pagina": 2, "texto": "2.500,00", "confianca": 0.72}
        ],
    )


def test_importacao_cnis_preserva_pdf_e_deixa_todos_os_registros_pendentes(tmp_path: Path) -> None:
    db = Database(tmp_path / "persistencia.sqlite3")
    client_id = _client(db)
    source_pdf = tmp_path / "cnis-sintetico.pdf"
    source_pdf.write_bytes(b"%PDF-1.4\\nCNIS SINTETICO PARA TESTES\\n%%EOF")
    expected_hash = hashlib.sha256(source_pdf.read_bytes()).hexdigest()

    saved = leitor_cnis.save_to_database(_result(source_pdf), client_id, db)

    assert saved["status"] == "PENDENTE_CONFERENCIA"
    assert saved["vinculos_inseridos"] == 1
    assert saved["remuneracoes_inseridas"] == 2
    assert saved["paginas_ocr"] == [2]
    assert saved["paginas_ocr_solicitadas"] == [2]
    assert saved["linhas_ocr_rejeitadas"] == 1

    stored_pdf = Path(saved["arquivo_armazenado"])
    assert stored_pdf.is_file()
    assert hashlib.sha256(stored_pdf.read_bytes()).hexdigest() == expected_hash

    with db.connection() as conn:
        document = conn.execute(
            "SELECT * FROM documentos_cnis WHERE id=?", (saved["documento_id"],)
        ).fetchone()
        links = conn.execute(
            "SELECT * FROM vinculos WHERE cliente_id=?", (client_id,)
        ).fetchall()
        salaries = conn.execute(
            "SELECT * FROM remuneracoes WHERE cliente_id=? ORDER BY competencia",
            (client_id,),
        ).fetchall()
        history = conn.execute(
            "SELECT * FROM historico_alteracoes WHERE tabela='documentos_cnis' AND registro_id=?",
            (saved["documento_id"],),
        ).fetchone()

    assert document is not None
    assert document["sha256"] == expected_hash
    assert document["status_leitura"] == "EXTRAIDO_PENDENTE_REVISAO"
    assert len(links) == 1
    assert links[0]["sequencia_cnis"] == 4
    assert links[0]["incluir_calculo"] == 0
    assert links[0]["status_revisao"] == "PENDENTE_CONFERENCIA"
    assert len(salaries) == 2
    assert salaries[0]["vinculo_id"] == links[0]["id"]
    assert salaries[0]["sequencia_cnis"] == 4
    assert salaries[0]["valor_centavos"] == 250000
    assert salaries[0]["status_validacao"] == "PENDENTE_CONFERENCIA"
    assert salaries[0]["origem"] == "CNIS_PDF_OCR"
    assert salaries[1]["vinculo_id"] == links[0]["id"]
    assert salaries[1]["sequencia_cnis"] == 4
    assert salaries[1]["valor_centavos"] == 0
    assert salaries[1]["salario_contribuicao_ausente"] == 1
    assert salaries[1]["valor_contribuicao_centavos"] == 20000
    assert salaries[1]["status_validacao"] == "PENDENTE_CONFERENCIA"

    audit = json.loads(document["dados_extraidos_json"])
    assert audit["paginas_ocr"] == [2]
    assert audit["linhas_ocr_rejeitadas"][0]["confianca"] == 0.72
    assert history is not None
    assert history["acao"] == "IMPORTACAO_CNIS"


def test_importacao_cnis_duplicada_e_bloqueada_sem_criar_novo_registro(tmp_path: Path) -> None:
    db = Database(tmp_path / "duplicado.sqlite3")
    client_id = _client(db)
    source_pdf = tmp_path / "cnis-duplicado.pdf"
    source_pdf.write_bytes(b"%PDF-1.4\\nCNIS DUPLICADO PARA TESTES\\n%%EOF")
    result = _result(source_pdf)

    first = leitor_cnis.save_to_database(result, client_id, db)
    with pytest.raises(leitor_cnis.CNISReaderError, match="importado"):
        leitor_cnis.save_to_database(result, client_id, db)

    with db.connection() as conn:
        docs = conn.execute(
            "SELECT COUNT(*) FROM documentos_cnis WHERE cliente_id=?", (client_id,)
        ).fetchone()[0]
        links = conn.execute(
            "SELECT COUNT(*) FROM vinculos WHERE cliente_id=?", (client_id,)
        ).fetchone()[0]
        salaries = conn.execute(
            "SELECT COUNT(*) FROM remuneracoes WHERE cliente_id=?", (client_id,)
        ).fetchone()[0]

    assert docs == 1
    assert links == 1
    assert salaries == 2
    assert Path(first["arquivo_armazenado"]).is_file()


def test_importacao_cnis_recusa_pdf_alterado_apos_leitura(tmp_path: Path) -> None:
    db = Database(tmp_path / "alterado.sqlite3")
    client_id = _client(db)
    source_pdf = tmp_path / "cnis-alterado.pdf"
    source_pdf.write_bytes(b"%PDF-1.4\\nVERSAO ORIGINAL\\n%%EOF")
    result = _result(source_pdf)

    source_pdf.write_bytes(b"%PDF-1.4\\nARQUIVO ALTERADO DEPOIS DA LEITURA\\n%%EOF")
    with pytest.raises(leitor_cnis.CNISReaderError, match="alterado"):
        leitor_cnis.save_to_database(result, client_id, db)

    with db.connection() as conn:
        docs = conn.execute("SELECT COUNT(*) FROM documentos_cnis").fetchone()[0]
        links = conn.execute("SELECT COUNT(*) FROM vinculos").fetchone()[0]
        salaries = conn.execute("SELECT COUNT(*) FROM remuneracoes").fetchone()[0]

    stored_dir = tmp_path / "documentos" / f"cliente_{client_id}"
    assert docs == 0
    assert links == 0
    assert salaries == 0
    assert not stored_dir.exists()



def test_importacao_nao_associa_remuneracao_a_sequencia_cnis_ambigua(tmp_path: Path) -> None:
    db = Database(tmp_path / "sequencia-ambigua.sqlite3")
    client_id = _client(db)
    source_pdf = tmp_path / "cnis-sequencia-ambigua.pdf"
    source_pdf.write_bytes(b"%PDF-1.4\\nCNIS TESTE SEQUENCIA AMBIGUA\\n%%EOF")
    result = _result(source_pdf)
    result.vinculos.append(
        leitor_cnis.Vinculo(
            sequencia=4, empregador="SEGUNDO REGISTRO SINTETICO",
            tipo_filiado="EMPREGADO", data_inicio="2021-01-01",
            data_fim="2022-12-31", natureza_registro="VINCULO", confianca="MEDIA",
        )
    )
    result.remuneracoes = [result.remuneracoes[0]]
    result.inconsistencias = leitor_cnis._validate_extracted_records(
        result.vinculos, result.remuneracoes
    )
    saved = leitor_cnis.save_to_database(result, client_id, db)
    with db.connection() as conn:
        salary = conn.execute(
            "SELECT vinculo_id, sequencia_cnis, observacoes FROM remuneracoes WHERE cliente_id=?", (client_id,)
        ).fetchone()
    assert saved["inconsistencias_quantidade"] == 1
    assert salary is not None
    assert salary["vinculo_id"] is None
    assert salary["sequencia_cnis"] == 4
    assert '"sequencia_cnis": 4' in salary["observacoes"]
    assert "SEQUENCIA_CNIS_REPETIDA" in salary["observacoes"]
    from auditoria_cnis import auditar_registros_cnis
    with db.connection() as conn:
        links = [dict(row) for row in conn.execute(
            "SELECT * FROM vinculos WHERE cliente_id=?", (client_id,)
        ).fetchall()]
        salaries = [dict(row) for row in conn.execute(
            "SELECT * FROM remuneracoes WHERE cliente_id=?", (client_id,)
        ).fetchall()]
    findings = auditar_registros_cnis(links, salaries)
    assert any(
        item["codigo"] == "SEQUENCIA_REMUNERACAO_ASSOCIACAO_AMBIGUA"
        for item in findings
    )



def test_migracao_aditiva_cria_coluna_sequencia_cnis_sem_perder_registro(tmp_path: Path) -> None:
    import sqlite3

    legacy_path = tmp_path / "banco-legado.sqlite3"
    conn = sqlite3.connect(legacy_path)
    conn.execute(
        """CREATE TABLE remuneracoes (
               id INTEGER PRIMARY KEY,
               cliente_id INTEGER NOT NULL,
               vinculo_id INTEGER,
               competencia TEXT NOT NULL,
               valor_centavos INTEGER NOT NULL,
               observacoes TEXT
           )"""
    )
    conn.execute(
        "INSERT INTO remuneracoes VALUES (1, 7, NULL, '2021-04', 123456, '{}')"
    )
    leitor_cnis._ensure_db_columns(conn)
    columns = {row[1] for row in conn.execute("PRAGMA table_info(remuneracoes)")}
    row = conn.execute(
        "SELECT id, cliente_id, competencia, valor_centavos, sequencia_cnis FROM remuneracoes WHERE id=1"
    ).fetchone()
    conn.commit()
    conn.close()

    assert "sequencia_cnis" in columns
    assert row == (1, 7, "2021-04", 123456, None)
