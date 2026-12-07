from pathlib import Path
from decimal import Decimal
import hashlib
import json

import pytest

from database import Database
from leitor_cnis import CNISReaderError, CNISResult, Remuneracao, Segurado, Vinculo, save_to_database, _parse_remunerations
from app import month_or_raise, money, _ui_centavos_inteiros_nao_negativos, _texto_centavos_seguro, _centavos_para_editor, _inteiro_ui_para_editor, _texto_bps_seguro, cnis_import_preview_text, codigo_marco_pbc, PBC_MARCO_OPCOES, montar_snapshot_calculo, remuneration_validation_label, cnis_ocr_status_label, build_vinculo_association_options, SEM_VINCULO_ASSOCIADO, remuneration_filter_clause, REMUNERATION_FILTERS, remuneration_review_update, cnis_validation_findings_text, iso_date_or_none, formatar_data_br


def _cnis(sha: str = "hash-teste", arquivo: str = "extrato-teste.pdf") -> CNISResult:
    return CNISResult(
        arquivo=arquivo,
        sha256=sha,
        paginas=2,
        tipo_extrato=["EXTRATO_PREVIDENCIARIO"],
        segurado=Segurado(cpf="12345678901", nome="Segurado Teste"),
        vinculos=[
            Vinculo(
                sequencia=1,
                empregador="EMPRESA TESTE",
                data_inicio="1990-01-01",
                data_fim="1995-12-31",
                tipo_filiado="EMPREGADO",
                natureza_registro="VINCULO",
                confianca="ALTA",
            )
        ],
        remuneracoes=[
            Remuneracao(
                sequencia_vinculo=1,
                competencia="1990-01",
                salario_contribuicao_centavos=150000,
                valor_contribuicao_centavos=30000,
                tipo_lancamento="REMUNERACAO",
            )
        ],
        avisos=[],
    )

def _make_cnis_file(tmp_path: Path, name: str = "extrato-teste.pdf") -> CNISResult:
    source = tmp_path / name
    source.write_bytes(b"%PDF-1.4\n% fixture CNIS para teste de integridade\n%%EOF")
    digest = hashlib.sha256(source.read_bytes()).hexdigest()
    return _cnis(digest, str(source))


def test_migracao_aditiva_cria_colunas_de_remuneracao(tmp_path: Path) -> None:
    db = Database(tmp_path / "simulador.sqlite3")
    db.initialize(seed=False)
    with db.connection() as conn:
        columns = {row["name"] for row in conn.execute("PRAGMA table_info(remuneracoes)")}
    assert {"data_pagamento", "valor_contribuicao_centavos", "tipo_lancamento"} <= columns


def test_importacao_cnis_usa_o_banco_injetado_e_fica_pendente(tmp_path: Path) -> None:
    db = Database(tmp_path / "simulador.sqlite3")
    db.initialize(seed=True)
    client_id = db.add_client(
        nome="Segurado Teste",
        cpf="12345678901",
        data_nascimento="1965-04-23",
        sexo="M",
    )

    cnis = _make_cnis_file(tmp_path)
    result = save_to_database(cnis, client_id, database=db)

    assert result["vinculos_inseridos"] == 1
    assert result["remuneracoes_inseridas"] == 1
    with db.connection() as conn:
        link = conn.execute("SELECT * FROM vinculos WHERE cliente_id=?", (client_id,)).fetchone()
        salary = conn.execute("SELECT * FROM remuneracoes WHERE cliente_id=?", (client_id,)).fetchone()
        document = conn.execute("SELECT * FROM documentos_cnis WHERE cliente_id=?", (client_id,)).fetchone()
    assert link["incluir_calculo"] == 0
    assert link["status_revisao"] == "PENDENTE_CONFERENCIA"
    assert salary["valor_centavos"] == 150000
    assert salary["valor_contribuicao_centavos"] == 30000
    assert document["sha256"] == cnis.sha256
    stored_pdf = Path(document["caminho_arquivo"])
    assert stored_pdf.exists()
    assert stored_pdf != Path(cnis.arquivo)
    assert stored_pdf.read_bytes() == Path(cnis.arquivo).read_bytes()
    assert result["arquivo_armazenado"] == str(stored_pdf)


def test_importacao_duplicada_e_bloqueada(tmp_path: Path) -> None:
    db = Database(tmp_path / "simulador.sqlite3")
    db.initialize(seed=False)
    client_id = db.add_client(
        nome="Segurado Teste",
        cpf="12345678901",
        data_nascimento="1965-04-23",
        sexo="M",
    )
    result = _make_cnis_file(tmp_path, "duplicado.pdf")
    save_to_database(result, client_id, database=db)
    with pytest.raises(CNISReaderError, match="já foi importado"):
        save_to_database(result, client_id, database=db)


def test_validacao_visual_de_valores_e_competencia() -> None:
    assert money(123456) == "R$ 1.234,56"
    assert month_or_raise("2024-02") == "2024-02"
    with pytest.raises(ValueError):
        month_or_raise("2024-13")


def test_remuneracao_sem_salario_preserva_contribuicao_sem_exibir_zero(tmp_path: Path) -> None:
    db = Database(tmp_path / "simulador.sqlite3")
    db.initialize(seed=False)
    client_id = db.add_client(
        nome="Segurado Teste",
        cpf="12345678901",
        data_nascimento="1965-04-23",
        sexo="M",
    )
    result = _make_cnis_file(tmp_path, "sem-salario.pdf")
    result.remuneracoes = [
        Remuneracao(
            sequencia_vinculo=1,
            competencia="1990-02",
            salario_contribuicao_centavos=None,
            valor_contribuicao_centavos=18000,
            tipo_lancamento="CONTRIBUICAO",
        )
    ]

    saved = save_to_database(result, client_id, database=db)
    assert saved["remuneracoes_inseridas"] == 1
    with db.connection() as conn:
        row = conn.execute("SELECT * FROM remuneracoes WHERE cliente_id=?", (client_id,)).fetchone()
    assert row["valor_contribuicao_centavos"] == 18000
    assert row["salario_contribuicao_ausente"] == 1
    assert row["valor_centavos"] == 0  # valor técnico protegido pelo flag de ausência


def test_previa_usa_apenas_vinculos_c_e_salarios_revisados(tmp_path: Path) -> None:
    from integracao_calculos import analisar_cliente
    db = Database(tmp_path / "simulador.sqlite3")
    db.initialize(seed=True)
    client_id = db.add_client(
        nome="Cliente de Análise",
        cpf="98765432100",
        data_nascimento="1965-04-23",
        sexo="M",
        der="2026-12-01",
    )
    now = Database._now()
    with db.connection() as conn:
        cur = conn.execute(
            """INSERT INTO vinculos (cliente_id, categoria, empregador, tipo_filiado,
               data_inicio, data_fim, incluir_calculo, status_revisao, criado_em, atualizado_em)
               VALUES (?, 'COMUM', 'Vínculo selecionado', 'EMPREGADO',
                       '1980-01-01', '2000-01-01', 1, 'REVISADO', ?, ?)""",
            (client_id, now, now),
        )
        selected_id = int(cur.lastrowid)
        conn.execute(
            """INSERT INTO vinculos (cliente_id, categoria, empregador, data_inicio, data_fim,
               incluir_calculo, status_revisao, criado_em, atualizado_em)
               VALUES (?, 'COMUM', 'Vínculo excluído', '2000-01-01', '2020-01-01', 0, 'REVISADO', ?, ?)""",
            (client_id, now, now),
        )
        conn.execute(
            """INSERT INTO vinculos (cliente_id, categoria, empregador, data_inicio, data_fim,
               incluir_calculo, status_revisao, criado_em, atualizado_em)
               VALUES (?, 'COMUM', 'Vínculo C pendente', '1970-01-01', '1979-12-31', 1, 'PENDENTE_CONFERENCIA', ?, ?)""",
            (client_id, now, now),
        )
        conn.execute(
            """INSERT INTO remuneracoes (cliente_id, vinculo_id, competencia, valor_centavos,
               origem, status_validacao, descartar, salario_contribuicao_ausente, criado_em, atualizado_em)
               VALUES (?, ?, '1999-01', 150000, 'MANUAL', 'REVISADO', 0, 0, ?, ?)""",
            (client_id, selected_id, now, now),
        )
        conn.execute(
            """INSERT INTO remuneracoes (cliente_id, vinculo_id, competencia, valor_centavos,
               origem, status_validacao, descartar, salario_contribuicao_ausente, criado_em, atualizado_em)
               VALUES (?, ?, '1999-02', 150000, 'MANUAL', 'PENDENTE_CONFERENCIA', 0, 0, ?, ?)""",
            (client_id, selected_id, now, now),
        )

    result = analisar_cliente(db, client_id, "2026-12-01")
    assert result["vinculos_selecionados"] == 1
    assert result["vinculos_pendentes"] == 1
    assert result["remuneracoes_revisadas"] == 1
    assert result["primeira_filiacao"] == "1970-01-01"
    # O vínculo mais antigo está pendente; o vínculo de 1980 não pode ser
    # apresentado como primeira filiação confirmada enquanto isso não for revisto.
    assert result["primeira_filiacao_confirmada"] is None
    assert result["carencia_meses"] == 1
    assert any("não revisada" in warning for warning in result["avisos"])
    assert any("pendentes de revisão documental" in warning for warning in result["avisos"])
    assert any("vínculo mais antigo não revisado" in warning for warning in result["avisos"])
    permanent = next(
        item for item in result["regras"]
        if item.regra == "Regra permanente — aposentadoria urbana por idade (art. 19)"
    )
    assert any("20 anos" in warning for warning in permanent.observacoes)
    assert result["rmi_disponivel"] is False


def test_regras_transicao_anuais_ficam_rastreaveis_no_banco(tmp_path: Path) -> None:
    db = Database(tmp_path / "simulador.sqlite3")
    db.initialize(seed=True)
    female = db.get_transition_rule(2027, "F")
    male = db.get_transition_rule(2027, "M")
    assert female is not None and male is not None
    assert female["pontos_minimos"] == "94"
    assert female["idade_progressiva"] == "60.0"
    assert male["pontos_minimos"] == "104"
    assert Decimal(male["idade_progressiva"]) == Decimal("65")
    assert "Emenda Constitucional nº 103/2019" in female["fundamento_legal"]
    assert "2027" in female["fonte_titulo"]
    assert "planalto.gov.br" in female["fonte_legal_url"]


def test_backup_database_cria_copia_sqlite_consistente(tmp_path: Path) -> None:
    import sqlite3

    db = Database(tmp_path / "original.sqlite3")
    db.initialize(seed=True)
    db.add_client(
        nome="Cliente Backup",
        cpf="11122233344",
        data_nascimento="1970-05-10",
        sexo="F",
    )

    backup_path = db.backup_database(tmp_path / "backups" / "copia.sqlite3")
    assert backup_path.exists()
    with sqlite3.connect(backup_path) as conn:
        clients = conn.execute("SELECT COUNT(*) FROM clientes").fetchone()[0]
        transitions = conn.execute("SELECT COUNT(*) FROM regras_transicao_anuais").fetchone()[0]
    assert clients == 1
    assert transitions >= 16


