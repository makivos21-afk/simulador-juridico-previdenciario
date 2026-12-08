"""Planejamento conservador de ajustes de competências pós-EC 103/2019.

Este módulo apenas propõe cenários por ano civil. Não emite guias, não altera o
CNIS, não executa ajustes no Meu INSS e não substitui a conferência documental.
"""
from __future__ import annotations

from functools import lru_cache
from itertools import combinations
from decimal import Decimal, InvalidOperation
from typing import Any


CATEGORIAS_EMPREGADO = {
    "EMPREGADO",
    "EMPREGADO_DOMESTICO",
    "TRABALHADOR_AVULSO",
    "DOMESTICO",
    "AVULSO",
}
CATEGORIAS_CI_PRESTADOR_EMPRESA = {
    "CONTRIBUINTE_INDIVIDUAL_PRESTADOR_EMPRESA",
    "CONTRIBUINTE_INDIVIDUAL_PRESTADOR_COOPERATIVA",
}
CATEGORIAS_CI = {
    "CONTRIBUINTE_INDIVIDUAL",
    "CONTRIBUINTE_INDIVIDUAL_20",
    "CI",
    "AUTONOMO",
    *CATEGORIAS_CI_PRESTADOR_EMPRESA,
}
CATEGORIAS_BLOQUEADAS = {
    "CONTRIBUINTE_INDIVIDUAL_11",
    "FACULTATIVO",
    "FACULTATIVO_20",
    "FACULTATIVO_5",
    "FACULTATIVO_11",
    "FACULTATIVO_BAIXA_RENDA",
    "MEI",
    "MEI_5",
    "SEGURADO_ESPECIAL",
    "SEGURADO_ESPECIAL_FACULTATIVO",
}


INDICADORES_AJUSTE_JA_PROCESSADO = {
    "ICOMPL-VR-SM-EC103",
    "IVLR-DARF-LIMITADO",
    "IAGRUP-ZER-EC103",
    "IAGRUP-VR-EC103",
    "IAGRUP-SM-EC103",
    "IAGRUP-MN-SM-EC103",
    "IUTILIZ-EXC-EC103",
}


def _integer_cents(value: Any, *, positive: bool = False) -> int | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        number = Decimal(str(value).strip())
    except (InvalidOperation, TypeError, ValueError):
        return None
    if not number.is_finite() or number != number.to_integral_value():
        return None
    if number < 0 or (positive and number <= 0):
        return None
    return int(number)


def _category(value: Any) -> str:
    raw = str(value or "").strip().upper()
    return "_".join(part for part in raw.replace("-", "_").split() if part)


def _eligibility(item: dict[str, Any]) -> tuple[bool, str]:
    competence = str(item.get("competencia") or "")
    if len(competence) != 7 or competence[4:5] != "-":
        return False, "Competência inválida ou sem formato AAAA-MM."
    try:
        year = int(competence[:4])
        month = int(competence[5:7])
    except ValueError:
        return False, "Competência inválida."
    if month < 1 or month > 12:
        return False, "Competência inválida."
    if competence < "2019-11":
        return False, "A competência é anterior ao início dos ajustes da EC 103/2019."
    if item.get("decimo_terceiro") or item.get("status") == "DECIMO_TERCEIRO_FORA_AJUSTE":
        return False, "13º salário excluído dos ajustes entre competências."
    if item.get("quantidade_salarios_sem_valor") or item.get("quantidade_registros_invalidos"):
        return False, "Há remuneração ausente ou inválida nesta competência."
    if item.get("achados_impeditivos"):
        return False, "A auditoria identificou pendência impeditiva nesta competência."
    existing_adjustments = {
        "".join(str(value or "").upper().split())
        for value in (
            item.get("indicadores_cnis")
            or item.get("indicadores_lista")
            or []
        )
    }
    processed = sorted(existing_adjustments & INDICADORES_AJUSTE_JA_PROCESSADO)
    if processed:
        return False, (
            "O CNIS já contém indicador de ajuste processado nesta competência "
            f"({', '.join(processed)}); não reutilizar sem conferir o histórico do ajuste."
        )
    if item.get("status") in {
        "CONFERENCIA_OBRIGATORIA",
        "BASE_OFICIAL_AUSENTE",
        "SALARIO_NAO_IDENTIFICADO",
        "SEM_LANCAMENTO_NO_VINCULO",
        "SEM_LANCAMENTO_NO_VINCULO_ATIVO",
        "REVISAR_REGRA_ANTERIOR",
    }:
        return False, "A competência está pendente de conferência ou sem base oficial."
    salary = _integer_cents(item.get("total_salario_centavos"))
    minimum = _integer_cents(item.get("salario_minimo_centavos"), positive=True)
    if salary is None or minimum is None:
        return False, "Salário consolidado ou salário mínimo oficial ausente/inválido."

    categories = {_category(value) for value in (item.get("categorias") or []) if _category(value)}
    if not categories:
        return False, "Categoria previdenciária não identificada."
    if categories & CATEGORIAS_BLOQUEADAS:
        return False, "A categoria/plano exige procedimento específico; não entra neste planejador DARF."
    allowed = CATEGORIAS_EMPREGADO | CATEGORIAS_CI
    if not categories <= allowed:
        return False, "Há categoria não abrangida pelo fluxo de ajustes aqui simulado."

    has_ci = bool(categories & CATEGORIAS_CI)
    if has_ci:
        plans = {_category(value) for value in (item.get("planos_contribuicao") or [])}
        explicit_20 = (
            "CONTRIBUINTE_INDIVIDUAL_20" in categories
            or bool(plans & {"20", "PLANO_NORMAL_20", "CONTRIBUINTE_INDIVIDUAL_20"})
            or (
                bool(categories & CATEGORIAS_CI_PRESTADOR_EMPRESA)
                and bool(plans & CATEGORIAS_CI_PRESTADOR_EMPRESA)
            )
        )
        if not explicit_20:
            return False, "Contribuinte individual sem confirmação do plano normal de 20%."
    return True, ""


