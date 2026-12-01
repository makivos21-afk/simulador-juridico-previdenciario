from __future__ import annotations

from pathlib import Path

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
                VALUES (?, NULL, ?, ?, ?, 0, ?, ?, ?)
                """,
                (client_id, competencia, valor, status, ausente, now, now),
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