def test_relatorio_pdf_preliminar_e_exportado_com_alerta_de_rmi(tmp_path: Path) -> None:
    import pymupdf
    from gerador_pdf import gerar_relatorio_previdenciario

    db = Database(tmp_path / "simulador.sqlite3")
    db.initialize(seed=True)
    client_id = db.add_client(
        nome="Cliente Relatório",
        cpf="55566677788",
        data_nascimento="1965-04-23",
        sexo="M",
        der="2027-01-01",
    )
    output = gerar_relatorio_previdenciario(db, client_id, tmp_path / "relatorio.pdf")
    assert output.exists()
    assert output.read_bytes().startswith(b"%PDF-")
    with pymupdf.open(output) as pdf:
        content = "\\n".join(page.get_text() for page in pdf)
    assert "Relatório preliminar" in content
    assert "61 anos, 8 meses e 9 dias" in content
    assert "RMI não foi calculada" in content
    assert "referência 2027-01" in content
    assert "Não há fatores oficiais MPS importados" in content
    assert "O INPC é uma série estatística mensal" in content
    assert "bases históricas de INPC" not in content
    assert "planalto.gov.br" in content
    assert "Memória de cálculo da média salarial por competência" in content
    assert "Média do PBC — 100% das competências válidas" in content
    assert "Média histórica — seleção dos 80% maiores salários" in content
    assert "Nenhuma remuneração válida foi localizada" in content



def test_backup_completo_inclui_banco_pdfs_cnis_e_manifesto(tmp_path: Path) -> None:
    import json
    import zipfile

    db = Database(tmp_path / "dados" / "simulador.sqlite3")
    db.initialize(seed=True)
    client_id = db.add_client(
        nome="Cliente Backup Completo",
        cpf="22233344455",
        data_nascimento="1970-01-01",
        sexo="F",
    )
    cnis = _make_cnis_file(tmp_path, "origem-backup.pdf")
    save_to_database(cnis, client_id, database=db)

    package = db.backup_complete(tmp_path / "backup_completo.zip")
    assert package.exists()
    with zipfile.ZipFile(package) as archive:
        names = set(archive.namelist())
        assert "banco/simulador_previdenciario.sqlite3" in names
        assert "manifesto.json" in names
        assert "LEIA-ME.txt" in names
        manifest = json.loads(archive.read("manifesto.json"))
        record = manifest["documentos"][0]
        assert record["incluido"] is True
        assert record["sha256_registrado"] == cnis.sha256
        assert record["caminho_no_backup"] in names
        assert archive.read(record["caminho_no_backup"]) == Path(cnis.arquivo).read_bytes()


def test_importacao_recusa_pdf_alterado_depois_da_extracao(tmp_path: Path) -> None:
    db = Database(tmp_path / "simulador.sqlite3")
    db.initialize(seed=False)
    client_id = db.add_client(
        nome="Cliente Hash",
        cpf="99988877766",
        data_nascimento="1975-05-05",
        sexo="F",
    )
    cnis = _make_cnis_file(tmp_path, "alterado.pdf")
    Path(cnis.arquivo).write_bytes(b"%PDF-1.4\\nCONTEUDO ALTERADO\\n%%EOF")

    with pytest.raises(CNISReaderError, match="foi alterado depois da leitura"):
        save_to_database(cnis, client_id, database=db)
    with db.connection() as conn:
        count = conn.execute("SELECT COUNT(*) FROM documentos_cnis").fetchone()[0]
    assert count == 0

def test_marco_pbc_da_tela_e_convertido_para_codigo_estavel():
    for label, code in PBC_MARCO_OPCOES.items():
        assert codigo_marco_pbc(label) == code
        assert codigo_marco_pbc(code) == code
    with pytest.raises(ValueError, match="marco válido"):
        codigo_marco_pbc("Data aleatória")



def test_historico_de_planejamentos_salva_e_lista_versoes_por_cliente(tmp_path: Path) -> None:
    db = Database(tmp_path / "simulador.sqlite3")
    db.initialize(seed=False)
    first = db.add_client(
        nome="Cliente Um", cpf="12345678901",
        data_nascimento="1965-04-23", sexo="M", der="2026-12-01",
    )
    second = db.add_client(
        nome="Cliente Dois", cpf="98765432100",
        data_nascimento="1970-05-10", sexo="F",
    )

    snapshot = {
        "formato_snapshot": 1,
        "data_referencia": "2026-12-01",
        "tempo_dias": 8000,
        "avisos": ["Prévia preliminar"],
        "regras": [],
    }
    saved_id = db.save_calculation(
        first, "Primeira análise", "2026-12-01", "2026-12-01", "0.4.0", snapshot,
    )
    db.save_calculation(
        first, "Segunda análise", "2026-12-01", "2026-12-02", "0.4.0",
        {**snapshot, "tempo_dias": 8001},
    )

    records = db.list_calculations(first)
    assert len(records) == 2
    assert records[0]["nome_calculo"] == "Segunda análise"
    assert records[1]["id"] == saved_id
    assert records[1]["resultado"]["tempo_dias"] == 8000
    assert db.list_calculations(second) == []


def test_excluir_uma_versao_preserva_cliente_documentos_e_demais_planejamentos(tmp_path: Path) -> None:
    db = Database(tmp_path / "simulador.sqlite3")
    db.initialize(seed=False)
    client_id = db.add_client(
        nome="Cliente com histórico", cpf="12345678901",
        data_nascimento="1965-04-23", sexo="M",
    )
    other_client_id = db.add_client(
        nome="Outro cliente", cpf="98765432100",
        data_nascimento="1970-05-10", sexo="F",
    )

    cnis = _make_cnis_file(tmp_path, "cnis-preservado.pdf")
    save_to_database(cnis, client_id, database=db)

    snapshot = {"formato_snapshot": 1, "tempo_dias": 8000, "avisos": []}
    delete_id = db.save_calculation(
        client_id, "Versão a excluir", "2026-12-01", "2026-12-01", "0.5.0-dev", snapshot,
    )
    keep_id = db.save_calculation(
        client_id, "Versão a manter", "2026-12-01", "2026-12-02", "0.5.0-dev", snapshot,
    )
    other_plan_id = db.save_calculation(
        other_client_id, "Plano de outro cliente", None, "2026-12-01", "0.5.0-dev", snapshot,
    )

    with pytest.raises(LookupError, match="não encontrado para este cliente"):
        db.delete_calculation(other_client_id, delete_id)

    assert [item["id"] for item in db.list_calculations(client_id)] == [keep_id, delete_id]
    db.delete_calculation(client_id, delete_id)

    assert [item["id"] for item in db.list_calculations(client_id)] == [keep_id]
    assert [item["id"] for item in db.list_calculations(other_client_id)] == [other_plan_id]
    assert db.get_client(client_id) is not None
    with db.connection() as conn:
        assert conn.execute("SELECT COUNT(*) FROM documentos_cnis WHERE cliente_id=?", (client_id,)).fetchone()[0] == 1
        assert conn.execute("SELECT COUNT(*) FROM vinculos WHERE cliente_id=?", (client_id,)).fetchone()[0] == 1
        assert conn.execute("SELECT COUNT(*) FROM remuneracoes WHERE cliente_id=?", (client_id,)).fetchone()[0] == 1

    with pytest.raises(LookupError, match="não encontrado para este cliente"):
        db.delete_calculation(client_id, delete_id)


def test_salvar_planejamento_rejeita_resultado_nao_json(tmp_path: Path) -> None:
    db = Database(tmp_path / "simulador.sqlite3")
    db.initialize(seed=False)
    client_id = db.add_client(
        nome="Cliente JSON", cpf="12345678901",
        data_nascimento="1965-04-23", sexo="M",
    )
    with pytest.raises(ValueError, match="não podem ser armazenadas em JSON"):
        db.save_calculation(
            client_id, "Versão inválida", None, "2026-12-01", "0.4.0",
            {"valor": object()},
        )


def test_snapshot_do_planejamento_nao_duplica_dados_pessoais() -> None:
    from decimal import Decimal
    from motor_calculo import ResultadoRegra

    rule = ResultadoRegra(
        regra="Transição — pontos",
        elegivel=False,
        data_implemento=None,
        tempo_dias=100,
        idade_anos=40,
        pontos=Decimal("40.27"),
        media_centavos=None,
        coeficiente=None,
        fator_previdenciario=None,
        rmi_centavos=345678,
        observacoes=["Falta confirmar vínculo."],
    )
    result = {
        "cliente": {"nome": "Pessoa Teste", "cpf": "12345678901"},
        "data_referencia": "2026-12-01",
        "idade": (40, 2, 3),
        "tempo_dias": 100,
        "tempo_anos_decimal": Decimal("0.27"),
        "carencia_meses": 2,
        "regras": [rule],
        "rmi_disponivel": False,
        "avisos": [],
    }
    snapshot = montar_snapshot_calculo(result)
    assert snapshot["rmi_disponivel"] is False
    assert snapshot["regras"][0]["rmi_centavos"] is None

    # A fotografia pode preservar uma RMI somente se a camada declarar
    # explicitamente a homologação; a ausência da flag nunca libera números.
    result["rmi_disponivel"] = True
    homologated_snapshot = montar_snapshot_calculo(result)
    assert homologated_snapshot["regras"][0]["rmi_centavos"] == 345678

    result["rmi_disponivel"] = False
    serialized = json.dumps(snapshot, ensure_ascii=False)
    assert "12345678901" not in serialized
    assert "Pessoa Teste" not in serialized
    assert snapshot["regras"][0]["pontos"] == "40.27"


def test_leitor_preserva_competencia_sem_valor_legivel_em_tabela_cnis() -> None:
    raw_text = (
        "DETALHAMENTO DE REMUNERAÇÕES - SEQ. 1\n"
        "Competência Remuneração\n"
        "01/2020 1.500,00\n"
        "02/2020\n"
        "03/2020 1.800,00\n"
    )
    items = _parse_remunerations(raw_text, {1})
    by_month = {item.competencia: item for item in items}

    assert set(by_month) == {"2020-01", "2020-02", "2020-03"}
    missing = by_month["2020-02"]
    assert missing.salario_contribuicao_centavos is None
    assert missing.valor_contribuicao_centavos is None
    assert missing.confianca == "BAIXA"
    assert missing.sequencia_vinculo == 1
    assert "02/2020" in missing.texto_original
    assert by_month["2020-01"].salario_contribuicao_centavos == 150000
    assert by_month["2020-03"].salario_contribuicao_centavos == 180000


