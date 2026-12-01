"""Consulta e importa fatores mensais oficiais do MPS para cálculo do salário-benefício.

A tabela do MPS (art. 33 do Decreto 3.048/1999) é a fonte primária dos fatores.
O INPC do IBGE permanece como série estatística separada e não é convertido aqui
em fator previdenciário. A importação é transacional e nunca preenche lacunas.
"""
from __future__ import annotations

from datetime import date, datetime, timezone
from decimal import Decimal, InvalidOperation
from hashlib import sha256
from html.parser import HTMLParser
from io import BytesIO
from pathlib import Path
import re
import unicodedata
from urllib.parse import unquote, urljoin, urlparse
from urllib.request import Request, urlopen
from typing import Any

from openpyxl import load_workbook

PAGINA_MPS = (
    "https://www.gov.br/previdencia/pt-br/assuntos/previdencia-social/"
    "legislacao/indice-de-atualizacao-das-contribuicoes-para-calculo-do-salario-de-beneficio"
)
COMPETENCIA_INICIAL_PBC = "1994-07"
MAX_XLSX_BYTES = 25 * 1024 * 1024
_ARQUIVO_RE = re.compile(
    r"fatores_de_atualizacao_(?P<mes>0[1-9]|1[0-2])_(?P<ano>20\d{2})_art_33\.xlsx$",
    re.IGNORECASE,
)
_MESES = {
    "jan": 1, "janeiro": 1, "fev": 2, "fevereiro": 2,
    "mar": 3, "marco": 3, "abril": 4, "abr": 4,
    "mai": 5, "maio": 5, "jun": 6, "junho": 6,
    "jul": 7, "julho": 7, "ago": 8, "agosto": 8,
    "set": 9, "setembro": 9, "out": 10, "outubro": 10,
    "nov": 11, "novembro": 11, "dez": 12, "dezembro": 12,
}


def _mes_ordinal(competencia: str) -> int:
    ano, mes = (int(x) for x in competencia.split("-"))
    if not 1 <= mes <= 12:
        raise ValueError(f"Competência inválida: {competencia}")
    return ano * 12 + mes - 1


def _ordinal_mes(valor: int) -> str:
    ano, mes0 = divmod(valor, 12)
    return f"{ano:04d}-{mes0 + 1:02d}"


def _normalizar(value: Any) -> str:
    raw = unicodedata.normalize("NFKD", str(value or ""))
    raw = "".join(c for c in raw if not unicodedata.combining(c))
    return re.sub(r"[^a-z0-9]+", "", raw.lower())


def _competencia_cell(value: Any) -> str | None:
    if isinstance(value, (datetime, date)):
        return f"{value.year:04d}-{value.month:02d}"
    if value is None:
        return None
    raw = str(value).strip().replace("\xa0", " ")
    if not raw:
        return None
    patterns = (
        (r"(?<!\d)(20\d{2}|19\d{2})[-/.](0?[1-9]|1[0-2])(?!\d)", True),
        (r"(?<!\d)(0?[1-9]|1[0-2])[-/.](19\d{2}|20\d{2})(?!\d)", False),
    )
    for pattern, year_first in patterns:
        match = re.search(pattern, raw)
        if match:
            year, month = match.groups() if year_first else (match.group(2), match.group(1))
            return f"{int(year):04d}-{int(month):02d}"
    match = re.search(r"([A-Za-zÀ-ÿ]{3,12})[ /.-]+(19\d{2}|20\d{2})", raw)
    if match:
        month = _MESES.get(_normalizar(match.group(1)))
        if month:
            return f"{int(match.group(2)):04d}-{month:02d}"
    match = re.search(r"(19\d{2}|20\d{2})[ /.-]+([A-Za-zÀ-ÿ]{3,12})", raw)
    if match:
        month = _MESES.get(_normalizar(match.group(2)))
        if month:
            return f"{int(match.group(1)):04d}-{month:02d}"
    return None


