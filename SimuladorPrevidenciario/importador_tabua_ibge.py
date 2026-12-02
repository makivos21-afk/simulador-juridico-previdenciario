"""Importação da tábua IBGE de ambos os sexos para o fator previdenciário RGPS."""
from __future__ import annotations

import hashlib
import re
import unicodedata
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any

from openpyxl import load_workbook

from database import Database

IBGE_TABUA_2025_URL = (
    "https://ftp.ibge.gov.br/Tabuas_Completas_de_Mortalidade/"
    "Tabuas_Completas_de_Mortalidade_2025/xlsx/ambos_os_sexos.xlsx"
)
IBGE_TABUA_2025_SOURCE = "IBGE_TABUA_RGPS_2025_AMBOS"
EXPECTED_AGES = tuple(range(81))


def _norm(value: Any) -> str:
    raw = unicodedata.normalize("NFKD", str(value or ""))
    raw = "".join(ch for ch in raw if not unicodedata.combining(ch))
    return re.sub(r"[^a-z0-9]+", " ", raw.casefold()).strip()


def _decimal(value: Any, field: str) -> Decimal:
    if value is None or str(value).strip() == "":
        raise ValueError(f"Valor ausente em {field}.")
    raw = str(value).strip().replace(" ", "")
    if isinstance(value, str) and "," in raw:
        raw = raw.replace(".", "").replace(",", ".")
    try:
        result = Decimal(raw)
    except InvalidOperation as exc:
        raise ValueError(f"Valor inválido em {field}: {value!r}.") from exc
    if not result.is_finite():
        raise ValueError(f"Valor não finito em {field}.")
    return result


def _find_table(workbook) -> tuple[list[dict[str, Any]], str]:
    for sheet in workbook.worksheets:
        max_header = min(sheet.max_row or 0, 50)
        max_col = sheet.max_column or 0
        for header_row in range(1, max_header + 1):
            headers = [sheet.cell(header_row, c).value for c in range(1, max_col + 1)]
            next_headers = [sheet.cell(header_row + 1, c).value for c in range(1, max_col + 1)]
            combined = [
                _norm(headers[idx]) + " " + _norm(next_headers[idx])
                for idx in range(len(headers))
            ]
            age_col = next((
                idx for idx, val in enumerate(combined)
                if "idade" in val or _norm(headers[idx]) in {"x", "idade x"}
            ), None)
            exp_col = next((
                idx for idx, val in enumerate(combined)
                if ("expectativa" in val and "vida" in val)
                or _norm(headers[idx]) == "ex"
                or _norm(next_headers[idx]) == "ex"
            ), None)
            if age_col is None or exp_col is None or age_col == exp_col:
                continue

            records: dict[int, Decimal] = {}
            for row in sheet.iter_rows(
                min_row=header_row + 1,
                max_col=max(age_col, exp_col) + 1,
                values_only=True,
            ):
                age_value = row[age_col] if age_col < len(row) else None
                exp_value = row[exp_col] if exp_col < len(row) else None
                if age_value is None:
                    continue
                try:
                    age_num = _decimal(age_value, "idade")
                except ValueError:
                    continue
                if age_num != age_num.to_integral_value():
                    continue
                age = int(age_num)
                if age < 0 or age > 80:
                    continue
                expectation = _decimal(exp_value, "expectativa de vida")
                if expectation <= 0 or expectation > Decimal("150"):
                    raise ValueError(f"Expectativa de vida fora do intervalo na idade {age}.")
                if age in records:
                    raise ValueError(f"Idade duplicada na planilha IBGE: {age}.")
                records[age] = expectation
            if records:
                actual = tuple(sorted(records))
                if actual != EXPECTED_AGES:
                    missing = sorted(set(EXPECTED_AGES) - set(actual))
                    raise ValueError(
                        "A tábua IBGE deve conter todas as idades exatas de 0 a 80. "
                        f"Idades ausentes: {missing[:12]}."
                    )
                return [
                    {"idade": age, "expectativa_sobrevida": records[age]}
                    for age in EXPECTED_AGES
                ], sheet.title
    raise ValueError(
        "Não foi localizado o cabeçalho de idade exata e expectativa de vida. "
        "Use o arquivo oficial XLSX 'ambos os sexos' do IBGE."
    )


