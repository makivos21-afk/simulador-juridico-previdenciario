"""Importação dos fatores oficiais mensais do MPS para salário-de-benefício.

A tabela de referência é publicada mensalmente pelo Ministério da Previdência
Social em XLSX, com fundamento no art. 33 do Decreto 3.048/1999. O módulo
identifica o arquivo pelo próprio catálogo oficial, lê a coluna de fator/índice
e grava uma tabela por competência e mês de referência. Não calcula fatores
pela variação do INPC nem preenche lacunas por estimativa.
"""
from __future__ import annotations

import csv
import hashlib
import io
import re
import unicodedata
import urllib.request
import zipfile
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from html.parser import HTMLParser
from pathlib import Path
from typing import Any
from urllib.parse import urljoin, urlparse

from openpyxl import load_workbook

from database import Database
from importador_tabelas import importar_tabela_csv

MPS_INDEX_URL = (
    "https://www.gov.br/previdencia/pt-br/assuntos/previdencia-social/"
    "legislacao/indice-de-atualizacao-das-contribuicoes-para-calculo-do-salario-de-beneficio"
)
MPS_ARCHIVE_BASE = (
    "https://www.gov.br/previdencia/pt-br/assuntos/previdencia-social/arquivos/"
)
FILENAME_RE = re.compile(r"fatores_de_atualizacao_(\d{2})_(\d{4})_art_33\.xlsx$", re.I)
MONTHS = {
    "jan": 1, "janeiro": 1,
    "fev": 2, "fevereiro": 2,
    "mar": 3, "marco": 3,
    "abr": 4, "abril": 4,
    "mai": 5, "maio": 5,
    "jun": 6, "junho": 6,
    "jul": 7, "julho": 7,
    "ago": 8, "agosto": 8,
    "set": 9, "setembro": 9,
    "out": 10, "outubro": 10,
    "nov": 11, "novembro": 11,
    "dez": 12, "dezembro": 12,
}
START_COMPETENCE = "1994-07"
MAX_XLSX_BYTES = 25 * 1024 * 1024


class MPSFactorError(ValueError):
    """Planilha ausente, ambígua ou inválida."""


class _LinkParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.hrefs: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag.lower() != "a":
            return
        values = dict(attrs)
        href = values.get("href")
        if href:
            self.hrefs.append(href)


def _norm(value: Any) -> str:
    raw = unicodedata.normalize("NFKD", str(value or ""))
    return "".join(ch for ch in raw if not unicodedata.combining(ch)).strip().lower()


def _month_from_value(value: Any) -> str | None:
    if isinstance(value, (datetime, date)):
        return f"{value.year:04d}-{value.month:02d}"
    raw = _norm(value)
    if not raw:
        return None

    numeric = re.fullmatch(r"(\d{1,2})[./-](\d{2,4})", raw)
    if numeric:
        month, year = int(numeric.group(1)), int(numeric.group(2))
        if year < 100:
            year += 1900 if year >= 90 else 2000
        if 1 <= month <= 12 and 1900 <= year <= 2100:
            return f"{year:04d}-{month:02d}"

    textual = re.fullmatch(r"([a-z]{3,9})\s*/\s*(\d{2,4})", raw)
    if textual:
        month = MONTHS.get(textual.group(1))
        year = int(textual.group(2))
        if year < 100:
            year += 1900 if year >= 90 else 2000
        if month and 1900 <= year <= 2100:
            return f"{year:04d}-{month:02d}"
    return None


def reference_month_from_filename(filename: str | Path) -> str:
    match = FILENAME_RE.search(Path(filename).name)
    if not match:
        raise MPSFactorError(
            "O nome do arquivo não informa o mês de referência MPS esperado "
            "(fatores_de_atualizacao_MM_AAAA_art_33.xlsx)."
        )
    month, year = int(match.group(1)), int(match.group(2))
    if not 1 <= month <= 12:
        raise MPSFactorError("Mês de referência inválido no nome do arquivo.")
    return f"{year:04d}-{month:02d}"


