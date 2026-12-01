"""Consulta e consolidação de séries oficiais para bases previdenciárias.

Fontes:
- IBGE/SIDRA, tabela 1736, variáveis 2289 (número-índice) e 44 (variação mensal).
- Banco Central do Brasil, SGS 1619 (salário mínimo mensal).
- MPS/AEPS 2017, MPS/AEPS 2025 e Portaria Interministerial MPS/MF 13/2026 (teto RGPS).

O módulo gera CSVs de atualização offline. Não altera o banco de clientes e não
envia dados pessoais para a internet.
"""
from __future__ import annotations

import csv
import hashlib
import io
import json
import re
import urllib.parse
import urllib.request
import zipfile
from datetime import date, datetime
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from pathlib import Path
from typing import Any, Callable

START_MONTH = "1994-07"
SIDRA_TABLE = "1736"
SIDRA_INDEX_VARIABLE = "2289"
SIDRA_VARIATION_VARIABLE = "44"
BCB_MINIMUM_WAGE_SERIES = "1619"

SOURCE_AEPS_2017 = (
    "https://www.gov.br/previdencia/pt-br/outros/imagens/2019/04/"
    "aeps2017suphist.pdf/@@download/file"
)
SOURCE_AEPS_2025 = (
    "https://www.gov.br/previdencia/pt-br/assuntos/previdencia-social/arquivos/"
    "copy_of_aeps-2025/secao-i-beneficios/apresentacao-beneficios"
)
SOURCE_PORTARIA_2026 = (
    "https://www.gov.br/previdencia/pt-br/assuntos/rpps/legislacao-dos-rpps/"
    "arquivos/2025/PortariaInterministerialMPSMF13de9dejaneirode2026.pdf/@@download/file"
)
SOURCE_SIDRA_TABLE = "https://sidra.ibge.gov.br/tabela/1736"
SOURCE_BCB_SERIES = (
    "https://www3.bcb.gov.br/sgspub/consultarvalores/consultarValoresSeries.do"
    "?method=consultarSeries&series=1619"
)


# Limite máximo do salário-de-contribuição (centavos), extraído da coluna
# "Limite Máximo do Salário-de-Contribuição" da tabela 1.1 do AEPS 2017.
# Os intervalos reproduzem mudanças intranuais, não apenas valores anuais.
CEILING_RANGES: tuple[tuple[str, str, int], ...] = (
    ("1994-07", "1995-04", 58286),
    ("1995-05", "1996-04", 83266),
    ("1996-05", "1997-05", 95756),
    ("1997-06", "1998-05", 103187),
    ("1998-06", "1998-11", 108150),
    ("1998-12", "1999-05", 120000),
    ("1999-06", "2000-05", 125532),
    ("2000-06", "2001-05", 132825),
    ("2001-06", "2002-05", 143000),
    ("2002-06", "2003-05", 156156),
    ("2003-06", "2004-01", 186934),
    ("2004-02", "2004-04", 240000),
    ("2004-05", "2005-04", 250872),
    ("2005-05", "2006-03", 266815),
    ("2006-04", "2006-07", 280156),
    ("2006-08", "2007-03", 280182),
    ("2007-04", "2008-02", 289428),
    ("2008-03", "2009-01", 303899),
    ("2009-02", "2009-12", 321890),
    ("2010-01", "2010-12", 346740),
    ("2011-01", "2011-02", 368966),
    ("2011-03", "2011-12", 369174),
    ("2012-01", "2012-12", 391620),
    ("2013-01", "2013-12", 415900),
    ("2014-01", "2014-12", 439024),
    ("2015-01", "2015-12", 466375),
    ("2016-01", "2016-12", 518982),
    ("2017-01", "2017-12", 553131),
    ("2018-01", "2018-12", 564580),
    ("2019-01", "2019-12", 583945),
    ("2020-01", "2020-12", 610106),
    ("2021-01", "2021-12", 643357),
    ("2022-01", "2022-12", 708722),
    ("2023-01", "2023-12", 750749),
    ("2024-01", "2024-12", 778602),
    ("2025-01", "2025-12", 815741),
    ("2026-01", "2026-12", 847555),
)


