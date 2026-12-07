"""Camada de análise prática do CNIS: indicadores, salários e ajustes.

Não altera o CNIS original nem emite guia. A análise abaixo é uma simulação
documental, com valores e hipóteses identificados para conferência profissional.
"""
from __future__ import annotations

import json
import re
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from typing import Any


CATEGORIAS_EMPREGADO = {
    "EMPREGADO",
    "EMPREGADO_DOMESTICO",
    "TRABALHADOR_AVULSO",
}
CATEGORIAS_CI = {
    "CONTRIBUINTE_INDIVIDUAL",
    "CI",
    "AUTONOMO",
    "CONTRIBUINTE_INDIVIDUAL_20",
}
CATEGORIAS_FORA_AJUSTE_EC103 = {
    "CONTRIBUINTE_INDIVIDUAL_11",
    "FACULTATIVO",
    "FACULTATIVO_20",
    "FACULTATIVO_5",
    "FACULTATIVO_11",
    "FACULTATIVO_BAIXA_RENDA",
    "MEI",
    "MEI_5",
    "SEGURADO_ESPECIAL",
}
CODIGOS_QUE_IMPEDEM_ESTIMATIVA = {
    "REMUNERACAO_VALOR_INVALIDO",
    "SALARIOS_CONFLITANTES_NA_COMPETENCIA",
    "POSSIVEL_REMUNERACAO_DUPLICADA",
    "REMUNERACAO_VINCULO_NAO_ENCONTRADO",
    "SEQUENCIA_REMUNERACAO_DIVERGENTE",
    "SEQUENCIA_REMUNERACAO_ASSOCIACAO_AMBIGUA",
    "REMUNERACAO_SEM_VINCULO_OU_SEQUENCIA",
    "COMPETENCIA_INVALIDA",
}

STATUS_APRESENTACAO = {
    "BASE_OFICIAL_AUSENTE": (
        "Base oficial não localizada",
        "Atualize ou confira a tabela histórica do salário mínimo antes de calcular a diferença.",
    ),
    "CONFERENCIA_OBRIGATORIA": (
        "Conferência obrigatória",
        "Revise todos os vínculos e salários da competência, inclusive concomitâncias, valores ilegíveis e associações.",
    ),
    "SALARIO_NAO_IDENTIFICADO": (
        "Salário não identificado",
        "Confira a página original do CNIS e localize o salário desta competência; não presuma dívida do mês inteiro.",
    ),
    "ACIMA_DO_MINIMO": (
        "Acima do mínimo",
        "A soma mensal identificada supera o mínimo. Não foi apontada diferença de base.",
    ),
    "NO_MINIMO": (
        "No mínimo",
        "A soma mensal identificada alcança o mínimo. Não foi apontada diferença de base.",
    ),
    "REVISAR_REGRA_ANTERIOR": (
        "Regra anterior a novembro de 2019",
        "Confira a regra aplicável à competência; o ajuste pós-Reforma não foi aplicado automaticamente.",
    ),
    "ESTIMATIVA_POR_CATEGORIA": (
        "Estimativa principal disponível",
        "Confira categoria, código de recolhimento, vínculos concomitantes e histórico oficial antes de qualquer recolhimento.",
    ),
    "CONFIRMAR_PLANO_CI": (
        "Confirmar plano do contribuinte individual",
        "Confira GPS, código de pagamento e forma de prestação para distinguir plano normal de 20% do simplificado de 11%.",
    ),
    "REGULARIZACAO_ESPECIFICA": (
        "Regularização por procedimento específico",
        "Confira o código de pagamento e o serviço adequado no Meu INSS/GPS; não use a estimativa padrão desta tela.",
    ),
    "CONFIRMAR_CONCOMITANCIA": (
        "Conferir atividades concomitantes",
        "Revise todas as categorias e remunerações do mês antes de definir a forma de ajuste.",
    ),
    "CONFIRMAR_CATEGORIA": (
        "Confirmar categoria previdenciária",
        "Confira o tipo de filiação e a origem do recolhimento na página do CNIS.",
    ),
    "CATEGORIA_NAO_IDENTIFICADA": (
        "Categoria não identificada",
        "Identifique a categoria e o vínculo associados à remuneração antes de estimar qualquer valor.",
    ),
}


