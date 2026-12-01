"""Importação controlada de séries oficiais por CSV.

Cada importação cria uma versão de conjunto de referência e registra fonte,
período, checksum e estado de cobertura. O importador não inventa competências
nem declara uma série histórica globalmente completa.
"""
from __future__ import annotations

import csv
import hashlib
import re
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

from database import Database

TIPOS = {"INPC_MENSAL", "SALARIO_MINIMO", "TETO_RGPS", "TABUA_MORTALIDADE", "FATOR_CORRECAO_SALARIOS"}


def _decimal(value: Any, label: str) -> Decimal:
    raw = str(value if value is not None else "").strip().replace(" ", "")
    if not raw:
        raise ValueError(f"Campo obrigatório ausente: {label}.")
    if "," in raw:
        raw = raw.replace(".", "").replace(",", ".")
    try:
        return Decimal(raw)
    except InvalidOperation as exc:
        raise ValueError(f"Valor inválido em {label}: {value!r}.") from exc


def _integer(value: Any, label: str) -> int:
    number = _decimal(value, label)
    if number != number.to_integral_value():
        raise ValueError(f"{label} deve ser um número inteiro.")
    return int(number)


def _competence(value: str) -> str:
    raw = str(value).strip()
    if not re.fullmatch(r"\d{4}-\d{2}", raw):
        raise ValueError(f"Competência inválida: {raw!r}. Use AAAA-MM.")
    year, month = map(int, raw.split("-"))
    if year < 1900 or month < 1 or month > 12:
        raise ValueError(f"Competência fora do padrão: {raw!r}.")
    return raw


def _months_between(start: str, end: str) -> list[str]:
    a, b = _competence(start), _competence(end)
    sy, sm = map(int, a.split("-"))
    ey, em = map(int, b.split("-"))
    if (ey, em) < (sy, sm):
        raise ValueError("O fim do período não pode ser anterior ao início.")
    result = []
    year, month = sy, sm
    while (year, month) <= (ey, em):
        result.append(f"{year:04d}-{month:02d}")
        month += 1
        if month == 13:
            month = 1
            year += 1
    return result


def _read_csv(path: Path) -> tuple[list[dict[str, str]], str]:
    raw = path.read_bytes()
    if not raw:
        raise ValueError("O CSV está vazio.")
    checksum = hashlib.sha256(raw).hexdigest()
    content = raw.decode("utf-8-sig")
    try:
        dialect = csv.Sniffer().sniff(content[:4096], delimiters=";,\t")
    except csv.Error:
        dialect = csv.excel
    reader = csv.DictReader(content.splitlines(), dialect=dialect)
    if not reader.fieldnames:
        raise ValueError("Não foi possível identificar o cabeçalho do CSV.")
    rows = []
    for line_number, row in enumerate(reader, start=2):
        normalized = {str(k).strip().lower(): (v or "").strip() for k, v in row.items() if k}
        if any(normalized.values()):
            normalized["_linha"] = str(line_number)
            rows.append(normalized)
    if not rows:
        raise ValueError("O CSV não contém linhas de dados.")
    return rows, checksum


def _to_cents(row: dict[str, str]) -> int:
    if row.get("valor_centavos"):
        amount = _decimal(row["valor_centavos"], "valor_centavos")
        if amount != amount.to_integral_value():
            raise ValueError("valor_centavos deve ser um número inteiro.")
        cents = int(amount)
    else:
        amount = _decimal(row.get("valor_reais"), "valor_reais")
        cents = int((amount * 100).quantize(Decimal("1"), rounding=ROUND_HALF_UP))
    if cents <= 0:
        raise ValueError("O valor monetário deve ser maior que zero.")
    return cents