def month_key(year: int, month: int) -> str:
    if month < 1 or month > 12:
        raise ValueError("Mês inválido.")
    return f"{year:04d}-{month:02d}"


def add_months(month: str, offset: int) -> str:
    year, number = (int(part) for part in month.split("-"))
    absolute = year * 12 + number - 1 + offset
    new_year, month_index = divmod(absolute, 12)
    return month_key(new_year, month_index + 1)


def months_between(start: str, end: str) -> list[str]:
    if end < start:
        raise ValueError("Período final anterior ao inicial.")
    result: list[str] = []
    current = start
    while current <= end:
        result.append(current)
        current = add_months(current, 1)
    return result


def _decimal(raw: Any, label: str) -> Decimal:
    text = str(raw).strip()
    if not text or text in {"-", "...", "X"}:
        raise ValueError(f"Valor ausente ou indisponível em {label}.")
    # SIDRA usa ponto decimal; SGS pode usar vírgula decimal com ponto milhar.
    if "," in text:
        text = text.replace(".", "").replace(",", ".")
    try:
        return Decimal(text)
    except InvalidOperation as exc:
        raise ValueError(f"Número inválido em {label}: {raw!r}.") from exc


def _month_from_sidra_row(row: dict[str, Any]) -> str:
    for value in row.values():
        raw = str(value).strip()
        if re.fullmatch(r"\d{6}", raw):
            return month_key(int(raw[:4]), int(raw[4:]))
        if re.fullmatch(r"\d{4}-\d{2}", raw):
            year, month = raw.split("-")
            return month_key(int(year), int(month))
    raise ValueError("A resposta SIDRA não contém código de competência reconhecível.")


def parse_sidra_series(payload: Any) -> dict[str, Decimal]:
    """Converte a resposta JSON do SIDRA para {AAAA-MM: Decimal}."""
    if not isinstance(payload, list) or len(payload) < 2:
        raise ValueError("Resposta SIDRA vazia ou em formato inesperado.")
    output: dict[str, Decimal] = {}
    for row in payload[1:]:
        if not isinstance(row, dict) or "V" not in row:
            continue
        month = _month_from_sidra_row(row)
        if month in output:
            raise ValueError(f"Competência SIDRA duplicada: {month}.")
        output[month] = _decimal(row["V"], f"SIDRA {month}")
    if not output:
        raise ValueError("SIDRA não retornou valores utilizáveis.")
    return dict(sorted(output.items()))


def parse_bcb_minimum_wage(payload: Any) -> dict[str, int]:
    """Converte SGS 1619 para valores do salário mínimo em centavos."""
    if not isinstance(payload, list) or not payload:
        raise ValueError("Resposta do Banco Central vazia ou em formato inesperado.")
    output: dict[str, int] = {}
    for row in payload:
        if not isinstance(row, dict) or not row.get("data"):
            continue
        parsed_date = datetime.strptime(str(row["data"]), "%d/%m/%Y").date()
        competence = month_key(parsed_date.year, parsed_date.month)
        if competence in output:
            raise ValueError(f"Competência BCB duplicada: {competence}.")
        value = _decimal(row.get("valor"), f"SGS 1619 {competence}")
        cents = int((value * 100).quantize(Decimal("1"), rounding=ROUND_HALF_UP))
        if cents <= 0:
            raise ValueError(f"Salário mínimo inválido em {competence}.")
        output[competence] = cents
    if not output:
        raise ValueError("SGS 1619 não retornou valores utilizáveis.")
    return dict(sorted(output.items()))


