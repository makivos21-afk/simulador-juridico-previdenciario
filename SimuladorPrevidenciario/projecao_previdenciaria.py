"""Projeção previdenciária em cenários hipotéticos.

As contribuições futuras deste módulo existem somente em memória. Elas não são
gravadas no CNIS nem confundidas com recolhimentos efetivamente pagos. A RMI
produzida é estimativa em valores reais da data-base e não está homologada.
"""
from __future__ import annotations

import calendar
from datetime import date
from decimal import Decimal, InvalidOperation, ROUND_CEILING, ROUND_HALF_UP
from typing import Any

from motor_calculo import (
    Periodo, Salario, Segurado, avaliar_regras, dias_contribuicao,
    identificar_sobreposicoes_especial_graus,
)


MODALIDADES_SUPORTADAS = {
    "CONTRIBUINTE_INDIVIDUAL_20": {
        "titulo": "Contribuinte individual — plano normal (20%)",
        "aliquota": Decimal("20"),
        "base_minima_obrigatoria": False,
        "somente_aposentadoria_por_idade": False,
        "exige_declaracao": False,
    },
    "FACULTATIVO_20": {
        "titulo": "Facultativo — plano normal (20%)",
        "aliquota": Decimal("20"),
        "base_minima_obrigatoria": False,
        "somente_aposentadoria_por_idade": False,
        "exige_declaracao": False,
    },
    "CONTRIBUINTE_INDIVIDUAL_11": {
        "titulo": "Contribuinte individual por conta própria — plano simplificado (11%)",
        "aliquota": Decimal("11"),
        "base_minima_obrigatoria": True,
        "somente_aposentadoria_por_idade": True,
        "exige_declaracao": True,
    },
    "FACULTATIVO_11": {
        "titulo": "Facultativo — plano simplificado (11%)",
        "aliquota": Decimal("11"),
        "base_minima_obrigatoria": True,
        "somente_aposentadoria_por_idade": True,
        "exige_declaracao": True,
    },
    "FACULTATIVO_BAIXA_RENDA_5": {
        "titulo": "Facultativo de baixa renda — 5%",
        "aliquota": Decimal("5"),
        "base_minima_obrigatoria": True,
        "somente_aposentadoria_por_idade": True,
        "exige_declaracao": True,
    },
    "MEI_5": {
        "titulo": "Microempreendedor individual (MEI) — componente previdenciário de 5%",
        "aliquota": Decimal("5"),
        "base_minima_obrigatoria": True,
        "somente_aposentadoria_por_idade": True,
        "exige_declaracao": True,
    },
}
HORIZONTE_MAXIMO_ANOS = 50


def _decimal(value: Any, label: str) -> Decimal:
    raw = str(value if value is not None else "").strip().replace(",", ".")
    try:
        number = Decimal(raw)
    except (InvalidOperation, ValueError) as exc:
        raise ValueError(f"{label} deve ser numérico.") from exc
    if not number.is_finite():
        raise ValueError(f"{label} deve ser finito.")
    return number


def _mes_seguinte(value: date) -> date:
    if value.month == 12:
        return date(value.year + 1, 1, 1)
    return date(value.year, value.month + 1, 1)


def _fim_mes(value: date) -> date:
    return date(value.year, value.month, calendar.monthrange(value.year, value.month)[1])


def _competencia(value: date) -> str:
    return value.strftime("%Y-%m")