def _best_disjoint_groupings(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Escolhe grupos exatos, sem reutilizar competências e sem ultrapassar o piso."""
    count = len(items)
    if count < 2 or count > 12:
        return []

    candidates: dict[int, dict[str, Any]] = {}
    for size in range(2, count + 1):
        for indexes in combinations(range(count), size):
            selected = [items[index] for index in indexes]
            signatures = {
                tuple(sorted(_category(value) for value in item.get("categorias", [])))
                for item in selected
            }
            if len(signatures) != 1:
                continue
            total = sum(int(item["salario_centavos"]) for item in selected)
            destinations = [
                item for item in selected
                if total == int(item["salario_minimo_centavos"])
            ]
            if not destinations:
                continue
            destination = min(destinations, key=lambda item: item["competencia"])
            mask = sum(1 << index for index in indexes)
            candidate = {
                "mask": mask,
                "competencias_origem": [item["competencia"] for item in selected],
                "competencia_destino_sugerida": destination["competencia"],
                "salario_agrupado_centavos": total,
                "salario_minimo_centavos": int(destination["salario_minimo_centavos"]),
            }
            existing = candidates.get(mask)
            if existing is None or candidate["competencia_destino_sugerida"] < existing["competencia_destino_sugerida"]:
                candidates[mask] = candidate

    by_index: dict[int, list[int]] = {index: [] for index in range(count)}
    for mask in candidates:
        for index in range(count):
            if mask & (1 << index):
                by_index[index].append(mask)

    def ranking(groups: tuple[int, ...]) -> tuple[int, int, tuple[tuple[str, ...], ...]]:
        selected = [candidates[mask] for mask in groups]
        keys = tuple(sorted(tuple(item["competencias_origem"]) for item in selected))
        return (
            len(groups),
            sum(len(item["competencias_origem"]) for item in selected),
            tuple(tuple(chr(255 - ord(char)) for char in "|".join(key)) for key in keys),
        )

    @lru_cache(maxsize=None)
    def solve(available_mask: int) -> tuple[int, ...]:
        if available_mask == 0:
            return ()
        first_index = (available_mask & -available_mask).bit_length() - 1
        best = solve(available_mask & ~(1 << first_index))
        best_rank = ranking(best)
        for group_mask in by_index[first_index]:
            if group_mask & available_mask != group_mask:
                continue
            option = (group_mask,) + solve(available_mask ^ group_mask)
            option_rank = ranking(option)
            if option_rank > best_rank:
                best, best_rank = option, option_rank
        return best

    selected_masks = solve((1 << count) - 1)
    return [
        {
            key: value
            for key, value in candidates[mask].items()
            if key != "mask"
        }
        for mask in selected_masks
    ]


def planejar_ajustes_ec103(competencias: list[dict[str, Any]]) -> dict[str, Any]:
    """Gera alternativas conservadoras de uso de excedentes e agrupamento por ano.

    O uso de excedentes mantém a competência de origem no mínimo ou acima dele.
    O agrupamento só é sugerido quando os valores fecham exatamente o mínimo,
    com competências distintas e sem reutilizar a mesma competência em dois grupos.
    """
    annual: dict[str, list[dict[str, Any]]] = {}
    for raw in competencias or []:
        item = dict(raw)
        competence = str(item.get("competencia") or "")
        if len(competence) != 7 or competence < "2019-11":
            continue
        year = competence[:4]
        annual.setdefault(year, []).append(item)

    years_result: list[dict[str, Any]] = []
    for year, raw_items in sorted(annual.items()):
        normalized = []
        blocked = []
        competence_counts: dict[str, int] = {}
        for item in raw_items:
            competence = str(item.get("competencia") or "")
            competence_counts[competence] = competence_counts.get(competence, 0) + 1

        for item in sorted(raw_items, key=lambda row: str(row.get("competencia") or "")):
            eligible, reason = _eligibility(item)
            competence = str(item.get("competencia") or "")
            if competence_counts.get(competence, 0) > 1:
                blocked.append({
                    "competencia": competence,
                    "motivo": (
                        "Há mais de um resumo para a mesma competência na entrada do planejador. "
                        "Reconcilie os registros antes de reutilizar salário ou excedente."
                    ),
                })
                continue
            if not eligible:
                # Uma competência acima do mínimo também precisa ter categoria
                # confirmada para poder fornecer excedente a outro mês.
                if reason:
                    blocked.append({"competencia": competence, "motivo": reason})
                continue
            salary = int(_integer_cents(item.get("total_salario_centavos")) or 0)
            minimum = int(_integer_cents(item.get("salario_minimo_centavos"), positive=True) or 0)
            normalized.append({
                "competencia": competence,
                "salario_centavos": salary,
                "salario_minimo_centavos": minimum,
                "excedente_centavos": max(0, salary - minimum),
                "deficit_centavos": max(0, minimum - salary),
                "categorias": sorted({_category(value) for value in (item.get("categorias") or []) if _category(value)}),
                "planos_contribuicao": sorted({_category(value) for value in (item.get("planos_contribuicao") or []) if _category(value)}),
                "complementacao_estimada_centavos": _integer_cents(item.get("complementacao_estimada_centavos")),
            })

        donors = [item for item in normalized if item["excedente_centavos"] > 0]
        recipients = [item for item in normalized if item["deficit_centavos"] > 0]
        remaining = {item["competencia"]: item["excedente_centavos"] for item in donors}
        transfers: list[dict[str, Any]] = []
        complete: list[str] = []
        partial: list[dict[str, Any]] = []
        for recipient in recipients:
            gap = recipient["deficit_centavos"]
            original_gap = gap
            for donor in sorted(donors, key=lambda item: (-remaining[item["competencia"]], item["competencia"])):
                available = remaining[donor["competencia"]]
                if available <= 0 or gap <= 0:
                    continue
                amount = min(available, gap)
                transfers.append({
                    "competencia_origem": donor["competencia"],
                    "competencia_destino": recipient["competencia"],
                    "valor_transferido_centavos": amount,
                })
                remaining[donor["competencia"]] -= amount
                gap -= amount
            if gap == 0:
                complete.append(recipient["competencia"])
            elif gap < original_gap:
                partial.append({
                    "competencia": recipient["competencia"],
                    "valor_transferido_centavos": original_gap - gap,
                    "valor_ainda_faltante_centavos": gap,
                })

        # Para agrupamento, só são considerados meses abaixo do mínimo,
        # com categoria compatível e dados completos. O módulo exige soma
        # exata do piso e não cria resultado acima dele.
        grouping_sources = [
            item for item in normalized
            if 0 < item["salario_centavos"] < item["salario_minimo_centavos"]
        ]
        # Competências duplicadas já foram bloqueadas; em um ano civil
        # existem no máximo 12 competências mensais elegíveis.
        groupings = _best_disjoint_groupings(grouping_sources)

        individual_complements = [
            item for item in normalized
            if item["deficit_centavos"] > 0
            and item["complementacao_estimada_centavos"] is not None
        ]
        years_result.append({
            "ano": year,
            "quantidade_competencias_elegiveis": len(normalized),
            "quantidade_competencias_abaixo_minimo": len(recipients),
            "quantidade_competencias_com_excedente": len(donors),
            "total_excedentes_disponiveis_centavos": sum(item["excedente_centavos"] for item in donors),
            "total_diferencas_abaixo_minimo_centavos": sum(item["deficit_centavos"] for item in recipients),
            "uso_excedentes": {
                "transferencias": transfers,
                "competencias_totalmente_completadas": complete,
                "competencias_parcialmente_completadas": partial,
                "valor_transferido_centavos": sum(item["valor_transferido_centavos"] for item in transfers),
            },
            "agrupamentos_exatos": groupings,
            "complementacao_individual_estimada_centavos": sum(
                int(item["complementacao_estimada_centavos"] or 0)
                for item in individual_complements
            ),
            "quantidade_complementacoes_individuais_estimadas": len(individual_complements),
            "competencias_bloqueadas": blocked,
            "observacao": (
                "As alternativas de uso de excedente, agrupamento e complementação são cenários separados. "
                "Não some os valores entre estratégias. O planejador não executa nem registra o ajuste."
            ),
        })

    return {
        "anos": years_result,
        "observacao_geral": (
            "Ajustes limitados ao mesmo ano civil e excluído o 13º salário. O uso de excedentes e o agrupamento "
            "podem tornar-se irreversíveis após processamento pelo INSS; confira cada competência e categoria "
            "antes de solicitar. Nenhuma guia é emitida por este planejador."
        ),
    }
