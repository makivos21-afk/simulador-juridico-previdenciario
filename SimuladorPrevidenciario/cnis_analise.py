"""Camada de análise prática do CNIS: indicadores, salários e ajustes.

Não altera o CNIS original nem emite guia. A análise abaixo é uma simulação
documental, com valores e hipóteses identificados para conferência profissional.
"""
from __future__ import annotations

import json
import re
from datetime import date, timedelta
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from typing import Any
from planejador_ajustes_ec103 import planejar_ajustes_ec103


CATEGORIAS_EMPREGADO = {
    "EMPREGADO",
    "EMPREGADO_DOMESTICO",
    "TRABALHADOR_AVULSO",
}
CATEGORIAS_CI_PRESTADOR_EMPRESA = {
    "CONTRIBUINTE_INDIVIDUAL_PRESTADOR_EMPRESA",
    "CONTRIBUINTE_INDIVIDUAL_PRESTADOR_COOPERATIVA",
}
CATEGORIAS_CI = {
    "CONTRIBUINTE_INDIVIDUAL",
    "CI",
    "AUTONOMO",
    "CONTRIBUINTE_INDIVIDUAL_20",
    *CATEGORIAS_CI_PRESTADOR_EMPRESA,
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
    "DECIMO_TERCEIRO_FORA_AJUSTE": (
        "13º salário — fora do ajuste mensal",
        "O 13º foi preservado no histórico, mas não entra na comparação mensal deste planejamento.",
    ),
    "BASE_OFICIAL_AUSENTE": (
        "Salário mínimo histórico não localizado",
        "Confira e atualize a tabela oficial da competência antes de estimar qualquer diferença.",
    ),
    "CONFERENCIA_OBRIGATORIA": (
        "Conferência obrigatória",
        "Revise os vínculos, remunerações, valores ilegíveis, duplicidades e associações desta competência.",
    ),
    "SALARIO_NAO_IDENTIFICADO": (
        "Salário não identificado",
        "Confira a página original do CNIS. Não presuma que o segurado deve complementar o mês inteiro.",
    ),
    "ACIMA_DO_MINIMO": (
        "Acima do mínimo",
        "A soma preliminar das remunerações identificadas supera o mínimo histórico.",
    ),
    "NO_MINIMO": (
        "Alcança o mínimo",
        "A soma preliminar das remunerações identificadas alcança o mínimo histórico.",
    ),
    "REVISAR_REGRA_ANTERIOR": (
        "Regra anterior a novembro de 2019",
        "Confira a regra específica do período. Não foi aplicada automaticamente a fórmula de ajustes pós-Reforma.",
    ),
    "ESTIMATIVA_POR_CATEGORIA": (
        "Estimativa do principal disponível",
        "Confira categoria, código de recolhimento, atividades concomitantes e histórico antes de orientar pagamento. O valor não inclui juros ou multa.",
    ),
    "CONFIRMAR_PLANO_CI": (
        "Confirmar plano do contribuinte individual",
        "Confira a forma de prestação e o código/plano de recolhimento. Sem essa confirmação o sistema não estima o complemento.",
    ),
    "REGULARIZACAO_ESPECIFICA": (
        "Procedimento específico de regularização",
        "Confira a categoria, o código de pagamento e o serviço adequado no Meu INSS/GPS. Não use a estimativa padrão desta tela.",
    ),
    "CONFIRMAR_CONCOMITANCIA": (
        "Conferir atividades concomitantes",
        "Revise todas as categorias e remunerações da competência antes de definir a modalidade de ajuste.",
    ),
    "CONFIRMAR_CATEGORIA": (
        "Confirmar categoria previdenciária",
        "Confira o tipo de filiação e a origem do recolhimento no CNIS e nos documentos de suporte.",
    ),
    "CATEGORIA_NAO_IDENTIFICADA": (
        "Categoria não identificada",
        "Identifique o enquadramento previdenciário antes de estimar valores ou sugerir regularização.",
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


def _format_employer_identifier(value: Any) -> tuple[str | None, str | None]:
    raw = str(value or "").strip()
    if not raw:
        return None, None
    digits = re.sub(r"\D", "", raw)
    if len(digits) == 14:
        formatted = f"{digits[:2]}.{digits[2:5]}.{digits[5:8]}/{digits[8:12]}-{digits[12:]}"
        return "CNPJ", formatted
    if len(digits) == 11:
        formatted = f"{digits[:3]}.{digits[3:6]}.{digits[6:9]}-{digits[9:]}"
        return "CPF", formatted
    if len(digits) == 12:
        return "CEI", digits
    return "Identificador", raw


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

def _is_thirteenth_salary(row: dict[str, Any]) -> bool:
    """Identifica explicitamente lançamento de 13º, sem inferir pelo mês."""
    payload = _json_object(row.get("observacoes"))
    candidates = [
        row.get("tipo_lancamento"),
        row.get("natureza_lancamento"),
        payload.get("tipo_lancamento"),
        payload.get("natureza_lancamento"),
    ]
    text_value = " ".join(str(value or "") for value in candidates).upper()
    return bool(re.search(
        r"(?:\b13\s*(?:º|O)?\s*SAL(?:A|Á)RIO\b|"
        r"\bD[IÍ]CIMO\s+TERCEIRO\b|"
        r"\bGRATIFICA[CÇ][AÃ]O\s+NATALINA\b|"
        r"\b13TH\s+SALARY\b)",
        text_value,
        re.IGNORECASE,
    ))

def _eligible_adjustment(
    competence: str,
    categories: set[str],
    rows: list[dict[str, Any]],
) -> tuple[str, Decimal | None, str]:
    """Determina se há base documental suficiente para estimar o ajuste do mínimo."""
    provider_categories = categories & CATEGORIAS_CI_PRESTADOR_EMPRESA
    if provider_categories:
        provider_plan_confirmed = any(
            _category(row.get("categoria_contribuicao")) in CATEGORIAS_CI_PRESTADOR_EMPRESA
            and _category(row.get("plano_contribuicao")) in CATEGORIAS_CI_PRESTADOR_EMPRESA
            for row in rows
        )
        if not provider_plan_confirmed:
            return (
                "CONFIRMAR_PLANO_CI",
                None,
                "O vínculo/remuneração foi classificado como contribuinte individual prestador "
                "a empresa ou cooperativa, mas falta confirmar esse enquadramento no plano da "
                "competência. Confira contrato, recibo, informe da fonte pagadora e CNIS.",
            )

        if not categories <= (CATEGORIAS_CI_PRESTADOR_EMPRESA | CATEGORIAS_EMPREGADO):
            return (
                "CONFIRMAR_CONCOMITANCIA",
                None,
                "Há contribuinte individual prestador a empresa/cooperativa junto com outra "
                "categoria ou forma de recolhimento. Confira todas as remunerações e a regra "
                "da concomitância antes de estimar qualquer valor.",
            )

        if competence < "2019-11":
            if categories & CATEGORIAS_EMPREGADO:
                return (
                    "CONFIRMAR_CONCOMITANCIA",
                    None,
                    "Competência anterior a 11/2019 com atividade concomitante. A regra e a "
                    "base de cálculo precisam ser conferidas individualmente; não foi "
                    "presumida uma alíquota única.",
                )
            return (
                "ESTIMATIVA_POR_CATEGORIA",
                Decimal("20"),
                "Contribuinte individual prestador de serviço a empresa ou associado à "
                "cooperativa. Para competências até 10/2019, a orientação do INSS prevê "
                "complementação da diferença para o mínimo à alíquota de 20%, por GPS "
                "(código 1007/serviço próprio). Estimativa nominal, sem juros ou multa; "
                "confira a remuneração e o enquadramento antes de orientar o recolhimento.",
            )

        if categories & CATEGORIAS_EMPREGADO:
            rate = Decimal("8") if competence <= "2020-02" else Decimal("7.5")
            return (
                "ESTIMATIVA_POR_CATEGORIA",
                rate,
                "Há contribuinte individual prestador a empresa/cooperativa concomitante "
                "com empregado, doméstico ou avulso. Para o ajuste pós-EC 103/2019, foi "
                "aplicada a alíquota da categoria de empregado: 8% entre 11/2019 e 02/2020 "
                "ou 7,5% a partir de 03/2020. Estimativa nominal, sem juros/multa; confirme "
                "o somatório mensal e a regra administrativa antes do recolhimento.",
            )

        return (
            "ESTIMATIVA_POR_CATEGORIA",
            Decimal("20"),
            "Contribuinte individual prestador de serviço a empresa ou associado à "
            "cooperativa, com enquadramento confirmado e sem outra categoria concomitante. "
            "Para o ajuste pós-EC 103/2019, a estimativa utiliza 20% sobre a diferença de "
            "base até o mínimo. Não inclui encargos nem substitui o cálculo oficial no "
            "Meu INSS.",
        )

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
    *,
    data_referencia: str | None = None,
) -> dict[str, Any]:
    """Gera uma análise conjunta de vínculos, remunerações, indicadores e lacunas."""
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
        identifier_type, identifier_value = _format_employer_identifier(
            link.get("identificador_empregador") or link.get("cnpj") or link.get("codigo_empregador")
        )
        link_rows.append({
            **link,
            "tipo_identificador_empregador": identifier_type,
            "identificador_empregador_legivel": (
                f"{identifier_type}: {identifier_value}" if identifier_type and identifier_value else "Não informado"
            ),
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
            "decimo_terceiro": _is_thirteenth_salary(row),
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
        thirteenth_rows = [row for row in month_rows if _is_thirteenth_salary(row)]
        monthly_rows = [row for row in month_rows if not _is_thirteenth_salary(row)]
        # O 13º é mantido na tabela de lançamentos, mas não é somado ao salário
        # mensal para o planejamento de ajustes do art. 29 da EC 103/2019.
        included = [
            row for row in monthly_rows
            if not bool(row.get("salario_contribuicao_ausente"))
            and _centavos(row.get("valor_centavos")) not in (None, 0)
        ]
        missing_rows = [
            row for row in monthly_rows
            if bool(row.get("salario_contribuicao_ausente"))
            or _centavos(row.get("valor_centavos")) in (None, 0)
        ]
        invalid_rows = [
            row for row in monthly_rows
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
        plans: set[str] = set()
        indicators: set[str] = set()
        employers: set[str] = set()
        sequences: set[str] = set()
        for row in monthly_rows:
            indicators.update(_indicators(row))
        for row in included:
            link = links_by_id.get(str(row.get("vinculo_id"))) if row.get("vinculo_id") is not None else None
            if link is None and row.get("sequencia_cnis") is not None:
                matches = links_by_sequence.get(str(row.get("sequencia_cnis")), [])
                if len(matches) == 1:
                    link = matches[0]
            category = _category(row.get("categoria_contribuicao") or (link or {}).get("tipo_filiado"))
            if category:
                categories.add(category)
            plan = _category(row.get("plano_contribuicao"))
            if plan:
                plans.add(plan)
            employers.add(str((link or {}).get("empregador") or "Vínculo não associado"))
            if row.get("sequencia_cnis") is not None:
                sequences.add(str(row.get("sequencia_cnis")))

        if not monthly_rows and thirteenth_rows:
            status = "DECIMO_TERCEIRO_FORA_AJUSTE"
            gap = None
            rate = None
            estimated = None
            total = None
            paid_total = None
            explanation = (
                "O lançamento identificado é de 13º salário. Ele foi preservado na lista de remunerações, "
                "mas não compõe a base mensal deste planejamento de ajustes."
            )
        elif minimum is None:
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
            has_ci_provider = bool(categories & CATEGORIAS_CI_PRESTADOR_EMPRESA)
            if competence < "2019-11" and not has_ci_provider:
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
            "status_label": status_label,
            "situacao_legivel": status_label,
            "providencia_sugerida": next_step,
            "explicacao": explanation,
            "categorias": sorted(categories),
            "planos_contribuicao": sorted(plans),
            "indicadores_cnis": sorted(indicators),
            "quantidade_salarios_13_salario": len(thirteenth_rows),
            "decimo_terceiro_exclusivo": bool(thirteenth_rows and not monthly_rows),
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

    # Identifica meses sem qualquer lançamento associado a vínculos encerrados.
    # Isso é uma lacuna documental para revisão: não presume salário devido,
    # contribuição em atraso ou valor de complemento.
    sequence_counts: dict[str, int] = {}
    for link in links:
        sequence = link.get("sequencia_cnis")
        if sequence is not None:
            key = str(sequence)
            sequence_counts[key] = sequence_counts.get(key, 0) + 1

    reference_date: date | None = None
    try:
        if data_referencia:
            reference_date = date.fromisoformat(str(data_referencia))
    except (TypeError, ValueError):
        # Sem data-base válida, não estimar lacunas em vínculos ainda abertos.
        reference_date = None
    last_complete_month_end = (
        reference_date.replace(day=1) - timedelta(days=1)
        if reference_date is not None else None
    )

    missing_competence_rows: list[dict[str, Any]] = []
    for link in links:
        link_payload = _json_object(link.get("observacoes"))
        nature = _category(
            link.get("natureza_registro")
            or link_payload.get("natureza_registro")
            or link.get("categoria")
        )
        if nature in {"BENEFICIO", "AUXILIO", "APOSENTADORIA", "PENSAO"}:
            continue

        sequence = link.get("sequencia_cnis")
        link_id = link.get("id")
        sequence_is_unique = (
            sequence is not None and sequence_counts.get(str(sequence)) == 1
        )
        has_explicit_linked_salary = any(
            link_id is not None
            and salary.get("vinculo_id") is not None
            and str(salary.get("vinculo_id")) == str(link_id)
            for salary in salaries
        )
        # Uma sequência repetida sem IDs explícitos não permite distinguir
        # qual vínculo recebeu cada remuneração. Não criar falsos meses faltantes.
        can_associate = sequence_is_unique or has_explicit_linked_salary
        if not can_associate:
            continue

        try:
            start_date = date.fromisoformat(str(link.get("data_inicio") or ""))
            raw_end_date = link.get("data_fim")
            if raw_end_date:
                end_date = date.fromisoformat(str(raw_end_date))
                is_open_link = False
            else:
                # Para vínculo ativo, analisar apenas até o fim do último mês
                # completo anterior à data-base; a competência corrente pode
                # ainda não ter sido transmitida pelo empregador.
                if last_complete_month_end is None:
                    continue
                end_date = last_complete_month_end
                is_open_link = True
        except (TypeError, ValueError):
            continue
        if end_date < start_date:
            continue

        registered_competences: set[str] = set()
        for salary in salaries:
            salary_link_id = salary.get("vinculo_id")
            if salary_link_id is not None:
                associated = link_id is not None and str(salary_link_id) == str(link_id)
            else:
                associated = (
                    sequence is not None
                    and sequence_counts.get(str(sequence)) == 1
                    and salary.get("sequencia_cnis") is not None
                    and str(salary.get("sequencia_cnis")) == str(sequence)
                )
            if not associated:
                continue
            competence = str(salary.get("competencia") or "")
            if re.fullmatch(r"\d{4}-(?:0[1-9]|1[0-2])", competence):
                registered_competences.add(competence)

        cursor = date(start_date.year, start_date.month, 1)
        last_month = date(end_date.year, end_date.month, 1)
        while cursor <= last_month:
            competence = f"{cursor.year:04d}-{cursor.month:02d}"
            if competence not in registered_competences:
                employer = str(link.get("empregador") or "Empregador não identificado")
                if is_open_link:
                    status = "SEM_LANCAMENTO_NO_VINCULO_ATIVO"
                    explanation = (
                        f"Não foi encontrado lançamento de remuneração/contribuição no CNIS "
                        f"para o vínculo ativo de {employer}"
                        + (f" (sequência {sequence})" if sequence is not None else "")
                        + f" na competência {competence}. A análise de vínculo ativo foi limitada "
                        f"ao último mês completo ({last_complete_month_end.strftime('%m/%Y')}). "
                        "O lançamento pode estar pendente de envio ou atualização do CNIS. "
                        "É uma pendência documental: não presume trabalho sem pagamento, "
                        "contribuição em atraso ou valor de complemento."
                    )
                    analysis_origin = "LACUNA_DOCUMENTAL_VINCULO_ATIVO"
                else:
                    status = "SEM_LANCAMENTO_NO_VINCULO"
                    explanation = (
                        f"Não foi encontrado lançamento de remuneração/contribuição no CNIS "
                        f"para {employer}"
                        + (f" (sequência {sequence})" if sequence is not None else "")
                        + " nesta competência. É uma lacuna documental para conferência; "
                        "não significa, por si só, que houve trabalho sem pagamento ou que "
                        "seja devido complemento. Confira o extrato original e os demais "
                        "documentos antes de incluir qualquer valor."
                    )
                    analysis_origin = "LACUNA_DOCUMENTAL_NO_VINCULO"
                missing_competence_rows.append({
                    "competencia": competence,
                    "total_salario_centavos": None,
                    "total_contribuicao_centavos": None,
                    "salario_minimo_centavos": None,
                    "diferenca_base_centavos": None,
                    "aliquota_complementacao_percentual": None,
                    "complementacao_estimada_centavos": None,
                    "status": status,
                    "explicacao": explanation,
                    "categorias": [str(link.get("tipo_filiado") or "NÃO IDENTIFICADA")],
                    "empregadores": [employer],
                    "sequencias": [str(sequence)] if sequence is not None else [],
                    "vinculo_id": link_id,
                    "quantidade_registros": 0,
                    "quantidade_salarios_validos": 0,
                    "quantidade_salarios_sem_valor": 0,
                    "quantidade_registros_invalidos": 0,
                    "achados_impeditivos": [],
                    "origem_analise": analysis_origin,
                })

            if cursor.month == 12:
                cursor = date(cursor.year + 1, 1, 1)
            else:
                cursor = date(cursor.year, cursor.month + 1, 1)

    below_minimum_rows.extend(missing_competence_rows)
    below_minimum_rows.sort(
        key=lambda item: (str(item.get("competencia") or ""), str(item.get("status") or ""))
    )
    status_labels = {
        "BASE_OFICIAL_AUSENTE": "Salário mínimo oficial não cadastrado",
        "CONFERENCIA_OBRIGATORIA": "Conferência obrigatória",
        "SALARIO_NAO_IDENTIFICADO": "Salário não identificado",
        "ACIMA_DO_MINIMO": "Acima do mínimo",
        "NO_MINIMO": "No mínimo",
        "ESTIMATIVA_POR_CATEGORIA": "Complemento estimado — revisar",
        "CONFIRMAR_PLANO_CI": "Confirmar plano do contribuinte individual",
        "REGULARIZACAO_ESPECIFICA": "Regularização específica",
        "REVISAR_REGRA_ANTERIOR": "Revisar regra anterior à Reforma",
        "CONFIRMAR_CONCOMITANCIA": "Conferir vínculos concomitantes",
        "CONFIRMAR_CATEGORIA": "Confirmar categoria",
        "CATEGORIA_NAO_IDENTIFICADA": "Categoria não identificada",
        "SEM_LANCAMENTO_NO_VINCULO": "Sem lançamento no vínculo encerrado",
        "SEM_LANCAMENTO_NO_VINCULO_ATIVO": "Sem lançamento no vínculo ativo — conferir atualização",
        "DECIMO_TERCEIRO_FORA_AJUSTE": "13º salário — fora do ajuste mensal",
    }
    for item in below_minimum_rows:
        item["status_label"] = status_labels.get(
            str(item.get("status") or ""),
            str(item.get("status") or "Situação não classificada").replace("_", " ").title(),
        )

    adjustment_plan = planejar_ajustes_ec103(below_minimum_rows)

    indicator_rows = []
    for item in all_indicators:
        indicator_rows.append(item)

    return {
        "resumo": {
            "quantidade_vinculos": len(link_rows),
            "quantidade_competencias": len(rows_by_competence),
            "quantidade_lacunas_remuneracao": len(missing_competence_rows),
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
        "planejamento_ajustes_ec103": adjustment_plan,
        "achados": findings,
    }
