"""Séries históricas oficiais de teto RGPS e salário mínimo.

Valores em centavos, expandidos por competência a partir das datas de vigência
constantes das fontes oficiais. Não extrapola além dos intervalos declarados.
"""
from __future__ import annotations

from collections import defaultdict
from typing import Any, Callable

# (competência inicial, valor em centavos, código da fonte, fundamento).
TETO_EVENTOS = (
    ("1994-07", 58286, "AEPS_HISTORICO_TETO_1960_2017", "AEPS 2017, Suplemento Histórico, tabela 1.1; valores em R$; nota 5: conversão para Real."),
    ("1995-05", 83266, "AEPS_HISTORICO_TETO_1960_2017", "AEPS 2017, Suplemento Histórico, tabela 1.1."),
    ("1996-05", 95756, "AEPS_HISTORICO_TETO_1960_2017", "AEPS 2017, Suplemento Histórico, tabela 1.1."),
    ("1997-06", 103187, "AEPS_HISTORICO_TETO_1960_2017", "AEPS 2017, Suplemento Histórico, tabela 1.1."),
    ("1998-06", 108150, "AEPS_HISTORICO_TETO_1960_2017", "AEPS 2017, Suplemento Histórico, tabela 1.1."),
    ("1998-12", 120000, "AEPS_HISTORICO_TETO_1960_2017", "AEPS 2017, Suplemento Histórico, tabela 1.1."),
    ("1999-06", 125532, "AEPS_HISTORICO_TETO_1960_2017", "AEPS 2017, Suplemento Histórico, tabela 1.1."),
    ("2000-06", 132825, "AEPS_HISTORICO_TETO_1960_2017", "AEPS 2017, Suplemento Histórico, tabela 1.1."),
    ("2001-06", 143000, "AEPS_HISTORICO_TETO_1960_2017", "AEPS 2017, Suplemento Histórico, tabela 1.1."),
    ("2002-06", 156156, "AEPS_HISTORICO_TETO_1960_2017", "AEPS 2017, Suplemento Histórico, tabela 1.1."),
    ("2003-06", 186934, "AEPS_HISTORICO_TETO_1960_2017", "AEPS 2017, Suplemento Histórico, tabela 1.1."),
    ("2004-02", 240000, "AEPS_HISTORICO_TETO_1960_2017", "AEPS 2017, Suplemento Histórico, tabela 1.1."),
    ("2004-05", 250872, "AEPS_HISTORICO_TETO_1960_2017", "AEPS 2017, Suplemento Histórico, tabela 1.1."),
    ("2005-05", 266815, "AEPS_HISTORICO_TETO_1960_2017", "AEPS 2017, Suplemento Histórico, tabela 1.1."),
    ("2006-04", 280156, "AEPS_HISTORICO_TETO_1960_2017", "AEPS 2017, Suplemento Histórico, tabela 1.1."),
    ("2006-08", 280182, "AEPS_HISTORICO_TETO_1960_2017", "AEPS 2017, Suplemento Histórico, tabela 1.1."),
    ("2007-04", 289428, "AEPS_HISTORICO_TETO_1960_2017", "AEPS 2017, Suplemento Histórico, tabela 1.1."),
    ("2008-03", 303899, "AEPS_HISTORICO_TETO_1960_2017", "AEPS 2017, Suplemento Histórico, tabela 1.1."),
    ("2009-02", 321890, "AEPS_HISTORICO_TETO_1960_2017", "AEPS 2017, Suplemento Histórico, tabela 1.1."),
    ("2010-01", 346740, "AEPS_HISTORICO_TETO_1960_2017", "AEPS 2017, Suplemento Histórico, tabela 1.1."),
    ("2011-01", 368966, "AEPS_HISTORICO_TETO_1960_2017", "AEPS 2017, Suplemento Histórico, tabela 1.1."),
    ("2011-03", 369174, "AEPS_HISTORICO_TETO_1960_2017", "AEPS 2017, Suplemento Histórico, tabela 1.1."),
    ("2012-01", 391620, "AEPS_HISTORICO_TETO_1960_2017", "AEPS 2017, Suplemento Histórico, tabela 1.1."),
    ("2013-01", 415900, "AEPS_HISTORICO_TETO_1960_2017", "AEPS 2017, Suplemento Histórico, tabela 1.1."),
    ("2014-01", 439024, "AEPS_HISTORICO_TETO_1960_2017", "AEPS 2017, Suplemento Histórico, tabela 1.1."),
    ("2015-01", 466375, "AEPS_HISTORICO_TETO_1960_2017", "AEPS 2017, Suplemento Histórico, tabela 1.1."),
    ("2016-01", 518982, "AEPS_HISTORICO_TETO_1960_2017", "AEPS 2017, Suplemento Histórico, tabela 1.1."),
    ("2017-01", 553131, "AEPS_HISTORICO_TETO_1960_2017", "AEPS 2017, Suplemento Histórico, tabela 1.1."),
    ("2018-01", 564580, "INSS_TABELA_CONTRIBUICAO_HISTORICO", "Tabela de contribuição histórica INSS, 2018."),
    ("2019-01", 583945, "INSS_TABELA_CONTRIBUICAO_HISTORICO", "Tabela de contribuição histórica INSS, 2019."),
    ("2020-01", 610106, "INSS_TABELA_CONTRIBUICAO_HISTORICO", "Tabela de contribuição histórica INSS, 2020."),
    ("2021-01", 643357, "INSS_TABELA_CONTRIBUICAO_HISTORICO", "Tabela de contribuição histórica INSS, 2021."),
    ("2022-01", 708722, "MPS_TETO_2022_PORTARIA_12", "Portaria Interministerial MTP/ME nº 12/2022."),
    ("2023-01", 750749, "MPS_TETO_2023_PORTARIA_26", "Portaria Interministerial MPS/MF nº 26/2023."),
    ("2024-01", 778602, "MPS_TETO_2024_PORTARIA_2", "Portaria Interministerial MPS/MF nº 2/2024."),
    ("2025-01", 815741, "MPS_TETO_2025_PORTARIA_6", "Portaria Interministerial MPS/MF nº 6/2025."),
    ("2026-01", 847555, "MPS_TETO_2026_PORTARIA_13", "Portaria Interministerial MPS/MF nº 13/2026."),
)