def _centavos(value: Any) -> int | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        number = Decimal(str(value).strip())
    except (InvalidOperation, TypeError, ValueError):
        return None
    if not number.is_finite() or number < 0 or number != number.to_integral_value():
        return None
    return int(number)


def _json_object(value: Any) -> dict[str, Any]:
    if isinstance(value, dict):
        return value
    try:
        result = json.loads(str(value or "{}"))
    except (TypeError, ValueError, json.JSONDecodeError):
        return {}
    return result if isinstance(result, dict) else {}


def _category(value: Any) -> str:
    raw = str(value or "").strip().upper()
    raw = re.sub(r"[^A-Z0-9_]", "_", raw)
    return re.sub(r"_+", "_", raw).strip("_")


def _indicator_tokens(value: Any) -> list[str]:
    text = str(value or "").strip().upper()
    pattern = r"PREC\s*-\s*FBR\s*\(\s*FBR\s*-\s*AUT\s*-\s*[A-Z0-9]+\s*\)"
    composites = re.findall(pattern, text)
    text = re.sub(pattern, " ", text)
    tokens = re.findall(r"[A-Z][A-Z0-9]*(?:-[A-Z0-9]+)*", text)
    result: list[str] = []
    for token in composites + tokens:
        normalized = re.sub(r"\s+", "", str(token).upper())
        if normalized and normalized not in result:
            result.append(normalized)
    return result

def _indicators(row: dict[str, Any]) -> list[str]:
    values: list[str] = []
    raw = row.get("indicador_cnis")
    if raw:
        values.extend(_indicator_tokens(raw))
    payload = _json_object(row.get("observacoes"))
    payload_values = payload.get("indicadores") or []
    if isinstance(payload_values, str):
        values.extend(_indicator_tokens(payload_values))
    elif isinstance(payload_values, list):
        for item in payload_values:
            values.extend(_indicator_tokens(item))
    return list(dict.fromkeys(values))

def _eligible_adjustment(
    competence: str,
    categories: set[str],
    rows: list[dict[str, Any]],
) -> tuple[str, Decimal | None, str]:
    """Determina se há base documental suficiente para estimar o complemento EC103."""
    if competence < "2019-11":
        return (
            "REVISAR_REGRA_ANTERIOR",
            None,
            "Competência anterior à aplicação dos ajustes do art. 29 da EC 103/2019. "
            "Não foi aplicada automaticamente a fórmula pós-Reforma.",
        )

    if not categories:
        return (
            "CATEGORIA_NAO_IDENTIFICADA",
            None,
            "O CNIS não permitiu identificar a categoria de filiação vinculada ao salário.",
        )

    if categories & CATEGORIAS_FORA_AJUSTE_EC103:
        return (
            "REGULARIZACAO_ESPECIFICA",
            None,
            "A categoria identificada não participa do ajuste padrão do art. 29 da EC 103/2019 "
            "ou exige procedimento próprio. Conferir código de recolhimento e serviço de GPS.",
        )

    if categories <= CATEGORIAS_EMPREGADO:
        rate = Decimal("8") if competence <= "2020-02" else Decimal("7.5")
        return (
            "ESTIMATIVA_POR_CATEGORIA",
            rate,
            "Estimativa para empregado, doméstico ou avulso: diferença entre o mínimo e "
            "a remuneração mensal consolidada, multiplicada pela alíquota da categoria. "
            "Não inclui juros/multa nem comprova reconhecimento pelo INSS.",
        )

    explicit_20 = (
        "CONTRIBUINTE_INDIVIDUAL_20" in categories
        or any(
            _category(row.get("plano_contribuicao")) in {
                "20", "PLANO_NORMAL_20", "CONTRIBUINTE_INDIVIDUAL_20"
            }
            or _category(row.get("categoria_contribuicao")) == "CONTRIBUINTE_INDIVIDUAL_20"
            for row in rows
        )
    )
    explicit_11 = any(
        _category(row.get("plano_contribuicao")) in {
            "11", "PLANO_SIMPLIFICADO_11", "CONTRIBUINTE_INDIVIDUAL_11"
        }
        or _category(row.get("categoria_contribuicao")) == "CONTRIBUINTE_INDIVIDUAL_11"
        for row in rows
    )
    if explicit_11:
        return (
            "REGULARIZACAO_ESPECIFICA",
            None,
            "Plano simplificado de 11%: não aplicar automaticamente o ajuste comum do art. 29 da EC 103/2019. "
            "A regularização depende do código de pagamento e do serviço próprio de GPS.",
        )
    if categories <= CATEGORIAS_CI and explicit_20:
        rate = Decimal("20")
        return (
            "ESTIMATIVA_POR_CATEGORIA",
            rate,
            "Estimativa condicionada à confirmação de que o contribuinte individual "
            "recolheu pelo plano normal de 20% e se enquadra nas hipóteses admitidas.",
        )

    if categories <= CATEGORIAS_CI:
        return (
            "CONFIRMAR_PLANO_CI",
            None,
            "O CNIS identifica contribuinte individual, mas não permite distinguir com "
            "segurança o plano de 20% do plano simplificado de 11% ou a forma da prestação.",
        )

    if categories & CATEGORIAS_EMPREGADO and categories <= (CATEGORIAS_EMPREGADO | CATEGORIAS_CI):
        return (
            "CONFIRMAR_CONCOMITANCIA",
            None,
            "Há categorias concomitantes. Confirme se todas são elegíveis ao ajuste e "
            "se o somatório mensal está completo antes de estimar o complemento.",
        )

    return (
        "CONFIRMAR_CATEGORIA",
        None,
        "A categoria ou o enquadramento não foi identificado com segurança suficiente "
        "para calcular uma complementação.",
    )