def importar_tabela_csv(
    database: Database,
    arquivo: str | Path,
    *,
    tipo: str,
    codigo_conjunto: str,
    versao: str,
    descricao: str,
    periodo_inicio: str,
    periodo_fim: str,
    orgao: str,
    titulo_fonte: str,
    url_fonte: str,
    data_publicacao: str | None = None,
    data_referencia: str | None = None,
    fundamento_legal: str | None = None,
    base_indice: str = "1993-12=100",
    oficial: bool = False,
    substituir_competencias: bool = False,
) -> dict[str, Any]:
    """Importa tabela CSV em transação única, exigindo fonte identificada."""
    tipo = tipo.upper().strip()
    if tipo not in TIPOS:
        raise ValueError(f"Tipo não suportado. Escolha: {', '.join(sorted(TIPOS))}.")
    if not oficial:
        raise ValueError("A fonte precisa ser explicitamente identificada como oficial.")
    parsed_url = urlparse(url_fonte.strip())
    host = (parsed_url.hostname or "").lower()
    official_host = (
        host == "gov.br" or host.endswith(".gov.br")
        or host == "ibge.gov.br" or host.endswith(".ibge.gov.br")
        or host == "bcb.gov.br" or host.endswith(".bcb.gov.br")
    )
    if parsed_url.scheme.lower() != "https" or not official_host:
        raise ValueError("A fonte deve usar HTTPS e domínio oficial gov.br, ibge.gov.br ou bcb.gov.br.")
    if data_publicacao:
        try:
            datetime.fromisoformat(data_publicacao)
        except ValueError as exc:
            raise ValueError("Data de publicação inválida. Use AAAA-MM-DD.") from exc
    if any(not str(item).strip() for item in (codigo_conjunto, versao, descricao, orgao, titulo_fonte)):
        raise ValueError("Código, versão, descrição, órgão e título da fonte são obrigatórios.")

    source_path = Path(arquivo).expanduser().resolve()
    rows, checksum = _read_csv(source_path)
    prepared: list[dict[str, Any]] = []

    if tipo == "FATOR_CORRECAO_SALARIOS":
        if not data_referencia:
            raise ValueError("Informe o mês de referência dos fatores (AAAA-MM).")
        reference_month = _competence(data_referencia)
        expected = _months_between(periodo_inicio, periodo_fim)
        seen: set[str] = set()
        for row in rows:
            comp = _competence(row.get("competencia", ""))
            if comp in seen:
                raise ValueError(f"Competência duplicada no CSV: {comp}.")
            seen.add(comp)
            factor = _decimal(row.get("fator_correcao"), "fator_correcao")
            if factor <= 0 or factor > Decimal("1000000"):
                raise ValueError(f"Fator de correção fora do intervalo permitido na linha {row['_linha']}.")
            prepared.append({"competencia": comp, "fator_correcao": factor})
        prepared.sort(key=lambda item: item["competencia"])
        actual = [item["competencia"] for item in prepared]
        if actual != expected:
            missing = sorted(set(expected) - set(actual))
            extra = sorted(set(actual) - set(expected))
            raise ValueError(
                "A cobertura mensal dos fatores não corresponde ao período declarado. "
                f"Competências ausentes: {missing[:8] or 'nenhuma'}. "
                f"Fora do período: {extra[:8] or 'nenhuma'}."
            )
        period_start, period_end = expected[0], expected[-1]
    elif tipo in {"INPC_MENSAL", "SALARIO_MINIMO", "TETO_RGPS"}:
        expected = _months_between(periodo_inicio, periodo_fim)
        seen: set[str] = set()
        for row in rows:
            comp = _competence(row.get("competencia", ""))
            if comp in seen:
                raise ValueError(f"Competência duplicada no CSV: {comp}.")
            seen.add(comp)
            item: dict[str, Any] = {"competencia": comp}
            if tipo == "INPC_MENSAL":
                index_number = _decimal(row.get("numero_indice"), "numero_indice")
                variation = _decimal(row.get("variacao_mensal"), "variacao_mensal")
                if index_number <= 0 or not Decimal("-100") <= variation <= Decimal("100"):
                    raise ValueError(f"Índice ou variação inválida na linha {row['_linha']}.")
                item.update(numero_indice=float(index_number), variacao_mensal=float(variation))
            else:
                item["valor_centavos"] = _to_cents(row)
                item["fundamento_legal"] = row.get("fundamento_legal") or fundamento_legal or ""
            prepared.append(item)
        prepared.sort(key=lambda item: item["competencia"])
        actual = [item["competencia"] for item in prepared]
        if actual != expected:
            missing = sorted(set(expected) - set(actual))
            extra = sorted(set(actual) - set(expected))
            raise ValueError(
                "A cobertura mensal não corresponde ao período declarado. "
                f"Competências ausentes: {missing[:8] or 'nenhuma'}. "
                f"Fora do período: {extra[:8] or 'nenhuma'}."
            )
        period_start, period_end = expected[0], expected[-1]
    else:
        seen_keys: set[tuple[int, str, int]] = set()
        for row in rows:
            year = _integer(row.get("ano_tabu"), "ano_tabu")
            sex = row.get("sexo", "").upper()
            age = _integer(row.get("idade"), "idade")
            expectation = _decimal(row.get("expectativa_vida"), "expectativa_vida")
            if year < 1900 or sex not in {"M", "F"} or age < 0 or age > 130 or expectation < 0:
                raise ValueError(f"Registro de tábua inválido na linha {row['_linha']}.")
            key = (year, sex, age)
            if key in seen_keys:
                raise ValueError(f"Registro duplicado na tábua: {key}.")
            seen_keys.add(key)
            prepared.append({
                "ano_tabu": year,
                "sexo": sex,
                "idade": age,
                "expectativa_vida": float(expectation),
                "prob_morte_por_mil": float(_decimal(row["prob_morte_por_mil"], "prob_morte_por_mil")) if row.get("prob_morte_por_mil") else None,
                "sobreviventes": _integer(row["sobreviventes"], "sobreviventes") if row.get("sobreviventes") else None,
            })
        years = {item["ano_tabu"] for item in prepared}
        ages_by_sex = {
            sex: sorted(item["idade"] for item in prepared if item["sexo"] == sex)
            for sex in ("M", "F")
        }
        complete = (
            len(years) == 1
            and ages_by_sex["M"] == ages_by_sex["F"]
            and bool(ages_by_sex["M"])
            and ages_by_sex["M"][0] == 0
            and ages_by_sex["M"] == list(range(0, ages_by_sex["M"][-1] + 1))
        )
        if not complete:
            raise ValueError("A tábua deve conter idades contínuas desde zero, iguais para M e F, em um único ano.")
        period_start, period_end = str(min(years)), str(max(years))

    now = datetime.now(timezone.utc).replace(microsecond=0).isoformat()
    dataset_status = "COMPLETO_NO_PERIODO_DECLARADO"

    with database.connection() as conn:
        source_code = f"CSV_{codigo_conjunto}_{versao}"
        conn.execute(
            """INSERT INTO fontes_dados
               (codigo, orgao, titulo, url, data_publicacao, data_consulta, oficial, observacoes)
               VALUES (?, ?, ?, ?, ?, ?, 1, ?)""",
            (source_code, orgao.strip(), titulo_fonte.strip(), url_fonte.strip(),
             data_publicacao, now[:10], f"Importado de {source_path.name}; SHA-256 {checksum}."),
        )
        source_id = int(conn.execute(
            "SELECT id FROM fontes_dados WHERE codigo=?", (source_code,)
        ).fetchone()["id"])

        conn.execute(
            """INSERT INTO conjuntos_referencia
               (codigo, versao, descricao, tipo, periodo_inicio, periodo_fim, completo,
                status, fonte_id, importado_em, checksum, observacoes)
               VALUES (?, ?, ?, ?, ?, ?, 1, ?, ?, ?, ?, ?)""",
            (codigo_conjunto, versao, descricao, tipo, period_start, period_end, dataset_status,
             source_id, now, checksum,
             "Cobertura conferida pelo importador apenas no período/faixa declarada; não implica cobertura histórica global."),
        )
        dataset_id = int(conn.execute(
            "SELECT id FROM conjuntos_referencia WHERE codigo=? AND versao=?",
            (codigo_conjunto, versao),
        ).fetchone()["id"])

        if tipo == "FATOR_CORRECAO_SALARIOS":
            if not data_referencia:
                raise ValueError("Informe o mês de referência da tabela de atualização (AAAA-MM).")
            reference_month = _competence(data_referencia)
            competencies = [item["competencia"] for item in prepared]
            placeholders = ",".join("?" for _ in competencies)
            existing = int(conn.execute(
                f"SELECT COUNT(*) FROM fatores_correcao_salarios WHERE data_referencia=? "
                f"AND competencia IN ({placeholders})",
                [reference_month, *competencies],
            ).fetchone()[0]) if competencies else 0
            if existing and not substituir_competencias:
                raise ValueError(
                    f"{existing} fator(es) já existem para a referência {reference_month}. "
                    "Confirme explicitamente a substituição para importar uma revisão."
                )
            for item in prepared:
                conn.execute(
                    """INSERT INTO fatores_correcao_salarios
                       (competencia, data_referencia, fator_correcao, conjunto_id, fonte_id, observacoes)
                       VALUES (?, ?, ?, ?, ?, ?)
                       ON CONFLICT(competencia, data_referencia) DO UPDATE SET
                         fator_correcao=excluded.fator_correcao,
                         conjunto_id=excluded.conjunto_id,
                         fonte_id=excluded.fonte_id,
                         observacoes=excluded.observacoes""",
                    (item["competencia"], reference_month, str(item["fator_correcao"]),
                     dataset_id, source_id,
                     f"Conjunto {codigo_conjunto}/{versao}; SHA-256 {checksum}."),
                )
        elif tipo in {"INPC_MENSAL", "SALARIO_MINIMO", "TETO_RGPS"}:
            table = {"INPC_MENSAL": "inpc_mensal", "SALARIO_MINIMO": "salario_minimo", "TETO_RGPS": "teto_rgps"}[tipo]
            competencies = [item["competencia"] for item in prepared]
            placeholders = ",".join("?" for _ in competencies)
            existing = int(conn.execute(
                f"SELECT COUNT(*) FROM {table} WHERE competencia IN ({placeholders})",
                competencies,
            ).fetchone()[0]) if competencies else 0
            if existing and not substituir_competencias:
                raise ValueError(
                    f"{existing} competência(s) já existem em {table}. "
                    "Crie uma nova versão e confirme explicitamente a substituição."
                )

            if tipo == "INPC_MENSAL":
                for item in prepared:
                    conn.execute(
                        """INSERT INTO inpc_mensal
                           (competencia, numero_indice, variacao_mensal, base_indice, conjunto_id, fonte_id, observacoes)
                           VALUES (?, ?, ?, ?, ?, ?, ?)
                           ON CONFLICT(competencia) DO UPDATE SET
                             numero_indice=excluded.numero_indice,
                             variacao_mensal=excluded.variacao_mensal,
                             base_indice=excluded.base_indice, conjunto_id=excluded.conjunto_id,
                             fonte_id=excluded.fonte_id, observacoes=excluded.observacoes""",
                        (item["competencia"], item["numero_indice"], item["variacao_mensal"],
                         base_indice, dataset_id, source_id, f"Conjunto {codigo_conjunto}/{versao}; SHA-256 {checksum}."),
                    )
            else:
                for item in prepared:
                    conn.execute(
                        f"""INSERT INTO {table}
                            (competencia, valor_centavos, conjunto_id, fonte_id, fundamento_legal)
                            VALUES (?, ?, ?, ?, ?)
                            ON CONFLICT(competencia) DO UPDATE SET
                              valor_centavos=excluded.valor_centavos, conjunto_id=excluded.conjunto_id,
                              fonte_id=excluded.fonte_id, fundamento_legal=excluded.fundamento_legal""",
                        (item["competencia"], item["valor_centavos"], dataset_id, source_id,
                         item.get("fundamento_legal") or fundamento_legal or ""),
                    )
        else:
            for item in prepared:
                conn.execute(
                    """INSERT INTO tabua_mortalidade
                       (ano_tabu, sexo, idade, expectativa_vida, prob_morte_por_mil,
                        sobreviventes, conjunto_id, fonte_id)
                       VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
                    (item["ano_tabu"], item["sexo"], item["idade"], item["expectativa_vida"],
                     item["prob_morte_por_mil"], item["sobreviventes"], dataset_id, source_id),
                )

    return {
        "tipo": tipo, "conjunto_id": dataset_id, "codigo": codigo_conjunto, "versao": versao,
        "registros_importados": len(prepared), "periodo_inicio": period_start, "periodo_fim": period_end,
        "data_referencia": data_referencia if tipo == "FATOR_CORRECAO_SALARIOS" else None,
        "completo_no_periodo_declarado": True, "sha256": checksum, "status": dataset_status,
    }