def latest_mps_factor_url(
    page_html: str,
    *,
    index_url: str = MPS_INDEX_URL,
    not_after: str | None = None,
) -> tuple[str, str]:
    """Localiza o arquivo mais recente listado no catálogo oficial do MPS."""
    parser = _LinkParser()
    parser.feed(page_html)
    candidates: list[tuple[str, str]] = []
    for href in parser.hrefs:
        url = urljoin(index_url, href)
        parsed = urlparse(url)
        host = (parsed.hostname or "").lower()
        if parsed.scheme != "https" or not (host == "gov.br" or host.endswith(".gov.br")):
            continue
        month = reference_month_from_filename(Path(parsed.path).name) if FILENAME_RE.search(Path(parsed.path).name) else None
        if not month:
            continue
        if not_after and month > not_after:
            continue
        candidates.append((month, url))
    if not candidates:
        raise MPSFactorError(
            "O catálogo oficial não apresentou planilha de fatores no período permitido."
        )
    return max(candidates, key=lambda item: item[0])


def _validate_official_url(url: str) -> None:
    parsed = urlparse(url)
    host = (parsed.hostname or "").lower()
    if parsed.scheme != "https" or not (host == "gov.br" or host.endswith(".gov.br")):
        raise MPSFactorError("A consulta deve ocorrer exclusivamente em domínio oficial gov.br.")


def mps_factor_url_for_reference(
    page_html: str,
    reference_month: str,
    *,
    index_url: str = MPS_INDEX_URL,
) -> str:
    """Localiza exatamente o mês de referência solicitado no catálogo oficial."""
    if not re.fullmatch(r"\d{4}-\d{2}", reference_month):
        raise MPSFactorError("Referência deve estar no formato AAAA-MM.")
    parser = _LinkParser()
    parser.feed(page_html)
    for href in parser.hrefs:
        url = urljoin(index_url, href)
        parsed = urlparse(url)
        host = (parsed.hostname or "").lower()
        filename = Path(parsed.path).name
        if parsed.scheme != "https" or not (host == "gov.br" or host.endswith(".gov.br")):
            continue
        match = FILENAME_RE.search(filename)
        if not match:
            continue
        candidate = f"{int(match.group(2)):04d}-{int(match.group(1)):02d}"
        if candidate == reference_month:
            return url
    raise MPSFactorError(
        f"O catálogo oficial consultado não apresenta uma planilha para a referência {reference_month}. "
        "Não será usada uma tabela de outro mês como substituta."
    )