def test_importacao_preserva_competencia_sem_salario_ou_contribuicao(tmp_path: Path) -> None:
    db = Database(tmp_path / "simulador.sqlite3")
    db.initialize(seed=False)
    client_id = db.add_client(
        nome="Segurado Teste",
        cpf="12345678901",
        data_nascimento="1965-04-23",
        sexo="M",
    )
    result = _make_cnis_file(tmp_path, "competencia-sem-valor.pdf")
    result.remuneracoes = [
        Remuneracao(
            sequencia_vinculo=1,
            competencia="1990-03",
            salario_contribuicao_centavos=None,
            valor_contribuicao_centavos=None,
            tipo_lancamento="REMUNERACAO",
            confianca="BAIXA",
            texto_original="03/1990",
        )
    ]

    saved = save_to_database(result, client_id, database=db)
    assert saved["remuneracoes_inseridas"] == 1
    assert saved["remuneracoes_ignoradas"] == 0
    with db.connection() as conn:
        row = conn.execute(
            "SELECT * FROM remuneracoes WHERE cliente_id=?",
            (client_id,),
        ).fetchone()
    assert row["competencia"] == "1990-03"
    assert row["valor_centavos"] == 0
    assert row["salario_contribuicao_ausente"] == 1
    assert row["status_validacao"] == "PENDENTE_CONFERENCIA"
    assert row["vinculo_id"] is not None


def test_leitor_nao_confunde_contribuicao_paga_com_salario_contribuicao() -> None:
    raw_text = (
        "CONTRIBUIÇÕES - SEQ. 1\n"
        "Competência Data Pgto. Valor da Contribuição Salário de Contribuição\n"
        "01/2020 15/02/2020 200,00\n"
    )
    items = _parse_remunerations(raw_text, {1})

    assert len(items) == 1
    item = items[0]
    assert item.competencia == "2020-01"
    assert item.tipo_lancamento == "CONTRIBUICAO"
    assert item.valor_contribuicao_centavos == 20000
    assert item.salario_contribuicao_centavos is None
    assert item.confianca == "BAIXA"


def test_rotulo_da_competencia_expoe_salario_ausente() -> None:
    assert remuneration_validation_label("PENDENTE_CONFERENCIA", True) == (
        "PENDENTE_CONFERENCIA — SALÁRIO AUSENTE"
    )
    assert remuneration_validation_label("REVISADO", False) == "REVISADO"


def test_leitor_prioriza_secao_remuneracoes_sobre_rotulo_de_coluna_salario_contribuicao() -> None:
    raw_text = (
        "DETALHAMENTO DE REMUNERAÇÕES - SEQ. 1\n"
        "Competência Salário de Contribuição\n"
        "01/2020 1.500,00\n"
        "02/2020\n"
    )
    items = _parse_remunerations(raw_text, {1})
    by_month = {item.competencia: item for item in items}

    assert by_month["2020-01"].tipo_lancamento == "REMUNERACAO"
    assert by_month["2020-02"].tipo_lancamento == "REMUNERACAO"
    assert by_month["2020-02"].salario_contribuicao_centavos is None

def test_importacao_ocr_registra_origem_e_auditoria_no_banco(tmp_path: Path) -> None:
    db = Database(tmp_path / "ocr.sqlite3")
    db.initialize(seed=False)
    client_id = db.add_client(
        nome="Segurado Teste",
        cpf="12345678901",
        data_nascimento="1965-04-23",
        sexo="M",
    )
    result = _make_cnis_file(tmp_path, "cnis-ocr.pdf")
    result.paginas_ocr = [2]
    result.paginas_ocr_solicitadas = [2, 3]
    result.linhas_ocr_rejeitadas = [
        {"pagina": 2, "texto": "1.500,00", "confianca": 0.71}
    ]

    saved = save_to_database(result, client_id, database=db)

    assert saved["paginas_ocr"] == [2]
    assert saved["paginas_ocr_solicitadas"] == [2, 3]
    assert saved["linhas_ocr_rejeitadas"] == 1
    with db.connection() as conn:
        remuneration = conn.execute(
            "SELECT origem, status_validacao, observacoes FROM remuneracoes WHERE cliente_id=?",
            (client_id,),
        ).fetchone()
        history = conn.execute(
            "SELECT depois_json FROM historico_alteracoes WHERE tabela='documentos_cnis'",
        ).fetchone()
        document = conn.execute(
            "SELECT dados_extraidos_json FROM documentos_cnis WHERE cliente_id=?",
            (client_id,),
        ).fetchone()
    assert remuneration["origem"] == "CNIS_PDF_OCR"
    assert remuneration["status_validacao"] == "PENDENTE_CONFERENCIA"
    remuneration_audit = json.loads(remuneration["observacoes"])
    assert remuneration_audit["origem_ocr"] is True
    assert "linhas_ocr_rejeitadas" not in remuneration_audit
    document_audit = json.loads(document["dados_extraidos_json"])
    assert document_audit["paginas_ocr"] == [2]
    assert document_audit["paginas_ocr_solicitadas"] == [2, 3]
    assert document_audit["linhas_ocr_rejeitadas"][0]["confianca"] == 0.71
    history_audit = json.loads(history["depois_json"])
    assert history_audit["paginas_ocr"] == [2]
    assert history_audit["paginas_ocr_solicitadas"] == [2, 3]
    assert history_audit["linhas_ocr_rejeitadas_quantidade"] == 1

def test_status_ocr_distingue_sucesso_falha_e_nao_necessario() -> None:
    assert cnis_ocr_status_label([1, 3], []) == (
        "OCR local executado nas páginas: 1, 3"
    )
    assert cnis_ocr_status_label([], []) == (
        "OCR local: não necessário; texto extraível do PDF."
    )
    assert cnis_ocr_status_label(
        [],
        ["O mecanismo OCR local não está instalado."],
    ) == "OCR local solicitado, mas não concluído; confira os avisos da leitura."
    assert cnis_ocr_status_label(
        [],
        ["Falha no OCR da página 2: erro no modelo."],
    ) == "OCR local solicitado, mas não concluído; confira os avisos da leitura."
    assert cnis_ocr_status_label(
        [],
        ["Falha no OCR da página 2: erro no modelo."],
        [2, 3],
    ) == (
        "OCR local solicitado nas páginas 2, 3, mas não concluído; "
        "confira os avisos da leitura."
    )
    assert cnis_ocr_status_label(
        [2],
        ["Falha no OCR da página 3: erro no modelo."],
        [2, 3],
    ) == "OCR concluído nas páginas 2; não concluído nas páginas 3. Confira os avisos."

def test_relatorio_pdf_exibe_memoria_mensal_da_media(monkeypatch, tmp_path: Path) -> None:
    import pymupdf
    import gerador_pdf

    db = Database(tmp_path / "memoria.sqlite3")
    db.initialize(seed=True)
    client_id = db.add_client(
        nome="Cliente Memória",
        cpf="55566677789",
        data_nascimento="1965-04-23",
        sexo="M",
        der="2027-01-01",
    )
    original_analyze = gerador_pdf.analisar_cliente

    def analyze_with_memory(database, selected_id, *, modo_automatico=False):
        result = original_analyze(database, selected_id, modo_automatico=modo_automatico)
        result["memoria_media_100"] = {
            "percentil": "100",
            "status": "CALCULAVEL_PARA_CONFERENCIA",
            "quantidade_competencias": 2,
            "quantidade_selecionadas": 2,
            "media_previa_centavos": 31750,
            "linhas": [
                {
                    "competencia": "2020-01",
                    "quantidade_lancamentos": 2,
                    "salarios_concomitantes_centavos": 30000,
                    "salario_minimo_centavos": 25000,
                    "teto_historico_centavos": 25000,
                    "fator_correcao": "1.10000000",
                    "salario_corrigido_centavos": 27500,
                    "incluida_na_media": True,
                    "pendencias": [],
                },
                {
                    "competencia": "2020-02",
                    "quantidade_lancamentos": 1,
                    "salarios_concomitantes_centavos": 30000,
                    "salario_minimo_centavos": 25000,
                    "teto_historico_centavos": 40000,
                    "fator_correcao": "1.20000000",
                    "salario_corrigido_centavos": 36000,
                    "incluida_na_media": True,
                    "pendencias": [],
                },
            ],
            "pendencias": [],
            "ignoradas": [],
            "observacao": "Memória técnica para conferência.",
        }
        return result

    monkeypatch.setattr(gerador_pdf, "analisar_cliente", analyze_with_memory)
    output = gerador_pdf.gerar_relatorio_previdenciario(
        db, client_id, tmp_path / "relatorio-memoria.pdf"
    )

    with pymupdf.open(output) as pdf:
        content = "\n".join(page.get_text() for page in pdf)
    assert "2020-01" in content
    assert "2020-02" in content
    assert "1.10000000" in content
    assert "R$ 275,00" in content
    assert "R$ 360,00" in content
    assert "Média matemática prévia" in content
    assert "não equivale a RMI" in content

def test_comparador_cenarios_projeta_tempo_sem_criar_carencia_ou_gravar_dados(tmp_path: Path) -> None:
    from comparador_cenarios import comparar_cenarios_por_data

    db = Database(tmp_path / "cenarios.sqlite3")
    db.initialize(seed=True)
    client_id = db.add_client(
        nome="Cliente Cenários", cpf="55566677790",
        data_nascimento="1970-01-01", sexo="M", der="2026-01-01",
    )
    with db.connection() as conn:
        conn.execute(
            """INSERT INTO vinculos (
                   cliente_id, categoria, data_inicio, data_fim, tipo_filiado,
                   incluir_calculo, status_revisao, criado_em, atualizado_em
               ) VALUES (?, 'COMUM', '2020-01-01', NULL, 'EMPREGADO',
                         1, 'REVISADO', '2026-01-01T00:00:00Z', '2026-01-01T00:00:00Z')""",
            (client_id,),
        )
        before = {
            table: conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
            for table in ("clientes", "vinculos", "remuneracoes", "calculos")
        }

    comparison = comparar_cenarios_por_data(db, client_id, ["2027-01-01", "2029-01-01"])
    first, second = comparison["cenarios"]
    assert first["data_referencia"] == "2027-01-01"
    assert second["data_referencia"] == "2029-01-01"
    # O vínculo é aberto, mas não há salários pós-Reforma documentados.
    # O comparador pode avançar idade, não pode inventar tempo ou carência.
    assert second["tempo_dias"] == first["tempo_dias"] == 0
    assert second["idade"][0] > first["idade"][0]
    assert first["carencia_meses_registrados"] == 0
    assert second["carencia_meses_registrados"] == 0
    assert first["rmi_disponivel"] is False
    assert second["rmi_disponivel"] is False
    assert comparison["dados_gravados"] is False
    assert "Nenhum salário, recolhimento ou competência futura é criado; a carência futura não é presumida." in comparison["premissas"]

    with db.connection() as conn:
        after = {
            table: conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
            for table in ("clientes", "vinculos", "remuneracoes", "calculos")
        }
    assert after == before