# Série do mínimo desde 11/2019, início da exigência pós-EC 103 utilizada
# pelo motor para carência conservadora.
MINIMO_EVENTOS = (
    ("2019-01", 99800, "MINIMO_2019", "Decreto nº 9.661/2019; R$ 998,00 desde 01/01/2019."),
    ("2020-01", 103900, "MINIMO_2020_JAN", "MP nº 916/2019; R$ 1.039,00 em janeiro de 2020; substituída a partir de fevereiro."),
    ("2020-02", 104500, "MINIMO_2020_FEV", "MP nº 919/2020, convertida na Lei nº 14.013/2020; R$ 1.045,00 desde 01/02/2020."),
    ("2021-01", 110000, "MINIMO_2021", "Lei nº 14.158/2021; R$ 1.100,00 desde 01/01/2021."),
    ("2022-01", 121200, "MINIMO_2022", "Lei nº 14.358/2022; R$ 1.212,00 desde 01/01/2022."),
    ("2023-01", 130200, "MINIMO_2023_JAN", "MP nº 1.143/2022; R$ 1.302,00 desde 01/01/2023."),
    ("2023-05", 132000, "MINIMO_2023_MAI", "Lei nº 14.663/2023; R$ 1.320,00 desde 01/05/2023."),
    ("2024-01", 141200, "MINIMO_2024", "Decreto nº 11.864/2023; R$ 1.412,00 desde 01/01/2024."),
    ("2025-01", 151800, "MINIMO_2025", "Decreto nº 12.342/2024; R$ 1.518,00 desde 01/01/2025."),
    ("2026-01", 162100, "PLANALTO_MINIMO_2026", "Decreto nº 12.797/2025; R$ 1.621,00 desde 01/01/2026."),
)


def _ordinal(month: str) -> int:
    year, month_number = (int(part) for part in month.split("-"))
    if not 1 <= month_number <= 12:
        raise ValueError(f"Competência inválida: {month}")
    return year * 12 + month_number - 1


def _from_ordinal(value: int) -> str:
    year, month_zero = divmod(value, 12)
    return f"{year:04d}-{month_zero + 1:02d}"


def expandir_eventos_mensais(eventos, inicio: str, fim: str) -> list[dict[str, Any]]:
    """Expande eventos de vigência em um registro mensal sem lacunas."""
    if not eventos:
        raise ValueError("A série não tem eventos.")
    if _ordinal(fim) < _ordinal(inicio):
        raise ValueError("O fim não pode ser anterior ao início.")
    ordered = sorted(eventos, key=lambda item: _ordinal(item[0]))
    if len({item[0] for item in ordered}) != len(ordered):
        raise ValueError("A série contém duas vigências para a mesma competência.")
    if _ordinal(ordered[0][0]) > _ordinal(inicio):
        raise ValueError("Não existe evento de vigência para o início declarado.")

    current_index = 0
    active = ordered[current_index]
    result: list[dict[str, Any]] = []
    for number in range(_ordinal(inicio), _ordinal(fim) + 1):
        competence = _from_ordinal(number)
        while (
            current_index + 1 < len(ordered)
            and _ordinal(ordered[current_index + 1][0]) <= number
        ):
            current_index += 1
            active = ordered[current_index]
        if int(active[1]) <= 0:
            raise ValueError(f"Valor não positivo na vigência {active[0]}.")
        result.append({
            "competencia": competence,
            "valor_centavos": int(active[1]),
            "fonte_codigo": active[2],
            "fundamento_legal": active[3],
        })
    expected = _ordinal(fim) - _ordinal(inicio) + 1
    if len(result) != expected:
        raise RuntimeError("A expansão mensal deixou competências de fora.")
    return result