def _download_page(url: str, timeout: int = 30) -> bytes:
    _validate_official_url(url)
    request = urllib.request.Request(
        url,
        headers={
            "User-Agent": "SimuladorJuridicoPrevidenciario/0.5.0",
            "Accept": "text/html,application/xhtml+xml",
        },
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            final = urlparse(response.geturl())
            _validate_official_url(response.geturl())
            payload = response.read(5 * 1024 * 1024 + 1)
    except Exception as exc:
        if isinstance(exc, MPSFactorError):
            raise
        raise MPSFactorError(f"Não foi possível consultar o catálogo oficial MPS: {exc}") from exc
    if len(payload) > 5 * 1024 * 1024:
        raise MPSFactorError("A página oficial excede o limite permitido.")
    return payload


def _download(url: str, timeout: int = 45) -> bytes:
    _validate_official_url(url)
    request = urllib.request.Request(
        url,
        headers={
            "User-Agent": "SimuladorJuridicoPrevidenciario/0.5.0 (atualização de índices oficiais)",
            "Accept": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet,*/*",
        },
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            final = urlparse(response.geturl())
            final_host = (final.hostname or "").lower()
            if final.scheme != "https" or not (final_host == "gov.br" or final_host.endswith(".gov.br")):
                raise MPSFactorError("O redirecionamento saiu do domínio oficial gov.br.")
            payload = response.read(MAX_XLSX_BYTES + 1)
    except Exception as exc:
        if isinstance(exc, MPSFactorError):
            raise
        raise MPSFactorError(f"Não foi possível baixar a tabela oficial MPS: {exc}") from exc
    if len(payload) > MAX_XLSX_BYTES:
        raise MPSFactorError("A planilha excede o limite de tamanho permitido.")
    if not payload.startswith(b"PK"):
        raise MPSFactorError("O endereço oficial não retornou um arquivo XLSX válido.")
    return payload


def baixar_ultima_planilha_mps(
    *,
    fetch: Any = _download,
    page_fetch: Any = None,
    not_after: str | None = None,
) -> tuple[str, str, bytes]:
    """Baixa a última planilha listada no catálogo oficial."""
    if page_fetch is None:
        page_payload = _download_page(MPS_INDEX_URL)
    else:
        page_payload = page_fetch(MPS_INDEX_URL)
    if isinstance(page_payload, bytes):
        page_html = page_payload.decode("utf-8", errors="replace")
    else:
        page_html = str(page_payload)
    reference_month, url = latest_mps_factor_url(
        page_html, not_after=not_after
    )
    return reference_month, url, fetch(url)


def baixar_planilha_mps_referencia(
    reference_month: str,
    *,
    page_fetch: Any = None,
    file_fetch: Any = _download,
) -> tuple[str, bytes]:
    """Baixa somente a planilha da referência exata; não usa mês aproximado."""
    if page_fetch is None:
        page_bytes = _download_page(MPS_INDEX_URL)
    else:
        page_bytes = page_fetch(MPS_INDEX_URL)
    page_html = page_bytes.decode("utf-8", errors="replace") if isinstance(page_bytes, bytes) else str(page_bytes)
    url = mps_factor_url_for_reference(page_html, reference_month)
    return url, file_fetch(url)


def _decimal_factor(value: Any, sheet: str, row: int) -> Decimal | None:
    if value is None or (isinstance(value, str) and not value.strip()):
        return None
    if isinstance(value, bool):
        return None
    raw = str(value).strip().replace(" ", "")
    if "," in raw:
        raw = raw.replace(".", "").replace(",", ".")
    try:
        number = Decimal(raw)
    except InvalidOperation:
        return None
    if number <= 0 or number > Decimal("1000000"):
        raise MPSFactorError(f"Fator fora do intervalo permitido em {sheet}, linha {row}.")
    return number


def _collect_factor_tables(workbook: Any) -> list[dict[str, Decimal]]:
    tables: list[dict[str, Decimal]] = []
    for worksheet in workbook.worksheets:
        max_header = min(worksheet.max_row or 0, 30)
        for header_row in range(1, max_header + 1):
            headers = [
                _norm(worksheet.cell(header_row, column).value)
                for column in range(1, (worksheet.max_column or 0) + 1)
            ]
            factor_columns = [
                index + 1 for index, header in enumerate(headers)
                if ("indice" in header or "fator" in header)
                and not any(term in header for term in ("remuneracao", "salario", "contribuicao"))
            ]
            if not factor_columns:
                continue
            month_columns = [
                index + 1 for index, header in enumerate(headers)
                if header in {"mes", "competencia", "competencia mensal"}
                or header.startswith("mes ")
            ]
            for factor_column in factor_columns:
                values: dict[str, Decimal] = {}
                for row_number in range(header_row + 1, (worksheet.max_row or 0) + 1):
                    row_values = [
                        worksheet.cell(row_number, column).value
                        for column in range(1, (worksheet.max_column or 0) + 1)
                    ]
                    competence = None
                    for column in month_columns:
                        competence = _month_from_value(row_values[column - 1])
                        if competence:
                            break
                    if competence is None:
                        for value in row_values:
                            competence = _month_from_value(value)
                            if competence:
                                break
                    if competence is None:
                        continue
                    factor = _decimal_factor(
                        row_values[factor_column - 1], worksheet.title, row_number
                    )
                    if factor is None:
                        continue
                    if competence in values and values[competence] != factor:
                        raise MPSFactorError(
                            f"Competência duplicada com fatores divergentes: {competence}."
                        )
                    values[competence] = factor
                if values:
                    tables.append(values)
    # Algumas versões podem exibir duas tabelas equivalentes (fator simplificado
    # e índice da remuneração). Preferir a cobertura mais longa, mas não escolher
    # silenciosamente entre colunas com os mesmos meses e fatores diferentes.
    return tables


def parse_mps_factor_xlsx(
    payload: bytes,
    *,
    reference_month: str,
) -> dict[str, Decimal]:
    """Extrai fatores da coluna Índice/Fator, exigindo série mensal contínua."""
    if not payload or len(payload) > MAX_XLSX_BYTES or not payload.startswith(b"PK"):
        raise MPSFactorError("Arquivo XLSX ausente, inválido ou acima do limite.")
    if not re.fullmatch(r"\d{4}-\d{2}", reference_month):
        raise MPSFactorError("Mês de referência deve estar no formato AAAA-MM.")
    try:
        workbook = load_workbook(io.BytesIO(payload), read_only=True, data_only=True)
    except Exception as exc:
        raise MPSFactorError(f"Não foi possível ler o XLSX MPS: {exc}") from exc
    try:
        tables = _collect_factor_tables(workbook)
    finally:
        workbook.close()
    if not tables:
        raise MPSFactorError(
            "Não foi localizada tabela com coluna Mês e Índice/Fator. "
            "A planilha não foi importada para evitar interpretação incorreta."
        )
    tables.sort(key=lambda item: (len(item), max(item)))
    factors = tables[-1]
    if len(tables) > 1:
        largest = tables[-1]
        for candidate in tables[:-1]:
            overlap = set(candidate).intersection(largest)
            if any(candidate[key] != largest[key] for key in overlap):
                raise MPSFactorError(
                    "A planilha contém tabelas/colunas de fatores divergentes; "
                    "é necessária conferência manual."
                )
    start, end = min(factors), max(factors)
    if start != START_COMPETENCE:
        raise MPSFactorError(
            f"A tabela começa em {start}, mas o esperado para o PBC é {START_COMPETENCE}."
        )
    if end > reference_month:
        raise MPSFactorError(
            f"A planilha contém competência {end} posterior à referência {reference_month}."
        )
    year, month = map(int, start.split("-"))
    expected: list[str] = []
    current_year, current_month = year, month
    end_year, end_month = map(int, end.split("-"))
    while (current_year, current_month) <= (end_year, end_month):
        expected.append(f"{current_year:04d}-{current_month:02d}")
        current_month += 1
        if current_month == 13:
            current_month = 1
            current_year += 1
    actual = sorted(factors)
    if actual != expected:
        missing = sorted(set(expected) - set(actual))
        raise MPSFactorError(
            "A tabela oficial tem lacunas mensais: " + ", ".join(missing[:12]) + "."
        )
    return dict(sorted(factors.items()))


def importar_planilha_mps(
    database: Database,
    payload: bytes,
    *,
    reference_month: str,
    source_url: str,
    original_filename: str,
    substituir_competencias: bool = False,
) -> dict[str, Any]:
    """Converte XLSX oficial em CSV temporário e importa por referência mensal."""
    factors = parse_mps_factor_xlsx(payload, reference_month=reference_month)
    source_hash = hashlib.sha256(payload).hexdigest()
    csv_stream = io.StringIO(newline="")
    writer = csv.DictWriter(
        csv_stream, fieldnames=["competencia", "fator_correcao"], delimiter=";",
        lineterminator="\n",
    )
    writer.writeheader()
    writer.writerows(
        {"competencia": competence, "fator_correcao": format(value, "f")}
        for competence, value in factors.items()
    )
    csv_payload = csv_stream.getvalue().encode("utf-8")

    from tempfile import NamedTemporaryFile
    with NamedTemporaryFile("wb", suffix=".csv", delete=False) as temp_csv:
        temp_csv.write(csv_payload)
        csv_path = Path(temp_csv.name)
    code = f"MPS_FATORES_ART33_{reference_month.replace('-', '_')}"
    version = f"mps_{reference_month.replace('-', '')}_{source_hash[:12]}"
    csv_checksum = hashlib.sha256(csv_payload).hexdigest()
    with database.connection() as conn:
        existing_set = conn.execute(
            "SELECT id, checksum FROM conjuntos_referencia WHERE codigo=? AND versao=?",
            (code, version),
        ).fetchone()
        if existing_set:
            existing_count = conn.execute(
                "SELECT COUNT(*) FROM fatores_correcao_salarios "
                "WHERE conjunto_id=? AND data_referencia=?",
                (int(existing_set["id"]), reference_month),
            ).fetchone()[0]
            if str(existing_set["checksum"]).lower() == csv_checksum and int(existing_count) == len(factors):
                return {
                    "referencia": reference_month,
                    "competencia_inicial": min(factors),
                    "competencia_final": max(factors),
                    "fatores_importados": len(factors),
                    "sha256_xlsx": source_hash,
                    "nome_arquivo": original_filename,
                    "url_fonte": source_url,
                    "ja_estava_importado": True,
                    "resultado_importacao": None,
                }
            raise MPSFactorError(
                "Existe um conjunto com a mesma versão, mas o conteúdo gravado não corresponde ao XLSX."
            )
    try:
        result = importar_tabela_csv(
            database,
            csv_path,
            tipo="FATOR_CORRECAO_SALARIOS",
            codigo_conjunto=code,
            versao=version,
            descricao=(
                "Fatores oficiais de atualização das contribuições para cálculo do "
                f"salário-de-benefício — referência {reference_month}"
            ),
            periodo_inicio=min(factors),
            periodo_fim=max(factors),
            data_referencia=reference_month,
            orgao="Ministério da Previdência Social",
            titulo_fonte=(
                "Índice de atualização das contribuições para cálculo do salário-de-benefício "
                f"— {reference_month}"
            ),
            url_fonte=source_url,
            fundamento_legal="Art. 33 do Decreto nº 3.048/1999; planilha oficial MPS.",
            oficial=True,
            substituir_competencias=substituir_competencias,
        )
    finally:
        csv_path.unlink(missing_ok=True)

    return {
        "referencia": reference_month,
        "competencia_inicial": min(factors),
        "competencia_final": max(factors),
        "fatores_importados": len(factors),
        "sha256_xlsx": source_hash,
        "nome_arquivo": original_filename,
        "url_fonte": source_url,
        "ja_estava_importado": False,
        "resultado_importacao": result,
    }


def baixar_e_importar_ultima_tabela_mps(
    database: Database,
    *,
    not_after: str | None = None,
    page_fetch: Any = None,
    file_fetch: Any = _download,
) -> dict[str, Any]:
    """Baixa do catálogo oficial e importa a tabela mais recente disponível."""
    if page_fetch is None:
        page_bytes = _download_page(MPS_INDEX_URL)
    else:
        page_bytes = page_fetch(MPS_INDEX_URL)
    page_html = page_bytes.decode("utf-8", errors="replace") if isinstance(page_bytes, bytes) else str(page_bytes)
    reference, url = latest_mps_factor_url(page_html, not_after=not_after)
    payload = file_fetch(url)
    return importar_planilha_mps(
        database,
        payload,
        reference_month=reference,
        source_url=url,
        original_filename=Path(urlparse(url).path).name,
    )