def test_detalhe_cenario_exibe_regras_pendentes_e_motivos(tmp_path: Path) -> None:
    from comparador_cenarios import formatar_detalhe_cenario

    scenario = {
        "data_referencia": "2027-01-01",
        "idade": [57, 4, 12],
        "tempo_dias": 9000,
        "tempo_anos_decimal": "24.64",
        "carencia_meses_registrados": 170,
        "regras_elegiveis_na_data": [
            {
                "regra": "Regra de pontos — art. 15",
                "tempo_dias": 9000,
                "idade_anos": 57,
                "pontos": "81",
            }
        ],
        "regras_nao_elegiveis_na_data": [
            {
                "regra": "Regra de idade — art. 18",
                "observacoes": [
                    "Idade mínima ainda não atingida.",
                    "Carência registrada inferior a 180 meses.",
                ],
            },
            {
                "regra": "Regra permanente — art. 19",
                "observacoes": [],
            },
        ],
        "avisos": ["Há competências pendentes de revisão."],
    }

    output = formatar_detalhe_cenario(scenario)

    assert "01/01/2027" in output
    assert "REGRAS COM REQUISITOS IDENTIFICADOS" in output
    assert "Regra de pontos — art. 15" in output
    assert "REGRAS AINDA NÃO IDENTIFICADAS COMO ELEGÍVEIS" in output
    assert "Regra de idade — art. 18" in output
    assert "Idade mínima ainda não atingida." in output
    assert "Carência registrada inferior a 180 meses." in output
    assert "Regra permanente — art. 19" in output
    assert "O motor não detalhou o motivo" in output
    assert "Há competências pendentes de revisão." in output
    assert "MÉDIA / RMI: não projetada" in output


def test_comparador_cenarios_valida_quantidade_datas_e_ordena(tmp_path: Path) -> None:
    from comparador_cenarios import comparar_cenarios_por_data

    db = Database(tmp_path / "validacao-cenarios.sqlite3")
    db.initialize(seed=True)
    client_id = db.add_client(
        nome="Cliente Validação", cpf="55566677791",
        data_nascimento="1970-01-01", sexo="F",
    )
    with pytest.raises(ValueError, match="2 a 5 datas"):
        comparar_cenarios_por_data(db, client_id, ["2027-01-01"])
    with pytest.raises(ValueError, match="diferentes"):
        comparar_cenarios_por_data(db, client_id, ["2027-01-01", "2027-01-01"])
    with pytest.raises(ValueError, match="AAAA-MM-DD"):
        comparar_cenarios_por_data(db, client_id, ["01/01/2027", "2028-01-01"])

    result = comparar_cenarios_por_data(db, client_id, ["2029-01-01", "2027-01-01"])
    assert [item["data_referencia"] for item in result["cenarios"]] == ["2027-01-01", "2029-01-01"]

def test_comparador_cenarios_recusa_data_anterior_a_der_cadastrada(tmp_path: Path) -> None:
    from comparador_cenarios import comparar_cenarios_por_data

    db = Database(tmp_path / "cenarios-der.sqlite3")
    db.initialize(seed=True)
    client_id = db.add_client(
        nome="Cliente DER", cpf="55566677792",
        data_nascimento="1970-01-01", sexo="M", der="2026-01-01",
    )
    with pytest.raises(ValueError, match="anterior à DER cadastrada"):
        comparar_cenarios_por_data(db, client_id, ["2025-12-31", "2027-01-01"])

def test_integracao_suprime_rmi_numerica_enquanto_modalidade_nao_homologada(tmp_path: Path, monkeypatch) -> None:
    import integracao_calculos
    from motor_calculo import ResultadoRegra

    db = Database(tmp_path / "rmi-bloqueada.sqlite3")
    db.initialize(seed=True)
    client_id = db.add_client(
        nome="Cliente Teste RMI", cpf="77788899900",
        data_nascimento="1960-01-01", sexo="M", der="2026-12-01",
    )
    simulated_rule = ResultadoRegra(
        regra="Regra sintética de teste",
        elegivel=True,
        data_implemento="2026-12-01",
        tempo_dias=35 * 365,
        idade_anos=66,
        pontos=Decimal("101.0"),
        media_centavos=250000,
        coeficiente=Decimal("0.80"),
        fator_previdenciario=None,
        rmi_centavos=200000,
        observacoes=[],
    )
    monkeypatch.setattr(
        integracao_calculos,
        "avaliar_regras",
        lambda *args, **kwargs: [simulated_rule],
    )

    result = integracao_calculos.analisar_cliente(
        db, client_id, data_referencia="2026-12-01"
    )

    assert result["rmi_disponivel"] is False
    assert result["regras"][0].rmi_centavos is None
    assert any("RMI numérica suprimida" in item for item in result["regras"][0].observacoes)
    assert any("RMI não liberada na integração" in item for item in result["avisos"])

def test_integracao_aplica_divisor_108_apenas_com_filiacao_especie_e_fato_gerador_confirmados(tmp_path: Path) -> None:
    from integracao_calculos import analisar_cliente

    db = Database(tmp_path / "divisor108.sqlite3")
    db.initialize(seed=True)
    client_id = db.add_client(
        nome="Cliente Divisor 108", cpf="55566677793",
        data_nascimento="1960-01-01", sexo="M", der="2022-05-05",
        tipo_beneficio="APOSENTADORIA_PROGRAMADA",
        data_fato_gerador="2022-05-05",
    )
    now = Database._now()
    with db.connection() as conn:
        conn.execute(
            """INSERT INTO vinculos (
                   cliente_id, categoria, data_inicio, data_fim, tipo_filiado,
                   incluir_calculo, status_revisao, criado_em, atualizado_em
               ) VALUES (?, 'COMUM', '1990-01-01', '2022-05-04', 'EMPREGADO',
                         1, 'REVISADO', ?, ?)""",
            (client_id, now, now),
        )

    result = analisar_cliente(db, client_id, "2022-05-05")
    assert result["primeira_filiacao_confirmada"] == "1990-01-01"
    assert result["divisor_minimo_108"]["status"] == "APLICAVEL"
    assert result["memoria_media_100"]["divisor_minimo_meses"] == 108
    assert result["memoria_media_80"]["divisor_minimo_meses"] is None
    assert result["rmi_disponivel"] is False


def test_integracao_mantem_divisor_108_pendente_quando_fato_gerador_ausente(tmp_path: Path) -> None:
    from integracao_calculos import analisar_cliente

    db = Database(tmp_path / "divisor108-pendente.sqlite3")
    db.initialize(seed=True)
    client_id = db.add_client(
        nome="Cliente Divisor Pendente", cpf="55566677794",
        data_nascimento="1960-01-01", sexo="M", der="2022-05-05",
        tipo_beneficio="APOSENTADORIA_PROGRAMADA",
    )
    now = Database._now()
    with db.connection() as conn:
        conn.execute(
            """INSERT INTO vinculos (
                   cliente_id, categoria, data_inicio, data_fim, tipo_filiado,
                   incluir_calculo, status_revisao, criado_em, atualizado_em
               ) VALUES (?, 'COMUM', '1990-01-01', '2022-05-04', 'EMPREGADO',
                         1, 'REVISADO', ?, ?)""",
            (client_id, now, now),
        )

    result = analisar_cliente(db, client_id, "2022-05-05")
    assert result["divisor_minimo_108"]["status"] == "PENDENTE_FATO_GERADOR"
    assert result["memoria_media_100"]["divisor_minimo_meses"] is None
    assert any("Divisor mínimo de 108 meses não avaliado" in item for item in result["avisos"])
    assert result["rmi_disponivel"] is False


def test_migracao_e_cadastro_preservam_especie_e_data_do_fato_gerador(tmp_path: Path) -> None:
    db = Database(tmp_path / "cadastro-fato-gerador.sqlite3")
    db.initialize(seed=False)
    with db.connection() as conn:
        columns = {row["name"] for row in conn.execute("PRAGMA table_info(clientes)")}
    assert {"tipo_beneficio", "data_fato_gerador"} <= columns

    client_id = db.add_client(
        nome="Cliente Cadastro Benefício", cpf="55566677795",
        data_nascimento="1960-01-01", sexo="F",
        tipo_beneficio="APOSENTADORIA_ESPECIAL",
        data_fato_gerador="2024-02-01",
    )
    client = db.get_client(client_id)
    assert client["tipo_beneficio"] == "APOSENTADORIA_ESPECIAL"
    assert client["data_fato_gerador"] == "2024-02-01"

    db.update_client(
        client_id,
        tipo_beneficio="APOSENTADORIA_INCAPACIDADE_PERMANENTE",
    )
    assert db.get_client(client_id)["tipo_beneficio"] == "APOSENTADORIA_INCAPACIDADE_PERMANENTE"

def test_relatorio_pdf_exibe_status_do_divisor_minimo_108(tmp_path: Path) -> None:
    import pymupdf
    from database import Database
    from gerador_pdf import gerar_relatorio_previdenciario

    db = Database(tmp_path / "pdf-divisor108.sqlite3")
    db.initialize(seed=True)
    client_id = db.add_client(
        nome="Cliente PDF Divisor",
        cpf="55566677796",
        data_nascimento="1960-01-01",
        sexo="M",
        der="2022-05-05",
        tipo_beneficio="APOSENTADORIA_PROGRAMADA",
        data_fato_gerador="2022-05-05",
    )
    now = Database._now()
    with db.connection() as conn:
        conn.execute(
            """INSERT INTO vinculos (
                   cliente_id, categoria, data_inicio, data_fim, tipo_filiado,
                   incluir_calculo, status_revisao, criado_em, atualizado_em
               ) VALUES (?, 'COMUM', '1990-01-01', '2022-05-04', 'EMPREGADO',
                         1, 'REVISADO', ?, ?)""",
            (client_id, now, now),
        )

    output = tmp_path / "relatorio-divisor108.pdf"
    gerar_relatorio_previdenciario(db, client_id, output)
    with pymupdf.open(output) as document:
        content = "\n".join(page.get_text() for page in document)

    assert "Divisor mínimo de 108 meses: APLICAVEL" in content
    assert "05/05/2022" in content
    assert "RMI não foi calculada" in content


def test_integracao_inconsistencia_na_data_do_fato_gerador_nao_interrompe_previa(tmp_path: Path) -> None:
    from integracao_calculos import analisar_cliente

    db = Database(tmp_path / "divisor108-inconsistente.sqlite3")
    db.initialize(seed=True)
    client_id = db.add_client(
        nome="Cliente Data Inconsistente",
        cpf="55566677797",
        data_nascimento="1960-01-01",
        sexo="M",
        der="2022-05-05",
        tipo_beneficio="APOSENTADORIA_PROGRAMADA",
        data_fato_gerador="1989-12-31",
    )
    now = Database._now()
    with db.connection() as conn:
        conn.execute(
            """INSERT INTO vinculos (
                   cliente_id, categoria, data_inicio, data_fim, tipo_filiado,
                   incluir_calculo, status_revisao, criado_em, atualizado_em
               ) VALUES (?, 'COMUM', '1990-01-01', '2022-05-04', 'EMPREGADO',
                         1, 'REVISADO', ?, ?)""",
            (client_id, now, now),
        )

    result = analisar_cliente(db, client_id, "2022-05-05")
    assert result["divisor_minimo_108"]["status"] == "DADOS_INCONSISTENTES"
    assert result["rmi_disponivel"] is False
    assert any("Divisor mínimo de 108 meses não avaliado" in item for item in result["avisos"])

