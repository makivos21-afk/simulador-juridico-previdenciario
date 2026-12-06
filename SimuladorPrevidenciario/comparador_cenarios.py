"""Comparação de cenários por data, sem inventar contribuições futuras."""
from __future__ import annotations
from datetime import date
from motor_calculo import _years_days
from typing import Any, Iterable
from database import Database
from integracao_calculos import analisar_cliente


def formatar_detalhe_cenario(scenario: dict[str, Any]) -> str:
    """Formata o detalhe da comparação, incluindo os requisitos ainda pendentes."""
    if not isinstance(scenario, dict):
        raise TypeError("O cenário deve ser um dicionário.")

    raw_date = str(scenario.get("data_referencia") or "")
    try:
        display_date = date.fromisoformat(raw_date).strftime("%d/%m/%Y")
    except ValueError:
        display_date = raw_date or "não informada"

    age = scenario.get("idade") or (None, None, None)
    if not isinstance(age, (list, tuple)) or len(age) != 3:
        age = (None, None, None)
    age_text = (
        f"{age[0]} anos, {age[1]} meses e {age[2]} dias"
        if all(value is not None for value in age)
        else "não identificada"
    )

    time_days = scenario.get("tempo_dias")
    time_years = str(scenario.get("tempo_anos_decimal") or "—").replace(".", ",")
    carencia = scenario.get("carencia_meses_registrados", "não identificada")
    lines = [
        f"Cenário: {display_date}",
        f"Idade: {age_text}",
        f"Tempo contado: {time_days if time_days is not None else 'não identificado'} dias ({time_years} anos)",
        f"Carência registrada: {carencia} meses",
        "",
        "REGRAS COM REQUISITOS IDENTIFICADOS:",
    ]

    eligible = scenario.get("regras_elegiveis_na_data") or []
    if eligible:
        for rule in eligible:
            lines.append(
                f"• {rule.get('regra', 'Regra sem identificação')} — "
                f"tempo {rule.get('tempo_dias', '—')} dias; "
                f"idade {rule.get('idade_anos', '—')} anos; "
                f"pontos {rule.get('pontos', '—')}."
            )
    else:
        lines.append("Nenhuma regra geral teve todos os requisitos identificados nesta data.")

    lines.extend(["", "REGRAS AINDA NÃO IDENTIFICADAS COMO ELEGÍVEIS:"])
    pending = scenario.get("regras_nao_elegiveis_na_data") or []
    if pending:
        for rule in pending:
            lines.append(f"• {rule.get('regra', 'Regra sem identificação')}")
            observations = rule.get("observacoes") or []
            if isinstance(observations, str):
                observations = [observations]
            for observation in observations:
                if str(observation).strip():
                    lines.append(f"   - {str(observation).strip()}")
            if not observations:
                lines.append("   - O motor não detalhou o motivo nesta prévia; confira os dados e a regra aplicável.")
    else:
        lines.append("Nenhuma regra pendente foi registrada pelo motor nesta prévia.")

    lines.extend(["", "PENDÊNCIAS E ALERTAS:"])
    warnings = scenario.get("avisos") or []
    if warnings:
        lines.extend("• " + str(item) for item in warnings[:30])
    else:
        lines.append("Nenhum aviso adicional registrado nesta prévia.")

    lines.extend([
        "",
        "MÉDIA / RMI: não projetada nem homologada nesta comparação.",
    ])
    return "\n".join(lines)


def comparar_cenarios_por_data(
    database: Database,
    client_id: int,
    datas_referencia: Iterable[str],
) -> dict[str, Any]:
    """Compara de 2 a 5 datas, sem gravar dados ou criar salários futuros."""
    client = database.get_client(client_id)
    if not client:
        raise LookupError("Cliente não encontrado.")
    raw_dates = list(datas_referencia)
    if not 2 <= len(raw_dates) <= 5:
        raise ValueError("Informe de 2 a 5 datas para comparar.")

    normalized: list[str] = []
    for value in raw_dates:
        raw = str(value).strip()
        try:
            parsed = date.fromisoformat(raw)
        except (TypeError, ValueError) as exc:
            raise ValueError(f"Data de cenário inválida: {value!r}. Use AAAA-MM-DD.") from exc
        iso = parsed.isoformat()
        if iso != raw:
            raise ValueError(f"Data de cenário inválida: {value!r}. Use AAAA-MM-DD.")
        if parsed < date.fromisoformat(client["data_nascimento"]):
            raise ValueError("A data do cenário não pode ser anterior ao nascimento.")
        if client.get("der") and parsed < date.fromisoformat(client["der"]):
            raise ValueError(
                "A data do cenário não pode ser anterior à DER cadastrada. "
                "Ajuste a DER de referência antes de simular um cenário histórico."
            )
        normalized.append(iso)
    if len(set(normalized)) != len(normalized):
        raise ValueError("As datas dos cenários devem ser diferentes.")

    scenarios: list[dict[str, Any]] = []
    for reference in sorted(normalized):
        result = analisar_cliente(database, client_id, data_referencia=reference, modo_automatico=True)
        age_y, age_m, age_d = result["idade"]
        eligible = [
            {
                "regra": rule.regra,
                "data_implemento": rule.data_implemento,
                "tempo_dias": int(rule.tempo_dias),
                "idade_anos": int(rule.idade_anos),
                "pontos": str(rule.pontos),
            }
            for rule in result["regras"] if rule.elegivel
        ]
        ineligible = [
            {"regra": rule.regra, "observacoes": list(rule.observacoes or [])}
            for rule in result["regras"] if not rule.elegivel
        ]
        scenarios.append({
            "data_referencia": reference,
            "idade": [int(age_y), int(age_m), int(age_d)],
            "tempo_dias": int(result["tempo_dias"]),
            "tempo_anos_decimal": str(_years_days(result["tempo_dias"])),
            "carencia_meses_registrados": int(result["carencia_meses"]),
            "regras_elegiveis_na_data": eligible,
            "regras_nao_elegiveis_na_data": ineligible,
            "avisos": list(result["avisos"]),
            "rmi_disponivel": False,
        })
    return {
        "cliente_id": int(client_id),
        "cenarios": scenarios,
        "premissas": [
            "A comparação não altera DER, DIB, vínculos, remunerações nem planejamentos salvos.",
            "Vínculos selecionados, revisados e sem data fim permanecem abertos até a data de cada cenário; até 12/11/2019 o tempo é contado de data a data.",
            "Desde 13/11/2019, o tempo depende de remuneração mensal válida igual ou superior ao mínimo; um vínculo aberto, sem salários documentados, não cria contribuições futuras.",
            "A carência considera apenas competências salariais efetivamente registradas, revisadas e válidas no banco.",
            "Nenhum salário, recolhimento ou competência futura é criado; a carência futura não é presumida.",
            "A média/RMI não é projetada nesta comparação e continua indisponível.",
            "Períodos especiais, rurais, magistério, PcD e benefícios continuam exigindo módulos e análise próprios.",
        ],
        "dados_gravados": False,
        "observacao": "Comparação preliminar de datas sob as premissas acima; não representa projeção de recolhimentos futuros, parecer jurídico ou reconhecimento de direito.",
    }