def _fator_decimal(value: Any) -> Decimal | None:
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, (int, float, Decimal)):
        try:
            number = Decimal(str(value))
        except InvalidOperation:
            return None
    else:
        raw = str(value).strip().replace("\xa0", "").replace(" ", "")
        if not raw:
            return None
        if "," in raw and "." in raw:
            raw = raw.replace(".", "").replace(",", ".") if raw.rfind(",") > raw.rfind(".") else raw.replace(",", "")
        elif "," in raw:
            raw = raw.replace(".", "").replace(",", ".")
        try:
            number = Decimal(raw)
        except InvalidOperation:
            return None
    if not number.is_finite() or number <= 0 or number > Decimal("1000000000"):
        return None
    return number


def _header_columns(rows: list[tuple[Any, ...]]) -> tuple[int, int, int] | None:
    for row_number, row in enumerate(rows[:40]):
        labels = [_normalizar(value) for value in row]
        competence_col = next((i for i, label in enumerate(labels) if (
            label in {"competencia", "mes", "mesano", "periodo", "mescompetencia"}
            or "competencia" in label
        )), None)
        factor_col = next((i for i, label in enumerate(labels) if (
            "fator" in label or "indiceatualizacao" in label or "coeficiente" in label
        )), None)
        if competence_col is not None and factor_col is not None and competence_col != factor_col:
            return row_number, competence_col, factor_col
    return None


def _add_factor(target: dict[str, Decimal], competence: str, factor: Decimal) -> None:
    if competence in target and target[competence] != factor:
        raise ValueError(f"Há fatores divergentes para a competência {competence} na planilha.")
    target[competence] = factor


def parsear_planilha_fatores(source: str | Path | bytes | bytearray) -> list[dict[str, Any]]:
    """Extrai pares competência/fator de um XLSX MPS e rejeita conflitos."""
    stream: Any = BytesIO(source) if isinstance(source, (bytes, bytearray)) else Path(source)
    try:
        workbook = load_workbook(stream, read_only=True, data_only=True)
    except Exception as exc:
        raise ValueError("O arquivo oficial não é uma planilha XLSX válida.") from exc
    extracted: dict[str, Decimal] = {}
    try:
        for sheet in workbook.worksheets:
            rows = list(sheet.iter_rows(values_only=True))
            header = _header_columns(rows)
            if header:
                header_row, competence_col, factor_col = header
                for row in rows[header_row + 1:]:
                    if max(competence_col, factor_col) >= len(row):
                        continue
                    competence = _competencia_cell(row[competence_col])
                    factor = _fator_decimal(row[factor_col])
                    if competence and factor is not None:
                        _add_factor(extracted, competence, factor)
                continue
            for row in rows:
                if not row:
                    continue
                month_cells = [(i, _competencia_cell(value)) for i, value in enumerate(row)]
                month_cells = [(i, comp) for i, comp in month_cells if comp]
                if len(month_cells) != 1:
                    continue
                month_col, competence = month_cells[0]
                candidates = [
                    (i, factor) for i, value in enumerate(row) if i != month_col
                    if (factor := _fator_decimal(value)) is not None
                ]
                adjacent = [item for item in candidates if item[0] == month_col + 1]
                if len(adjacent) == 1:
                    factor = adjacent[0][1]
                elif len(candidates) == 1:
                    factor = candidates[0][1]
                else:
                    continue
                _add_factor(extracted, competence, factor)
    finally:
        workbook.close()
    if not extracted:
        raise ValueError(
            "Não foi possível identificar as colunas de competência e fator na planilha do MPS. "
            "A importação foi interrompida para evitar interpretação incorreta."
        )
    return [
        {"competencia": competence, "fator_correcao": extracted[competence]}
        for competence in sorted(extracted)
    ]