def test_migracao_v9_preserva_clientes_e_adiciona_campos_do_divisor_108(tmp_path: Path) -> None:
    import sqlite3

    path = tmp_path / "banco-legado-v9.sqlite3"
    with sqlite3.connect(path) as conn:
        conn.execute(
            """CREATE TABLE clientes (
                   id INTEGER PRIMARY KEY AUTOINCREMENT,
                   nome TEXT NOT NULL,
                   cpf TEXT NOT NULL UNIQUE,
                   data_nascimento TEXT NOT NULL,
                   sexo TEXT NOT NULL CHECK (sexo IN ('M', 'F', 'NAO_INFORMADO')),
                   der TEXT,
                   dib TEXT,
                   pbc_marco TEXT NOT NULL DEFAULT 'DER',
                   pbc_data TEXT,
                   observacoes TEXT,
                   criado_em TEXT NOT NULL,
                   atualizado_em TEXT NOT NULL
               )"""
        )
        conn.execute(
            """INSERT INTO clientes (
                   id, nome, cpf, data_nascimento, sexo, der, dib,
                   pbc_marco, pbc_data, observacoes, criado_em, atualizado_em
               ) VALUES (
                   1, 'Cliente legado', '55566677798', '1960-01-01', 'F',
                   '2022-05-05', NULL, 'DER', NULL, 'dados anteriores preservados',
                   '2022-01-01T00:00:00Z', '2022-01-01T00:00:00Z'
               )"""
        )

    db = Database(path)
    db.initialize(seed=False)
    client = db.get_client(1)
    assert client["nome"] == "Cliente legado"
    assert client["cpf"] == "55566677798"
    assert client["observacoes"] == "dados anteriores preservados"
    assert client["tipo_beneficio"] == "NAO_INFORMADO"
    assert client["data_fato_gerador"] is None

    with db.connection() as conn:
        columns = {row["name"] for row in conn.execute("PRAGMA table_info(clientes)")}
        assert {"tipo_beneficio", "data_fato_gerador"} <= columns
        assert conn.execute("SELECT COUNT(*) FROM clientes").fetchone()[0] == 1

def test_integracao_mantem_tema_1499_pendente_sem_aplicar_divisor_automaticamente(tmp_path: Path) -> None:
    from integracao_calculos import analisar_cliente

    db = Database(tmp_path / "tema1499.sqlite3")
    db.initialize(seed=True)
    client_id = db.add_client(
        nome="Cliente Tema 1499", cpf="55566677797",
        data_nascimento="1960-01-01", sexo="M", der="2021-06-30",
        tipo_beneficio="APOSENTADORIA_PROGRAMADA",
        data_fato_gerador="2021-06-30",
    )
    now = Database._now()
    with db.connection() as conn:
        conn.execute(
            """INSERT INTO vinculos (
                   cliente_id, categoria, data_inicio, data_fim, tipo_filiado,
                   incluir_calculo, status_revisao, criado_em, atualizado_em
               ) VALUES (?, 'COMUM', '1990-01-01', '2021-06-29', 'EMPREGADO',
                         1, 'REVISADO', ?, ?)""",
            (client_id, now, now),
        )

    result = analisar_cliente(db, client_id, "2021-06-30")

    assert result["primeira_filiacao_confirmada"] == "1990-01-01"
    assert result["divisor_minimo_108"]["status"] == "PENDENTE_TEMA_1499_STF"
    assert result["memoria_media_100"]["divisor_minimo_meses"] is None
    assert any("Tema 1.499" in item for item in result["avisos"])
    assert result["rmi_disponivel"] is False

def test_integracao_audita_divisor_historico_com_dib_sem_confundir_der_fato_gerador(tmp_path: Path) -> None:
    from integracao_calculos import analisar_cliente

    db = Database(tmp_path / "historico60-dib.sqlite3")
    db.initialize(seed=True)
    client_id = db.add_client(
        nome="Cliente Histórico 60", cpf="55566677798",
        data_nascimento="1960-01-01", sexo="M",
        der="2018-06-10", dib="2020-03-15",
        tipo_beneficio="APOSENTADORIA_POR_IDADE",
        data_fato_gerador="2018-06-10",
    )
    now = Database._now()
    with db.connection() as conn:
        conn.execute(
            """INSERT INTO vinculos (
                   cliente_id, categoria, data_inicio, data_fim, tipo_filiado,
                   incluir_calculo, status_revisao, criado_em, atualizado_em
               ) VALUES (?, 'COMUM', '1990-01-01', '2018-06-09', 'EMPREGADO',
                         1, 'REVISADO', ?, ?)""",
            (client_id, now, now),
        )

    result = analisar_cliente(db, client_id, "2018-06-10")
    history = result["divisor_historico_60"]

    assert history["status"] == "PENDENTE_VALIDAR_PERIODO_CONTRIBUTIVO"
    assert history["data_dib"] == "2020-03-15"
    assert history["data_fato_gerador"] == "2018-06-10"
    assert history["periodo_decorrido_meses"] == 309
    assert result["memoria_media_80"]["divisor_minimo_meses"] is None
    assert history["divisor_final_meses"] is None
    assert result["rmi_disponivel"] is False


def test_integracao_nao_usa_der_como_dib_na_trilha_historica_60(tmp_path: Path) -> None:
    from integracao_calculos import analisar_cliente

    db = Database(tmp_path / "historico60-sem-dib.sqlite3")
    db.initialize(seed=True)
    client_id = db.add_client(
        nome="Cliente sem DIB", cpf="55566677799",
        data_nascimento="1960-01-01", sexo="F",
        der="2018-06-10",
        tipo_beneficio="APOSENTADORIA_ESPECIAL",
        data_fato_gerador="2018-06-10",
    )
    now = Database._now()
    with db.connection() as conn:
        conn.execute(
            """INSERT INTO vinculos (
                   cliente_id, categoria, data_inicio, data_fim, tipo_filiado,
                   incluir_calculo, status_revisao, criado_em, atualizado_em
               ) VALUES (?, 'COMUM', '1990-01-01', '2018-06-09', 'EMPREGADO',
                         1, 'REVISADO', ?, ?)""",
            (client_id, now, now),
        )

    result = analisar_cliente(db, client_id, "2018-06-10")

    assert result["divisor_historico_60"]["status"] == "PENDENTE_DIB"
    assert result["divisor_historico_60"]["data_dib"] is None
    assert result["divisor_historico_60"]["periodo_decorrido_meses"] is None
    assert result["rmi_disponivel"] is False

def test_pdf_exibe_trilha_do_divisor_historico_60_com_dib_separada(tmp_path: Path) -> None:
    import pymupdf
    from database import Database
    from gerador_pdf import gerar_relatorio_previdenciario

    db = Database(tmp_path / "pdf-historico60-dib.sqlite3")
    db.initialize(seed=True)
    client_id = db.add_client(
        nome="Cliente PDF Histórico 60",
        cpf="55566677800",
        data_nascimento="1960-01-01",
        sexo="M",
        der="2018-06-10",
        dib="2020-03-15",
        tipo_beneficio="APOSENTADORIA_POR_IDADE",
        data_fato_gerador="2018-06-10",
    )
    now = Database._now()
    with db.connection() as conn:
        conn.execute(
            """INSERT INTO vinculos (
                   cliente_id, categoria, data_inicio, data_fim, tipo_filiado,
                   incluir_calculo, status_revisao, criado_em, atualizado_em
               ) VALUES (?, 'COMUM', '1990-01-01', '2018-06-09', 'EMPREGADO',
                         1, 'REVISADO', ?, ?)""",
            (client_id, now, now),
        )

    output = tmp_path / "relatorio-historico60-dib.pdf"
    gerar_relatorio_previdenciario(db, client_id, output)
    with pymupdf.open(output) as document:
        content = "\n".join(page.get_text() for page in document)

    assert "Divisor histórico de 60%" in content
    assert "15/03/2020" in content
    assert "309 meses" in content
    assert "185.40 meses" in content
    assert "não foi calculada" in content.lower()



def test_auditoria_divisor60_conta_competencia_concomitante_uma_vez_e_preserva_descarte(tmp_path: Path) -> None:
    from integracao_calculos import analisar_cliente

    db = Database(tmp_path / "auditoria-divisor60.sqlite3")
    db.initialize(seed=True)
    client_id = db.add_client(
        nome="Cliente Auditoria 60",
        cpf="55566677801",
        data_nascimento="1960-01-01",
        sexo="M",
        der="2018-06-10",
        dib="2020-03-15",
        tipo_beneficio="APOSENTADORIA_ESPECIAL",
        data_fato_gerador="2018-06-10",
    )
    now = Database._now()
    with db.connection() as conn:
        cursor = conn.execute(
            """INSERT INTO vinculos (
                   cliente_id, categoria, data_inicio, data_fim, tipo_filiado,
                   incluir_calculo, status_revisao, criado_em, atualizado_em
               ) VALUES (?, 'ESPECIAL', '1990-01-01', '2020-03-14', 'EMPREGADO',
                         1, 'REVISADO', ?, ?)""",
            (client_id, now, now),
        )
        link_id = cursor.lastrowid
        rows = [
            ("1994-07", 100000, "REVISADO", 0, 0),
            ("1994-07", 200000, "REVISADO", 1, 0),
            ("1994-08", 150000, "REVISADO", 0, 0),
            ("1994-09", 0, "REVISADO", 0, 1),
            ("1994-10", 120000, "PENDENTE", 0, 0),
        ]
        for competencia, valor, status, descartar, ausente in rows:
            conn.execute(
                """INSERT INTO remuneracoes (
                       cliente_id, vinculo_id, competencia, valor_centavos,
                       origem, status_validacao, descartar,
                       salario_contribuicao_ausente, criado_em, atualizado_em
                   ) VALUES (?, ?, ?, ?, 'CNIS', ?, ?, ?, ?, ?)""",
                (client_id, link_id, competencia, valor, status, descartar, ausente, now, now),
            )

    result = analisar_cliente(db, client_id, "2018-06-10")
    history = result["divisor_historico_60"]
    audit = history["auditoria_competencias"]

    assert history["status"] == "PENDENTE_VALIDAR_PERIODO_CONTRIBUTIVO"
    assert history["periodo_decorrido_meses"] == 309
    assert history["divisor_final_meses"] is None
    assert audit["status"] == "AUDITORIA_DOCUMENTAL_PARCIAL"
    assert audit["periodo_completo_confirmado"] is False
    assert audit["pode_definir_divisor_final"] is False
    assert audit["competencias_com_remuneracao_revisada_positiva"] == 2
    assert audit["competencias_confirmadas"] == ["1994-07", "1994-08"]
    assert audit["competencias_concomitantes"] == 1
    assert audit["registros_concomitantes_excedentes"] == 1
    assert audit["competencias_com_descarte_na_media"] == ["1994-07"]
    assert audit["competencias_com_registro_pendente"] == 2
    assert audit["competencias_sem_confirmacao"] == 2
    assert audit["competencias_sem_confirmacao_lista"] == ["1994-09", "1994-10"]
    assert audit["percentual_minimo_documentado"] == "0.65"
    assert result["rmi_disponivel"] is False