def _insert_complete_dataset(conn, insert_dataset: Callable[..., int], *,
                             code: str, version: str, description: str,
                             data_type: str, start: str, end: str,
                             source_id: int, notes: str) -> int:
    dataset_id = insert_dataset(
        conn, code=code, version=version, description=description,
        data_type=data_type, period_start=start, period_end=end,
        source_id=source_id, notes=notes,
    )
    conn.execute(
        "UPDATE conjuntos_referencia SET completo=1, status='COMPLETO_NO_PERIODO_DECLARADO' WHERE id=?",
        (dataset_id,),
    )
    return dataset_id


def seed_historico_oficial(conn, *, source_ids: dict[str, int],
                           insert_dataset: Callable[..., int]) -> None:
    """Insere/atualiza tetos e salários mínimos com vigência mensal oficial."""
    teto_rows = expandir_eventos_mensais(TETO_EVENTOS, "1994-07", "2026-12")
    teto_groups: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for row in teto_rows:
        teto_groups[row["fonte_codigo"]].append(row)
    for source_code, rows in teto_groups.items():
        start, end = rows[0]["competencia"], rows[-1]["competencia"]
        dataset_id = _insert_complete_dataset(
            conn, insert_dataset,
            code=f"TETO_RGPS_{source_code}", version="vigencias_mensais_v1",
            description=f"Teto do salário-de-contribuição RGPS — {start} a {end}",
            data_type="TETO_RGPS", start=start, end=end,
            source_id=source_ids[source_code],
            notes=("Série expandida por competência a partir da tabela 1.1 do AEPS 2017 "
                   "e/ou das tabelas/portarias oficiais indicadas na fonte. Completa "
                   "somente no período declarado; não extrapola para outros anos."),
        )
        for row in rows:
            conn.execute(
                """INSERT INTO teto_rgps
                   (competencia, valor_centavos, conjunto_id, fonte_id, fundamento_legal)
                   VALUES (?, ?, ?, ?, ?)
                   ON CONFLICT(competencia) DO UPDATE SET
                     valor_centavos=excluded.valor_centavos,
                     conjunto_id=excluded.conjunto_id,
                     fonte_id=excluded.fonte_id,
                     fundamento_legal=excluded.fundamento_legal""",
                (row["competencia"], row["valor_centavos"], dataset_id,
                 source_ids[source_code], row["fundamento_legal"]),
            )

    minimum_rows = expandir_eventos_mensais(MINIMO_EVENTOS, "2019-11", "2026-12")
    minimum_groups: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for row in minimum_rows:
        minimum_groups[row["fonte_codigo"]].append(row)
    for source_code, rows in minimum_groups.items():
        start, end = rows[0]["competencia"], rows[-1]["competencia"]
        dataset_id = _insert_complete_dataset(
            conn, insert_dataset,
            code=f"SALARIO_MINIMO_{source_code}", version="vigencias_mensais_v1",
            description=f"Salário mínimo nacional — {start} a {end}",
            data_type="SALARIO_MINIMO", start=start, end=end,
            source_id=source_ids[source_code],
            notes=("Série mensal derivada dos atos legais de fixação do salário mínimo "
                   "indicados na fonte. Completa somente no período declarado."),
        )
        for row in rows:
            conn.execute(
                """INSERT INTO salario_minimo
                   (competencia, valor_centavos, conjunto_id, fonte_id, fundamento_legal)
                   VALUES (?, ?, ?, ?, ?)
                   ON CONFLICT(competencia) DO UPDATE SET
                     valor_centavos=excluded.valor_centavos,
                     conjunto_id=excluded.conjunto_id,
                     fonte_id=excluded.fonte_id,
                     fundamento_legal=excluded.fundamento_legal""",
                (row["competencia"], row["valor_centavos"], dataset_id,
                 source_ids[source_code], row["fundamento_legal"]),
            )

    conn.execute(
        """UPDATE conjuntos_referencia
           SET completo=0, status='SUBSTITUIDO_POR_SERIE_MENSAL_HISTORICA',
               observacoes=COALESCE(observacoes, '') ||
                 ' Substituído por conjuntos mensais históricos vigentes.'
           WHERE codigo IN ('TETO_RGPS', 'SALARIO_MINIMO_BR')
             AND status <> 'SUBSTITUIDO_POR_SERIE_MENSAL_HISTORICA'"""
    )
