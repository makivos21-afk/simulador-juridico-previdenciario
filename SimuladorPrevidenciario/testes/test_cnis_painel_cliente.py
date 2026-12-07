from __future__ import annotations

from app import PrevidenciarioApp
import app as app_module
from database import Database


def test_painel_cnis_abre_para_cliente_cadastrado_sem_alterar_registros(tmp_path, monkeypatch):
    db = Database(tmp_path / "painel-cliente.sqlite3")
    db.initialize(seed=False)
    client_id = db.add_client(
        nome="Segurado Painel",
        cpf="12345678901",
        data_nascimento="1965-04-23",
        sexo="M",
        der="2026-12-01",
    )
    now = Database._now()
    with db.connection() as conn:
        link = conn.execute(
            """INSERT INTO vinculos
               (cliente_id, categoria, empregador, tipo_filiado, data_inicio,
                incluir_calculo, status_revisao, criado_em, atualizado_em)
               VALUES (?, 'COMUM', 'Empresa Teste', 'EMPREGADO', '2000-01-01',
                       1, 'REVISADO', ?, ?)""",
            (client_id, now, now),
        )
        link_id = int(link.lastrowid)
        salary = conn.execute(
            """INSERT INTO remuneracoes
               (cliente_id, vinculo_id, competencia, valor_centavos, indicador_cnis,
                origem, status_validacao, descartar, salario_contribuicao_ausente,
                observacoes, criado_em, atualizado_em)
               VALUES (?, ?, '2020-01', 90000, 'IREM-INDPEND',
                       'CNIS', 'REVISADO', 0, 0, '{}', ?, ?)""",
            (client_id, link_id, now, now),
        )
        salary_id = int(salary.lastrowid)

    monkeypatch.setattr(
        app_module,
        "auditar_cnis_cliente",
        lambda _db, _client_id: [{
            "codigo": "TESTE_PAINEL",
            "severidade": "CONFERIR",
            "titulo": "Achado de teste",
            "competencia": "2020-01",
        }],
    )
    monkeypatch.setattr(
        app_module,
        "analisar_cliente",
        lambda _db, _client_id, data_referencia=None: {
            "data_referencia": data_referencia,
            "tempo_dias": 365,
            "tempo_anos_decimal": "1,00",
            "carencia_meses": 12,
            "avisos": [],
        },
    )

    instance = object.__new__(PrevidenciarioApp)
    instance.db = db
    captured = {}

    instance._show_cnis_analysis_workspace = (
        lambda parsed, calculation, snapshot, cadastro_cliente_id=None: captured.update({
            "parsed": parsed,
            "calculation": calculation,
            "snapshot": snapshot,
            "cadastro_cliente_id": cadastro_cliente_id,
        })
    )

    instance._show_selected_client_cnis_analysis(client_id)

    assert captured["cadastro_cliente_id"] == client_id
    assert captured["parsed"].segurado.nome == "Segurado Painel"
    assert captured["parsed"].segurado.cpf == "12345678901"
    assert captured["snapshot"]["origem_extracao"] == "CNIS_CADASTRO_EXISTENTE"
    assert [row["id"] for row in captured["snapshot"]["vinculos"]] == [link_id]
    assert [row["id"] for row in captured["snapshot"]["remuneracoes"]] == [salary_id]
    assert captured["calculation"]["auditoria_cnis"][0]["codigo"] == "TESTE_PAINEL"

    with db.connection() as conn:
        assert conn.execute("SELECT COUNT(*) FROM clientes").fetchone()[0] == 1
        assert conn.execute("SELECT COUNT(*) FROM vinculos").fetchone()[0] == 1
        assert conn.execute("SELECT COUNT(*) FROM remuneracoes").fetchone()[0] == 1