def test_auditoria_divisor60_nao_promove_remuneracao_com_vinculo_pendente(tmp_path: Path) -> None:
    from integracao_calculos import analisar_cliente

    db = Database(tmp_path / "auditoria-divisor60-vinculo-pendente.sqlite3")
    db.initialize(seed=True)
    client_id = db.add_client(
        nome="Cliente Vínculo Pendente",
        cpf="55566677802",
        data_nascimento="1960-01-01",
        sexo="F",
        der="2018-06-10",
        dib="2020-03-15",
        tipo_beneficio="APOSENTADORIA_POR_IDADE",
        data_fato_gerador="2018-06-10",
    )
    now = Database._now()
    with db.connection() as conn:
        conn.execute(
            """INSERT INTO vinculos (
                   cliente_id, categoria, data_inicio, data_fim, tipo_filiado,
                   incluir_calculo, status_revisao, criado_em, atualizado_em
               ) VALUES (?, 'COMUM', '1990-01-01', '1994-06-30', 'EMPREGADO',
                         1, 'REVISADO', ?, ?)""",
            (client_id, now, now),
        )
        pending_link = conn.execute(
            """INSERT INTO vinculos (
                   cliente_id, categoria, data_inicio, data_fim, tipo_filiado,
                   incluir_calculo, status_revisao, criado_em, atualizado_em
               ) VALUES (?, 'COMUM', '1994-07-01', '2020-03-14', 'EMPREGADO',
                         1, 'PENDENTE', ?, ?)""",
            (client_id, now, now),
        )
        conn.execute(
            """INSERT INTO remuneracoes (
                   cliente_id, vinculo_id, competencia, valor_centavos,
                   origem, status_validacao, criado_em, atualizado_em
               ) VALUES (?, ?, '1994-07', 100000, 'CNIS', 'REVISADO', ?, ?)""",
            (client_id, pending_link.lastrowid, now, now),
        )

    result = analisar_cliente(db, client_id, "2018-06-10")
    audit = result["divisor_historico_60"]["auditoria_competencias"]

    assert audit["competencias_com_remuneracao_revisada_positiva"] == 0
    assert audit["competencias_com_registro_pendente"] == 1
    assert audit["competencias_sem_confirmacao"] == 1
    assert audit["competencias_pendentes"] == ["1994-07"]
    assert audit["periodo_completo_confirmado"] is False
    assert result["rmi_disponivel"] is False


def test_pdf_mostra_auditoria_parcial_das_competencias_do_divisor60(tmp_path: Path) -> None:
    import pymupdf
    from gerador_pdf import gerar_relatorio_previdenciario

    db = Database(tmp_path / "pdf-auditoria-divisor60.sqlite3")
    db.initialize(seed=True)
    client_id = db.add_client(
        nome="Cliente PDF Auditoria 60",
        cpf="55566677803",
        data_nascimento="1960-01-01",
        sexo="M",
        der="2018-06-10",
        dib="2020-03-15",
        tipo_beneficio="APOSENTADORIA_POR_IDADE",
        data_fato_gerador="2018-06-10",
    )
    now = Database._now()
    with db.connection() as conn:
        cursor = conn.execute(
            """INSERT INTO vinculos (
                   cliente_id, categoria, data_inicio, data_fim, tipo_filiado,
                   incluir_calculo, status_revisao, criado_em, atualizado_em
               ) VALUES (?, 'COMUM', '1990-01-01', '2020-03-14', 'EMPREGADO',
                         1, 'REVISADO', ?, ?)""",
            (client_id, now, now),
        )
        for competencia in ("1994-07", "1994-08", "1994-09"):
            conn.execute(
                """INSERT INTO remuneracoes (
                       cliente_id, vinculo_id, competencia, valor_centavos,
                       origem, status_validacao, criado_em, atualizado_em
                   ) VALUES (?, ?, ?, 100000, 'CNIS', 'REVISADO', ?, ?)""",
                (client_id, cursor.lastrowid, competencia, now, now),
            )

    output = tmp_path / "pdf-auditoria-divisor60.pdf"
    gerar_relatorio_previdenciario(db, client_id, output)
    with pymupdf.open(output) as document:
        content = "\n".join(page.get_text() for page in document)

    assert "Auditoria documental parcial de competências" in content
    assert "3 competência(s) com remuneração positiva" in content
    assert "completude do período não foi confirmada" in content.lower()



def test_relatorio_pdf_comparacao_cenarios_mostra_dados_e_premissas(tmp_path: Path) -> None:
    import pymupdf
    from gerador_pdf import gerar_relatorio_comparacao_cenarios

    comparison = {
        "cliente_id": 77,
        "cenarios": [
            {
                "data_referencia": "2026-12-01",
                "idade": [60, 0, 0],
                "tempo_dias": 9000,
                "tempo_anos_decimal": "24.64",
                "carencia_meses_registrados": 180,
                "regras_elegiveis_na_data": [
                    {
                        "regra": "Regra de pontos — art. 15",
                        "data_implemento": "2026-12-01",
                        "tempo_dias": 9000,
                        "idade_anos": 60,
                        "pontos": "93",
                    }
                ],
                "regras_nao_elegiveis_na_data": [
                    {"regra": "Regra de idade — art. 18", "observacoes": ["Idade mínima não identificada."]}
                ],
                "avisos": ["Carência futura não presumida."],
                "rmi_disponivel": False,
            },
            {
                "data_referencia": "2027-12-01",
                "idade": [61, 0, 0],
                "tempo_dias": 9365,
                "tempo_anos_decimal": "25.64",
                "carencia_meses_registrados": 180,
                "regras_elegiveis_na_data": [],
                "regras_nao_elegiveis_na_data": [],
                "avisos": ["RMI indisponível."],
                "rmi_disponivel": False,
            },
        ],
        "premissas": [
            "Nenhum salário, recolhimento ou competência futura é criado.",
            "A carência futura não é presumida.",
        ],
        "dados_gravados": False,
        "observacao": "Comparação preliminar; não é parecer jurídico.",
    }
    output = tmp_path / "comparacao-cenarios.pdf"
    saved = gerar_relatorio_comparacao_cenarios(comparison, output, "Cliente Teste")
    assert saved.exists()
    with pymupdf.open(saved) as document:
        content = " ".join(" ".join(page.get_text().split()) for page in document)

    assert "Relatório comparativo de cenários previdenciários" in content
    assert "Cliente: Cliente Teste" in content
    assert "01/12/2026" in content
    assert "01/12/2027" in content
    assert "Regra de pontos" in content
    assert "Carência futura não presumida" in content
    assert "Nenhum salário, recolhimento ou competência futura é criado" in content
    assert "Não calculada / indisponível" in content


def test_relatorio_pdf_comparacao_rejeita_resultado_persistido_ou_menos_de_dois_cenarios(tmp_path: Path) -> None:
    from gerador_pdf import gerar_relatorio_comparacao_cenarios

    with pytest.raises(ValueError, match="não persistente"):
        gerar_relatorio_comparacao_cenarios(
            {"dados_gravados": True, "cenarios": [{}, {}]},
            tmp_path / "invalido-persistido.pdf",
        )

    with pytest.raises(ValueError, match="2 a 5 cenários"):
        gerar_relatorio_comparacao_cenarios(
            {"dados_gravados": False, "cenarios": []},
            tmp_path / "invalido-poucos-cenarios.pdf",
        )



def test_opcoes_de_associacao_manual_preservam_vinculo_atual_e_estado_sem_vinculo() -> None:
    links = [
        {"id": 7, "empregador": "EMPRESA A", "categoria": "COMUM", "data_inicio": "2000-01-01", "data_fim": "2005-12-31"},
        {"id": 8, "empregador": "EMPRESA B", "categoria": "COMUM", "data_inicio": "2006-01-01", "data_fim": None},
    ]
    options, mapping, selected = build_vinculo_association_options(links, 8)

    assert options[0] == SEM_VINCULO_ASSOCIADO
    assert mapping[SEM_VINCULO_ASSOCIADO] is None
    assert selected in options
    assert mapping[selected] == 8
    assert "EMPRESA B" in selected and "em aberto" in selected

    empty_options, empty_mapping, empty_selected = build_vinculo_association_options([], None)
    assert empty_options == [SEM_VINCULO_ASSOCIADO]
    assert empty_mapping[empty_selected] is None


def test_validacao_de_associacao_impede_vinculo_de_outro_cliente(tmp_path: Path) -> None:
    db = Database(tmp_path / "associacao-vinculo.sqlite3")
    db.initialize(seed=False)
    first_client = db.add_client(
        nome="Cliente Um", cpf="12345678901", data_nascimento="1965-04-23", sexo="M"
    )
    second_client = db.add_client(
        nome="Cliente Dois", cpf="12345678902", data_nascimento="1966-04-23", sexo="F"
    )
    now = Database._now()
    with db.connection() as conn:
        cursor = conn.execute(
            """INSERT INTO vinculos (cliente_id, categoria, empregador, data_inicio, criado_em, atualizado_em)
               VALUES (?, 'COMUM', 'EMPRESA TESTE', '2000-01-01', ?, ?)""",
            (first_client, now, now),
        )
        link_id = int(cursor.lastrowid)

    assert db.validate_client_vinculo(first_client, link_id) == link_id
    assert db.validate_client_vinculo(first_client, None) is None
    with pytest.raises(ValueError, match="não pertence ao cliente atual"):
        db.validate_client_vinculo(second_client, link_id)
    with pytest.raises(ValueError, match="não pertence ao cliente atual"):
        db.validate_client_vinculo(first_client, link_id + 999)



def test_filtros_de_competencias_selecionam_apenas_condicoes_sql_permitidas() -> None:
    assert REMUNERATION_FILTERS == (
        "Todas",
        "Sem vínculo associado",
        "Com vínculo associado",
        "Pendentes de revisão",
    )
    assert remuneration_filter_clause("Todas") == ""
    assert remuneration_filter_clause("Sem vínculo associado") == " AND r.vinculo_id IS NULL"
    assert remuneration_filter_clause("Com vínculo associado") == " AND r.vinculo_id IS NOT NULL"
    pending = remuneration_filter_clause("Pendentes de revisão")
    assert "status_validacao" in pending
    assert "salario_contribuicao_ausente" in pending
    with pytest.raises(ValueError, match="Filtro de competências inválido"):
        remuneration_filter_clause("1=1; DROP TABLE clientes")