def _candidate(
    rule: Any,
    *,
    data_dib: str,
    meses_futuros: int,
    custo_futuro_centavos: int,
    salario_contribuicao_centavos: int,
    aliquota: Decimal,
) -> dict[str, Any]:
    rmi = int(rule.rmi_centavos) if rule.rmi_centavos is not None else None
    payback = None
    if rmi is not None and rmi > 0:
        payback = int(
            (Decimal(custo_futuro_centavos) / Decimal(rmi)).to_integral_value(
                rounding=ROUND_CEILING
            )
        )
    return {
        "regra": str(rule.regra),
        "data_dib_estimada": data_dib,
        "meses_contribuicoes_futuras": int(meses_futuros),
        "custo_contribuicoes_futuras_centavos": int(custo_futuro_centavos),
        "salario_contribuicao_inicial_centavos": int(salario_contribuicao_centavos),
        "aliquota_percentual": str(aliquota),
        "media_estimada_centavos": (
            int(rule.media_centavos) if rule.media_centavos is not None else None
        ),
        "coeficiente_estimado": (
            str(rule.coeficiente) if rule.coeficiente is not None else None
        ),
        "fator_previdenciario_estimado": (
            str(rule.fator_previdenciario)
            if rule.fator_previdenciario is not None else None
        ),
        "rmi_estimada_centavos_valores_atuais": rmi,
        "recuperacao_simples_meses_de_beneficio": payback,
        "tempo_dias": int(rule.tempo_dias),
        "idade_anos": int(rule.idade_anos),
        "pontos": str(rule.pontos),
        "observacoes_regra": list(rule.observacoes or []),
    }