class _LinksMPS(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.hrefs: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag.lower() == "a":
            href = dict(attrs).get("href")
            if href:
                self.hrefs.append(href)


def listar_planilhas_mps(html: str, pagina: str = PAGINA_MPS) -> dict[str, str]:
    parser = _LinksMPS()
    parser.feed(html)
    links: dict[str, str] = {}
    for href in parser.hrefs:
        url = urljoin(pagina, href)
        parsed = urlparse(url)
        host = (parsed.hostname or "").lower()
        if parsed.scheme != "https" or not (host == "gov.br" or host.endswith(".gov.br")):
            continue
        parts = [unquote(part) for part in parsed.path.split("/") if part]
        match = next((_ARQUIVO_RE.search(part) for part in parts if _ARQUIVO_RE.search(part)), None)
        if not match:
            continue
        competence = f"{match.group('ano')}-{match.group('mes')}"
        if competence in links and links[competence] != url:
            raise ValueError(f"A página do MPS apresenta mais de uma planilha para {competence}.")
        links[competence] = url
    return dict(sorted(links.items()))


def _is_official_gov_url(url: str) -> bool:
    parsed = urlparse(url)
    host = (parsed.hostname or "").lower()
    return parsed.scheme.lower() == "https" and (host == "gov.br" or host.endswith(".gov.br"))


def _baixar(url: str, timeout: int = 40) -> bytes:
    if not _is_official_gov_url(url):
        raise ValueError("O download foi bloqueado: a fonte não pertence a domínio oficial HTTPS.")
    request = Request(url, headers={"User-Agent": "SimuladorJuridicoPrevidenciario/0.5"})
    try:
        with urlopen(request, timeout=timeout) as response:
            if not _is_official_gov_url(response.geturl()):
                raise ValueError("O portal oficial redirecionou o download para um domínio não autorizado.")
            content_type = (response.headers.get("Content-Type") or "").lower()
            data = response.read(MAX_XLSX_BYTES + 1)
    except ValueError:
        raise
    except Exception as exc:
        raise RuntimeError(f"Não foi possível baixar a planilha oficial do MPS: {exc}") from exc
    if len(data) > MAX_XLSX_BYTES:
        raise ValueError("A planilha excede o limite seguro de 25 MB.")
    if not data.startswith(b"PK\x03\x04"):
        raise ValueError(f"O endereço do MPS não retornou um XLSX válido (Content-Type: {content_type or 'não informado'}).")
    return data


def consultar_links_mps(timeout: int = 40) -> dict[str, str]:
    request = Request(PAGINA_MPS, headers={"User-Agent": "SimuladorJuridicoPrevidenciario/0.5"})
    try:
        with urlopen(request, timeout=timeout) as response:
            if not _is_official_gov_url(response.geturl()):
                raise ValueError("O portal oficial redirecionou para um domínio não autorizado.")
            data = response.read(5 * 1024 * 1024)
    except ValueError:
        raise
    except Exception as exc:
        raise RuntimeError(f"Não foi possível consultar a página oficial do MPS: {exc}") from exc
    links = listar_planilhas_mps(data.decode("utf-8", errors="replace"))
    if not links:
        raise ValueError("A página oficial do MPS não apresentou planilhas mensais reconhecíveis.")
    return links


def _serie_continua(records: list[dict[str, Any]], referencia: str) -> list[dict[str, Any]]:
    by_competence = {row["competencia"]: row["fator_correcao"] for row in records}
    if COMPETENCIA_INICIAL_PBC not in by_competence:
        raise ValueError(
            f"A planilha não contém o início do PBC em {COMPETENCIA_INICIAL_PBC}; a importação foi bloqueada."
        )
    reference_ordinal = _mes_ordinal(referencia)
    start = _mes_ordinal(COMPETENCIA_INICIAL_PBC)
    end = max(_mes_ordinal(comp) for comp in by_competence)
    if end > reference_ordinal:
        raise ValueError("A planilha contém competência posterior ao seu mês de referência.")

    # A tabela mensal deve alcançar o mês imediatamente anterior à referência.
    # Uma série antiga, embora contínua, não é uma tabela completa para aquela DIB.
    expected_end = reference_ordinal - 1
    if end != expected_end:
        raise ValueError(
            "A planilha oficial não alcança o mês imediatamente anterior à referência "
            f"{referencia}; deveria terminar em {_ordinal_mes(expected_end)}, "
            f"mas termina em {_ordinal_mes(end)}."
        )

    expected = [_ordinal_mes(value) for value in range(start, expected_end + 1)]
    actual = sorted(comp for comp in by_competence if _mes_ordinal(comp) >= start)
    if actual != expected:
        missing = sorted(set(expected) - set(actual))
        raise ValueError(
            "A série oficial tem lacunas no período declarado; nada foi importado. "
            f"Exemplos de competências ausentes: {', '.join(missing[:8])}."
        )
    return [{"competencia": comp, "fator_correcao": by_competence[comp]} for comp in expected]


def importar_fatores_mps(
    database: Any,
    data_referencia: str,
    *,
    url_fonte: str | None = None,
    arquivo_xlsx: str | Path | bytes | bytearray | None = None,
    substituir: bool = False,
) -> dict[str, Any]:
    """Importa uma planilha oficial MPS para a DER indicada, sem preencher lacunas."""
    if not re.fullmatch(r"\d{4}-(0[1-9]|1[0-2])", data_referencia or ""):
        raise ValueError("Mês de referência inválido. Use AAAA-MM.")
    reference_date = date.fromisoformat(f"{data_referencia}-01")
    reference = f"{reference_date.year:04d}-{reference_date.month:02d}"
    if arquivo_xlsx is None:
        links = consultar_links_mps()
        if reference not in links:
            raise ValueError(f"A página do MPS ainda não disponibilizou planilha para {reference}.")
        url_fonte = links[reference]
        workbook_bytes = _baixar(url_fonte)
        filename = urlparse(url_fonte).path.rsplit("/", 1)[-1]
    elif isinstance(arquivo_xlsx, (bytes, bytearray)):
        if not url_fonte:
            raise ValueError("Informe a URL oficial da planilha usada na importação.")
        workbook_bytes, filename = bytes(arquivo_xlsx), "fatores_mps.xlsx"
    else:
        if not url_fonte:
            raise ValueError("Informe a URL oficial da planilha usada na importação.")
        path = Path(arquivo_xlsx)
        workbook_bytes, filename = path.read_bytes(), path.name
    if not url_fonte:
        raise ValueError("A URL oficial da planilha não foi identificada.")
    parsed_url = urlparse(url_fonte)
    host = (parsed_url.hostname or "").lower()
    if parsed_url.scheme != "https" or not (host == "gov.br" or host.endswith(".gov.br")):
        raise ValueError("A URL da fonte deve pertencer ao domínio oficial gov.br com HTTPS.")
    source_match = next(
        (
            _ARQUIVO_RE.search(unquote(part))
            for part in parsed_url.path.split("/")
            if _ARQUIVO_RE.search(unquote(part))
        ),
        None,
    )
    if not source_match:
        raise ValueError("O endereço oficial não identifica uma planilha mensal MPS reconhecida.")
    source_reference = f"{source_match.group('ano')}-{source_match.group('mes')}"
    if source_reference != reference:
        raise ValueError(
            f"A planilha da URL é da referência {source_reference}, mas foi solicitada a referência {reference}."
        )
    if not workbook_bytes.startswith(b"PK\x03\x04") or len(workbook_bytes) > MAX_XLSX_BYTES:
        raise ValueError("Arquivo XLSX inválido ou acima do limite seguro de 25 MB.")

    records = _serie_continua(parsear_planilha_fatores(workbook_bytes), reference)
    checksum = sha256(workbook_bytes).hexdigest()
    version = checksum[:16]
    dataset_code = f"MPS_FATORES_SALARIO_BENEFICIO_{reference.replace('-', '_')}"
    source_code = f"MPS_FATORES_{reference.replace('-', '_')}_{version}"
    period_end = records[-1]["competencia"]
    now = datetime.now(timezone.utc).replace(microsecond=0).isoformat()

    with database.connection() as conn:
        existing = int(conn.execute(
            "SELECT COUNT(*) FROM fatores_correcao_salarios WHERE data_referencia=?",
            (reference,),
        ).fetchone()[0])
        if existing and not substituir:
            raise ValueError(
                f"Já existem {existing} fator(es) cadastrados para {reference}. "
                "A substituição exige confirmação explícita."
            )
        if existing:
            conn.execute("DELETE FROM fatores_correcao_salarios WHERE data_referencia=?", (reference,))

        source_row = conn.execute("SELECT id FROM fontes_dados WHERE codigo=?", (source_code,)).fetchone()
        if source_row:
            source_id = int(source_row[0])
            conn.execute(
                """UPDATE fontes_dados SET titulo=?, url=?, data_consulta=?, oficial=1, observacoes=?
                   WHERE id=?""",
                (f"Índice de atualização das contribuições — referência {reference}", url_fonte,
                 now[:10], f"Arquivo {filename}; SHA-256 {checksum}; fundamento: art. 33 do Decreto 3.048/1999.",
                 source_id),
            )
        else:
            conn.execute(
                """INSERT INTO fontes_dados
                   (codigo, orgao, titulo, url, data_publicacao, data_consulta, oficial, observacoes)
                   VALUES (?, ?, ?, ?, NULL, ?, 1, ?)""",
                (source_code, "Ministério da Previdência Social",
                 f"Índice de atualização das contribuições — referência {reference}",
                 url_fonte, now[:10], f"Arquivo {filename}; SHA-256 {checksum}; fundamento: art. 33 do Decreto 3.048/1999."),
            )
            source_id = int(conn.execute(
                "SELECT id FROM fontes_dados WHERE codigo=?", (source_code,)
            ).fetchone()[0])

        dataset_row = conn.execute(
            "SELECT id FROM conjuntos_referencia WHERE codigo=? AND versao=?",
            (dataset_code, version),
        ).fetchone()
        notes = (
            "Série mensal contínua e conferida de 07/1994 até o último mês presente na planilha; "
            "não extrapola competências posteriores nem declara cobertura de DERs diferentes."
        )
        if dataset_row:
            dataset_id = int(dataset_row[0])
            conn.execute(
                """UPDATE conjuntos_referencia SET descricao=?, periodo_inicio=?, periodo_fim=?,
                   completo=1, status='COMPLETO_NO_PERIODO_DECLARADO', fonte_id=?, importado_em=?,
                   checksum=?, observacoes=? WHERE id=?""",
                (f"Fatores oficiais MPS para salário-de-benefício — {reference}",
                 COMPETENCIA_INICIAL_PBC, period_end, source_id, now, checksum, notes, dataset_id),
            )
        else:
            conn.execute(
                """INSERT INTO conjuntos_referencia
                   (codigo, versao, descricao, tipo, periodo_inicio, periodo_fim, completo,
                    status, fonte_id, importado_em, checksum, observacoes)
                   VALUES (?, ?, ?, 'FATOR_CORRECAO_SALARIOS', ?, ?, 1,
                           'COMPLETO_NO_PERIODO_DECLARADO', ?, ?, ?, ?)""",
                (dataset_code, version, f"Fatores oficiais MPS para salário-de-benefício — {reference}",
                 COMPETENCIA_INICIAL_PBC, period_end, source_id, now, checksum, notes),
            )
            dataset_id = int(conn.execute(
                "SELECT id FROM conjuntos_referencia WHERE codigo=? AND versao=?",
                (dataset_code, version),
            ).fetchone()[0])

        for record in records:
            conn.execute(
                """INSERT INTO fatores_correcao_salarios
                   (competencia, data_referencia, fator_correcao, conjunto_id, fonte_id, observacoes)
                   VALUES (?, ?, ?, ?, ?, ?)
                   ON CONFLICT(competencia, data_referencia) DO UPDATE SET
                     fator_correcao=excluded.fator_correcao,
                     conjunto_id=excluded.conjunto_id,
                     fonte_id=excluded.fonte_id,
                     observacoes=excluded.observacoes""",
                (record["competencia"], reference, str(record["fator_correcao"]),
                 dataset_id, source_id, f"Fonte MPS; SHA-256 {checksum}; arquivo {filename}."),
            )

    return {
        "tipo": "FATOR_CORRECAO_SALARIOS",
        "data_referencia": reference,
        "registros_importados": len(records),
        "periodo_inicio": COMPETENCIA_INICIAL_PBC,
        "periodo_fim": period_end,
        "conjunto_id": dataset_id,
        "sha256": checksum,
        "url_fonte": url_fonte,
        "completo_no_periodo_declarado": True,
    }


def validar_ultima_planilha_mps() -> dict[str, Any]:
    """Baixa a planilha mais recente do portal e valida seu leiaute e continuidade."""
    links = consultar_links_mps()
    reference = max(links)
    url = links[reference]
    records = _serie_continua(parsear_planilha_fatores(_baixar(url)), reference)
    return {
        "data_referencia": reference, "url": url, "competencias": len(records),
        "periodo_inicio": records[0]["competencia"], "periodo_fim": records[-1]["competencia"],
    }


if __name__ == "__main__":
    result = validar_ultima_planilha_mps()
    print(
        "Planilha oficial MPS validada: "
        f"referência {result['data_referencia']}; {result['competencias']} competências "
        f"de {result['periodo_inicio']} a {result['periodo_fim']}; origem {result['url']}"
    )