def test_estado_de_revisao_da_competencia_pode_ser_reaberto_com_status_restrito() -> None:
    assert remuneration_review_update(
        "REVISADO", "2026-12-02T12:00:00Z"
    ) == {
        "status_validacao": "REVISADO",
        "atualizado_em": "2026-12-02T12:00:00Z",
    }
    assert remuneration_review_update(
        "PENDENTE_CONFERENCIA", "2026-12-02T12:05:00Z"
    ) == {
        "status_validacao": "PENDENTE_CONFERENCIA",
        "atualizado_em": "2026-12-02T12:05:00Z",
    }
    with pytest.raises(ValueError, match="Situação de revisão"):
        remuneration_review_update("APROVADO_AUTOMATICAMENTE", "2026-12-02T12:00:00Z")
    with pytest.raises(ValueError, match="data e hora"):
        remuneration_review_update("REVISADO", "")


def test_revisao_em_lote_e_atomica_auditada_e_limitada_ao_cliente(tmp_path: Path) -> None:
    db = Database(tmp_path / "revisao-em-lote.sqlite3")
    db.initialize(seed=False)
    client_id = db.add_client(
        nome="Cliente Lote", cpf="12345678901",
        data_nascimento="1965-04-23", sexo="M",
    )
    other_client_id = db.add_client(
        nome="Outro Cliente", cpf="12345678902",
        data_nascimento="1966-04-23", sexo="F",
    )
    now = Database._now()
    with db.connection() as conn:
        ids = {}
        for key, owner, competence, salary, missing, status in [
            ("pendente", client_id, "2020-01", 150000, 0, "PENDENTE_CONFERENCIA"),
            ("sem_salario", client_id, "2020-02", 0, 1, "PENDENTE_CONFERENCIA"),
            ("revisada", client_id, "2020-03", 175000, 0, "REVISADO"),
            ("outro_cliente", other_client_id, "2020-04", 190000, 0, "PENDENTE_CONFERENCIA"),
        ]:
            cursor = conn.execute(
                """INSERT INTO remuneracoes (
                       cliente_id, competencia, valor_centavos, origem,
                       status_validacao, salario_contribuicao_ausente,
                       criado_em, atualizado_em
                   ) VALUES (?, ?, ?, 'CNIS', ?, ?, ?, ?)""",
                (owner, competence, salary, status, missing, now, now),
            )
            ids[key] = int(cursor.lastrowid)

    marked = db.update_remuneration_review_status(
        client_id, [ids["pendente"], ids["sem_salario"], ids["revisada"], ids["pendente"]],
        "REVISADO", updated_at="2026-12-02T12:00:00Z",
    )
    assert marked == {
        "solicitadas": 3,
        "atualizadas": 1,
        "sem_alteracao": 1,
        "ignoradas_salario_ausente": 1,
        "ids_atualizados": [ids["pendente"]],
    }
    with db.connection() as conn:
        pending = conn.execute(
            "SELECT * FROM remuneracoes WHERE id=?", (ids["pendente"],)
        ).fetchone()
        missing = conn.execute(
            "SELECT * FROM remuneracoes WHERE id=?", (ids["sem_salario"],)
        ).fetchone()
        audit = conn.execute(
            """SELECT registro_id, acao, antes_json, depois_json
               FROM historico_alteracoes
               WHERE tabela='remuneracoes' ORDER BY id"""
        ).fetchall()
    assert pending["status_validacao"] == "REVISADO"
    assert pending["valor_centavos"] == 150000
    assert pending["salario_contribuicao_ausente"] == 0
    assert missing["status_validacao"] == "PENDENTE_CONFERENCIA"
    assert missing["salario_contribuicao_ausente"] == 1
    assert len(audit) == 1
    assert audit[0]["registro_id"] == ids["pendente"]
    assert audit[0]["acao"] == "REVISAO_MANUAL"
    assert json.loads(audit[0]["antes_json"])["status_validacao"] == "PENDENTE_CONFERENCIA"
    assert json.loads(audit[0]["depois_json"])["status_validacao"] == "REVISADO"

    with pytest.raises(ValueError, match="Nenhuma alteração foi aplicada"):
        db.update_remuneration_review_status(
            client_id, [ids["pendente"], ids["outro_cliente"]], "PENDENTE_CONFERENCIA",
        )
    with db.connection() as conn:
        still_reviewed = conn.execute(
            "SELECT status_validacao FROM remuneracoes WHERE id=?",
            (ids["pendente"],),
        ).fetchone()["status_validacao"]
    assert still_reviewed == "REVISADO"

    reopened = db.update_remuneration_review_status(
        client_id, [ids["pendente"], ids["revisada"]],
        "PENDENTE_CONFERENCIA", updated_at="2026-12-02T12:10:00Z",
    )
    assert reopened["atualizadas"] == 2
    assert reopened["sem_alteracao"] == 0
    assert reopened["ignoradas_salario_ausente"] == 0
    with db.connection() as conn:
        statuses = {
            row["id"]: row["status_validacao"]
            for row in conn.execute(
                "SELECT id, status_validacao FROM remuneracoes WHERE cliente_id=?",
                (client_id,),
            )
        }
        audit_count = conn.execute(
            "SELECT COUNT(*) FROM historico_alteracoes WHERE tabela='remuneracoes'"
        ).fetchone()[0]
    assert statuses[ids["pendente"]] == "PENDENTE_CONFERENCIA"
    assert statuses[ids["revisada"]] == "PENDENTE_CONFERENCIA"
    assert statuses[ids["sem_salario"]] == "PENDENTE_CONFERENCIA"
    assert audit_count == 3


def test_revisao_em_lote_rejeita_identificadores_e_status_invalidos(tmp_path: Path) -> None:
    db = Database(tmp_path / "revisao-em-lote-invalida.sqlite3")
    db.initialize(seed=False)
    client_id = db.add_client(
        nome="Cliente Lote", cpf="12345678903",
        data_nascimento="1965-04-23", sexo="M",
    )
    with pytest.raises(ValueError, match="ao menos uma competência"):
        db.update_remuneration_review_status(client_id, [], "REVISADO")
    with pytest.raises(ValueError, match="Situação de revisão inválida"):
        db.update_remuneration_review_status(client_id, [1], "APROVADO")
    with pytest.raises(ValueError, match="Identificador de competência inválido"):
        db.update_remuneration_review_status(client_id, [True], "REVISADO")



def test_detalhe_de_importacao_formata_alertas_e_preserva_valores_alternativos() -> None:
    formatted = cnis_validation_findings_text([
        {
            "codigo": "SALARIOS_CONFLITANTES_NA_COMPETENCIA",
            "severidade": "REVISAO_OBRIGATORIA",
            "sequencia_cnis": 7,
            "competencia": "2020-03",
            "valores_centavos": [250000, 275000],
            "descricao": "Dois valores foram preservados sem escolha automática.",
        }
    ])
    assert "REVISAO_OBRIGATORIA" in formatted
    assert "2020-03" in formatted
    assert "R$ 2.500,00" in formatted
    assert "R$ 2.750,00" in formatted
    assert "sem escolha automática" in formatted



def test_detalhe_de_importacao_mostra_datas_invalidas_e_campo_afetado() -> None:
    formatted = cnis_validation_findings_text([
        {
            "codigo": "DATA_VINCULO_INVALIDA",
            "severidade": "REVISAO_OBRIGATORIA",
            "sequencia_cnis": 2,
            "campos": ["data_inicio", "data_fim"],
            "datas_invalidas": ["31/02/2020"],
            "descricao": "Confira as datas no PDF.",
        }
    ])
    assert "DATA_VINCULO_INVALIDA" in formatted
    assert "data_inicio" in formatted
    assert "data_fim" in formatted
    assert "31/02/2020" in formatted



def test_pdf_inclui_triagem_documental_especial_rural_professor_e_pcd(tmp_path: Path) -> None:
    import pymupdf
    from gerador_pdf import gerar_relatorio_previdenciario

    db = Database(tmp_path / "pdf-triagem-modalidades.sqlite3")
    db.initialize(seed=True)
    client_id = db.add_client(
        nome="Cliente PDF Modalidades",
        cpf="55566677804",
        data_nascimento="1965-04-23",
        sexo="F",
        der="2026-12-01",
    )
    now = Database._now()
    rows = [
        ("ESPECIAL", "1990-01-01", "2000-12-31", "EMPREGADO", 25, 0, 0, 0),
        ("RURAL", "1985-01-01", "1990-12-31", "SEGURADO_ESPECIAL", None, 1, 0, 0),
        ("MAGISTERIO", "2001-01-01", "2020-12-31", "EMPREGADO", None, 0, 1, 0),
        ("PCD", "2005-01-01", "2026-12-01", "EMPREGADO", None, 0, 0, 1),
    ]
    with db.connection() as conn:
        for category, start, end, affiliate, degree, rural, teacher, pcd in rows:
            conn.execute(
                """
                INSERT INTO vinculos (
                    cliente_id, categoria, data_inicio, data_fim, tipo_filiado,
                    especial_grau, rural, magisterio, pcd, incluir_calculo,
                    status_revisao, criado_em, atualizado_em
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 1, 'REVISADO', ?, ?)
                """,
                (
                    client_id, category, start, end, affiliate, degree,
                    rural, teacher, pcd, now, now,
                ),
            )

    output = tmp_path / "triagem-modalidades.pdf"
    gerar_relatorio_previdenciario(db, client_id, output)
    assert output.exists()
    with pymupdf.open(output) as document:
        text = " ".join(" ".join(page.get_text().split()) for page in document)

    assert "Triagem documental" in text
    assert "Atividade especial" in text
    assert "PPP" in text and "LTCAT" in text
    assert "Atividade rural" in text
    assert "autodeclaração rural" in text
    assert "Professor" in text and "efetivo exercício de magistério" in text
    assert "Pessoa com deficiência" in text
    assert "avaliação médica e funcional" in text
    assert "Documentação não homologada" in text
    assert "Tempo reconhecido automaticamente nesta triagem: nenhum" in text



def test_previa_da_importacao_exibe_salario_contribuicao_valor_pago_e_indicadores() -> None:
    result = _cnis()
    row = result.remuneracoes[0]
    row.data_pagamento = "1990-02-15"
    row.indicadores = ["IREM-INDPEND", "PEXT"]

    preview = cnis_import_preview_text(result)

    assert "Vínculos identificados: 1" in preview
    assert "Com salário de contribuição reconhecido: 1" in preview
    assert "Com valor de contribuição pago reconhecido: 1" in preview
    assert "Com data de pagamento reconhecida: 1" in preview
    result.vinculos[0].codigo_empregador = "12.345.678/0001-95"
    result.vinculos[0].indicadores = ["IREC-INDPEND"]
    preview = cnis_import_preview_text(result)

    assert "Vínculos com CNPJ/CEI/CPF reconhecido: 1" in preview
    assert "Vínculos com indicador: 1" in preview
    assert "Competências com indicador: 1" in preview
    assert "IREC-INDPEND (1)" in preview
    assert "IREM-INDPEND (1), PEXT (1)" in preview
    assert "Contribuição: R$ 300,00" in preview
    assert "Salário: R$ 1.500,00" in preview
    assert "Pagamento: 15/02/1990" in preview
    assert "EMPRESA TESTE" in preview
    assert "CNPJ: 12.345.678/0001-95" in preview
    assert "Período: 01/01/1990 a 31/12/1995" in preview
    assert "Categoria: EMPREGADO" in preview
    assert "dígitos verificadores não são validados" in preview