def ensure_contiguous(values: dict[str, Any], start: str, label: str) -> str:
    actual = sorted(values)
    if not actual or actual[0] != start:
        raise ValueError(f"{label}: a série não começa em {start}.")
    expected = months_between(start, actual[-1])
    if actual != expected:
        missing = sorted(set(expected) - set(actual))
        raise ValueError(f"{label}: lacunas mensais detectadas: {missing[:12]}.")
    return actual[-1]


def build_ceiling_series(end_month: str) -> dict[str, int]:
    """Expande os intervalos oficiais de teto para uma série mensal."""
    output: dict[str, int] = {}
    for start, end, cents in CEILING_RANGES:
        for competence in months_between(start, end):
            if competence <= end_month:
                if competence in output:
                    raise ValueError(f"Faixa duplicada no teto RGPS: {competence}.")
                output[competence] = cents
    ensure_contiguous(output, START_MONTH, "Teto RGPS")
    if max(output) != end_month:
        raise ValueError(f"Teto RGPS não está documentado até {end_month}.")
    return dict(sorted(output.items()))


def _official_api_url(url: str) -> bool:
    parsed = urllib.parse.urlparse(url)
    host = (parsed.hostname or "").lower()
    return (
        parsed.scheme.lower() == "https"
        and (
            host == "ibge.gov.br" or host.endswith(".ibge.gov.br")
            or host == "bcb.gov.br" or host.endswith(".bcb.gov.br")
        )
    )


def _fetch_json(url: str, timeout: int = 45) -> Any:
    if not _official_api_url(url):
        raise ValueError("Consulta bloqueada: a API não pertence a domínio oficial IBGE ou BCB com HTTPS.")
    request = urllib.request.Request(
        url,
        headers={
            "Accept": "application/json",
            "User-Agent": "SimuladorJuridicoPrevidenciario/0.5.0 (consulta de fontes oficiais)",
        },
    )
    with urllib.request.urlopen(request, timeout=timeout) as response:
        if not _official_api_url(response.geturl()):
            raise ValueError("A API oficial redirecionou a consulta para domínio não autorizado.")
        return json.loads(response.read().decode("utf-8"))


def fetch_sidra(variable: str, end_period: str, fetch_json: Callable[[str], Any] = _fetch_json) -> dict[str, Decimal]:
    encoded = urllib.parse.quote(
        f"https://apisidra.ibge.gov.br/values/t/{SIDRA_TABLE}/n1/1/v/{variable}/p/199407-{end_period}?formato=json",
        safe=":/?=&",
    )
    payload = fetch_json(encoded)
    return parse_sidra_series(payload)


def fetch_bcb_minimum_wage(
    end_date: date,
    fetch_json: Callable[[str], Any] = _fetch_json,
) -> dict[str, int]:
    params = urllib.parse.urlencode({
        "formato": "json",
        "dataInicial": "01/07/1994",
        "dataFinal": end_date.strftime("%d/%m/%Y"),
    })
    url = f"https://api.bcb.gov.br/dados/serie/bcdata.sgs.{BCB_MINIMUM_WAGE_SERIES}/dados?{params}"
    return parse_bcb_minimum_wage(fetch_json(url))