def analisar_cnis(
    vinculos: list[dict[str, Any]],
    remuneracoes: list[dict[str, Any]],
    salarios_minimos: dict[str, Any],
    achados_auditoria: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Gera dados prontos para abas de vínculos, indicadores e salários."""
    links = [dict(item) for item in vinculos]
    salaries = [dict(item) for item in remuneracoes]
    findings = [dict(item) for item in (achados_auditoria or [])]
    links_by_id = {
        str(item.get("id")): item for item in links if item.get("id") is not None
    }
    links_by_sequence: dict[str, list[dict[str, Any]]] = {}
    for item in links:
        sequence = item.get("sequencia_cnis")
        if sequence is not None:
            links_by_sequence.setdefault(str(sequence), []).append(item)

    all_indicators: list[dict[str, Any]] = []
    indicator_seen: set[tuple[str, str, str, str]] = set()
    link_rows = []
    for link in links:
        payload = _json_object(link.get("observacoes"))
        sequence = link.get("sequencia_cnis")
        codes = _indicators(link)
        start = str(link.get("data_inicio") or "")
        end = str(link.get("data_fim") or "")
        link_rows.append({
            **link,
            "indicadores_lista": codes,
            "quantidade_indicadores": len(codes),
            "situacao_periodo": (
                "SEM DATA INICIAL" if not start
                else "EM ABERTO" if not end
                else "ENCERRADO"
            ),
            "confianca_extracao": (
                link.get("confianca_extracao")
                or payload.get("confianca_extracao")
                or "NÃO CLASSIFICADA"
            ),
        })
        for code in codes:
            key = ("VINCULO", str(sequence or ""), "", code)
            if key not in indicator_seen:
                indicator_seen.add(key)
                all_indicators.append({
                    "origem_registro": "Vínculo",
                    "sequencia_cnis": sequence,
                    "competencia": None,
                    "indicador": code,
                    "vinculo": link.get("empregador") or "Vínculo sem identificação",
                    "vinculo_id": link.get("id"),
                    "remuneracao_id": None,
                })

    rows_by_competence: dict[str, list[dict[str, Any]]] = {}
    salary_rows = []
    for row in salaries:
        competence = str(row.get("competencia") or "")
        payload = _json_object(row.get("observacoes"))
        link = links_by_id.get(str(row.get("vinculo_id"))) if row.get("vinculo_id") is not None else None
        if link is None and row.get("sequencia_cnis") is not None:
            matches = links_by_sequence.get(str(row.get("sequencia_cnis")), [])
            if len(matches) == 1:
                link = matches[0]
        base = _centavos(row.get("valor_centavos"))
        paid = _centavos(row.get("valor_contribuicao_centavos"))
        codes = _indicators(row)
        salary_missing = (
            bool(row.get("salario_contribuicao_ausente"))
            or row.get("valor_centavos") is None
            or base == 0
        )
        salary_invalid = (
            not salary_missing
            and row.get("valor_centavos") is not None
            and base is None
        )
        contribution_invalid = (
            row.get("valor_contribuicao_centavos") is not None
            and paid is None
        )
        salary_rows.append({
            **row,
            "salario_cents_validado": base,
            "contribuicao_cents_validada": paid,
            "salario_ausente": salary_missing,
            "salario_valor_invalido": salary_invalid,
            "contribuicao_valor_invalido": contribution_invalid,
            "empregador": (link or {}).get("empregador") or "Vínculo não associado",
            "categoria": (
                row.get("categoria_contribuicao")
                or (link or {}).get("tipo_filiado")
                or "NÃO IDENTIFICADA"
            ),
            "indicadores_lista": codes,
            "confianca_extracao": (
                payload.get("confianca_extracao")
                or row.get("confianca_extracao")
                or "NÃO CLASSIFICADA"
            ),
        })
        if competence:
            rows_by_competence.setdefault(competence, []).append(row)
        for code in codes:
            key = (
                "REMUNERACAO",
                str(row.get("sequencia_cnis") or ""),
                competence,
                code,
            )
            if key not in indicator_seen:
                indicator_seen.add(key)
                all_indicators.append({
                    "origem_registro": "Salário/contribuição",
                    "sequencia_cnis": row.get("sequencia_cnis"),
                    "competencia": competence or None,
                    "indicador": code,
                    "vinculo": (link or {}).get("empregador") or "Vínculo não associado",
                    "vinculo_id": row.get("vinculo_id"),
                    "remuneracao_id": row.get("id"),
                })

    blocked_by_competence: dict[str, list[dict[str, Any]]] = {}
    for finding in findings:
        competence = str(finding.get("competencia") or "")
        if competence:
            blocked_by_competence.setdefault(competence, []).append(finding)

    below_minimum_rows = []
    for competence in sorted(rows_by_competence):
        month_rows = rows_by_competence[competence]
        minimum = _centavos(salarios_minimos.get(competence))
        # O descarte de salário é uma opção para a média do benefício; não
        # apaga a remuneração realmente existente na competência para verificar
        # o piso contributivo mensal.
        included = [
            row for row in month_rows
            if not bool(row.get("salario_contribuicao_ausente"))
            and _centavos(row.get("valor_centavos")) not in (None, 0)
        ]
        missing_rows = [
            row for row in month_rows
            if bool(row.get("salario_contribuicao_ausente"))
            or _centavos(row.get("valor_centavos")) in (None, 0)
        ]
        invalid_rows = [
            row for row in month_rows
            if (
                not bool(row.get("salario_contribuicao_ausente"))
                and row.get("valor_centavos") is not None
                and _centavos(row.get("valor_centavos")) is None
            )
        ]
        evidence = blocked_by_competence.get(competence, [])
        blocking = [
            finding for finding in evidence
            if str(finding.get("codigo") or "") in CODIGOS_QUE_IMPEDEM_ESTIMATIVA
        ]
        conflict = bool(blocking or invalid_rows or (missing_rows and included))
        total = sum(_centavos(row.get("valor_centavos")) or 0 for row in included)
        paid_total = sum(_centavos(row.get("valor_contribuicao_centavos")) or 0 for row in included)
        categories: set[str] = set()
        employers: set[str] = set()
        sequences: set[str] = set()
        for row in included:
            link = links_by_id.get(str(row.get("vinculo_id"))) if row.get("vinculo_id") is not None else None
            if link is None and row.get("sequencia_cnis") is not None:
                matches = links_by_sequence.get(str(row.get("sequencia_cnis")), [])
                if len(matches) == 1:
                    link = matches[0]
            category = _category(row.get("categoria_contribuicao") or (link or {}).get("tipo_filiado"))
            if category:
                categories.add(category)
            employers.add(str((link or {}).get("empregador") or "Vínculo não associado"))
            if row.get("sequencia_cnis") is not None:
                sequences.add(str(row.get("sequencia_cnis")))

        if minimum is None:
            status = "BASE_OFICIAL_AUSENTE"
            gap = None
            rate = None
            estimated = None
            explanation = "Não existe salário mínimo histórico validado para esta competência. Nenhum valor foi presumido."
        elif conflict:
            status = "CONFERENCIA_OBRIGATORIA"
            gap = None
            rate = None
            estimated = None
            explanation = (
                "Há conflito, concomitância parcialmente ilegível, duplicidade, associação ou valor inválido nesta competência. "
                "O total mensal pode estar incompleto; reconcilie todos os registros antes de comparar com o mínimo."
            )
        elif not included:
            status = "SALARIO_NAO_IDENTIFICADO"
            gap = None
            rate = None
            estimated = None
            explanation = (
                "O CNIS não forneceu salário de contribuição positivo e legível para esta competência. "
                "Não é correto presumir que o segurado deve complementar o mês inteiro; confira o documento e a categoria."
            )
        elif total >= minimum:
            status = "ACIMA_DO_MINIMO" if total > minimum else "NO_MINIMO"
            gap = 0
            rate = None
            estimated = 0
            explanation = "A soma preliminar dos salários de contribuição alcança o limite mínimo mensal."
        else:
            gap = minimum - total
            if competence < "2019-11":
                status = "REVISAR_REGRA_ANTERIOR"
                rate = None
                estimated = None
                explanation = "A comparação com o mínimo é informativa. O ajuste do art. 29 da EC 103/2019 não é aplicado automaticamente a esta competência."
            else:
                status, rate, explanation = _eligible_adjustment(competence, categories, included)
                if rate is not None:
                    estimated = int(
                        (Decimal(gap) * rate / Decimal(100)).quantize(
                            Decimal("1"), rounding=ROUND_HALF_UP
                        )
                    )
                else:
                    estimated = None

        status_label, next_step = STATUS_APRESENTACAO.get(
            status,
            ("Revisar enquadramento", "Confira os dados e a regra aplicável antes de concluir."),
        )
        below_minimum_rows.append({
            "competencia": competence,
            "total_salario_centavos": total,
            "total_contribuicao_centavos": paid_total,
            "salario_minimo_centavos": minimum,
            "diferenca_base_centavos": gap,
            "aliquota_complementacao_percentual": str(rate) if rate is not None else None,
            "complementacao_estimada_centavos": estimated,
            "status": status,
            "situacao_legivel": status_label,
            "providencia_sugerida": next_step,
            "explicacao": explanation,
            "categorias": sorted(categories),
            "empregadores": sorted(employers),
            "sequencias": sorted(sequences),
            "quantidade_registros": len(month_rows),
            "quantidade_salarios_validos": len(included),
            "quantidade_salarios_sem_valor": len(missing_rows),
            "quantidade_registros_invalidos": len(invalid_rows),
            "achados_impeditivos": [
                str(item.get("titulo") or item.get("codigo") or "Pendência")
                for item in blocking
            ],
        })

    indicator_rows = []
    for item in all_indicators:
        indicator_rows.append(item)

    return {
        "resumo": {
            "quantidade_vinculos": len(link_rows),
            "quantidade_competencias": len(rows_by_competence),
            "quantidade_indicadores": len(indicator_rows),
            "competencias_abaixo_minimo": sum(
                1 for row in below_minimum_rows
                if row["status"] in {
                    "ESTIMATIVA_POR_CATEGORIA",
                    "CONFIRMAR_PLANO_CI",
                    "CONFIRMAR_CATEGORIA",
                    "CONFIRMAR_CONCOMITANCIA",
                    "REGULARIZACAO_ESPECIFICA",
                    "REVISAR_REGRA_ANTERIOR",
                    "CONFERENCIA_OBRIGATORIA",
                }
            ),
            "soma_diferencas_base_centavos": sum(
                row["diferenca_base_centavos"] or 0 for row in below_minimum_rows
            ),
            "soma_complementacao_estimadas_centavos": sum(
                row["complementacao_estimada_centavos"] or 0 for row in below_minimum_rows
            ),
        },
        "vinculos": link_rows,
        "salarios": salary_rows,
        "indicadores": indicator_rows,
        "abaixo_minimo": below_minimum_rows,
        "achados": findings,
    }