def test_previa_classifica_e_mostra_identificadores_cei_e_cpf() -> None:
    from leitor_cnis import Vinculo

    result = _cnis()
    result.vinculos = [
        Vinculo(
            sequencia=2,
            empregador="EMPRESA COM CEI",
            codigo_empregador="123456789012",
            data_inicio="2001-01-01",
            data_fim="2005-12-31",
            tipo_filiado="EMPREGADO",
            indicadores=["PEXT"],
            confianca="MEDIA",
        ),
        Vinculo(
            sequencia=3,
            empregador="EMPREGADOR PESSOA FISICA",
            codigo_empregador="123.456.789-01",
            data_inicio="2006-01-01",
            data_fim=None,
            tipo_filiado="EMPREGADO",
            confianca="BAIXA",
        ),
    ]

    preview = cnis_import_preview_text(result)

    assert "CEI: 123456789012" in preview
    assert "CPF: 123.456.789-01" in preview
    assert "EMPRESA COM CEI" in preview
    assert "EMPREGADOR PESSOA FISICA" in preview
    assert "Indicadores: PEXT" in preview


def test_previa_exibe_interpretacao_dos_indicadores_conhecidos_e_aviso_para_desconhecidos() -> None:
    from types import SimpleNamespace

    result = SimpleNamespace(
        vinculos=[
            SimpleNamespace(
                indicadores=["IREC-INDPEND"],
                codigo_empregador=None,
            )
        ],
        remuneracoes=[
            SimpleNamespace(
                competencia="2011-01",
                data_pagamento="2011-02-15",
                valor_contribuicao_centavos=5610,
                salario_contribuicao_centavos=51000,
                indicadores=["IREC-LC123", "IREC-LIM-SM", "IREC-LC123-SUP", "CODIGO-NAO-CATALOGADO"],
                sequencia_vinculo=1,
            )
        ],
    )
    preview = cnis_import_preview_text(result)
    assert "IREC-INDPEND [PENDENCIA_OFICIAL" in preview
    assert "Contribuição com indicador agregado de pendência" in preview
    assert "IREC-LC123 [PENDENCIA_OFICIAL" in preview
    assert "IREC-LIM-SM [Indicador de recolhimento]" in preview
    assert "IREC-LC123-SUP [Indicador de recolhimento]" in preview
    assert "CODIGO-NAO-CATALOGADO: código reconhecido, mas sem descrição no catálogo local" in preview



def test_previa_distingue_prec_menor_min_antes_e_depois_da_reforma() -> None:
    from types import SimpleNamespace

    result = SimpleNamespace(
        vinculos=[
            SimpleNamespace(
                sequencia=1,
                tipo_filiado="FACULTATIVO",
                indicadores=[],
                codigo_empregador=None,
            )
        ],
        remuneracoes=[
            SimpleNamespace(
                competencia="2011-01",
                sequencia_vinculo=1,
                data_pagamento="2011-02-15",
                valor_contribuicao_centavos=5610,
                salario_contribuicao_centavos=51000,
                indicadores=["PREC-MENOR-MIN"],
            ),
            SimpleNamespace(
                competencia="2020-01",
                sequencia_vinculo=1,
                data_pagamento="2020-02-15",
                valor_contribuicao_centavos=11495,
                salario_contribuicao_centavos=103900,
                indicadores=["PREC-MENOR-MIN"],
            ),
        ],
    )
    preview = cnis_import_preview_text(result)
    assert "competência anterior a 11/2019" in preview
    assert "competência a partir de 11/2019" in preview
    assert "PREC-MENOR-MIN" in preview


def test_datas_brasileiras_sao_aceitas_e_normalizadas_para_iso() -> None:
    assert iso_date_or_none("23/04/1965", "Data de nascimento", required=True) == "1965-04-23"
    assert iso_date_or_none("1965-04-23", "Data de nascimento", required=True) == "1965-04-23"
    assert iso_date_or_none("", "DER") is None
    assert formatar_data_br("1965-04-23") == "23/04/1965"
    assert formatar_data_br("23/04/1965") == "23/04/1965"
    assert formatar_data_br(None) == "—"


def test_data_brasileira_invalida_e_rejeitada() -> None:
    with pytest.raises(ValueError, match="DD/MM/AAAA"):
        iso_date_or_none("31/02/1965", "Data de nascimento", required=True)
    with pytest.raises(ValueError, match="DD/MM/AAAA"):
        iso_date_or_none("1965/04/23", "Data de nascimento", required=True)


def test_previa_cnis_exibe_datas_com_formato_brasileiro() -> None:
    result = _cnis()
    result.vinculos[0].data_inicio = "1990-01-01"
    result.vinculos[0].data_fim = "1995-12-31"
    result.remuneracoes[0].data_pagamento = "1990-02-15"

    preview = cnis_import_preview_text(result)

    assert "Período: 01/01/1990 a 31/12/1995" in preview
    assert "Pagamento: 15/02/1990" in preview


def test_autoteste_de_inicializacao_valida_banco_e_base_juridica(tmp_path: Path) -> None:
    from app import run_startup_self_test

    db = Database(tmp_path / "self-test" / "simulador.sqlite3")
    report = run_startup_self_test(db)

    assert report["ok"] is True
    assert report["schema_version"] == report["schema_version_esperado"]
    assert report["integridade_sqlite"] == ["ok"]
    assert report["violacoes_chaves_estrangeiras"] == []
    assert report["tabelas_ausentes"] == []
    assert report["contagens_base_juridica"]["normas_previdenciarias"] > 0
    assert report["contagens_base_juridica"]["regras_previdenciarias"] > 0
    assert report["contagens_base_juridica"]["jurisprudencia_previdenciaria"] > 0


def test_autoteste_de_inicializacao_bloqueia_catalogo_juridico_ausente(
    tmp_path: Path, monkeypatch
) -> None:
    import app

    db = Database(tmp_path / "sem-base-juridica.sqlite3")
    monkeypatch.setattr(app, "initialize_base_juridica", lambda _database: None)

    report = app.run_startup_self_test(db)

    assert report["ok"] is False
    assert {
        "normas_previdenciarias",
        "regras_previdenciarias",
        "jurisprudencia_previdenciaria",
    } <= set(report["tabelas_ausentes"])


@pytest.mark.parametrize(
    "invalid_value",
    [200000.5, "200000.5", True, False, -1, "NaN", "Infinity", "invalido", None],
)
def test_interface_nao_trunca_centavos_corrompidos(invalid_value):
    assert _ui_centavos_inteiros_nao_negativos(invalid_value) is None
    assert _texto_centavos_seguro(invalid_value) == "VALOR INVÁLIDO"
    assert _centavos_para_editor(invalid_value) == "VALOR INVÁLIDO — informe novamente"


def test_interface_formata_centavos_validos_sem_mudar_valor():
    assert _ui_centavos_inteiros_nao_negativos("200000") == 200000
    assert _texto_centavos_seguro(200000) == "R$ 2.000,00"
    assert _centavos_para_editor(200000) == "2.000,00"
    assert _inteiro_ui_para_editor(1100) == "11,00"
    assert _inteiro_ui_para_editor(None) == ""


@pytest.mark.parametrize("invalid_value", [1100.5, "1100.5", True, -1, "NaN", "invalido"])
def test_interface_nao_trunca_aliquota_em_pontos_base(invalid_value):
    assert _texto_bps_seguro(invalid_value) == "VALOR INVÁLIDO"


def test_interface_formata_aliquota_inteira_em_pontos_base():
    assert _texto_bps_seguro(1100) == "11,00%"
    assert _texto_bps_seguro(None) == "—"


def test_editor_nao_permite_salvar_valor_invalido_sem_substituicao():
    invalid_placeholder = _centavos_para_editor(200000.5)
    assert invalid_placeholder.startswith("VALOR INVÁLIDO")
    with pytest.raises(ValueError, match="Valor monetário inválido"):
        Database.money_to_cents(invalid_placeholder)


@pytest.mark.parametrize(
    "invalid_value",
    [200000.5, "200000.5", True, False, -1, "NaN", "Infinity", "invalido"],
)
def test_money_nao_trunca_centavos_invalidos(invalid_value):
    assert money(invalid_value) == "VALOR INVÁLIDO"


def test_money_mantem_none_e_centavos_inteiros():
    assert money(None) == "—"
    assert money(200000) == "R$ 2.000,00"


def test_alerta_cnis_mostra_centavos_fracionarios_sem_truncar():
    formatted = cnis_validation_findings_text([{
        "codigo": "SALARIOS_CONFLITANTES_NA_COMPETENCIA",
        "severidade": "REVISAO_OBRIGATORIA",
        "valores_centavos": [200000, 200000.5],
    }])
    assert "R$ 2.000,00" in formatted
    assert "VALOR INVÁLIDO" in formatted
    assert "R$ 2.000,01" not in formatted

def test_projection_screen_blocks_when_official_minimum_is_missing(monkeypatch):
    import app as app_module

    captured = {}

    class MissingBase:
        def get_salario_minimo(self, competence):
            captured["competence"] = competence
            return None

        def get_teto_rgps(self, competence):
            captured["ceiling_competence"] = competence
            return 847555

    instance = object.__new__(app_module.PrevidenciarioApp)
    instance.selected_client_id = 1
    instance.selected_client = {"id": 1}
    instance.db = MissingBase()
    instance.root = None

    monkeypatch.setattr(
        app_module.messagebox,
        "showwarning",
        lambda title, message, parent=None: captured.update(
            title=title, message=message
        ),
    )

    instance._project_retirement_scenarios()

    assert captured["title"] == "Bases oficiais ausentes"
    assert captured["competence"] == app_module.date.today().strftime("%Y-%m")
    assert captured["ceiling_competence"] == captured["competence"]
    assert "nenhum valor presumido será usado" in captured["message"]


def test_projection_screen_reports_invalid_official_ceiling(monkeypatch):
    import app as app_module

    captured = {}

    class CorruptedBase:
        def get_salario_minimo(self, competence):
            return 162100

        def get_teto_rgps(self, competence):
            raise ValueError(f"teto RGPS inválido em {competence}")

    instance = object.__new__(app_module.PrevidenciarioApp)
    instance.selected_client_id = 1
    instance.selected_client = {"id": 1}
    instance.db = CorruptedBase()
    instance.root = None

    monkeypatch.setattr(
        app_module.messagebox,
        "showerror",
        lambda title, message, parent=None: captured.update(
            title=title, message=message
        ),
    )

    instance._project_retirement_scenarios()

    assert captured["title"] == "Bases oficiais indisponíveis"
    assert "teto RGPS inválido" in captured["message"]