def _csv_bytes(headers: list[str], rows: list[dict[str, Any]]) -> bytes:
    stream = io.StringIO(newline="")
    writer = csv.DictWriter(stream, fieldnames=headers, delimiter=";", lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
    return stream.getvalue().encode("utf-8")


def build_official_update_package(
    destination: str | Path,
    *,
    end_date: date | None = None,
    fetch_json: Callable[[str], Any] = _fetch_json,
) -> dict[str, Any]:
    """Gera ZIP de atualização com séries oficiais e faixas históricas do teto."""
    reference_date = end_date or date.today()
    sidra_end = reference_date.strftime("%Y%m")
    index = fetch_sidra(SIDRA_INDEX_VARIABLE, sidra_end, fetch_json)
    variation = fetch_sidra(SIDRA_VARIATION_VARIABLE, sidra_end, fetch_json)
    minimum_wage = fetch_bcb_minimum_wage(reference_date, fetch_json)

    index_end = ensure_contiguous(index, START_MONTH, "INPC número-índice SIDRA")
    variation_end = ensure_contiguous(variation, START_MONTH, "INPC variação SIDRA")
    if set(index) != set(variation):
        raise ValueError("As séries de número-índice e variação do INPC têm coberturas diferentes.")
    inpc_end = min(index_end, variation_end)
    minimum_end = ensure_contiguous(minimum_wage, START_MONTH, "Salário mínimo SGS 1619")
    # Não reduzir salário mínimo e teto ao último mês publicado do INPC.
    ceilings = build_ceiling_series(minimum_end)
    snapshot = datetime.now().strftime("%Y%m%d_%H%M%S")
    datasets: list[dict[str, Any]] = []

    def add_dataset(
        filename: str,
        dataset_type: str,
        code: str,
        title: str,
        description: str,
        orgao: str,
        source_title: str,
        source_url: str,
        start: str,
        end: str,
        csv_payload: bytes,
        legal_basis: str | None = None,
    ) -> None:
        datasets.append({
            "arquivo": filename,
            "tipo": dataset_type,
            "codigo_conjunto": code,
            "versao": f"snapshot_{snapshot}",
            "descricao": description,
            "orgao": orgao,
            "titulo_fonte": source_title,
            "url_fonte": source_url,
            "data_publicacao": None,
            "periodo_inicio": start,
            "periodo_fim": end,
            "fundamento_legal": legal_basis,
            "sha256": hashlib.sha256(csv_payload).hexdigest(),
            "registros": len(csv_payload.decode("utf-8").splitlines()) - 1,
        })
        file_payloads[filename] = csv_payload

    file_payloads: dict[str, bytes] = {}
    inpc_rows = [
        {
            "competencia": month,
            "numero_indice": format(index[month], "f"),
            "variacao_mensal": format(variation[month], "f"),
        }
        for month in sorted(index)
    ]
    add_dataset(
        "inpc_sidra_1736.csv", "INPC_MENSAL", "INPC_SIDRA_1736",
        "INPC mensal — número-índice e variação",
        "IBGE/SIDRA tabela 1736; número-índice variável 2289 e variação mensal variável 44. Base oficial do índice: dezembro de 1993 = 100.",
        "IBGE",
        "SIDRA/IBGE — Tabela 1736, INPC",
        SOURCE_SIDRA_TABLE,
        START_MONTH, inpc_end,
        _csv_bytes(["competencia", "numero_indice", "variacao_mensal"], inpc_rows),
        "Série estatística oficial do IBGE; variável 2289 e variável 44 da tabela 1736.",
    )

    minimum_rows = [
        {"competencia": month, "valor_centavos": cents}
        for month, cents in sorted(minimum_wage.items())
    ]
    add_dataset(
        "salario_minimo_sgs_1619.csv", "SALARIO_MINIMO", "SALARIO_MINIMO_SGS_1619",
        "Salário mínimo mensal — SGS 1619",
        "Série mensal do salário mínimo disponibilizada pelo Banco Central do Brasil via Sistema Gerenciador de Séries Temporais.",
        "Banco Central do Brasil",
        "BCB — SGS 1619, Salário mínimo",
        SOURCE_BCB_SERIES,
        START_MONTH, minimum_end,
        _csv_bytes(["competencia", "valor_centavos"], minimum_rows),
        "Série oficial BCB/SGS 1619; valores nominais mensais.",
    )

    ceiling_groups = [
        ("TETO_RGPS_AEPS_1994_2017", "Limite máximo RGPS — AEPS Suplemento Histórico 2017", "1994-07", "2017-12", SOURCE_AEPS_2017,
         "MPS/AEPS 2017, Suplemento Histórico, tabela 1.1, coluna Limite Máximo do Salário-de-Contribuição."),
        ("TETO_RGPS_AEPS_2018_2025", "Limite máximo RGPS — AEPS 2025", "2018-01", "2025-12", SOURCE_AEPS_2025,
         "MPS/AEPS 2025, apresentação da seção de benefícios: valores nominais anuais 2018–2025."),
        ("TETO_RGPS_PORTARIA_2026", "Limite máximo RGPS — Portaria MPS/MF 13/2026", "2026-01", "2026-12", SOURCE_PORTARIA_2026,
         "Portaria Interministerial MPS/MF nº 13, de 9 de janeiro de 2026."),
    ]
    for code, description, range_start, range_end, source_url, basis in ceiling_groups:
        segment = {
            month: value for month, value in ceilings.items()
            if range_start <= month <= min(range_end, minimum_end)
        }
        if not segment:
            continue
        first, last = min(segment), max(segment)
        expected = months_between(first, last)
        if list(sorted(segment)) != expected:
            raise ValueError(f"Lacuna na série de teto RGPS {first} a {last}.")
        rows = [{"competencia": month, "valor_centavos": value} for month, value in sorted(segment.items())]
        filename = code.lower() + ".csv"
        add_dataset(
            filename, "TETO_RGPS", code, description, description,
            "Ministério da Previdência Social",
            description, source_url,
            first, last,
            _csv_bytes(["competencia", "valor_centavos"], rows),
            basis,
        )

    manifest = {
        "formato": "SIMULADOR_PREVIDENCIARIO_ATUALIZACAO_BASES",
        "versao_formato": 1,
        "gerado_em": datetime.now().astimezone().isoformat(timespec="seconds"),
        "data_referencia_consulta": reference_date.isoformat(),
        "periodo_inicio_comum": START_MONTH,
        "cobertura": {"inpc_fim": inpc_end, "salario_minimo_fim": minimum_end, "teto_rgps_fim": minimum_end},
        "observacoes": [
            "Os CSVs foram obtidos de fontes oficiais identificadas no próprio manifesto.",
            "A cobertura declarada é limitada ao período de cada arquivo; não certifica por si só todos os dados necessários ao cálculo de RMI.",
            "O teto de 1994–2017 usa a coluna Limite Máximo do Salário-de-Contribuição do AEPS 2017.",
            "O teto 2018–2025 usa valores anuais constantes de janeiro a dezembro, conforme AEPS 2025.",
            "O teto 2026 usa a Portaria Interministerial MPS/MF nº 13/2026.",
            "A série INPC é consultada no SIDRA no momento da geração; o último mês disponível pode ser anterior ao mês de consulta.",
            "Nenhum cadastro, CPF, CNIS, banco de clientes ou documento local é incluído no pacote.",
        ],
        "conjuntos": datasets,
    }
    manifest_bytes = json.dumps(manifest, ensure_ascii=False, indent=2).encode("utf-8")

    target = Path(destination).expanduser().resolve()
    target.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(target, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=8) as archive:
        archive.writestr("manifesto.json", manifest_bytes)
        archive.writestr(
            "LEIA-ME.txt",
            "Pacote de atualização de séries oficiais do Simulador Jurídico Previdenciário.\n"
            "Confira manifesto, fontes, cobertura e SHA-256 antes de importar.\n"
            "O pacote contém dados públicos de referência; não contém dados pessoais de clientes.\n"
            "O pacote não libera RMI automaticamente: a correção legal dos salários e os demais módulos ainda precisam de homologação.\n",
        )
        for filename, payload in file_payloads.items():
            archive.writestr("csv/" + filename, payload)

    return {
        "arquivo": str(target),
        "periodo_inicio": START_MONTH,
        "periodo_fim_inpc": inpc_end, "periodo_fim_salario_minimo": minimum_end, "periodo_fim_teto": minimum_end,
        "conjuntos": len(datasets),
        "registros_inpc": len(index),
        "registros_salario_minimo": len(minimum_wage),
        "registros_teto": len(ceilings),
        "manifesto": manifest,
    }
