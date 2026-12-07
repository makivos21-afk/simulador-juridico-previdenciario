"""Motor isolado de aposentadoria especial do RGPS.

O módulo só computa períodos cuja especialidade foi expressamente confirmada
por revisão profissional. Metadados de PPP/LTCAT, por si sós, não reconhecem
atividade especial. Não calcula RMI.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from typing import Any, Iterable

from motor_calculo import DIAS_POR_ANO_RGPS

DATA_ENTRADA_EC103 = date(2019, 11, 13)
DATA_CORTE_DIREITO_ADQUIRIDO = date(2019, 11, 12)
DIAS_POR_ANO = DIAS_POR_ANO_RGPS
CARÊNCIA_ESPECIAL = 180
ADI_6309_ANDAMENTO_VERIFICADO_EM = "2026-12-07"
ADI_6309_EMBARGOS_SESSAO_INICIO = "2026-12-18"
ADI_6309_EMBARGOS_SESSAO_FIM = "2027-02-05"
ADI_6309_FONTE_OFICIAL = (
    "https://portal.stf.jus.br/processos/listarProcessos.asp?classe=ADI&numeroProcesso=6309"
)
DATA_LIMITE_ART142 = date(1991, 7, 24)
TABELA_CARENCIA_ART142 = {
    1991: 60, 1992: 60, 1993: 66, 1994: 72, 1995: 78,
    1996: 90, 1997: 96, 1998: 102, 1999: 108, 2000: 114,
    2001: 120, 2002: 126, 2003: 132, 2004: 138, 2005: 144,
    2006: 150, 2007: 156, 2008: 162, 2009: 168, 2010: 174,
    2011: 180,
}
PONTOS_TRANSICAO = {15: 66, 20: 76, 25: 86}

# Art. 66, § 2º, do Decreto 3.048/1999: conversão entre graus especiais.
FATORES_ENTRE_GRAUS: dict[int, dict[int, Decimal]] = {
    15: {15: Decimal("1.00"), 20: Decimal("1.33"), 25: Decimal("1.67")},
    20: {15: Decimal("0.75"), 20: Decimal("1.00"), 25: Decimal("1.25")},
    25: {15: Decimal("0.60"), 20: Decimal("0.80"), 25: Decimal("1.00")},
}


@dataclass(frozen=True)
class PeriodoEspecial:
    inicio: str
    fim: str | None
    grau: int
    reconhecido: bool = False
    origem: str = ""


def _parse_data(value: str, campo: str) -> date:
    if not isinstance(value, str):
        raise ValueError(f"{campo}: informe uma data no formato AAAA-MM-DD.")
    try:
        parsed = date.fromisoformat(value)
    except ValueError as exc:
        raise ValueError(f"{campo}: informe uma data válida no formato AAAA-MM-DD.") from exc
    if parsed.isoformat() != value:
        raise ValueError(f"{campo}: informe uma data no formato AAAA-MM-DD.")
    return parsed


def _inteiro_nao_negativo(value: Any, campo: str) -> int:
    """Valida contagens inteiras sem truncar frações nem aceitar booleanos."""
    if isinstance(value, bool) or value is None:
        raise ValueError(f"{campo} deve ser um inteiro não negativo.")
    try:
        parsed = Decimal(str(value).strip())
    except (InvalidOperation, TypeError, ValueError) as exc:
        raise ValueError(f"{campo} deve ser um inteiro não negativo.") from exc
    if not parsed.is_finite() or parsed < 0 or parsed != parsed.to_integral_value():
        raise ValueError(f"{campo} deve ser um inteiro não negativo.")
    return int(parsed)


def _validar_grau_especial(value: Any) -> int:
    if isinstance(value, bool) or value is None:
        raise ValueError("Grau de atividade especial deve ser 15, 20 ou 25 anos.")
    try:
        parsed = Decimal(str(value).strip())
    except (InvalidOperation, TypeError, ValueError) as exc:
        raise ValueError("Grau de atividade especial deve ser 15, 20 ou 25 anos.") from exc
    if not parsed.is_finite() or parsed not in {
        Decimal("15"), Decimal("20"), Decimal("25")
    }:
        raise ValueError("Grau de atividade especial deve ser 15, 20 ou 25 anos.")
    return int(parsed)


def _coagir_periodo(item: PeriodoEspecial | dict[str, Any]) -> PeriodoEspecial:
    if isinstance(item, PeriodoEspecial):
        period = PeriodoEspecial(
            inicio=item.inicio,
            fim=item.fim,
            grau=_validar_grau_especial(item.grau),
            reconhecido=item.reconhecido,
            origem=item.origem,
        )
    elif isinstance(item, dict):
        raw_grade = item.get("grau")
        if raw_grade is None:
            raw_grade = item.get("especial_grau")
        period = PeriodoEspecial(
            inicio=str(item.get("inicio") or item.get("data_inicio") or ""),
            fim=(
                str(item.get("fim") or item.get("data_fim"))
                if item.get("fim") or item.get("data_fim")
                else None
            ),
            grau=_validar_grau_especial(raw_grade),
            reconhecido=item.get("reconhecido") is True,
            origem=str(item.get("origem") or ""),
        )
    else:
        raise TypeError("Cada período especial deve ser PeriodoEspecial ou dicionário.")
    _parse_data(period.inicio, "Início do período especial")
    if period.fim:
        _parse_data(period.fim, "Fim do período especial")
    _validar_grau_especial(period.grau)
    if period.fim and period.fim < period.inicio:
        raise ValueError("O fim do período especial não pode anteceder o início.")
    if not isinstance(period.reconhecido, bool):
        raise ValueError("A confirmação de atividade especial deve ser booleana.")
    return period


def _intervalos_reconhecidos(
    periodos: Iterable[PeriodoEspecial | dict[str, Any]],
    data_base: date,
) -> tuple[list[tuple[date, date, int]], int]:
    spans: list[tuple[date, date, int]] = []
    pendentes = 0
    for raw in periodos:
        item = _coagir_periodo(raw)
        start = _parse_data(item.inicio, "Início do período especial")
        end = _parse_data(item.fim, "Fim do período especial") if item.fim else data_base
        if start > data_base:
            continue
        end = min(end, data_base)
        if end < start:
            continue
        days = (end - start).days + 1
        if not item.reconhecido:
            pendentes += days
            continue
        spans.append((start, end, item.grau))
    return spans, pendentes


def _unir_intervalos(intervalos: list[tuple[date, date]]) -> list[tuple[date, date]]:
    if not intervalos:
        return []
    ordered = sorted(intervalos)
    merged: list[list[date]] = []
    for start, end in ordered:
        if not merged or start > merged[-1][1]:
            merged.append([start, end])
        elif end > merged[-1][1]:
            merged[-1][1] = end
    return [(start, end) for start, end in merged]


def _dias(intervalos: list[tuple[date, date]]) -> int:
    return sum((end - start).days + 1 for start, end in _unir_intervalos(intervalos))


def _sobreposicao_graus_distintos(
    spans: list[tuple[date, date, int]],
) -> bool:
    for index, (start, end, grade) in enumerate(spans):
        for other_start, other_end, other_grade in spans[index + 1 :]:
            if grade != other_grade and max(start, other_start) <= min(end, other_end):
                return True
    return False


def _apurar_tempo_especial(
    periodos: Iterable[PeriodoEspecial | dict[str, Any]],
    data_base: date,
) -> dict[str, Any]:
    spans, pendentes = _intervalos_reconhecidos(periodos, data_base)
    if not spans:
        return {
            "status": "PENDENTE_REVISAO_ESPECIAL" if pendentes else "SEM_PERIODO_ESPECIAL_RECONHECIDO",
            "dias_brutos": 0,
            "dias_equivalentes": 0,
            "grau_preponderante": None,
            "grau_enquadramento": None,
            "metodo_apuracao": "PENDENTE_REVISAO" if pendentes else None,
            "graus_individuais_qualificados": [],
            "dias_por_grau": {"15": 0, "20": 0, "25": 0},
            "dias_pendentes_revisao": pendentes,
            "fatores_aplicados": {},
        }

    if _sobreposicao_graus_distintos(spans):
        return {
            "status": "PENDENTE_SOBREPOSICAO_GRAUS_DIFERENTES",
            "dias_brutos": None,
            "dias_equivalentes": None,
            "grau_preponderante": None,
            "grau_enquadramento": None,
            "metodo_apuracao": "PENDENTE_SOBREPOSICAO",
            "graus_individuais_qualificados": [],
            "dias_por_grau": None,
            "dias_pendentes_revisao": pendentes,
            "fatores_aplicados": {},
            "avisos": [
                "Há períodos reconhecidos sobrepostos com graus especiais diferentes. "
                "A soma foi bloqueada para evitar contagem dupla ou escolha automática do grau."
            ],
        }

    days_by_grade = {
        grade: _dias([(start, end) for start, end, item_grade in spans if item_grade == grade])
        for grade in (15, 20, 25)
    }
    nonzero = {grade: days for grade, days in days_by_grade.items() if days > 0}
    # O art. 66 só autoriza a conversão entre graus quando nenhum dos períodos,
    # isoladamente, atingiu o tempo mínimo da própria atividade.
    individually_qualified = [
        grade for grade, days in nonzero.items()
        if days >= int(
            (Decimal(grade) * DIAS_POR_ANO).quantize(
                Decimal("1"), rounding=ROUND_HALF_UP
            )
        )
    ]
    if len(individually_qualified) > 1:
        return {
            "status": "PENDENTE_MULTIPLOS_GRAUS_INDIVIDUALMENTE_QUALIFICADOS",
            "metodo_apuracao": "PENDENTE_ESCOLHA_DE_ENQUADRAMENTO",
            "dias_brutos": sum(nonzero.values()),
            "dias_equivalentes": None,
            "grau_preponderante": None,
            "grau_enquadramento": None,
            "graus_individuais_qualificados": sorted(individually_qualified),
            "dias_por_grau": {str(k): v for k, v in days_by_grade.items()},
            "dias_pendentes_revisao": pendentes,
            "fatores_aplicados": {},
            "opcoes_individuais": [
                {
                    "grau": grade,
                    "dias": days_by_grade[grade],
                    "dias_minimos": int(
                        (Decimal(grade) * DIAS_POR_ANO).quantize(
                            Decimal("1"), rounding=ROUND_HALF_UP
                        )
                    ),
                }
                for grade in sorted(individually_qualified)
            ],
            "avisos": [
                "Mais de um grau especial atingiu individualmente o tempo mínimo. "
                "O sistema não seleciona automaticamente o enquadramento; confira os períodos e escolha a hipótese aplicável."
            ],
        }
    if len(individually_qualified) == 1:
        selected_grade = individually_qualified[0]
        return {
            "status": "APURADO",
            "metodo_apuracao": "TEMPO_INDIVIDUAL",
            "dias_brutos": sum(nonzero.values()),
            "dias_equivalentes": days_by_grade[selected_grade],
            "grau_preponderante": None,
            "grau_enquadramento": selected_grade,
            "graus_individuais_qualificados": sorted(individually_qualified),
            "dias_por_grau": {str(k): v for k, v in days_by_grade.items()},
            "dias_pendentes_revisao": pendentes,
            "fatores_aplicados": {str(selected_grade): "1.00"},
        }
    largest = max(nonzero.values())
    dominant = [grade for grade, days in nonzero.items() if days == largest]
    if len(dominant) != 1:
        return {
            "status": "PENDENTE_EMPATE_ATIVIDADE_PREPONDERANTE",
            "metodo_apuracao": "PENDENTE_ATIVIDADE_PREPONDERANTE",
            "dias_brutos": sum(nonzero.values()),
            "dias_equivalentes": None,
            "grau_preponderante": None,
            "grau_enquadramento": None,
            "graus_individuais_qualificados": [],
            "dias_por_grau": {str(k): v for k, v in days_by_grade.items()},
            "dias_pendentes_revisao": pendentes,
            "fatores_aplicados": {},
            "avisos": [
                "Há empate no tempo contribuído por grau especial. A atividade preponderante "
                "não foi presumida; revise o enquadramento antes de converter os períodos."
            ],
        }

    target = dominant[0]
    equivalent = Decimal(0)
    factors: dict[str, str] = {}
    for source_grade, days in nonzero.items():
        factor = FATORES_ENTRE_GRAUS[source_grade][target]
        equivalent += Decimal(days) * factor
        factors[str(source_grade)] = str(factor)
    equivalent_days = int(equivalent.quantize(Decimal("1"), rounding=ROUND_HALF_UP))
    return {
        "status": "APURADO",
        "metodo_apuracao": "ART66_ATIVIDADE_PREPONDERANTE",
        "dias_brutos": sum(nonzero.values()),
        "dias_equivalentes": equivalent_days,
        "grau_preponderante": target,
        "grau_enquadramento": target,
        "graus_individuais_qualificados": [],
        "dias_por_grau": {str(k): v for k, v in days_by_grade.items()},
        "dias_pendentes_revisao": pendentes,
        "fatores_aplicados": factors,
    }


def _resultado_regra(
    *,
    status: str,
    elegivel: bool | None,
    motivo: str,
    dias_especiais: int | None,
    dias_minimos: int | None,
    carencia: int | None,
    pontos: Decimal | None = None,
    pontos_minimos: int | None = None,
    carencia_minima: int = CARÊNCIA_ESPECIAL,
    ano_requisitos_cumpridos: int | None = None,
) -> dict[str, Any]:
    return {
        "status": status,
        "elegivel": elegivel,
        "motivo": motivo,
        "dias_especiais_equivalentes": dias_especiais,
        "dias_especiais_minimos": dias_minimos,
        "carencia_meses": carencia,
        "carencia_minima_meses": carencia_minima,
        "ano_requisitos_cumpridos": ano_requisitos_cumpridos,
        "pontos": str(pontos) if pontos is not None else None,
        "pontos_minimos": pontos_minimos,
    }


def _avaliar_direito_adquirido(
    periodos: list[PeriodoEspecial | dict[str, Any]],
    data_base: date,
    primeira_filiacao: date | None,
    carencia_ate_reforma_meses: int | None,
    carencia_meses_por_ano: dict[str, int] | None,
    carencia_tem_pendencias: bool,
) -> dict[str, Any]:
    """Apura a carência no ano em que todos os requisitos especiais foram completados."""
    cutoff = min(data_base, DATA_CORTE_DIREITO_ADQUIRIDO)
    final_time = _apurar_tempo_especial(periodos, cutoff)
    if final_time["status"].startswith("PENDENTE"):
        return _resultado_regra(
            status=final_time["status"],
            elegivel=None,
            motivo="A apuração do tempo especial até 12/11/2019 exige revisão dos períodos.",
            dias_especiais=final_time.get("dias_equivalentes"),
            dias_minimos=None,
            carencia=carencia_ate_reforma_meses,
        )

    final_grade = final_time.get("grau_enquadramento") or final_time.get("grau_preponderante")
    final_min_days = (
        int((Decimal(final_grade) * DIAS_POR_ANO).quantize(Decimal("1"), rounding=ROUND_HALF_UP))
        if final_grade in {15, 20, 25}
        else None
    )
    final_exposure_met = (
        final_time["status"] == "APURADO"
        and final_min_days is not None
        and final_time["dias_equivalentes"] >= final_min_days
    )
    if not final_exposure_met and final_time.get("dias_pendentes_revisao", 0):
        return _resultado_regra(
            status="PENDENTE_REVISAO_ESPECIAL",
            elegivel=None,
            motivo="Os períodos especiais reconhecidos ainda não completam o tempo mínimo, mas há outros períodos aguardando revisão profissional que podem alterar a apuração.",
            dias_especiais=final_time.get("dias_equivalentes"),
            dias_minimos=final_min_days,
            carencia=carencia_ate_reforma_meses,
        )
    if not final_exposure_met:
        return _resultado_regra(
            status="REQUISITO_TEMPO_ESPECIAL_NAO_CUMPRIDO_ATE_REFORMA",
            elegivel=False,
            motivo="O tempo especial mínimo não foi comprovado até 12/11/2019.",
            dias_especiais=final_time.get("dias_equivalentes"),
            dias_minimos=final_min_days,
            carencia=carencia_ate_reforma_meses,
        )

    if carencia_ate_reforma_meses is None:
        return _resultado_regra(
            status="PENDENTE_CARENCIA_ATE_REFORMA",
            elegivel=None,
            motivo="O tempo especial foi atingido até a Reforma, mas falta conferir a carência naquela data.",
            dias_especiais=final_time["dias_equivalentes"],
            dias_minimos=final_min_days,
            carencia=None,
        )

    # Com 180 contribuições, a carência está satisfeita mesmo para quem pode
    # utilizar a tabela progressiva. Abaixo disso, a primeira filiação define
    # se o art. 142 deve ser aplicado.
    if carencia_ate_reforma_meses >= CARÊNCIA_ESPECIAL:
        return _resultado_regra(
            status="DIREITO_ADQUIRIDO",
            elegivel=True,
            motivo="Tempo especial mínimo e pelo menos 180 contribuições cumpridos até 12/11/2019.",
            dias_especiais=final_time["dias_equivalentes"],
            dias_minimos=final_min_days,
            carencia=carencia_ate_reforma_meses,
            carencia_minima=CARÊNCIA_ESPECIAL,
        )

    if primeira_filiacao is None:
        return _resultado_regra(
            status="PENDENTE_PRIMEIRA_FILIACAO_OU_ART142",
            elegivel=None,
            motivo=(
                "Há menos de 180 contribuições até a Reforma. Confirme a primeira filiação "
                "e a evolução anual da carência para verificar eventual aplicação do art. 142."
            ),
            dias_especiais=final_time["dias_equivalentes"],
            dias_minimos=final_min_days,
            carencia=carencia_ate_reforma_meses,
        )

    if primeira_filiacao > DATA_LIMITE_ART142 and carencia_tem_pendencias:
        return _resultado_regra(
            status="PENDENTE_CARENCIA_COM_REGISTROS_NAO_REVISTOS",
            elegivel=None,
            motivo="Há competências ou salários pendentes, ilegíveis ou bloqueados que podem alterar a carência. Revise o CNIS antes de concluir que o mínimo de 180 contribuições não foi cumprido.",
            dias_especiais=final_time["dias_equivalentes"],
            dias_minimos=final_min_days,
            carencia=carencia_ate_reforma_meses,
            carencia_minima=CARÊNCIA_ESPECIAL,
        )

    if primeira_filiacao > DATA_LIMITE_ART142:
        return _resultado_regra(
            status="CARENCIA_NAO_CUMPRIDA_ATE_REFORMA",
            elegivel=False,
            motivo="A filiação ocorreu após 24/07/1991; eram exigidas 180 contribuições até 12/11/2019.",
            dias_especiais=final_time["dias_equivalentes"],
            dias_minimos=final_min_days,
            carencia=carencia_ate_reforma_meses,
            carencia_minima=CARÊNCIA_ESPECIAL,
        )

    if carencia_meses_por_ano is None:
        return _resultado_regra(
            status="PENDENTE_CARENCIA_ART142",
            elegivel=None,
            motivo=(
                "A primeira filiação ocorreu até 24/07/1991 e há menos de 180 contribuições. "
                "Informe a carência por ano para aplicar a tabela progressiva do art. 142."
            ),
            dias_especiais=final_time["dias_equivalentes"],
            dias_minimos=final_min_days,
            carencia=carencia_ate_reforma_meses,
        )

    missing_year = False
    pending_year_status: str | None = None
    last_required: int | None = None
    last_available: int | None = None
    last_year: int | None = None
    for year in range(1991, cutoff.year + 1):
        year_cutoff = min(date(year, 12, 31), cutoff)
        year_time = _apurar_tempo_especial(periodos, year_cutoff)
        if year_time["status"].startswith("PENDENTE"):
            pending_year_status = year_time["status"]
            continue
        if year_time["status"] != "APURADO":
            continue
        year_grade = year_time.get("grau_enquadramento") or year_time.get("grau_preponderante")
        year_min_days = (
            int((Decimal(year_grade) * DIAS_POR_ANO).quantize(Decimal("1"), rounding=ROUND_HALF_UP))
            if year_grade in {15, 20, 25}
            else None
        )
        if year_min_days is None or year_time["dias_equivalentes"] < year_min_days:
            if year_time.get("dias_pendentes_revisao", 0):
                pending_year_status = "PENDENTE_REVISAO_ESPECIAL"
            continue

        required = TABELA_CARENCIA_ART142.get(year, CARÊNCIA_ESPECIAL)
        available = carencia_meses_por_ano.get(str(year))
        if available is None:
            missing_year = True
            continue
        last_required, last_available, last_year = required, available, year
        if available >= required:
            return _resultado_regra(
                status="DIREITO_ADQUIRIDO_ART142",
                elegivel=True,
                motivo=(
                    f"Tempo especial mínimo e carência progressiva de {required} contribuições "
                    f"cumpridos em {year}, nos termos do art. 142 da Lei 8.213/1991."
                ),
                dias_especiais=year_time["dias_equivalentes"],
                dias_minimos=year_min_days,
                carencia=available,
                carencia_minima=required,
                ano_requisitos_cumpridos=year,
            )

    if carencia_tem_pendencias:
        return _resultado_regra(
            status="PENDENTE_CARENCIA_COM_REGISTROS_NAO_REVISTOS",
            elegivel=None,
            motivo="Há competências ou salários pendentes, ilegíveis ou bloqueados que podem alterar a carência do art. 142. Revise o CNIS antes de concluir que o requisito não foi cumprido.",
            dias_especiais=final_time["dias_equivalentes"],
            dias_minimos=final_min_days,
            carencia=carencia_ate_reforma_meses,
        )
    if pending_year_status:
        return _resultado_regra(
            status=pending_year_status,
            elegivel=None,
            motivo="A apuração anual do tempo especial exige revisão dos períodos.",
            dias_especiais=final_time["dias_equivalentes"],
            dias_minimos=final_min_days,
            carencia=carencia_ate_reforma_meses,
        )
    if missing_year:
        return _resultado_regra(
            status="PENDENTE_HISTORICO_CARENCIA_ART142",
            elegivel=None,
            motivo="Faltam competências anuais em anos nos quais o requisito especial já estava cumprido.",
            dias_especiais=final_time["dias_equivalentes"],
            dias_minimos=final_min_days,
            carencia=carencia_ate_reforma_meses,
        )

    required_at_cutoff = TABELA_CARENCIA_ART142.get(cutoff.year, CARÊNCIA_ESPECIAL)
    return _resultado_regra(
        status="CARENCIA_NAO_CUMPRIDA_ATE_REFORMA",
        elegivel=False,
        motivo=(
            f"A carência do art. 142 não foi atingida no ano de implementação dos requisitos "
            f"até 12/11/2019; exigiam-se {required_at_cutoff} contribuições no último ano analisado."
        ),
        dias_especiais=final_time["dias_equivalentes"],
        dias_minimos=final_min_days,
        carencia=carencia_ate_reforma_meses,
        carencia_minima=required_at_cutoff,
        ano_requisitos_cumpridos=last_year,
    )


def analisar_aposentadoria_especial(
    periodos: Iterable[PeriodoEspecial | dict[str, Any]],
    *,
    nascimento: str,
    primeira_filiacao: str | None,
    data_base: str,
    tempo_contribuicao_dias: int | None,
    carencia_meses: int | None,
    carencia_ate_reforma_meses: int | None = None,
    carencia_meses_por_ano: dict[str, int] | None = None,
    carencia_tem_pendencias: bool = False,
) -> dict[str, Any]:
    """Avalia direito adquirido, transição (art. 21) e regra pós-reforma.

    A entrada deve conter apenas a confirmação profissional expressa do
    caráter especial. Carência e tempo total de contribuição vêm do motor
    previdenciário principal; não são reconstruídos aqui.

    O resultado pós-reforma considera a declaração de inconstitucionalidade
    da idade mínima na ADI 6.309, mas sinaliza que os embargos de declaração
    ainda precisam ser monitorados. Não calcula RMI.
    """
    reference = _parse_data(data_base, "Data-base")
    birth = _parse_data(nascimento, "Nascimento")
    if birth > reference:
        raise ValueError("A data-base não pode ser anterior ao nascimento.")
    affiliation = (
        _parse_data(primeira_filiacao, "Primeira filiação")
        if primeira_filiacao
        else None
    )
    if tempo_contribuicao_dias is not None:
        tempo_contribuicao_dias = _inteiro_nao_negativo(
            tempo_contribuicao_dias, "Tempo total de contribuição em dias"
        )
    if carencia_meses is not None:
        carencia_meses = _inteiro_nao_negativo(carencia_meses, "Carência em meses")
    if carencia_ate_reforma_meses is not None:
        carencia_ate_reforma_meses = _inteiro_nao_negativo(
            carencia_ate_reforma_meses, "Carência na data da Reforma"
        )
    if not isinstance(carencia_tem_pendencias, bool):
        raise ValueError("O indicador de pendências de carência deve ser booleano.")
    if carencia_meses_por_ano is not None:
        if not isinstance(carencia_meses_por_ano, dict):
            raise ValueError("A carência por ano deve ser informada como dicionário.")
        normalized_history: dict[str, int] = {}
        for raw_year, raw_months in carencia_meses_por_ano.items():
            try:
                year = int(str(raw_year))
            except (TypeError, ValueError) as exc:
                raise ValueError("Histórico anual de carência inválido.") from exc
            months = _inteiro_nao_negativo(raw_months, "Carência do ano")
            if year < 1991 or year > 9999:
                raise ValueError("Histórico anual de carência contém ano ou quantidade inválida.")
            normalized_history[str(year)] = months
        carencia_meses_por_ano = normalized_history

    periods = list(periodos)
    historical = _apurar_tempo_especial(periods, reference)
    acquired_cutoff = _apurar_tempo_especial(
        periods,
        min(reference, DATA_CORTE_DIREITO_ADQUIRIDO),
    )
    target_grade = historical.get("grau_enquadramento") or historical.get("grau_preponderante")
    required_days = (
        int((Decimal(target_grade) * DIAS_POR_ANO).quantize(Decimal("1"), rounding=ROUND_HALF_UP))
        if target_grade in {15, 20, 25}
        else None
    )
    exposure_ready = historical["status"] == "APURADO"
    exposure_met = (
        exposure_ready
        and required_days is not None
        and historical["dias_equivalentes"] >= required_days
    )
    age_days = (reference - birth).days
    points = (
        Decimal(age_days + tempo_contribuicao_dias) / DIAS_POR_ANO
        if tempo_contribuicao_dias is not None
        else None
    )

    # Direito adquirido: requisitos completados antes da entrada em vigor da EC 103.
    acquired = _avaliar_direito_adquirido(
        periods,
        reference,
        affiliation,
        carencia_ate_reforma_meses,
        carencia_meses_por_ano,
        bool(carencia_tem_pendencias),
    )

    # Regra de transição do art. 21: filiação até 13/11/2019.
    if affiliation is None:
        transition = _resultado_regra(
            status="PENDENTE_PRIMEIRA_FILIACAO",
            elegivel=None,
            motivo="Confirme documentalmente a primeira filiação ao RGPS.",
            dias_especiais=historical.get("dias_equivalentes"),
            dias_minimos=required_days,
            carencia=carencia_meses,
        )
    elif affiliation > DATA_ENTRADA_EC103:
        transition = _resultado_regra(
            status="NAO_APLICAVEL_FILIACAO_POST_REFORMA",
            elegivel=False,
            motivo="A regra de transição do art. 21 exige filiação até 13/11/2019.",
            dias_especiais=historical.get("dias_equivalentes"),
            dias_minimos=required_days,
            carencia=carencia_meses,
        )
    elif not exposure_ready:
        transition = _resultado_regra(
            status=historical["status"],
            elegivel=None,
            motivo="O tempo de exposição especial está pendente de classificação segura.",
            dias_especiais=historical.get("dias_equivalentes"),
            dias_minimos=required_days,
            carencia=carencia_meses,
        )
    elif not exposure_met and historical.get("dias_pendentes_revisao", 0):
        transition = _resultado_regra(
            status="PENDENTE_REVISAO_ESPECIAL",
            elegivel=None,
            motivo="O tempo especial reconhecido ainda é insuficiente, mas existem outros períodos especiais aguardando revisão que podem completar o requisito.",
            dias_especiais=historical.get("dias_equivalentes"),
            dias_minimos=required_days,
            carencia=carencia_meses,
        )
    elif not exposure_met:
        transition = _resultado_regra(
            status="TEMPO_ESPECIAL_NAO_CUMPRIDO",
            elegivel=False,
            motivo="O tempo de efetiva exposição exigido pelo art. 21 não foi atingido.",
            dias_especiais=historical["dias_equivalentes"],
            dias_minimos=required_days,
            carencia=carencia_meses,
        )
    elif carencia_meses is None or tempo_contribuicao_dias is None:
        transition = _resultado_regra(
            status="PENDENTE_CARENCIA_OU_TEMPO_TOTAL",
            elegivel=None,
            motivo="Informe a carência e o tempo total de contribuição para conferir os pontos do art. 21.",
            dias_especiais=historical["dias_equivalentes"],
            dias_minimos=required_days,
            carencia=carencia_meses,
            pontos=points,
            pontos_minimos=PONTOS_TRANSICAO[target_grade],
        )
    elif carencia_meses < CARÊNCIA_ESPECIAL and carencia_tem_pendencias:
        transition = _resultado_regra(
            status="PENDENTE_CARENCIA_COM_REGISTROS_NAO_REVISTOS",
            elegivel=None,
            motivo="Há competências ou salários pendentes, ilegíveis ou bloqueados que podem alterar a carência. Revise o CNIS antes de concluir que o mínimo de 180 contribuições não foi cumprido.",
            dias_especiais=historical["dias_equivalentes"],
            dias_minimos=required_days,
            carencia=carencia_meses,
            pontos=points,
            pontos_minimos=PONTOS_TRANSICAO[target_grade],
        )
    elif carencia_meses < CARÊNCIA_ESPECIAL:
        transition = _resultado_regra(
            status="CARENCIA_NAO_CUMPRIDA",
            elegivel=False,
            motivo="A carência mínima de 180 contribuições não foi atingida.",
            dias_especiais=historical["dias_equivalentes"],
            dias_minimos=required_days,
            carencia=carencia_meses,
            pontos=points,
            pontos_minimos=PONTOS_TRANSICAO[target_grade],
        )
    elif points is not None and points < Decimal(PONTOS_TRANSICAO[target_grade]):
        transition = _resultado_regra(
            status="PONTOS_NAO_CUMPRIDOS",
            elegivel=False,
            motivo="O somatório de idade e tempo de contribuição ainda não alcançou a pontuação do art. 21.",
            dias_especiais=historical["dias_equivalentes"],
            dias_minimos=required_days,
            carencia=carencia_meses,
            pontos=points,
            pontos_minimos=PONTOS_TRANSICAO[target_grade],
        )
    else:
        transition = _resultado_regra(
            status="ELEGIVEL_REGRA_TRANSICAO_ART21",
            elegivel=True,
            motivo="Tempo de efetiva exposição, pontos e carência cumpridos na regra do art. 21.",
            dias_especiais=historical["dias_equivalentes"],
            dias_minimos=required_days,
            carencia=carencia_meses,
            pontos=points,
            pontos_minimos=PONTOS_TRANSICAO[target_grade],
        )

    # Regra pós-reforma do art. 19: a idade mínima foi afastada pelo STF na ADI 6.309.
    if affiliation is None:
        post_reform = _resultado_regra(
            status="PENDENTE_PRIMEIRA_FILIACAO",
            elegivel=None,
            motivo="Confirme documentalmente a primeira filiação para definir a regra aplicável.",
            dias_especiais=historical.get("dias_equivalentes"),
            dias_minimos=required_days,
            carencia=carencia_meses,
        )
    elif affiliation <= DATA_ENTRADA_EC103:
        post_reform = _resultado_regra(
            status="NAO_APLICAVEL_FILIACAO_ATE_REFORMA",
            elegivel=False,
            motivo="A regra permanente do art. 19 é destinada aos filiados após a entrada em vigor da EC 103.",
            dias_especiais=historical.get("dias_equivalentes"),
            dias_minimos=required_days,
            carencia=carencia_meses,
        )
    elif not exposure_ready:
        post_reform = _resultado_regra(
            status=historical["status"],
            elegivel=None,
            motivo="O tempo de exposição especial está pendente de classificação segura.",
            dias_especiais=historical.get("dias_equivalentes"),
            dias_minimos=required_days,
            carencia=carencia_meses,
        )
    elif not exposure_met and historical.get("dias_pendentes_revisao", 0):
        post_reform = _resultado_regra(
            status="PENDENTE_REVISAO_ESPECIAL",
            elegivel=None,
            motivo="O tempo especial reconhecido ainda é insuficiente, mas existem outros períodos especiais aguardando revisão que podem completar o requisito.",
            dias_especiais=historical.get("dias_equivalentes"),
            dias_minimos=required_days,
            carencia=carencia_meses,
        )
    elif not exposure_met:
        post_reform = _resultado_regra(
            status="TEMPO_ESPECIAL_NAO_CUMPRIDO",
            elegivel=False,
            motivo="O tempo de efetiva exposição de 15, 20 ou 25 anos ainda não foi atingido.",
            dias_especiais=historical["dias_equivalentes"],
            dias_minimos=required_days,
            carencia=carencia_meses,
        )
    elif carencia_meses is None:
        post_reform = _resultado_regra(
            status="PENDENTE_CARENCIA",
            elegivel=None,
            motivo="O tempo especial foi atingido, mas falta conferir a carência de 180 contribuições.",
            dias_especiais=historical["dias_equivalentes"],
            dias_minimos=required_days,
            carencia=None,
        )
    elif carencia_meses < CARÊNCIA_ESPECIAL and carencia_tem_pendencias:
        post_reform = _resultado_regra(
            status="PENDENTE_CARENCIA_COM_REGISTROS_NAO_REVISTOS",
            elegivel=None,
            motivo="Há competências ou salários pendentes, ilegíveis ou bloqueados que podem alterar a carência. Revise o CNIS antes de concluir que o mínimo de 180 contribuições não foi cumprido.",
            dias_especiais=historical["dias_equivalentes"],
            dias_minimos=required_days,
            carencia=carencia_meses,
        )
    elif carencia_meses < CARÊNCIA_ESPECIAL:
        post_reform = _resultado_regra(
            status="CARENCIA_NAO_CUMPRIDA",
            elegivel=False,
            motivo="A carência mínima de 180 contribuições não foi atingida.",
            dias_especiais=historical["dias_equivalentes"],
            dias_minimos=required_days,
            carencia=carencia_meses,
        )
    else:
        post_reform = _resultado_regra(
            status="ELEGIVEL_PRELIMINAR_ADI_6309",
            elegivel=True,
            motivo=(
                "Tempo especial e carência cumpridos. A idade mínima do art. 19 foi afastada "
                "pelo STF na ADI 6.309; confirme o alcance dos embargos antes da conclusão jurídica."
            ),
            dias_especiais=historical["dias_equivalentes"],
            dias_minimos=required_days,
            carencia=carencia_meses,
        )

    warnings = [
        "A atividade especial só foi computada nos períodos marcados expressamente como reconhecidos após revisão profissional. "
        "O cadastro de PPP/LTCAT ou a extração automática não reconhecem, por si sós, a exposição.",
        "O cálculo não substitui a análise do PPP, LTCAT, agentes nocivos, metodologia, habitualidade/permanência, EPI/EPC, "
        "responsabilidade técnica e legislação aplicável a cada período.",
        "Para direito adquirido, segurados inscritos até 24/07/1991 podem estar sujeitos à tabela progressiva de carência do art. 142; o sistema exige histórico anual para identificar o ano em que todos os requisitos foram completados.",
        (
            "A ADI 6.309 afastou a idade mínima do art. 19 da EC 103/2019. "
            "Conforme consulta ao andamento oficial em 07/12/2026, os embargos e segundos embargos "
            "de declaração constam da pauta virtual de 18/12/2026 a 05/02/2027. "
            "A pauta pode ser alterada; confira o andamento atualizado no STF. "
            "A elegibilidade pós-reforma é apresentada como preliminar, não como conclusão "
            "administrativa ou judicial definitiva."
        ),
        "A vedação à conversão de tempo especial em comum após 13/11/2019 e a fórmula de cálculo da EC 103 foram mantidas no julgamento da ADI 6.309.",
        "Na pontuação do art. 21, o tempo comum e especial é somado em dias, sem aplicação de fator de conversão especial-em-comum; a exposição especial permanece requisito separado.",
        "Esta etapa não calcula RMI e não utiliza a conversão especial-em-comum da simulação geral para completar tempo de exposição ou elevar pontos do art. 21.",
    ]
    return {
        "data_base": reference.isoformat(),
        "tempo_especial": historical,
        "direito_adquirido": acquired,
        "regra_transicao_art21": transition,
        "regra_permanente_art19": post_reform,
        "idade_anos_decimal": str(Decimal(age_days) / DIAS_POR_ANO),
        "tempo_contribuicao_dias_informado": tempo_contribuicao_dias,
        "carencia_meses_informada": carencia_meses,
        "adi_6309": {
            "idade_minima_art19_afastada": True,
            "embargos_pendentes_monitoramento": True,
            "andamento_verificado_em": ADI_6309_ANDAMENTO_VERIFICADO_EM,
            "embargos_sessao_virtual_inicio": ADI_6309_EMBARGOS_SESSAO_INICIO,
            "embargos_sessao_virtual_fim": ADI_6309_EMBARGOS_SESSAO_FIM,
            "fonte_oficial": ADI_6309_FONTE_OFICIAL,
            "rmi_homologada": False,
        },
        "rmi_homologada": False,
        "avisos": warnings,
        "fundamentos": [
            "Lei 8.213/1991, arts. 24, 25, II, 57, 58 e 142.",
            "EC 103/2019, arts. 19, 21, 25, § 2º, e 26.",
            "Decreto 3.048/1999, arts. 64 a 70, especialmente arts. 66 e 68.",
            "STF, ADI 6.309 — julgamento concluído em 03/06/2026; acórdão publicado em 02/10/2026; embargos e segundos embargos incluídos em pauta virtual de 18/12/2026 a 05/02/2027 (andamento consultado em 07/12/2026).",
            "TRF3, 10ª Turma, Apelação Cível 5003139-59.2023.4.03.6106 — pontuação do art. 21 considera períodos comuns e especiais sem fatores de conversão.",
        ],
    }