def importar_tabua_mortalidade_rgps_xlsx(
    database: Database,
    arquivo: str | Path,
    *,
    ano_tabu: int = 2025,
) -> dict[str, Any]:
    """Valida e importa a tábua unissex oficial por idade exata."""
    if int(ano_tabu) != 2025:
        raise ValueError("Esta versão está vinculada à tábua oficial IBGE 2025.")
    path = Path(arquivo).expanduser().resolve()
    if not path.is_file():
        raise FileNotFoundError(f"Arquivo não encontrado: {path}")
    if "ambos_os_sexos" not in path.stem.casefold():
        raise ValueError(
            "Apenas a planilha oficial 'ambos_os_sexos.xlsx' pode alimentar o fator previdenciário RGPS."
        )
    raw = path.read_bytes()
    if not raw:
        raise ValueError("A planilha IBGE está vazia.")
    checksum = hashlib.sha256(raw).hexdigest()
    try:
        workbook = load_workbook(path, read_only=True, data_only=True)
    except Exception as exc:
        raise ValueError("Não foi possível abrir a planilha XLSX do IBGE.") from exc
    try:
        records, sheet_name = _find_table(workbook)
    finally:
        workbook.close()

    version = f"2025-xlsx-{checksum[:12]}"
    description = (
        "Tábua completa de mortalidade IBGE 2025 — ambos os sexos, "
        "expectativa de vida por idade exata de 0 a 80 anos"
    )
    notes = (
        f"Importação XLSX validada; planilha {sheet_name}; 81 idades exatas (0–80); "
        f"SHA-256 {checksum}. Fonte: arquivo oficial IBGE ambos_os_sexos.xlsx."
    )
    with database.connection() as conn:
        source_id = database._insert_source(conn, IBGE_TABUA_2025_SOURCE)
        dataset_id = database._insert_dataset(
            conn,
            code="TABUA_IBGE_RGPS_AMBOS",
            version=version,
            description=description,
            data_type="TABUA_MORTALIDADE_RGPS",
            period_start="0",
            period_end="80",
            source_id=source_id,
            notes=notes,
        )
        conn.execute(
            """UPDATE conjuntos_referencia
               SET completo=1, status='COMPLETO_NO_PERIODO_DECLARADO',
                   checksum=?, observacoes=?
               WHERE id=?""",
            (checksum, notes, dataset_id),
        )
        for item in records:
            conn.execute(
                """INSERT OR IGNORE INTO tabua_mortalidade_rgps
                   (ano_tabu, idade, expectativa_sobrevida, conjunto_id, fonte_id)
                   VALUES (?, ?, ?, ?, ?)""",
                (
                    int(ano_tabu), int(item["idade"]),
                    str(item["expectativa_sobrevida"]), dataset_id, source_id,
                ),
            )
        count = int(conn.execute(
            "SELECT COUNT(*) FROM tabua_mortalidade_rgps WHERE conjunto_id=?",
            (dataset_id,),
        ).fetchone()[0])
        if count != len(EXPECTED_AGES):
            raise RuntimeError("A importação não gravou as 81 idades esperadas; operação cancelada.")

    return {
        "ano_tabu": int(ano_tabu),
        "registros_importados": count,
        "periodo_inicio": 0,
        "periodo_fim": 80,
        "planilha": sheet_name,
        "sha256": checksum,
        "fonte_url": IBGE_TABUA_2025_URL,
        "conjunto_id": dataset_id,
        "status": "COMPLETO_NO_PERIODO_DECLARADO",
    }