def simular_projecao(
    *,
    nascimento: str,
    sexo: str,
    primeira_filiacao_confirmada: str | None,
    periodos_historicos: list[dict[str, Any]],
    salarios_historicos: list[dict[str, Any]],
    fatores_correcao_atuais: dict[str, Decimal],
    salario_minimo_historico: dict[str, int],
    teto_historico: dict[str, int],
    data_referencia: str,
    salario_contribuicao_centavos: int,
    crescimento_real_anual_percentual: Decimal | str | int = 0,
    horizonte_anos: int = 40,
    modalidade: str = "FACULTATIVO_20",
    regras_anuais: dict[int, dict[str, Any]] | None = None,
    declaracao_enquadramento: bool = False,
    carencia_tem_pendencias: bool = False,
    tempo_tem_pendencias_documentais: bool = False,
) -> dict[str, Any]:
    """Projeta regras urbanas comuns mês a mês, sem persistir contribuições futuras.

    A média histórica é atualizada até a data-base disponível. Contribuições
    futuras são expressas em reais de hoje e recebem fator 1, mantendo constante
    seu poder de compra. Salário mínimo e teto futuros também ficam constantes
    em termos reais: é uma hipótese de planejamento, não previsão de inflação.
    """
    if modalidade not in MODALIDADES_SUPORTADAS:
        raise ValueError("Modalidade de projeção não suportada nesta versão.")
    if sexo not in {"M", "F"}:
        raise ValueError("Sexo deve ser M ou F para a projeção.")
    try:
        reference = date.fromisoformat(str(data_referencia))
    except (TypeError, ValueError) as exc:
        raise ValueError("Data de referência inválida. Use AAAA-MM-DD.") from exc
    if reference.isoformat() != str(data_referencia):
        raise ValueError("Data de referência inválida. Use AAAA-MM-DD.")
    if isinstance(horizonte_anos, bool) or not isinstance(horizonte_anos, int):
        raise ValueError("Horizonte deve ser um número inteiro de anos.")
    if not 1 <= horizonte_anos <= HORIZONTE_MAXIMO_ANOS:
        raise ValueError(f"Horizonte deve ficar entre 1 e {HORIZONTE_MAXIMO_ANOS} anos.")
    if isinstance(salario_contribuicao_centavos, bool) or not isinstance(salario_contribuicao_centavos, int):
        raise ValueError("Salário de contribuição deve ser informado em centavos inteiros.")
    if salario_contribuicao_centavos <= 0:
        raise ValueError("Salário de contribuição deve ser positivo.")
    growth = _decimal(crescimento_real_anual_percentual, "Crescimento real anual")
    if growth < Decimal("-5") or growth > Decimal("10"):
        raise ValueError("Crescimento real anual deve ficar entre -5% e 10%.")

    if not isinstance(carencia_tem_pendencias, bool):
        raise ValueError("O indicador de pendências de carência deve ser booleano.")
    if not isinstance(tempo_tem_pendencias_documentais, bool):
        raise ValueError("O indicador de pendências documentais de tempo deve ser booleano.")

    modality = MODALIDADES_SUPORTADAS[modalidade]
    aliquota = modality["aliquota"]
    if modality["exige_declaracao"] and declaracao_enquadramento is not True:
        raise ValueError(
            "Para simular a alíquota reduzida, confirme expressamente o enquadramento "
            "legal na modalidade selecionada. A declaração não substitui a validação do INSS."
        )
    reference_competence = _competencia(reference)
    minimum_current = salario_minimo_historico.get(reference_competence)
    ceiling_current = teto_historico.get(reference_competence)
    if minimum_current is None or ceiling_current is None:
        raise ValueError(
            f"Faltam salário mínimo e/ou teto oficiais na competência {reference_competence}; "
            "a projeção financeira foi interrompida."
        )
    minimum_current = int(minimum_current)
    ceiling_current = int(ceiling_current)
    if minimum_current <= 0 or ceiling_current < minimum_current:
        raise ValueError("Salário mínimo ou teto atual estão inconsistentes.")

    if modality["base_minima_obrigatoria"]:
        if int(salario_contribuicao_centavos) != minimum_current:
            raise ValueError(
                f"A modalidade {modality['titulo']} utiliza exclusivamente "
                f"o salário mínimo da data-base ({minimum_current} centavos)."
            )
        initial_salary = minimum_current
    else:
        initial_salary = max(minimum_current, min(int(salario_contribuicao_centavos), ceiling_current))
    salary_capped = initial_salary != int(salario_contribuicao_centavos)
    periods = [
        Periodo(
            str(item["inicio"]), item.get("fim"),
            str(item.get("categoria") or "COMUM"),
            item.get("especial_grau"), bool(item.get("contar", True)),
            str(item.get("observacao") or ""),
            bool(item.get("especial_conversao_confirmada", False)),
        )
        for item in periodos_historicos
    ]

    # Diferença de tempo histórico para auditoria da conversão selecionada.
    tempo_historico_sem_conversao_dias = dias_contribuicao(periods, reference.isoformat())
    tempo_historico_com_conversao_dias = dias_contribuicao(
        periods, reference.isoformat(), converter_especial=True, sexo=sexo
    )
    sobreposicoes_especial_graus_pendentes = identificar_sobreposicoes_especial_graus(
        periods, reference.isoformat()
    )
    vinculos_especiais_convertidos = sum(
        1 for item in periodos_historicos
        if str(item.get("categoria") or "").upper() == "ESPECIAL"
        and bool(item.get("especial_conversao_confirmada"))
        and item.get("especial_grau") in {15, 20, 25, "15", "20", "25"}
    )
    salaries = [
        Salario(
            competencia=str(item["competencia"]),
            valor_centavos=int(item["valor_centavos"]),
            indice_correcao=fatores_correcao_atuais.get(str(item["competencia"])),
            descartar=bool(item.get("descartar", False)),
            valido=bool(item.get("valido", True)),
            observacao="Base documental atual",
            # Snapshots legados não traziam a categoria. Não usar o fallback
            # de compatibilidade do motor puro: fotografia antiga sem categoria
            # deve permanecer pendente de revisão profissional.
            tipo_filiado=item.get("tipo_filiado") or "NAO_IDENTIFICADA",
            inicio_vinculo=item.get("inicio_vinculo"),
            carencia_confirmada=bool(item.get("carencia_confirmada", False)),
        )
        for item in salarios_historicos
    ]
    minimums = {str(k): int(v) for k, v in salario_minimo_historico.items()}
    ceilings = {str(k): int(v) for k, v in teto_historico.items()}
    first_affiliation = (
        date.fromisoformat(primeira_filiacao_confirmada).isoformat()
        if primeira_filiacao_confirmada else None
    )
    insured = Segurado(str(nascimento), sexo, first_affiliation)
    annual = regras_anuais or {}
    base_salary_months = len(salaries)
    factor_missing = sorted({
        item.competencia for item in salaries
        if item.valido and not item.descartar
        and item.competencia >= "1994-07"
        and item.indice_correcao is None
    })
    if factor_missing:
        # A memória continua útil para elegibilidade, mas não apresenta RMI estimada.
        pass

    def regra_permitida_na_modalidade(rule: Any) -> bool:
        if not modality["somente_aposentadoria_por_idade"]:
            return True
        # Planos de 5%/11% não geram direito às aposentadorias por tempo,
        # às transições de pontos/pedágios nem à CTC sem complementação.
        # Somente regras cujo fundamento é aposentadoria por idade entram.
        return "aposentadoria por idade" in str(rule.regra).casefold()

    candidates_by_rule: dict[str, list[dict[str, Any]]] = {}
    current_rules = avaliar_regras(
        insured,
        periods,
        salaries,
        reference.isoformat(),
        minimums,
        regra_anual=annual.get(reference.year),
        teto_por_competencia=ceilings,
        pbc_media_habilitada=True,
        piso_beneficio_centavos=minimum_current,
        teto_beneficio_centavos=ceiling_current,
        converter_especial=True,
        carencia_tem_pendencias=carencia_tem_pendencias,
        tempo_tem_pendencias_documentais=tempo_tem_pendencias_documentais,
    )
    for rule in current_rules:
        if rule.elegivel and regra_permitida_na_modalidade(rule):
            candidates_by_rule.setdefault(rule.regra, []).append(
                _candidate(
                    rule,
                    data_dib=reference.isoformat(),
                    meses_futuros=0,
                    custo_futuro_centavos=0,
                    salario_contribuicao_centavos=initial_salary,
                    aliquota=aliquota,
                )
            )

    contribution_start = _mes_seguinte(reference)
    total_cost = 0
    total_months = 0
    generated_competencies: list[str] = []
    for offset in range(1, horizonte_anos * 12 + 1):
        year_steps = (offset - 1) // 12
        growth_factor = (Decimal(1) + growth / Decimal(100)) ** year_steps
        proposed = int(
            (Decimal(initial_salary) * growth_factor).quantize(
                Decimal("1"), rounding=ROUND_HALF_UP
            )
        )
        # Os planos de 5% e 11% só admitem salário mínimo. Crescimento real
        # não pode elevar a base acima do mínimo nesses recolhimentos.
        projected_salary = (
            minimum_current
            if modality["base_minima_obrigatoria"]
            else max(minimum_current, min(proposed, ceiling_current))
        )
        # O cálculo do mês é feito por deslocamento inteiro, sem aproximações de 30 dias.
        absolute = contribution_start.year * 12 + contribution_start.month - 1 + offset - 1
        project_year, project_month_zero = divmod(absolute, 12)
        project_month = date(project_year, project_month_zero + 1, 1)
        competence = _competencia(project_month)
        month_end = _fim_mes(project_month)
        dib = _mes_seguinte(project_month)
        contribution = int(
            (Decimal(projected_salary) * aliquota / Decimal(100)).quantize(
                Decimal("1"), rounding=ROUND_HALF_UP
            )
        )
        total_cost += contribution
        total_months += 1
        generated_competencies.append(competence)
        periods.append(
            Periodo(
                project_month.isoformat(),
                month_end.isoformat(),
                "COMUM",
                None,
                True,
                "HIPOTESE_CONTRIBUICAO_FUTURA_NAO_PAGA",
            )
        )
        salaries.append(
            Salario(
                competence,
                projected_salary,
                Decimal(1),
                False,
                True,
                "HIPOTESE_CONTRIBUICAO_FUTURA_NAO_PAGA — condicionada a pagamento tempestivo",
                tipo_filiado=(
                    "FACULTATIVO" if modalidade.startswith("FACULTATIVO")
                    else "CONTRIBUINTE_INDIVIDUAL"
                ),
                carencia_confirmada=True,
            )
        )
        minimums[competence] = minimum_current
        ceilings[competence] = ceiling_current
        annual_rule = annual.get(dib.year)
        rules = avaliar_regras(
            insured,
            periods,
            salaries,
            dib.isoformat(),
            minimums,
            regra_anual=annual_rule,
            teto_por_competencia=ceilings,
            pbc_media_habilitada=True,
            piso_beneficio_centavos=minimum_current,
            teto_beneficio_centavos=ceiling_current,
            converter_especial=True,
            tempo_tem_pendencias_documentais=tempo_tem_pendencias_documentais,
            # A projeção futura é um cenário condicional: usa apenas a carência
            # comprovada na base e acrescenta competências futuras hipotéticas
            # com pagamento tempestivo. As pendências históricas permanecem
            # expostas no resultado e impedem tratar a data como definitiva.
            carencia_tem_pendencias=False,
        )
        for rule in rules:
            if not rule.elegivel or not regra_permitida_na_modalidade(rule):
                continue
            candidates_by_rule.setdefault(rule.regra, []).append(
                _candidate(
                    rule,
                    data_dib=dib.isoformat(),
                    meses_futuros=total_months,
                    custo_futuro_centavos=total_cost,
                    salario_contribuicao_centavos=projected_salary,
                    aliquota=aliquota,
                )
            )

    alternatives: list[dict[str, Any]] = []
    for rule_name, candidates in candidates_by_rule.items():
        earliest = min(candidates, key=lambda item: (item["data_dib_estimada"], item["meses_contribuicoes_futuras"]))
        early = dict(earliest)
        early["tipo_alternativa"] = "PRIMEIRA_DATA"
        early["id_alternativa"] = rule_name + "|PRIMEIRA_DATA"
        alternatives.append(early)

        with_rmi = [item for item in candidates if item["rmi_estimada_centavos_valores_atuais"] is not None]
        if with_rmi:
            highest = max(
                with_rmi,
                key=lambda item: (
                    item["rmi_estimada_centavos_valores_atuais"],
                    -item["meses_contribuicoes_futuras"],
                ),
            )
            if (
                highest["data_dib_estimada"] != earliest["data_dib_estimada"]
                or highest["rmi_estimada_centavos_valores_atuais"]
                != earliest["rmi_estimada_centavos_valores_atuais"]
            ):
                later = dict(highest)
                later["tipo_alternativa"] = "MAIOR_RMI_NO_HORIZONTE"
                later["id_alternativa"] = rule_name + "|MAIOR_RMI"
                alternatives.append(later)

    alternatives.sort(
        key=lambda item: (
            item["data_dib_estimada"],
            item["rmi_estimada_centavos_valores_atuais"] is None,
            -(item["rmi_estimada_centavos_valores_atuais"] or 0),
        )
    )
    fastest = min(alternatives, key=lambda item: item["data_dib_estimada"]) if alternatives else None
    highest_rmi = max(
        (item for item in alternatives if item["rmi_estimada_centavos_valores_atuais"] is not None),
        key=lambda item: item["rmi_estimada_centavos_valores_atuais"],
        default=None,
    )
    shortest_payback = min(
        (
            item for item in alternatives
            if item["recuperacao_simples_meses_de_beneficio"] is not None
        ),
        key=lambda item: item["recuperacao_simples_meses_de_beneficio"],
        default=None,
    )

    warnings: list[str] = []
    if salary_capped:
        warnings.append(
            "O salário projetado foi limitado ao teto RGPS da data-base; a base usada está expressa em valores reais atuais."
        )
    if modality["base_minima_obrigatoria"] and growth != 0:
        warnings.append(
            "O crescimento real informado não altera a base de contribuição desta modalidade, "
            "pois os planos de 5% e 11% usam exclusivamente o salário mínimo."
        )
    if modality["somente_aposentadoria_por_idade"]:
        warnings.append(
            "Modalidade reduzida: a projeção foi limitada às regras de aposentadoria por idade. "
            "Não foram consideradas aposentadorias por tempo de contribuição, transições por pontos/pedágio "
            "ou emissão de CTC sem a complementação legal dos recolhimentos."
        )
    if modalidade == "MEI_5":
        warnings.append(
            "O custo estimado inclui somente a parcela previdenciária de 5% do salário mínimo. "
            "Não inclui ICMS/ISS fixos nem outras obrigações do DAS-MEI."
        )
    if modalidade == "FACULTATIVO_BAIXA_RENDA_5":
        warnings.append(
            "A validade do facultativo baixa renda depende da ausência de renda própria e atividade remunerada, "
            "dedicação exclusiva ao trabalho doméstico na própria residência, CadÚnico atualizado e renda familiar "
            "nos limites legais. O sistema não consulta nem valida o CadÚnico."
        )
    if sobreposicoes_especial_graus_pendentes:
        warnings.append(
            "Conversão especial pendente: trechos concomitantes com graus diferentes "
            "foram contados uma única vez sem multiplicador automático."
        )
    if factor_missing:
        warnings.append(
            "RMI estimada bloqueada por falta de fator oficial MPS, na referência "
            + reference_competence + ", para: " + ", ".join(factor_missing[:10])
            + ("…" if len(factor_missing) > 10 else ".")
        )
    if not first_affiliation:
        warnings.append(
            "Primeira filiação não confirmada. As regras que dependem de filiação antes/depois da EC 103/2019 permanecem conservadoras."
        )
    if tempo_tem_pendencias_documentais:
        warnings.append(
            "Tempo histórico pendente de conferência documental: vínculos ou períodos "
            "não revisados/bloqueados não foram somados; as datas projetadas permanecem "
            "condicionais à conclusão da revisão."
        )
    if carencia_tem_pendencias:
        warnings.append(
            "Carência pendente de conferência documental: existem competências ou salários do CNIS não revisados/bloqueados. "
            "A projeção não usa a ausência desses registros como negativa definitiva e pode manter regras sem data de elegibilidade até a revisão."
        )
    missing_annual = sorted({
        int(item["data_dib_estimada"][:4])
        for item in alternatives
        if int(item["data_dib_estimada"][:4]) not in annual
    })
    if missing_annual:
        warnings.append(
            "Não há tabela anual oficial cadastrada para todos os anos projetados ("
            + ", ".join(str(year) for year in missing_annual)
            + "). Para esses anos, o motor usa a progressão matemática da EC 103/2019; confira o cadastro normativo."
        )
    if not alternatives:
        warnings.append(
            "Nenhuma regra urbana geral foi identificada no horizonte informado. A projeção não inclui aposentadoria especial, rural, professor ou PcD."
        )

    fundamentos_modalidade: list[str] = []
    if modalidade in {"CONTRIBUINTE_INDIVIDUAL_11", "FACULTATIVO_11"}:
        fundamentos_modalidade = [
            "Lei 8.212/1991, art. 21, § 2º, I — alíquota de 11% no plano simplificado.",
            "INSS — Plano Simplificado: https://www.gov.br/inss/pt-br/direitos-e-deveres/inscricao-e-contribuicao/plano-simplificado",
            "INSS — Contribuição dos segurados facultativo e contribuinte individual: https://www.gov.br/inss/pt-br/direitos-e-deveres/inscricao-e-contribuicao/contribuicao-dos-segurados-facultativo-e-contribuinte-individual",
        ]
    elif modalidade in {"FACULTATIVO_BAIXA_RENDA_5", "MEI_5"}:
        fundamentos_modalidade = [
            "Lei 8.212/1991, art. 21, § 2º, II — alíquota de 5% para MEI e facultativo de baixa renda.",
            "INSS — Tabela de contribuição mensal: https://www.gov.br/inss/pt-br/direitos-e-deveres/inscricao-e-contribuicao/tabela-de-contribuicao-mensal/",
        ]
        if modalidade == "FACULTATIVO_BAIXA_RENDA_5":
            fundamentos_modalidade.append(
                "INSS — Facultativo de baixa renda: https://www.gov.br/inss/pt-br/saiba-mais/seus-direitos-e-deveres/categorias-de-segurados/facultativo-de-baixa-renda-dono-de-casa"
            )

    return {
        "data_referencia": reference.isoformat(),
        "data_inicio_contribuicao_projetada": contribution_start.isoformat(),
        "data_fim_projecao": _mes_seguinte(date(
            contribution_start.year + ((horizonte_anos * 12 - 1 + contribution_start.month - 1) // 12),
            ((contribution_start.month - 1 + horizonte_anos * 12 - 1) % 12) + 1,
            1,
        )).isoformat(),
        "modalidade": modalidade,
        "modalidade_titulo": modality["titulo"],
        "aliquota_percentual": str(aliquota),
        "declaracao_enquadramento_confirmada": bool(declaracao_enquadramento),
        "regras_limitadas_a_aposentadoria_por_idade": bool(modality["somente_aposentadoria_por_idade"]),
        "carencia_tem_pendencias": bool(carencia_tem_pendencias),
        "tempo_tem_pendencias_documentais": bool(tempo_tem_pendencias_documentais),
        "fundamentos_modalidade": fundamentos_modalidade,
        "salario_contribuicao_inicial_centavos": initial_salary,
        "crescimento_real_anual_percentual": str(growth),
        "horizonte_anos": horizonte_anos,
        "competencias_historicas_utilizadas": base_salary_months,
        "tempo_historico_sem_conversao_especial_dias": tempo_historico_sem_conversao_dias,
        "tempo_historico_com_conversao_especial_dias": tempo_historico_com_conversao_dias,
        "sobreposicoes_especial_graus_pendentes": sobreposicoes_especial_graus_pendentes,
        "dias_acrescidos_conversao_especial_historica": tempo_historico_com_conversao_dias - tempo_historico_sem_conversao_dias,
        "vinculos_especiais_com_conversao_confirmada": vinculos_especiais_convertidos,
        "competencias_futuras_simuladas": total_months,
        "custo_total_contribuicoes_futuras_centavos_no_horizonte": int(total_cost),
        "alternativas": alternatives,
        "mais_rapida": fastest,
        "maior_rmi": highest_rmi,
        "menor_recuperacao_simples": shortest_payback,
        "premissas": [
            "Somente vínculos e remunerações que a prévia automática atual já aceitou foram usados como histórico. Registros pendentes, bloqueados ou sem valor legível não foram promovidos.",
            "As contribuições futuras são hipóteses não pagas, simuladas apenas em memória. Não são gravadas no CNIS, no histórico de contribuições ou no banco do cliente.",
            (
                "A projeção usa a modalidade selecionada. As modalidades de 5% e 11% ficam restritas às regras de aposentadoria por idade; "
                "o uso para aposentadoria por tempo de contribuição ou CTC depende de complementação legal não simulada como direito adquirido."
                if modality["somente_aposentadoria_por_idade"]
                else "A projeção considera o plano normal de 20% do contribuinte individual ou facultativo."
            ),
            *(
                ["A contribuição de 5% do facultativo baixa renda exige ausência de renda própria e atividade remunerada, dedicação exclusiva ao trabalho doméstico na própria residência, renda familiar de até 2 salários mínimos e CadÚnico atualizado nos últimos 2 anos."]
                if modalidade == "FACULTATIVO_BAIXA_RENDA_5"
                else ["O plano simplificado de 11% exige contribuinte individual que trabalhe por conta própria sem relação de trabalho com empresa/equiparada, ou segurado facultativo sem atividade remunerada."]
                if modalidade in {"CONTRIBUINTE_INDIVIDUAL_11", "FACULTATIVO_11"}
                else ["A modalidade MEI de 5% pressupõe enquadramento e inscrição ativos como microempreendedor individual."]
                if modalidade == "MEI_5"
                else []
            ),
            "O salário de contribuição projetado é mantido em reais de hoje e pode receber crescimento real anual informado. A inflação nominal futura não é prevista.",
            "Salário mínimo e teto futuros são mantidos constantes em poder de compra, usando os valores oficiais da data-base.",
            "A DIB estimada é o primeiro dia do mês seguinte à última competência projetada; não é um requerimento protocolado.",
            "A RMI estimada, quando disponível, é expressa em reais de hoje e depende de fatores MPS, salários mínimos, tetos e validação das competências históricas.",
            "A recuperação simples divide o custo apenas das contribuições futuras simuladas pelo valor mensal bruto estimado do benefício. Não inclui contribuições históricas, inflação, juros, valor do dinheiro no tempo, tributos, expectativa de vida nem reajustes futuros.",
            "A conversão de períodos especiais em tempo comum entra somente quando a opção correspondente está confirmada no histórico; isso não reconhece atividade especial nem habilita aposentadoria especial, rural, professor, PcD ou incapacidade.",
            "A conversão histórica usa os fatores do art. 70, § 5º, do Decreto 3.048/1999 e somente o trabalho até 13/11/2019, inclusive. A conversão não aumenta carência: ela permanece baseada nas competências efetivamente válidas.",
            "A RMI do sistema permanece sem homologação jurídica, matemática e operacional; esta tela é uma estimativa para planejamento e não uma garantia de concessão.",
        ],
        "avisos": warnings,
        "contribuicoes_futuras_persistidas": False,
        "rmi_homologada": False,
    }


def projetar_aposentadoria_cliente(
    database: Any,
    client_id: int,
    *,
    salario_contribuicao_centavos: int,
    crescimento_real_anual_percentual: Decimal | str | int = 0,
    horizonte_anos: int = 40,
    modalidade: str = "FACULTATIVO_20",
    data_referencia: str | None = None,
    declaracao_enquadramento: bool = False,
) -> dict[str, Any]:
    """Obtém a base documental atual do cliente e executa uma projeção em memória."""
    from integracao_calculos import analisar_cliente

    reference = data_referencia or date.today().isoformat()
    analysis = analisar_cliente(
        database,
        int(client_id),
        data_referencia=reference,
        modo_automatico=True,
        incluir_base_projecao=True,
    )
    base = analysis.get("base_projecao") or {}
    with database.connection() as conn:
        factor_rows = conn.execute(
            """SELECT competencia, fator_correcao
               FROM fatores_correcao_salarios WHERE data_referencia=?""",
            (date.fromisoformat(reference).strftime("%Y-%m"),),
        ).fetchall()
        minimum_rows = conn.execute(
            "SELECT competencia, valor_centavos FROM salario_minimo"
        ).fetchall()
        ceiling_rows = conn.execute(
            "SELECT competencia, valor_centavos FROM teto_rgps"
        ).fetchall()
    factors = {
        str(row["competencia"]): Decimal(str(row["fator_correcao"]))
        for row in factor_rows
    }
    minimums = {
        str(row["competencia"]): int(row["valor_centavos"])
        for row in minimum_rows
    }
    ceilings = {
        str(row["competencia"]): int(row["valor_centavos"])
        for row in ceiling_rows
    }
    max_year = date.fromisoformat(reference).year + int(horizonte_anos) + 2
    annual_rules: dict[int, dict[str, Any]] = {}
    for year in range(date.fromisoformat(reference).year, max_year + 1):
        item = database.get_transition_rule(year, str(base.get("sexo") or ""))
        if item:
            annual_rules[year] = item
    result = simular_projecao(
        nascimento=str(base.get("nascimento") or ""),
        sexo=str(base.get("sexo") or ""),
        primeira_filiacao_confirmada=base.get("primeira_filiacao_confirmada"),
        periodos_historicos=base.get("periodos") or [],
        salarios_historicos=base.get("salarios") or [],
        fatores_correcao_atuais=factors,
        salario_minimo_historico=minimums,
        teto_historico=ceilings,
        data_referencia=reference,
        salario_contribuicao_centavos=int(salario_contribuicao_centavos),
        crescimento_real_anual_percentual=crescimento_real_anual_percentual,
        horizonte_anos=horizonte_anos,
        modalidade=modalidade,
        regras_anuais=annual_rules,
        declaracao_enquadramento=declaracao_enquadramento,
        carencia_tem_pendencias=bool(
            base.get("carencia_tem_pendencias")
            or analysis.get("carencia_tem_pendencias")
            or analysis.get("competencias_pendentes_revisao")
            or analysis.get("competencias_sem_salario_identificado")
            or analysis.get("remuneracoes_cnis_bloqueadas")
        ),
        tempo_tem_pendencias_documentais=bool(
            base.get("tempo_tem_pendencias_documentais")
            or analysis.get("tempo_tem_pendencias_documentais")
        ),
    )
    result["cliente_id"] = int(client_id)
    result["modo_historico"] = analysis.get("modo_analise")
    result["vinculos_cnis_bloqueados"] = analysis.get("vinculos_cnis_bloqueados", 0)
    result["remuneracoes_cnis_bloqueadas"] = analysis.get("remuneracoes_cnis_bloqueadas", 0)
    return result
