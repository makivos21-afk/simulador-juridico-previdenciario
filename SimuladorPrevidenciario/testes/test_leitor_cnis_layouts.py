from __future__ import annotations

import leitor_cnis


def _next_month(year: int, month: int) -> tuple[int, int]:
    return (year + 1, 1) if month == 12 else (year, month + 1)


def test_tabela_longa_de_contribuicoes_preserva_sequencia_e_nao_inventa_salario() -> None:
    lines = [
        "EXTRATO PREVIDENCIARIO CNIS",
        "DETALHAMENTO DE REMUNERACOES - SEQ. 7",
        "Competência Data Pgto. Valor da Contribuição Salário de Contribuição",
    ]
    year, month = 2010, 1
    for index in range(31):
        competencia = f"{month:02d}/{year}"
        if index < 29:
            pay_year, pay_month = _next_month(year, month)
            lines.append(
                f"{competencia} 15/{pay_month:02d}/{pay_year} 200,00 1.500,00"
            )
        elif index == 29:
            pay_year, pay_month = _next_month(year, month)
            # O texto reconheceu apenas o valor da contribuição paga.
            # Não é seguro reutilizá-lo como salário de contribuição.
            lines.append(f"{competencia} 15/{pay_month:02d}/{pay_year} 250,00")
        else:
            # Competência presente, mas sem quantia legível.
            lines.append(competencia)
        year, month = _next_month(year, month)

    extracted = leitor_cnis._parse_remunerations("\n".join(lines), {7})

    assert len(extracted) == 31
    assert all(item.sequencia_vinculo == 7 for item in extracted)

    complete = extracted[0]
    assert complete.tipo_lancamento == "CONTRIBUICAO"
    assert complete.valor_contribuicao_centavos == 20_000
    assert complete.salario_contribuicao_centavos == 150_000

    single_amount = extracted[29]
    assert single_amount.tipo_lancamento == "CONTRIBUICAO"
    assert single_amount.valor_contribuicao_centavos == 25_000
    assert single_amount.salario_contribuicao_centavos is None
    assert single_amount.confianca == "BAIXA"

    unreadable = extracted[30]
    assert unreadable.competencia == "2012-07"
    assert unreadable.sequencia_vinculo == 7
    assert unreadable.salario_contribuicao_centavos is None
    assert unreadable.valor_contribuicao_centavos is None
    assert unreadable.confianca == "BAIXA"


def test_competencia_fora_de_tabela_nao_vira_salario_automaticamente() -> None:
    text = (
        "EXTRATO PREVIDENCIARIO CNIS\n"
        "DADOS DO SEGURADO\n"
        "Data de referência 01/2020\n"
        "Nenhuma seção de remunerações ou contribuições identificada."
    )

    extracted = leitor_cnis._parse_remunerations(text, set())

    assert extracted == []
