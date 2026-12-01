"""Adaptação dos dados revisados do SQLite para o núcleo de regras.

Esta camada não converte registros pendentes em dados válidos. A seleção C/E
feita pelo usuário controla os vínculos; remunerações precisam estar marcadas
como REVISADO e não descartadas para entrar na prévia de carência.
"""
from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Any

from database import Database
from motor_calculo import (
    Periodo,
    Salario,
    Segurado,
    avaliar_regras,
    carencia_meses,
    dias_contribuicao,
    idade_em,
)

CATEGORIAS_URBANAS_GERAIS = {"COMUM", "RECOLHIMENTO"}
CATEGORIAS_ESPECIAIS_NAO_CALCULADAS = {"ESPECIAL", "RURAL", "BENEFICIO", "PCD", "MAGISTERIO"}


def analisar_cliente(database: Database, client_id: int, data_referencia: str | None = None) -> dict[str, Any]:
    client = database.get_client(client_id)
    if not client:
        raise LookupError("Cliente não encontrado.")
    if client["sexo"] not in {"M", "F"}:
        raise ValueError("Informe o sexo cadastrado como M ou F antes de avaliar regras que dependem desse dado.")

    referencia = data_referencia or client.get("der") or date.today().isoformat()
    date.fromisoformat(referencia)
    warnings: list[str] = []
    if not client.get("der") and not data_referencia:
        warnings.append(
            f"DER não cadastrada. A prévia foi calculada até {referencia}, data atual do computador; isso não equivale a uma DER protocolada."
        )

    with database.connection() as conn:
        all_links = [dict(r) for r in conn.execute(
            "SELECT * FROM vinculos WHERE cliente_id=? ORDER BY data_inicio, id", (client_id,)
        ).fetchall()]
        all_salaries = [dict(r) for r in conn.execute(
            "SELECT * FROM remuneracoes WHERE cliente_id=? ORDER BY competencia, id", (client_id,)
        ).fetchall()]
        minimum_rows = conn.execute("SELECT competencia, valor_centavos FROM salario_minimo").fetchall()

    first_dates: list[str] = []
    confirmed_first_dates: list[str] = []
    selected_link_ids: set[int] = set()
    periods: list[Periodo] = []
    excluded_links = 0
    pending_links = 0
    skipped_special = 0
    invalid_periods = 0
    for row in all_links:
        start = row.get("data_inicio")
        if start and row.get("categoria") != "BENEFICIO":
            try:
                date.fromisoformat(start)
                first_dates.append(start)
                if row.get("status_revisao") == "REVISADO":
                    confirmed_first_dates.append(start)
            except ValueError:
                pass
        if not row.get("incluir_calculo"):
            excluded_links += 1
            continue
        if row.get("status_revisao") != "REVISADO":
            pending_links += 1
            continue
        category = (row.get("categoria") or "COMUM").upper()
        if category not in CATEGORIAS_URBANAS_GERAIS:
            if category in CATEGORIAS_ESPECIAIS_NAO_CALCULADAS or category != "COMUM":
                skipped_special += 1
            continue
        try:
            start = date.fromisoformat(row["data_inicio"]).isoformat()
            end = date.fromisoformat(row["data_fim"]).isoformat() if row.get("data_fim") else None
            if end and end < start:
                raise ValueError
        except (TypeError, ValueError, KeyError):
            invalid_periods += 1
            continue
        selected_link_ids.add(int(row["id"]))
        periods.append(Periodo(start, end, category, row.get("especial_grau"), True, row.get("observacoes") or ""))

    if invalid_periods:
        warnings.append(f"{invalid_periods} vínculo(s) selecionado(s) têm datas inválidas e foram ignorados nesta prévia.")
    if skipped_special:
        warnings.append(
            f"{skipped_special} vínculo(s) C de categoria especial, rural, benefício, PcD ou magistério não entraram nesta prévia urbana geral. As regras próprias ainda precisam ser integradas."
        )
    if excluded_links:
        warnings.append(f"{excluded_links} vínculo(s) marcados E ficaram fora da contagem de tempo desta prévia.")
    if pending_links:
        warnings.append(f"{pending_links} vínculo(s) marcados C, mas ainda pendentes de revisão documental, foram mantidos fora da contagem.")

    first_affiliation = min(first_dates) if first_dates else None
    confirmed_salary_months = [
        r["competencia"] for r in all_salaries
        if r.get("status_validacao") == "REVISADO" and not r.get("descartar")
        and not r.get("salario_contribuicao_ausente") and r.get("competencia")
    ]
    if not confirmed_first_dates and confirmed_salary_months:
        confirmed_first_dates.append(min(confirmed_salary_months) + "-01")
    confirmed_first_affiliation = min(confirmed_first_dates) if confirmed_first_dates else None
    if first_affiliation:
        warnings.append(f"Primeira filiação extraída dos registros: {first_affiliation}. Confira se o CNIS/documentos anteriores estão completos.")
        if not confirmed_first_affiliation:
            warnings.append("A primeira filiação ainda não foi confirmada como revisada. Para segurado homem, a prévia adota 20 anos na regra permanente até confirmação documental da filiação anterior à reforma.")
        elif confirmed_first_affiliation != first_affiliation:
            warnings.append(f"Primeira filiação confirmada para uso na regra permanente: {confirmed_first_affiliation}; há registro mais antigo ainda não revisado.")
    else:
        warnings.append("Não foi possível identificar automaticamente a primeira filiação; revise os períodos do CNIS e documentos anteriores.")

    salaries: list[Salario] = []
    pending_salaries = 0
    excluded_salaries = 0
    missing_salary_values = 0
    for row in all_salaries:
        if row.get("descartar"):
            excluded_salaries += 1
            continue
        link_id = row.get("vinculo_id")
        if link_id is not None and int(link_id) not in selected_link_ids:
            continue
        if row.get("status_validacao") != "REVISADO":
            pending_salaries += 1
            continue
        if row.get("salario_contribuicao_ausente"):
            missing_salary_values += 1
            continue
        if int(row.get("valor_centavos") or 0) <= 0:
            missing_salary_values += 1
            continue
        salaries.append(Salario(
            competencia=row["competencia"],
            valor_centavos=int(row["valor_centavos"]),
            indice_correcao=None,
            descartar=False,
            valido=True,
            observacao=row.get("observacoes") or "",
        ))

    if pending_salaries:
        warnings.append(f"{pending_salaries} competência(s) não revisada(s) foram excluídas da prévia de carência e salário.")
    if excluded_salaries:
        warnings.append(f"{excluded_salaries} competência(s) marcadas E foram excluídas da prévia.")
    if missing_salary_values:
        warnings.append(f"{missing_salary_values} competência(s) sem salário de contribuição identificado não foram usadas na carência ou média.")
    if not salaries:
        warnings.append("Nenhuma remuneração revisada e com salário de contribuição identificado está disponível para a prévia de carência.")

    minimums = {r["competencia"]: int(r["valor_centavos"]) for r in minimum_rows}
    segurado = Segurado(client["data_nascimento"], client["sexo"], confirmed_first_affiliation)
    age = idade_em(client["data_nascimento"], referencia)
    days = dias_contribuicao(periods, referencia)
    months = carencia_meses(salaries, minimums, referencia)
    annual_rule = database.get_transition_rule(date.fromisoformat(referencia).year, client["sexo"])
    if annual_rule is None:
        warnings.append("Não há requisito anual cadastrado para o ano da data de referência; foi usada a progressão matemática parametrizada na versão atual.")
    rules = avaliar_regras(segurado, periods, salaries, referencia, minimums, regra_anual=annual_rule)

    return {
        "cliente": client,
        "data_referencia": referencia,
        "primeira_filiacao": first_affiliation,
        "primeira_filiacao_confirmada": confirmed_first_affiliation,
        "idade": age,
        "tempo_dias": days,
        "tempo_anos_decimal": Decimal(days) / Decimal("365.2425"),
        "carencia_meses": months,
        "vinculos_selecionados": len(periods),
        "vinculos_pendentes": pending_links,
        "remuneracoes_revisadas": len(salaries),
        "regras": rules,
        "avisos": warnings,
        "rmi_disponivel": False,
    }
