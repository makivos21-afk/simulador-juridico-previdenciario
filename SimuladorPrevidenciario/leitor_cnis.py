"""Leitor local de CNIS em PDF — Simulador Previdenciário.

Etapa 2 do projeto.

Objetivos:
- Extrair texto de PDFs pesquisáveis com PyMuPDF e pdfplumber como alternativa.
- Identificar dados do segurado, relações previdenciárias e remunerações/contribuições.
- Preservar texto bruto, indicadores e avisos para conferência pelo profissional.
- Exportar JSON local e, opcionalmente, gravar dados pendentes de revisão no SQLite.

Limites importantes:
- Executa OCR local (RapidOCR/ONNX Runtime) em páginas digitalizadas ou mistas.
- Texto identificado por OCR tem confiança máxima MÉDIA e permanece pendente de revisão.
- Linhas abaixo do limiar técnico de confiança ficam na trilha de auditoria e não alimentam a extração estruturada.
- O leiaute do CNIS varia. Campos não identificados permanecem vazios; nunca são inventados.
- A extração não valida juridicamente vínculos, salários, indicadores ou direito a benefício.
- A importação no banco fica pendente de revisão e os vínculos entram com incluir_calculo=0.

Uso no terminal:
    python leitor_cnis.py "C:\\Documentos\\CNIS.pdf"
    python leitor_cnis.py "C:\\Documentos\\CNIS.pdf" --json "C:\\Documentos\\cnis_extraido.json"
    python leitor_cnis.py "C:\\Documentos\\CNIS.pdf" --cliente-id 1 --salvar-banco

Dependências:
    pip install PyMuPDF pdfplumber rapidocr onnxruntime
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
import unicodedata
import shutil
from dataclasses import asdict, dataclass, field
from datetime import datetime
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from pathlib import Path
from typing import Any, Iterable, Optional

APP_VERSION = "2.0.0-etapa2"
DATE_RE = re.compile(r"(?<!\d)\d{1,2}/\d{1,2}/\d{4}(?!\d)")
DATE_CANDIDATE_RE = DATE_RE
COMPETENCIA_RE = re.compile(r"(?<![\d/])(0?[1-9]|1[0-2])/(19\d{2}|20\d{2})\b")
MONEY_RE = re.compile(r"(?<![\w/])(?:R\$\s*)?\(?-?\d{1,3}(?:\.\d{3})*,\d{2}\)?|(?<![\w/])(?:R\$\s*)?\(?-?\d+,\d{2}\)?")
NIT_RE = re.compile(r"\b\d{3}\.?\d{5}\.?\d{2}-?\d\b")
CPF_RE = re.compile(r"\b\d{3}\.?\d{3}\.?\d{3}-?\d{2}\b")
CNPJ_RE = re.compile(r"\b\d{2}\.?\d{3}\.?\d{3}/?\d{4}-?\d{2}\b")
CEI_RE = re.compile(r"(?<!\d)\d{12}(?!\d)")
INDICATOR_RE = re.compile(r"\b(?:[IPA][A-Z0-9]{2,}(?:-[A-Z0-9_]{2,})+|FBR-AUT-[A-Z0-9_]+|PEXT|PRPPS|IEAN)\b")

STOP_INDICATORS = {
    "INSS", "CNIS", "CADASTRO", "NACIONAL", "INFORMACOES", "SOCIAIS",
    "EXTRATO", "PREVIDENCIARIO", "RELACOES", "PREVIDENCIARIAS", "REMUNERACOES",
    "CONTRIBUICOES", "COMPETENCIA", "REMUNERACAO", "SALARIO", "CONTRIB",
    "CONTRIBUICAO", "INDICADORES", "IDENTIFICACAO", "FILIADO", "PAGAMENTO",
    "PAGTO", "ORIGEM", "VINCULO", "VINCULOS", "TIPO", "FILIADO", "DATA",
    "INICIO", "FIM", "ULT", "REMUN", "SEQ", "NIT", "CPF", "CNPJ", "NB",
    "ESPECIE", "SITUACAO", "EMPREGADO", "EMPREGADOR", "BENEFICIO", "BENEFICIOS",
    "PAGINA", "PAG", "EMITIDO", "EMISSAO", "AUTENTICADO", "DADOS", "NAO",
    "INFORMADO", "INFORMADA", "TOTAL", "VALOR", "BASE", "CALCULO", "PORTAL",
}


class CNISReaderError(Exception):
    """Erro esperado de leitura ou validação do arquivo CNIS."""


@dataclass
class Segurado:
    nit: Optional[str] = None
    cpf: Optional[str] = None
    nome: Optional[str] = None
    data_nascimento: Optional[str] = None  # ISO AAAA-MM-DD
    nome_mae: Optional[str] = None
    sexo: Optional[str] = None  # M, F ou None quando o CNIS não informa explicitamente


@dataclass
class Vinculo:
    sequencia: Optional[int] = None
    nit: Optional[str] = None
    codigo_empregador: Optional[str] = None
    empregador: Optional[str] = None
    origem_vinculo: Optional[str] = None
    tipo_filiado: Optional[str] = None
    data_inicio: Optional[str] = None  # ISO AAAA-MM-DD
    data_fim: Optional[str] = None  # ISO AAAA-MM-DD
    ultima_remuneracao: Optional[str] = None  # AAAA-MM
    indicadores: list[str] = field(default_factory=list)
    natureza_registro: str = "VINCULO"  # VINCULO, BENEFICIO, RECOLHIMENTO ou NAO_CLASSIFICADO
    especie_beneficio: Optional[str] = None
    situacao_beneficio: Optional[str] = None
    texto_original: str = ""
    confianca: str = "BAIXA"
    avisos_validacao: list[str] = field(default_factory=list)
    cargo_funcao: Optional[str] = None
    cbo: Optional[str] = None


@dataclass
class Remuneracao:
    sequencia_vinculo: Optional[int] = None
    competencia: str = ""  # AAAA-MM
    data_pagamento: Optional[str] = None  # ISO AAAA-MM-DD
    valor_contribuicao_centavos: Optional[int] = None
    salario_contribuicao_centavos: Optional[int] = None
    indicadores: list[str] = field(default_factory=list)
    tipo_lancamento: str = "REMUNERACAO"  # REMUNERACAO ou CONTRIBUICAO
    texto_original: str = ""
    confianca: str = "MEDIA"
    avisos_validacao: list[str] = field(default_factory=list)


@dataclass
class CNISResult:
    arquivo: str
    sha256: str
    paginas: int
    tipo_extrato: list[str]
    segurado: Segurado
    vinculos: list[Vinculo] = field(default_factory=list)
    remuneracoes: list[Remuneracao] = field(default_factory=list)
    avisos: list[str] = field(default_factory=list)
    texto_extraido: str = ""
    paginas_ocr: list[int] = field(default_factory=list)
    paginas_ocr_solicitadas: list[int] = field(default_factory=list)
    linhas_ocr_rejeitadas: list[dict[str, Any]] = field(default_factory=list)
    inconsistencias: list[dict[str, Any]] = field(default_factory=list)
    versao_leitor: str = APP_VERSION

    def to_dict(self, incluir_texto_bruto: bool = True) -> dict[str, Any]:
        data = asdict(self)
        data["dados_pre_cadastro"] = montar_dados_pre_cadastro(self)
        if not incluir_texto_bruto:
            data.pop("texto_extraido", None)
            for item in data.get("vinculos", []):
                item.pop("texto_original", None)
            for item in data.get("remuneracoes", []):
                item.pop("texto_original", None)
        return data


# ---------------------------------------------------------------------------
# Normalização e valores
# ---------------------------------------------------------------------------
def _normalize_space(value: str) -> str:
    value = value.replace("\u00a0", " ").replace("\u200b", "")
    return re.sub(r"[ \t]+", " ", value).strip()


def _fold(value: str) -> str:
    value = unicodedata.normalize("NFKD", value)
    value = "".join(ch for ch in value if not unicodedata.combining(ch))
    return value.upper()


def _parse_date_br(value: Optional[str]) -> Optional[str]:
    """Interpreta exclusivamente DD/MM/AAAA e devolve AAAA-MM-DD.

    Não utiliza locale, heurística day/month ou parser dependente do sistema.
    """
    raw = str(value or "").strip()
    match = re.fullmatch(r"(\d{1,2})/(\d{1,2})/(\d{4})", raw)
    if not match:
        return None
    day, month, year = (int(part) for part in match.groups())
    try:
        return datetime(year, month, day).date().isoformat()
    except ValueError:
        return None


def _parse_competencia(value: Optional[str]) -> Optional[str]:
    """Normaliza competência para AAAA-MM sem confundi-la com data completa."""
    raw = str(value or "").strip()
    if not raw:
        return None
    match = COMPETENCIA_RE.search(raw)
    if match:
        month, year = int(match.group(1)), int(match.group(2))
        return f"{year:04d}-{month:02d}"
    folded = _fold(raw)
    month_names = {
        "JAN": 1, "JANEIRO": 1, "FEV": 2, "FEVEREIRO": 2,
        "MAR": 3, "MARCO": 3, "ABR": 4, "ABRIL": 4,
        "MAI": 5, "MAIO": 5, "JUN": 6, "JUNHO": 6,
        "JUL": 7, "JULHO": 7, "AGO": 8, "AGOSTO": 8,
        "SET": 9, "SETEMBRO": 9, "OUT": 10, "OUTUBRO": 10,
        "NOV": 11, "NOVEMBRO": 11, "DEZ": 12, "DEZEMBRO": 12,
    }
    textual = re.search(r"\b([A-ZÇ]{3,12})\s*(?:/|-|DE\s+)\s*((?:19|20)\d{2})\b", folded)
    if textual and textual.group(1) in month_names:
        return f"{int(textual.group(2)):04d}-{month_names[textual.group(1)]:02d}"
    return None


def parse_money_to_cents(value: str) -> Optional[int]:
    """Converte valor brasileiro em centavos; não utiliza float."""
    raw = value.strip().replace("R$", "").replace(" ", "")
    negative = raw.startswith("-") or (raw.startswith("(") and raw.endswith(")"))
    raw = raw.replace("(", "").replace(")", "")
    raw = raw.replace(".", "").replace(",", ".")
    try:
        amount = Decimal(raw)
    except (InvalidOperation, ValueError):
        return None
    cents = int((abs(amount) * 100).quantize(Decimal("1"), rounding=ROUND_HALF_UP))
    return -cents if negative else cents


def _money_matches(text: str) -> list[tuple[str, int, int]]:
    results: list[tuple[str, int, int]] = []
    for match in MONEY_RE.finditer(text):
        raw = match.group(0).strip()
        cents = parse_money_to_cents(raw)
        if cents is not None:
            results.append((raw, cents, match.start()))
    return results


def _extract_indicators(text: str) -> list[str]:
    found: list[str] = []
    # PDFs podem quebrar um código exatamente após o hífen, por exemplo
    # "IREC-" no fim da linha e "MEI" na linha seguinte. Remonta apenas
    # famílias conhecidas, sem concatenar palavras comuns.
    normalized = re.sub(
        r"\b((?:IREC|PREC|IREM|FBR-AUT)(?:-[A-Z0-9]+)*)-\s+([A-Z0-9]{2,})\b",
        r"\1-\2",
        str(text or "").upper(),
    )
    for match in INDICATOR_RE.finditer(normalized):
        token = match.group(0).strip("-_")
        if token in STOP_INDICATORS or token.isdigit():
            continue
        if token not in found:
            found.append(token)
    return found


def _label_value(text: str, label_pattern: str, next_labels: Iterable[str]) -> Optional[str]:
    labels = "|".join(next_labels)
    pattern = re.compile(
        rf"(?:^|\b){label_pattern}\s*:?\s*(.*?)"
        rf"(?=\s+(?:{labels})\s*:?|\s*$)",
        re.IGNORECASE | re.DOTALL,
    )
    match = pattern.search(text)
    if not match:
        return None
    value = _normalize_space(match.group(1)).strip(" :;|-\n\r")
    if not value or _fold(value) in {"NAO INFORMADO", "NÃO INFORMADO", "N/A", "-"}:
        return None
    return value


def _extract_insured(text: str) -> Segurado:
    flat = _normalize_space(text.replace("\n", " "))

    def simple(pattern: str) -> Optional[str]:
        match = re.search(pattern, flat, flags=re.IGNORECASE)
        if not match:
            return None
        value = _normalize_space(match.group(1)).strip(" :;|-\n\r")
        if _fold(value) in {"NAO INFORMADO", "NÃO INFORMADO", "-", "N/A"}:
            return None
        return value or None

    nit = simple(r"\bNIT\s*:?\s*([0-9.\-]{8,})")
    cpf = simple(r"\bCPF\s*:?\s*([0-9.\-]{11,14})")
    birth_raw = simple(r"\bData\s+de\s+nascimento\s*:?\s*(\d{1,2}/\d{1,2}/\d{4})")
    birth = _parse_date_br(birth_raw)
    sex_raw = simple(r"\bSexo\s*:?\s*(MASCULINO|FEMININO|M|F)\b")
    sex_folded = _fold(sex_raw or "")
    sex = "M" if sex_folded in {"M", "MASCULINO"} else "F" if sex_folded in {"F", "FEMININO"} else None

    nome = _label_value(
        flat,
        r"Nome",
        [r"Data\s+de\s+nascimento", r"Nome\s+da\s+m[aã]e", r"NIT", r"CPF"],
    )
    nome_mae = _label_value(
        flat,
        r"Nome\s+da\s+m[aã]e",
        [r"NIT", r"CPF", r"Data\s+de\s+nascimento", r"Rela[cç][oõ]es\s+Previdenci[aá]rias"],
    )
    # Em versões antigas, a identificação pode colocar todos os rótulos em linhas separadas.
    if not nome:
        nome = _value_from_lines(text, ["Nome:", "Nome do Filiado:"])
    if not nome_mae:
        nome_mae = _value_from_lines(text, ["Nome da mãe:", "Nome da mae:"])

    return Segurado(
        nit=nit,
        cpf=cpf,
        nome=nome,
        data_nascimento=birth,
        nome_mae=nome_mae,
        sexo=sex,
    )


def _value_from_lines(text: str, labels: list[str]) -> Optional[str]:
    lines = [_normalize_space(line) for line in text.splitlines()]
    folded_labels = {_fold(label.rstrip(":").strip()) for label in labels}
    for index, line in enumerate(lines):
        folded = _fold(line)
        for label in folded_labels:
            if folded.startswith(label):
                remainder = line[len(label):].strip(" :\t")
                if remainder:
                    return remainder
                if index + 1 < len(lines) and lines[index + 1]:
                    candidate = lines[index + 1]
                    if not re.search(r"(?i)^(NIT|CPF|DATA|RELAÇÕES|RELACOES)", candidate):
                        return candidate
    return None


# ---------------------------------------------------------------------------
# Extração de texto do PDF
# ---------------------------------------------------------------------------
OCR_DPI = 220
OCR_MIN_CONFIDENCE = 0.90


def _create_ocr_engine() -> Any:
    """Cria o mecanismo OCR local; os modelos acompanham o pacote instalado."""
    try:
        from rapidocr import ModelType, OCRVersion, RapidOCR
    except ImportError as exc:
        raise CNISReaderError(
            "O mecanismo OCR local não está instalado. Reinstale o Simulador atualizado "
            "ou instale as dependências do projeto."
        ) from exc
    try:
        return RapidOCR(
            params={
                "Det.lang_type": "pt",
                "Det.model_type": ModelType.SMALL,
                "Det.ocr_version": OCRVersion.PPOCRV6,
                "Rec.lang_type": "pt",
                "Rec.model_type": ModelType.SMALL,
                "Rec.ocr_version": OCRVersion.PPOCRV6,
            }
        )
    except Exception as exc:
        raise CNISReaderError(f"Não foi possível inicializar o OCR local em português: {exc}") from exc


def _format_ocr_output(result: Any, page_number: int) -> tuple[str, list[dict[str, Any]]]:
    """Ordena as linhas reconhecidas e separa textos abaixo do limite de confiança."""
    raw_texts = getattr(result, "txts", None)
    raw_scores = getattr(result, "scores", None)
    raw_boxes = getattr(result, "boxes", None)
    texts = list(raw_texts) if raw_texts is not None else []
    scores = list(raw_scores) if raw_scores is not None else []
    boxes = list(raw_boxes) if raw_boxes is not None else []
    records: list[dict[str, Any]] = []
    for index, raw_text in enumerate(texts):
        line = _normalize_space(str(raw_text or ""))
        if not line:
            continue
        try:
            score = float(scores[index])
        except (IndexError, TypeError, ValueError):
            score = 0.0
        x_pos, y_pos, height = float(index), float(index * 24), 18.0
        try:
            points = boxes[index]
            xs = [float(point[0]) for point in points]
            ys = [float(point[1]) for point in points]
            x_pos = min(xs)
            y_min, y_max = min(ys), max(ys)
            y_pos, height = (y_min + y_max) / 2, max(1.0, y_max - y_min)
        except (IndexError, TypeError, ValueError, KeyError):
            pass
        records.append({
            "x": x_pos, "y": y_pos, "height": height, "text": line,
            "score": max(0.0, min(1.0, score)), "page": int(page_number),
        })

    records.sort(key=lambda item: (item["y"], item["x"]))
    rows: list[list[dict[str, Any]]] = []
    centers: list[float] = []
    for record in records:
        tolerance = max(8.0, min(24.0, record["height"] * 0.55))
        if rows and abs(record["y"] - centers[-1]) <= tolerance:
            rows[-1].append(record)
            centers[-1] = sum(item["y"] for item in rows[-1]) / len(rows[-1])
        else:
            rows.append([record])
            centers.append(record["y"])

    accepted: list[str] = []
    rejected: list[dict[str, Any]] = []
    for row in rows:
        parts: list[str] = []
        for item in sorted(row, key=lambda value: value["x"]):
            if item["score"] < OCR_MIN_CONFIDENCE:
                rejected.append({
                    "pagina": item["page"], "texto": item["text"],
                    "confianca": round(item["score"], 4),
                })
            else:
                parts.append(item["text"])
        if parts:
            accepted.append(" ".join(parts))
    return "\n".join(accepted), rejected


def _run_page_ocr(page: Any, engine: Any, page_number: int) -> tuple[str, list[dict[str, Any]]]:
    """Renderiza uma página e executa OCR sem gravar imagens intermediárias em disco."""
    try:
        from PIL import Image
        pixmap = page.get_pixmap(dpi=OCR_DPI, alpha=False)
        image = Image.frombytes("RGB", (pixmap.width, pixmap.height), pixmap.samples)
        return _format_ocr_output(engine(image), page_number)
    except CNISReaderError:
        raise
    except Exception as exc:
        raise CNISReaderError(f"Falha no OCR da página {page_number}: {exc}") from exc


def _page_image_coverage(page: Any) -> float:
    """Estima a fração da página ocupada por imagens incorporadas."""
    try:
        page_area = float(page.rect.width) * float(page.rect.height)
        if page_area <= 0:
            return 0.0
        infos = page.get_image_info(xrefs=True)
        image_area = 0.0
        for info in infos:
            bbox = info.get("bbox")
            if not bbox or len(bbox) != 4:
                continue
            x0, y0, x1, y1 = (float(value) for value in bbox)
            width = max(0.0, min(float(page.rect.x1), x1) - max(float(page.rect.x0), x0))
            height = max(0.0, min(float(page.rect.y1), y1) - max(float(page.rect.y0), y0))
            image_area += width * height
        return min(1.0, image_area / page_area)
    except Exception:
        return 0.0



def _extract_pdfplumber_page_text(
    pdf_page: Any,
    known_layout: Optional[dict[str, list[float]]] = None,
    y_tolerance: float = 4.0,
) -> tuple[str, list[str], Optional[dict[str, list[float]]]]:
    """Reconstrói linhas CNIS e reassocia indicadores isolados pela posição da coluna.

    Há extratos em que um indicador fica poucos pontos acima/abaixo da linha mensal.
    Somente a proximidade vertical não basta: o código também precisa coincidir com
    a coluna "Indicadores" do mesmo bloco mensal (o CNIS pode ter 2 ou 3 blocos lado a lado).
    """
    try:
        lines = pdf_page.extract_text_lines(x_tolerance=2, y_tolerance=y_tolerance)
        words = pdf_page.extract_words(x_tolerance=2, y_tolerance=y_tolerance)
    except (AttributeError, TypeError):
        fallback = pdf_page.extract_text(x_tolerance=2, y_tolerance=y_tolerance) or ""
        return fallback, [], known_layout

    header_layouts: list[tuple[float, list[float], list[float]]] = []

    def add_header_layout(top: float, header_words: list[dict[str, Any]]) -> None:
        competence_x = sorted(
            float(word["x0"]) for word in header_words
            if _fold(str(word.get("text", ""))).startswith("COMPETENCIA")
        )
        indicator_x = sorted(
            float(word["x0"]) for word in header_words
            if _fold(str(word.get("text", ""))) == "INDICADORES"
        )
        if competence_x and len(competence_x) == len(indicator_x):
            candidate = (top, competence_x, indicator_x)
            if not any(
                abs(existing[0] - top) <= 1.0
                and existing[1] == competence_x
                and existing[2] == indicator_x
                for existing in header_layouts
            ):
                header_layouts.append(candidate)

    # Primeiro, utiliza as linhas de cabeçalho reconhecidas pelo pdfplumber.
    for line in lines:
        folded = _fold(str(line.get("text", "")))
        if "COMPETENCIA" not in folded or "INDICADORES" not in folded or not (
            "data" in folded
            or "pgto" in folded
            or "remuneracao" in folded
            or "salario" in folded
            or "contribuicao" in folded
        ):
            continue
        top = float(line.get("top", 0.0))
        header_words = [
            word for word in words
            if abs(float(word.get("top", 0.0)) - top) <= 3.5
        ]
        add_header_layout(top, header_words)

    # Em alguns PDFs a extração de linhas omite o cabeçalho, embora as palavras
    # e suas coordenadas estejam disponíveis. Reconstrói os grupos por posição.
    word_rows: list[list[dict[str, Any]]] = []
    word_row_tops: list[float] = []
    for word in sorted(words, key=lambda item: float(item.get("top", 0.0))):
        top = float(word.get("top", 0.0))
        if word_rows and abs(top - word_row_tops[-1]) <= 3.5:
            word_rows[-1].append(word)
            word_row_tops[-1] = sum(
                float(item.get("top", 0.0)) for item in word_rows[-1]
            ) / len(word_rows[-1])
        else:
            word_rows.append([word])
            word_row_tops.append(top)
    for top, row_words in zip(word_row_tops, word_rows):
        folded_words = [_fold(str(word.get("text", ""))) for word in row_words]
        if any(value.startswith("COMPETENCIA") for value in folded_words) and "INDICADORES" in folded_words:
            add_header_layout(top, row_words)

    # Fallback independente do agrupamento de linhas: recupera as posições
    # de todos os cabeçalhos da página. Isso cobre PDFs em que o pdfplumber
    # mistura ou fragmenta os grupos de competências lado a lado.
    pagewide_layout: Optional[tuple[float, list[float], list[float]]] = None
    competence_words = [
        word for word in words
        if _fold(str(word.get("text", ""))).startswith("COMPETENCIA")
    ]
    indicator_words = [
        word for word in words
        if _fold(str(word.get("text", ""))) == "INDICADORES"
    ]
    competence_x = sorted({
        round(float(word["x0"]), 2) for word in competence_words
    })
    indicator_x = sorted({
        round(float(word["x0"]), 2) for word in indicator_words
    })
    if competence_x and len(competence_x) == len(indicator_x):
        header_top = min(
            [float(word.get("top", 0.0)) for word in competence_words + indicator_words],
            default=0.0,
        )
        pagewide_layout = (header_top, competence_x, indicator_x)
        if not any(
            existing[1] == competence_x and existing[2] == indicator_x
            for existing in header_layouts
        ):
            header_layouts.append(pagewide_layout)

    updated_layout = known_layout
    if pagewide_layout:
        updated_layout = {
            "competencia_x": pagewide_layout[1],
            "indicadores_x": pagewide_layout[2],
        }
    elif header_layouts:
        latest = max(header_layouts, key=lambda item: item[0])
        updated_layout = {
            "competencia_x": latest[1],
            "indicadores_x": latest[2],
        }

    modified = {index: str(line.get("text", "")) for index, line in enumerate(lines)}
    removed_lines: set[int] = set()
    unassociated: list[str] = []
    competence_rows = [
        (index, line) for index, line in enumerate(lines)
        if COMPETENCIA_RE.search(str(line.get("text", "")))
    ]

    for indicator_line_index, indicator_line in enumerate(lines):
        line_text = str(indicator_line.get("text", ""))
        codes = _extract_indicators(line_text)
        if not codes or COMPETENCIA_RE.search(line_text):
            continue

        # Só trata linhas compostas apenas por códigos. Textos de relação/vínculo
        # que também contenham datas ou descrições continuam no texto original.
        remainder = line_text
        for code in codes:
            remainder = re.sub(re.escape(code), "", remainder, flags=re.IGNORECASE)
        remainder = re.sub(r"[\s,;.:]+", "", remainder)
        if remainder:
            continue

        indicator_top = float(indicator_line.get("top", 0.0))
        nearest = min(
            competence_rows,
            key=lambda pair: abs(float(pair[1].get("top", 0.0)) - indicator_top),
            default=None,
        )
        if nearest is None:
            continue
        row_index, row = nearest
        row_top = float(row.get("top", 0.0))
        if abs(row_top - indicator_top) > 12.0:
            continue

        row_matches = list(COMPETENCIA_RE.finditer(str(row.get("text", ""))))
        eligible_headers = [
            item for item in header_layouts if item[0] <= row_top + 1.0
        ]
        # Prefere o leiaute cujas colunas correspondam à quantidade efetiva
        # de competências desta linha; um cabeçalho incompleto não deve
        # bloquear a associação de uma tabela válida.
        matching_headers = [
            item for item in eligible_headers
            if len(item[1]) == len(row_matches) == len(item[2])
        ]
        if (
            pagewide_layout
            and pagewide_layout[0] <= row_top + 1.0
            and len(pagewide_layout[1]) == len(row_matches) == len(pagewide_layout[2])
        ):
            matching_headers.insert(0, pagewide_layout)
        if matching_headers:
            header = max(matching_headers, key=lambda item: item[0])
            layout = {
                "competencia_x": header[1],
                "indicadores_x": header[2],
            }
        else:
            layout = updated_layout

        if not layout:
            removed_lines.add(indicator_line_index)
            unassociated.extend(codes)
            continue

        competence_columns = layout["competencia_x"]
        indicator_columns = layout["indicadores_x"]
        # Os blocos mensais e os cabeçalhos são ordenados da esquerda para a direita.
        # Associar pelo índice da coluna evita depender de palavras de competência
        # que podem ser omitidas ou fragmentadas pelo extrator PDF.
        if (
            not row_matches
            or len(row_matches) != len(competence_columns)
            or len(competence_columns) != len(indicator_columns)
        ):
            removed_lines.add(indicator_line_index)
            unassociated.extend(codes)
            continue

        # Não deduplicar aqui: o mesmo código pode aparecer nas duas
        # colunas mensais da página e cada ocorrência pertence a uma competência.
        code_positions: list[tuple[str, float]] = []
        for word in words:
            # O pdfplumber pode posicionar o código na borda da linha mensal
            # (e não no centro da linha isolada). A tolerância acompanha a mesma
            # janela vertical usada para localizar a competência mais próxima.
            if abs(float(word.get("top", 0.0)) - indicator_top) > 12.0:
                continue
            word_text = re.sub(r"\s+", "", str(word.get("text", "")).upper())
            for token in codes:
                if token in word_text:
                    code_positions.append((token, float(word["x0"])))

        codes_by_competence: dict[int, list[str]] = {}
        for code, x_position in code_positions:
            group_index = min(
                range(len(indicator_columns)),
                key=lambda index: abs(x_position - indicator_columns[index]),
            )
            target_index = group_index
            if target_index < len(row_matches):
                codes_by_competence.setdefault(target_index, []).append(code)

        if not codes_by_competence:
            removed_lines.add(indicator_line_index)
            unassociated.extend(codes)
            continue

        source = str(row.get("text", ""))
        pieces: list[str] = []
        cursor = 0
        for index, match in enumerate(row_matches):
            segment_end = (
                row_matches[index + 1].start()
                if index + 1 < len(row_matches)
                else len(source)
            )
            segment = source[match.start():segment_end]
            extra_codes = [
                code for code in codes_by_competence.get(index, [])
                if code not in _extract_indicators(segment)
            ]
            if extra_codes:
                # Posiciona o indicador logo após a competência. Assim ele
                # permanece dentro do bloco mensal mesmo quando a data de
                # pagamento contém uma sequência MM/AAAA semelhante.
                competence_end = match.end() - match.start()
                segment = (
                    segment[:competence_end]
                    + " " + ", ".join(extra_codes) + " "
                    + segment[competence_end:]
                )
            pieces.append(source[cursor:match.start()] + segment)
            cursor = segment_end
        pieces.append(source[cursor:])
        modified[row_index] = "".join(pieces)
        removed_lines.add(indicator_line_index)

    output = "\n".join(
        text for index, text in modified.items()
        if index not in removed_lines and text.strip()
    )
    return output, list(dict.fromkeys(unassociated)), updated_layout


def _page_text_structure_score(text: str) -> float:
    """Pontua a preservação de linhas de tabelas mensais em PDFs CNIS.

    Alguns PDFs posicionam cada coluna em blocos verticais. Nesses casos, a
    extração textual ordenada por bloco pode colocar salários, contribuições
    e indicadores fora da competência correta. Um texto com competências
    agrupadas em linhas curtas é preferível para a leitura tabular.
    """
    lines = [line.strip() for line in str(text or "").splitlines() if line.strip()]
    if not lines:
        return -1_000_000.0

    competence_counts = [
        len(COMPETENCIA_RE.findall(line))
        for line in lines
        if COMPETENCIA_RE.search(line)
    ]
    longest_line = max(len(line) for line in lines)
    if competence_counts:
        row_like = sum(1 for count in competence_counts if count <= 4)
        oversized = sum(max(0, count - 4) for count in competence_counts)
        return (
            row_like * 6
            + len(competence_counts) * 2
            - oversized * 4
            - max(0, longest_line - 260) / 300
        )
    return min(len(lines), 120) * 2 - longest_line / 500


def _prefer_structured_page_text(primary: str, alternative: str) -> str:
    """Escolhe a extração que melhor preserva a estrutura mensal do CNIS."""
    if not str(alternative or "").strip():
        return primary or ""
    if not str(primary or "").strip():
        return alternative
    if _page_text_structure_score(alternative) > _page_text_structure_score(primary):
        return alternative
    return primary


def _extract_pdf_text_details(
    pdf_path: str | Path,
) -> tuple[str, int, list[str], list[int], list[int], list[dict[str, Any]]]:
    path = Path(pdf_path).expanduser().resolve()
    if not path.exists() or not path.is_file():
        raise CNISReaderError(f"Arquivo não encontrado: {path}")
    if path.suffix.lower() != ".pdf":
        raise CNISReaderError("O arquivo selecionado não possui extensão .pdf.")

    warnings: list[str] = []
    page_texts: list[str] = []
    page_image_coverages: list[float] = []
    page_count = 0
    try:
        import pymupdf
        with pymupdf.open(path) as document:
            if document.is_encrypted:
                raise CNISReaderError("O PDF está protegido por senha. Desbloqueie-o antes da importação.")
            page_count = len(document)
            for page in document:
                page_text = page.get_text("text", sort=True) or ""
                if not page_text.strip():
                    blocks = page.get_text("blocks") or []
                    page_text = "\n".join(str(block[4]) for block in blocks if len(block) > 4)
                page_texts.append(page_text)
                page_image_coverages.append(_page_image_coverage(page))
    except CNISReaderError:
        raise
    except Exception as exc:
        warnings.append(f"PyMuPDF não conseguiu ler o arquivo: {exc}")

    # Compara a extração do PyMuPDF com a leitura de linhas do pdfplumber.
    # Em tabelas CNIS com colunas lado a lado, o PyMuPDF pode agrupar cada
    # coluna verticalmente e trocar a ordem visual de contribuição/salário.
    # O pdfplumber é escolhido somente quando preserva melhor as linhas mensais.
    try:
        import pdfplumber
        layout_columns: Optional[dict[str, list[float]]] = None
        with pdfplumber.open(path) as pdf:
            if not page_count:
                page_count = len(pdf.pages)
            while len(page_texts) < len(pdf.pages):
                page_texts.append("")
            while len(page_image_coverages) < len(pdf.pages):
                page_image_coverages.append(0.0)
            for index, pdf_page in enumerate(pdf.pages):
                alternative, unassociated_indicators, layout_columns = (
                    _extract_pdfplumber_page_text(pdf_page, layout_columns)
                )
                if unassociated_indicators:
                    warnings.append(
                        f"Página {index + 1}: indicadores sem associação segura à competência: "
                        + ", ".join(unassociated_indicators)
                        + ". Confira visualmente o PDF antes de utilizá-los no cálculo."
                    )
                page_texts[index] = _prefer_structured_page_text(
                    page_texts[index], alternative
                )
    except Exception as exc:
        warnings.append(f"pdfplumber não conseguiu comparar a estrutura das páginas: {exc}")

    ocr_pages: list[int] = []
    rejected_lines: list[dict[str, Any]] = []
    needs_ocr = [
        index for index, value in enumerate(page_texts)
        if (
            not re.sub(r"\s", "", value)
            or (
                index < len(page_image_coverages)
                and page_image_coverages[index] >= 0.30
                and len(re.sub(r"\s", "", value)) < 1200
            )
        )
    ]
    requested_ocr_pages = [index + 1 for index in needs_ocr]
    ocr_failure: Optional[str] = None
    if needs_ocr:
        try:
            import pymupdf
            with pymupdf.open(path) as ocr_document:
                engine = _create_ocr_engine()
                for index in needs_ocr:
                    if index >= len(ocr_document):
                        continue
                    page_number = index + 1
                    try:
                        ocr_text, rejected = _run_page_ocr(ocr_document[index], engine, page_number)
                    except CNISReaderError as exc:
                        warnings.append(str(exc))
                        continue
                    ocr_pages.append(page_number)
                    rejected_lines.extend(rejected)
                    if ocr_text.strip():
                        page_texts[index] = "\n".join(
                            part for part in (page_texts[index].strip(), ocr_text.strip()) if part
                        )
                    else:
                        warnings.append(f"O OCR não identificou texto confiável na página {page_number}.")
        except CNISReaderError as exc:
            ocr_failure = str(exc)
            warnings.append(ocr_failure)
        except Exception as exc:
            ocr_failure = f"Falha ao renderizar páginas para OCR: {exc}"
            warnings.append(ocr_failure)

    primary_text = "\n\n".join(page_texts).strip()
    if not primary_text or len(re.sub(r"\s", "", primary_text)) < 50:
        if ocr_failure:
            raise CNISReaderError(
                "Não foi possível ler o conteúdo do PDF e o OCR local não ficou disponível. "
                f"Detalhe: {ocr_failure}"
            )
        raise CNISReaderError(
            "Não foi possível extrair texto suficiente do PDF. O arquivo pode estar vazio, "
            "protegido ou ter qualidade de imagem insuficiente para o OCR local."
        )

    normalized = primary_text.replace("\x00", "").replace("\f", "\n")
    if not re.search(r"(?i)CNIS|Cadastro Nacional de Informações Sociais|Extrato Previdenciário", normalized):
        warnings.append("O arquivo não contém identificação textual inequívoca de CNIS. Confira se é o documento correto.")
    if ocr_pages:
        warnings.append(
            "OCR local executado nas páginas: " + ", ".join(str(n) for n in ocr_pages)
            + ". A detecção considerou páginas sem camada textual suficiente ou com área relevante "
            "ocupada por imagem. Registros reconhecidos por OCR têm confiança máxima MÉDIA e exigem conferência."
        )
    if rejected_lines:
        warnings.append(
            f"{len(rejected_lines)} linha(s) de OCR abaixo de {OCR_MIN_CONFIDENCE:.0%} "
            "foram preservadas no relatório de auditoria e não foram usadas na extração estruturada."
        )
    return normalized, page_count, warnings, ocr_pages, requested_ocr_pages, rejected_lines


def extract_pdf_text(pdf_path: str | Path) -> tuple[str, int, list[str]]:
    """Compatibilidade: retorna texto, quantidade de páginas e avisos."""
    text, pages, warnings, _ocr_pages, _requested, _rejected = _extract_pdf_text_details(pdf_path)
    return text, pages, warnings

# ---------------------------------------------------------------------------
# Identificação do tipo de extrato e vínculos
# ---------------------------------------------------------------------------
def _detect_extract_types(text: str) -> list[str]:
    folded = _fold(text)
    kinds: list[str] = []
    if "RELACOES PREVIDENCIARIAS" in folded:
        kinds.append("RELACOES_PREVIDENCIARIAS")
    if "REMUNERACOES" in folded or "SALARIO CONTRIB" in folded or "CONTRIBUICOES" in folded:
        kinds.append("REMUNERACOES_E_CONTRIBUICOES")
    if "ANO CIVIL" in folded:
        kinds.append("ANO_CIVIL")
    if not kinds:
        kinds.append("NAO_IDENTIFICADO")
    return kinds


def _sequence_blocks(text: str) -> list[tuple[int, str]]:
    """Agrupa blocos que começam por número de sequência, tolerando quebra de linha."""
    lines = text.splitlines()
    blocks: list[tuple[int, list[str]]] = []
    current_seq: Optional[int] = None
    current_lines: list[str] = []

    def flush() -> None:
        nonlocal current_seq, current_lines
        if current_seq is not None and current_lines:
            blocks.append((current_seq, current_lines[:]))
        current_seq = None
        current_lines = []

    relations_section_seen = False
    for raw_line in lines:
        line = _normalize_space(raw_line)
        if not line:
            if current_seq is not None:
                current_lines.append("")
            continue
        folded = _fold(line)
        if "RELACOES PREVIDENCIARIAS" in folded or re.search(r"RELACAO PREVIDENCIARIA\s+\d+", folded):
            relations_section_seen = True
        # Ignora títulos repetidos de página, cabeçalhos e numeração de página.
        seq_match = re.match(r"^(\d{1,3})\s+(.+)$", line)
        starts_sequence = bool(seq_match and (DATE_CANDIDATE_RE.search(line) or NIT_RE.search(line) or CNPJ_RE.search(line)))
        standalone_seq = bool(relations_section_seen and re.fullmatch(r"\d{1,3}", line))
        if starts_sequence or standalone_seq:
            flush()
            current_seq = int(seq_match.group(1)) if seq_match else int(line)
            current_lines = [line] if seq_match else []
        elif current_seq is not None:
            # Não levar texto de remuneração para o bloco do vínculo.
            if re.search(r"(?i)^(Remunerações|Contribuições|Detalhamento de remunerações|Competência\b)", line):
                flush()
            else:
                current_lines.append(line)
    flush()
    return [(seq, " ".join(part for part in lines_part if part)) for seq, lines_part in blocks]


def _filiado_category_signals(text: str) -> list[str]:
    """Identifica somente marcadores textuais específicos de categoria.

    A palavra "rural", isoladamente, não comprova a condição de segurado
    especial: pode descrever empregado rural, empregador ou atividade.
    """
    value = _fold(text)
    signals: list[str] = []

    domestic = bool(re.search(
        r"\b(?:EMPREGADO|TRABALHADOR)\s+DOMESTICO\b|\bDOMESTICO\b",
        value,
    ))
    if domestic:
        signals.append("EMPREGADO_DOMESTICO")

    if re.search(r"\bMICROEMPREENDEDOR\s+INDIVIDUAL\b|\bMEI\b", value):
        signals.append("MEI")
    elif re.search(
        r"\bCONTRIBUINTE\s+INDIVIDUAL\b|\bAUTONOMO\b|\bEMPRESARIO\b",
        value,
    ):
        signals.append("CONTRIBUINTE_INDIVIDUAL")
    if re.search(r"\bFACULTATIVO\b", value):
        signals.append("FACULTATIVO")
    if re.search(r"\bTRABALHADOR\s+AVULSO\b|\bAVULSO\b", value):
        signals.append("TRABALHADOR_AVULSO")
    if re.search(
        r"\bSEGURADO\s+ESPECIAL\b|\bREGIME\s+DE\s+ECONOMIA\s+FAMILIAR\b",
        value,
    ):
        signals.append("SEGURADO_ESPECIAL")
    if not domestic and re.search(r"\bEMPREGADO\b|\bAGENTE\s+PUBLICO\b", value):
        signals.append("EMPREGADO")
    if re.search(r"\bBENEFICIO\b|\bAUXILIO\b|\bAPOSENTADORIA\b|\bPENSAO\b", value):
        signals.append("BENEFICIO")
    return signals


def _classify_filiado(text: str) -> Optional[str]:
    signals = _filiado_category_signals(text)
    # Marcadores simultâneos de categorias diferentes exigem revisão.
    return signals[0] if len(signals) == 1 else None


def _filiado_classification_alert(text: str) -> Optional[dict[str, Any]]:
    """Cria alerta quando o texto não permite enquadramento automático seguro."""
    value = _fold(text)
    signals = _filiado_category_signals(text)
    if len(signals) > 1:
        categories = ", ".join(signals)
        return {
            "codigo": "CATEGORIAS_FILIADO_CONFLITANTES",
            "severidade": "REVISAO_OBRIGATORIA",
            "categorias_detectadas": signals,
            "descricao": (
                "O bloco do CNIS contém marcadores de categorias diferentes "
                f"({categories}). O tipo de filiado ficou sem classificação automática; "
                "confira o vínculo no documento original."
            ),
        }
    if not signals and re.search(r"\bRURAL\b|\bRURICOLA\b", value):
        return {
            "codigo": "CATEGORIA_RURAL_AMBIGUA",
            "severidade": "REVISAO_OBRIGATORIA",
            "categorias_detectadas": [],
            "descricao": (
                "O texto menciona atividade rural, mas não identifica expressamente "
                "a categoria previdenciária. A palavra 'rural' não comprova, sozinha, "
                "a condição de segurado especial. Confira se o caso é de empregado, "
                "contribuinte individual ou segurado especial."
            ),
        }
    return None


def _parse_relation_block(sequence: int, block: str) -> Optional[Vinculo]:
    dates = list(DATE_CANDIDATE_RE.finditer(block))
    if not dates:
        return None
    start = _parse_date_br(dates[0].group(0))
    end = _parse_date_br(dates[1].group(0)) if len(dates) > 1 else None
    if not start:
        return None

    nit_match = NIT_RE.search(block)
    cnpj_match = CNPJ_RE.search(block)
    cpf_match = CPF_RE.search(block)
    cei_match = CEI_RE.search(block)
    # O campo armazena o identificador do empregador, que pode ser CNPJ, CPF ou CEI.
    code_match = cnpj_match or cpf_match or cei_match

    # O texto da origem/empregador costuma ficar entre os identificadores e as datas.
    first_date_pos = dates[0].start()
    before_dates = block[:first_date_pos]
    after_dates = block[dates[-1].end():]
    clean_before = before_dates
    clean_before = re.sub(rf"^\s*{sequence}\s+", "", clean_before)
    if nit_match:
        clean_before = clean_before.replace(nit_match.group(0), " ", 1)
    if code_match:
        clean_before = clean_before.replace(code_match.group(0), " ", 1)
    clean_before = _normalize_space(clean_before).strip(" -|:")

    tipo = _classify_filiado(block)
    origem = None
    empregador = None
    if clean_before:
        # Se a origem indicar recolhimento ou benefício, preservar o rótulo.
        if re.search(r"(?i)RECOLHIMENTO|BENEFICIO|CONTRIBUICAO", clean_before):
            origem = clean_before
        else:
            empregador = clean_before
            origem = clean_before

    tail_and_block = f"{block} {after_dates}"
    last_comp_matches = list(COMPETENCIA_RE.finditer(after_dates))
    last_rem = _parse_competencia(last_comp_matches[-1].group(0)) if last_comp_matches else None
    # Indicadores podem ficar depois das datas, no fim do bloco ou em linha própria.
    # O extrator reconhece somente códigos com formato oficial (ou códigos simples
    # conhecidos), evitando transformar palavras como EMPREGADO/ATIVO em indicadores.
    indicators = _extract_indicators(block)
    nature = "BENEFICIO" if tipo == "BENEFICIO" or re.search(r"(?i)\bBENEFICIO\b", block) else "VINCULO"
    if re.search(r"(?i)RECOLHIMENTO|CONTRIBUINTE INDIVIDUAL|FACULTATIVO", block) and not empregador:
        nature = "RECOLHIMENTO"

    species_match = re.search(r"(?i)(\d{1,3})\s*[-–]\s*([A-ZÀ-Ú][A-ZÀ-Ú /-]{3,})", block)
    species = f"{species_match.group(1)} - {species_match.group(2).strip()}" if species_match else None
    situation_match = re.search(r"(?i)\b(CESSADO|ATIVO|SUSPENSO|ENCERRADO)\b", block)
    cargo = _label_value(
        block, r"(?:CARGO|FUN[CÇ][AÃ]O|OCUPA[CÇ][AÃ]O)\s*:?",
        [r"CBO", r"DATA\s+IN[IÍ]CIO", r"DATA\s+FIM", r"INDICADORES", r"TIPO\s+FILIADO"],
    )
    cbo_raw = _label_value(
        block, r"CBO\s*:?",
        [r"CARGO", r"FUN[CÇ][AÃ]O", r"OCUPA[CÇ][AÃ]O", r"DATA\s+IN[IÍ]CIO", r"DATA\s+FIM"],
    )
    cbo_match = re.search(r"(?<!\d)(\d{4,6})(?!\d)", cbo_raw or "")
    cbo = cbo_match.group(1) if cbo_match else None

    confidence = "ALTA" if len(dates) >= 2 and (nit_match or code_match or tipo) else "MEDIA"
    if len(dates) == 1:
        confidence = "BAIXA"

    return Vinculo(
        sequencia=sequence,
        nit=nit_match.group(0) if nit_match else None,
        codigo_empregador=code_match.group(0) if code_match else None,
        empregador=empregador,
        origem_vinculo=origem,
        tipo_filiado=tipo,
        data_inicio=start,
        data_fim=end,
        ultima_remuneracao=last_rem,
        indicadores=indicators,
        natureza_registro=nature,
        especie_beneficio=species,
        situacao_beneficio=situation_match.group(1).upper() if situation_match else None,
        texto_original=block,
        confianca=confidence,
        cargo_funcao=cargo,
        cbo=cbo,
    )


def _parse_vinculos(text: str) -> list[Vinculo]:
    parsed: list[Vinculo] = []
    seen: set[tuple[Any, ...]] = set()
    for seq, block in _sequence_blocks(text):
        item = _parse_relation_block(seq, block)
        if not item:
            continue
        key = (item.sequencia, item.data_inicio, item.data_fim, item.codigo_empregador, item.origem_vinculo)
        if key not in seen:
            parsed.append(item)
            seen.add(key)

    # Fallback: layouts com número de sequência e datas dentro da mesma linha, mas sem quebra clara.
    if not parsed:
        for line in text.splitlines():
            line = _normalize_space(line)
            match = re.match(r"^(\d{1,3})\s+(.+)$", line)
            if not match or not DATE_RE.search(line):
                continue
            item = _parse_relation_block(int(match.group(1)), line)
            if item:
                key = (item.sequencia, item.data_inicio, item.data_fim, item.codigo_empregador, item.origem_vinculo)
                if key not in seen:
                    parsed.append(item)
                    seen.add(key)
    return parsed


# ---------------------------------------------------------------------------
# Remunerações e contribuições
# ---------------------------------------------------------------------------
def _current_sequence_before(text: str, position: int) -> Optional[int]:
    # Procura o último cabeçalho explícito em todo o texto anterior.
    # Tabelas CNIS extensas podem ultrapassar 700 caracteres entre o cabeçalho
    # do vínculo e suas últimas competências; limitar a janela perdia a sequência
    # e deixava remunerações sem associação auditável.
    prefix = text[:position]
    patterns = [
        r"(?i)(?:DETALHAMENTO\s+DE\s+REMUNERA[CÇ][OÕ]ES|CONTRIBUI[CÇ][OÕ]ES|REMUNERA[CÇ][OÕ]ES|RELA[CÇ][AÃ]O\s+PREVIDENCI[AÁ]RIA)\s*(?:[-–:]\s*)?SEQ\.?\s*(\d+)",
        r"(?i)SEQ\.?\s*(\d+)\s*(?:\n|\s)*(?:REMUNERA[CÇ][OÕ]ES|CONTRIBUI[CÇ][OÕ]ES)",
    ]
    last: Optional[tuple[int, int]] = None
    for pattern in patterns:
        for match in re.finditer(pattern, prefix):
            last = (match.start(), int(match.group(1)))
    if last:
        return last[1]
    # Alguns layouts informam "Relação Previdenciária 1".
    for match in re.finditer(r"(?i)RELA[CÇ][AÃ]O\s+PREVIDENCI[AÁ]RIA\s+(\d+)", prefix):
        last = (match.start(), int(match.group(1)))
    return last[1] if last else None


def _parse_remunerations(text: str, known_sequences: set[int]) -> list[Remuneracao]:
    parsed: list[Remuneracao] = []
    seen: set[tuple[Any, ...]] = set()
    competencies = list(COMPETENCIA_RE.finditer(text))

    for index, comp_match in enumerate(competencies):
        start = comp_match.start()
        end = competencies[index + 1].start() if index + 1 < len(competencies) else min(len(text), comp_match.end() + 240)
        # Uma linha de competência não pode herdar indicadores do próximo
        # vínculo. Entre a última competência de uma tabela e a próxima,
        # o PDF pode inserir outro cabeçalho "Seq. NIT" com IREC-INDPEND.
        section_boundary = re.search(
            r"(?i)\b(?:SEQ\.?\s*NIT\b|RELA[CÇ][OÕ]ES\s+PREVIDENCI[AÁ]RIAS\b)",
            text[comp_match.end():end],
        )
        if section_boundary:
            end = comp_match.end() + section_boundary.start()
        chunk = text[comp_match.end():end]
        line_start = text.rfind(chr(10), 0, start) + 1
        line_end = text.find(chr(10), start)
        if line_end < 0:
            line_end = len(text)
        row_line = text[line_start:line_end]

        # A competência deve ser preservada quando a linha pertence claramente
        # a uma tabela de remunerações/contribuições, mesmo sem valor legível.
        # O registro fica sem salário, com confiança baixa e revisão pendente.
        # Mantém o contexto desde o último título de seção, e não apenas
        # os 450 caracteres anteriores. Em extratos longos, o cabeçalho das
        # colunas pode ficar muitas competências atrás da linha atual.
        folded_prefix = _fold(text[:start])
        last_contribution_heading = folded_prefix.rfind("CONTRIBUICOES")
        last_remuneration_heading = folded_prefix.rfind("REMUNERACOES")
        section_start = max(last_contribution_heading, last_remuneration_heading)
        context = (
            folded_prefix[section_start:]
            if section_start >= 0
            else folded_prefix[-450:]
        )
        # Alguns leiautes apresentam a tabela como "Detalhamento de
        # Remunerações", mas as colunas são de contribuição. A combinação
        # Data Pgto + Valor da Contribuição identifica esse caso mesmo quando
        # uma das duas quantias não foi extraída; o valor isolado não pode
        # ser promovido a salário de contribuição.
        contribution_columns = (
            "DATA PGTO" in context
            and bool(re.search(r"\bVALOR\s+(?:DA\s+)?CONTRIB", context))
        )
        has_section_heading = max(last_contribution_heading, last_remuneration_heading) >= 0
        is_contribution_table = (
            contribution_columns
            or (
                last_contribution_heading > last_remuneration_heading
                if has_section_heading
                else ("DATA PGTO" in context or "SALARIO CONTRIB" in context)
            )
        )
        is_remuneration_table = (
            last_remuneration_heading > last_contribution_heading
            if has_section_heading
            else False
        )
        amounts = _money_matches(chunk)

        if not amounts:
            line_start = text.rfind("\n", 0, start) + 1
            line_end = text.find("\n", start)
            if line_end < 0:
                line_end = len(text)
            row_line = text[line_start:line_end]
            row_match = COMPETENCIA_RE.search(row_line)
            prefix = row_line[:row_match.start()].strip() if row_match else ""
            looks_like_competence_row = bool(
                row_match
                and (
                    not prefix
                    or re.fullmatch(r"\d{1,3}", prefix)
                )
            )
            if not looks_like_competence_row or not (is_contribution_table or is_remuneration_table):
                continue

            seq = _current_sequence_before(text, start)
            if seq not in known_sequences:
                seq = None
            tipo = "CONTRIBUICAO" if is_contribution_table else "REMUNERACAO"
            indicators = _extract_indicators(chunk)
            competencia = f"{int(comp_match.group(2)):04d}-{int(comp_match.group(1)):02d}"
            key = (seq, competencia, None, None, None, tuple(indicators), tipo)
            if key in seen:
                continue
            seen.add(key)
            parsed.append(
                Remuneracao(
                    sequencia_vinculo=seq,
                    competencia=competencia,
                    data_pagamento=None,
                    valor_contribuicao_centavos=None,
                    salario_contribuicao_centavos=None,
                    indicadores=indicators,
                    tipo_lancamento=tipo,
                    texto_original=f"{comp_match.group(0)} {row_line[:180]}".strip(),
                    confianca="BAIXA",
                )
            )
            continue

        # Evita capturar números de benefício ou valores que aparecem depois de um novo cabeçalho.
        if len(amounts) > 3:
            amounts = amounts[:3]

        payment_match = DATE_RE.search(chunk[:100])
        payment = _parse_date_br(payment_match.group(0)) if payment_match else None
        values = [item[1] for item in amounts]
        raw_money = [item[0] for item in amounts]
        is_competence_row_with_payment = bool(payment_match and len(values) >= 2)
        if is_contribution_table:
            tipo = "CONTRIBUICAO"
            if len(values) >= 2:
                paid_value, salary_value = values[0], values[1]
            else:
                # Em tabela de contribuições, um único valor não pode ser
                # presumido como salário: preservá-lo no campo de contribuição.
                paid_value = values[0] if values else None
                salary_value = None
        elif is_competence_row_with_payment:
            tipo = "CONTRIBUICAO"
            paid_value, salary_value = values[0], values[1]
        else:
            tipo = "REMUNERACAO"
            paid_value, salary_value = None, values[0]

        # O chunk termina na competência seguinte. Não usar a linha física inteira:
        # layouts com duas ou três competências lado a lado poderiam copiar o
        # indicador de uma competência vizinha para esta.
        indicators = _extract_indicators(chunk)
        seq = _current_sequence_before(text, start)
        if seq not in known_sequences:
            seq = None
        confidence = (
            "BAIXA" if salary_value is None
            else "ALTA" if len(values) >= 2 and payment
            else "MEDIA"
        )

        competencia = f"{int(comp_match.group(2)):04d}-{int(comp_match.group(1)):02d}"
        key = (seq, competencia, payment, paid_value, salary_value, tuple(indicators), tipo)
        if key in seen:
            continue
        seen.add(key)
        parsed.append(
            Remuneracao(
                sequencia_vinculo=seq,
                competencia=competencia,
                data_pagamento=payment,
                valor_contribuicao_centavos=paid_value,
                salario_contribuicao_centavos=salary_value,
                indicadores=indicators,
                tipo_lancamento=tipo,
                texto_original=f"{comp_match.group(0)} {chunk[:180]}".strip(),
                confianca=confidence,
            )
        )

    parsed.sort(key=lambda item: (item.competencia, item.sequencia_vinculo or 0))
    return parsed



def _validate_extracted_records(
    vinculos: list[Vinculo],
    remuneracoes: list[Remuneracao],
) -> list[dict[str, Any]]:
    """Aponta ambiguidades de extração sem alterar valores nem presumir correções."""
    findings: list[dict[str, Any]] = []
    links_by_sequence: dict[int, list[Vinculo]] = {}
    for link in vinculos:
        link.avisos_validacao = []
        if link.sequencia is not None:
            links_by_sequence.setdefault(int(link.sequencia), []).append(link)
        category_alert = _filiado_classification_alert(link.texto_original)
        if category_alert:
            link.avisos_validacao.append(category_alert["descricao"])
            link.confianca = "BAIXA"
            findings.append({
                **category_alert,
                "sequencia_cnis": link.sequencia,
            })
        if link.data_inicio and link.data_fim and link.data_fim < link.data_inicio:
            message = (
                "A data final do vínculo é anterior à data inicial. Confira as duas datas "
                "no PDF original; nenhuma delas foi ajustada automaticamente."
            )
            link.avisos_validacao.append(message)
            link.confianca = "BAIXA"
            findings.append({
                "codigo": "PERIODO_VINCULO_INVERTIDO",
                "severidade": "REVISAO_OBRIGATORIA",
                "sequencia_cnis": link.sequencia,
                "descricao": message,
            })

    ambiguous_sequences: set[int] = set()
    for sequence, links in links_by_sequence.items():
        if len(links) > 1:
            ambiguous_sequences.add(sequence)
            message = (
                f"A sequência CNIS {sequence} aparece em {len(links)} registros de vínculo. "
                "As remunerações dessa sequência não serão associadas automaticamente a nenhum deles."
            )
            for link in links:
                link.avisos_validacao.append(message)
                link.confianca = "BAIXA"
            for remuneration in remuneracoes:
                if remuneration.sequencia_vinculo == sequence:
                    remuneration.avisos_validacao.append(message)
                    remuneration.confianca = "BAIXA"
            findings.append({
                "codigo": "SEQUENCIA_CNIS_REPETIDA",
                "severidade": "REVISAO_OBRIGATORIA",
                "sequencia_cnis": sequence,
                "quantidade_registros": len(links),
                "descricao": message,
            })

    groups: dict[tuple[int, str, str], list[Remuneracao]] = {}
    for item in remuneracoes:
        item.avisos_validacao = list(item.avisos_validacao or [])
        if item.sequencia_vinculo is not None:
            key = (int(item.sequencia_vinculo), str(item.competencia), str(item.tipo_lancamento))
            groups.setdefault(key, []).append(item)

    for (sequence, competence, launch_type), rows in groups.items():
        distinct_salaries = sorted({
            int(row.salario_contribuicao_centavos)
            for row in rows
            if row.salario_contribuicao_centavos is not None
        })
        if len(distinct_salaries) > 1:
            message = (
                f"Há valores diferentes de salário de contribuição para a sequência {sequence}, "
                f"competência {competence}. Os valores foram preservados como alternativas e "
                "nenhum foi escolhido automaticamente."
            )
            for row in rows:
                row.avisos_validacao.append(message)
                row.confianca = "BAIXA"
            findings.append({
                "codigo": "SALARIOS_CONFLITANTES_NA_COMPETENCIA",
                "severidade": "REVISAO_OBRIGATORIA",
                "sequencia_cnis": sequence,
                "competencia": competence,
                "tipo_lancamento": launch_type,
                "quantidade_registros": len(rows),
                "valores_centavos": distinct_salaries,
                "descricao": message,
            })

    for item in remuneracoes:
        sequence = item.sequencia_vinculo
        if sequence is None or int(sequence) in ambiguous_sequences:
            continue
        links = links_by_sequence.get(int(sequence), [])
        if len(links) != 1 or links[0].natureza_registro == "BENEFICIO":
            continue
        competence = str(item.competencia or "")
        if not re.fullmatch(r"\d{4}-(0[1-9]|1[0-2])", competence):
            continue
        link = links[0]
        start_month = (link.data_inicio or "")[:7]
        end_month = (link.data_fim or "")[:7]
        if (start_month and competence < start_month) or (end_month and competence > end_month):
            message = (
                f"A competência {competence} está fora do período cadastrado para o vínculo "
                f"da sequência {sequence} ({start_month or 'início não identificado'} a "
                f"{end_month or 'em aberto'}). Confira o PDF; o período não foi alterado."
            )
            item.avisos_validacao.append(message)
            findings.append({
                "codigo": "COMPETENCIA_FORA_DO_PERIODO_DO_VINCULO",
                "severidade": "CONFERIR",
                "sequencia_cnis": sequence,
                "competencia": competence,
                "descricao": message,
            })
    return findings



def _validate_relation_date_tokens(
    text: str,
    vinculos: list[Vinculo],
) -> list[dict[str, Any]]:
    """Registra datas impossíveis em blocos de vínculo sem descartar o alerta.

    Uma data inválida no início pode impedir a criação do vínculo; uma data final
    inválida pode parecer um vínculo em aberto. Em ambos os casos, o texto não é
    corrigido e o alerta fica no documento CNIS para revisão.
    """
    links_by_sequence: dict[int, list[Vinculo]] = {}
    for link in vinculos:
        if link.sequencia is not None:
            links_by_sequence.setdefault(int(link.sequencia), []).append(link)

    findings: list[dict[str, Any]] = []
    seen: set[tuple[int, tuple[str, ...]]] = set()
    for sequence, block in _sequence_blocks(text):
        tokens = [match.group(0) for match in DATE_CANDIDATE_RE.finditer(block)]
        invalid = [token for token in tokens if _parse_date_br(token) is None]
        if not invalid:
            continue
        key = (int(sequence), tuple(invalid))
        if key in seen:
            continue
        seen.add(key)
        fields: list[str] = []
        for index, token in enumerate(tokens):
            if token not in invalid:
                continue
            field_name = "data_inicio" if index == 0 else "data_fim" if index == 1 else "outra_data"
            if field_name not in fields:
                fields.append(field_name)
        message = (
            f"O registro de vínculo da sequência {sequence} contém data(s) impossível(is) ou inválida(s): "
            f"{', '.join(invalid)}. Confira o documento original; nenhuma data foi corrigida."
        )
        for link in links_by_sequence.get(int(sequence), []):
            link.avisos_validacao.append(message)
            link.confianca = "BAIXA"
        findings.append({
            "codigo": "DATA_VINCULO_INVALIDA",
            "severidade": "REVISAO_OBRIGATORIA",
            "sequencia_cnis": int(sequence),
            "campos": fields,
            "datas_invalidas": invalid,
            "descricao": message,
        })
    return findings


# ---------------------------------------------------------------------------
# Serviço público do leitor
# ---------------------------------------------------------------------------
def montar_dados_pre_cadastro(result: CNISResult) -> dict[str, Any]:
    """Monta dados prontos para o cadastro a partir do que o CNIS realmente informa.

    Não confunde salário de contribuição com salário-base ou salário líquido.
    Campos ausentes permanecem None; os vínculos e competências seguem pendentes.
    """
    insured = result.segurado
    cpf_digits = re.sub(r"\D", "", insured.cpf or "")
    nit_digits = re.sub(r"\D", "", insured.nit or "")
    personal = {
        "nome_completo": insured.nome,
        "cpf": cpf_digits if len(cpf_digits) == 11 else None,
        "pis_pasep": nit_digits if len(nit_digits) in {10, 11} else None,
        "data_nascimento": insured.data_nascimento,
        "sexo": insured.sexo or "NAO_INFORMADO",
        "cargo_funcao": None,
        "cbo": None,
    }
    links = []
    for link in result.vinculos:
        identifier = re.sub(r"\D", "", link.codigo_empregador or "")
        identifier_type = (
            "CNPJ" if len(identifier) == 14
            else "CPF" if len(identifier) == 11
            else "CEI" if len(identifier) == 12
            else None
        )
        links.append({
            "sequencia_cnis": link.sequencia,
            "razao_social": link.empregador,
            "identificador_empregador": identifier or None,
            "tipo_identificador_empregador": identifier_type,
            "cnpj": identifier if identifier_type == "CNPJ" else None,
            "categoria": link.tipo_filiado,
            "natureza_registro": link.natureza_registro,
            "data_inicio_vinculo": link.data_inicio,
            "data_admissao": (
                link.data_inicio
                if link.tipo_filiado in {"EMPREGADO", "EMPREGADO_DOMESTICO"}
                else None
            ),
            "data_fim_vinculo": link.data_fim,
            "cargo_funcao": link.cargo_funcao,
            "cbo": link.cbo,
            "indicadores": list(link.indicadores),
            "confianca": link.confianca,
        })
    competences = [{
        "sequencia_cnis": item.sequencia_vinculo,
        "competencia": item.competencia,
        "data_pagamento": item.data_pagamento,
        "salario_contribuicao_centavos": item.salario_contribuicao_centavos,
        "valor_contribuicao_centavos": item.valor_contribuicao_centavos,
        "tipo_lancamento": item.tipo_lancamento,
        "indicadores": list(item.indicadores),
        "confianca": item.confianca,
        "salario_base_centavos": None,
        "total_proventos_centavos": None,
        "total_descontos_centavos": None,
        "valor_liquido_centavos": None,
    } for item in result.remuneracoes]
    missing = [
        key for key, value in personal.items()
        if value is None or (key == "sexo" and value == "NAO_INFORMADO")
    ]
    return {
        "origem": "CNIS",
        "dados_pessoais": personal,
        "empresas_vinculos": links,
        "competencias_remuneracoes": competences,
        "campos_nao_informados_no_cnis": [
            "salario_base_centavos",
            "total_proventos_centavos",
            "total_descontos_centavos",
            "valor_liquido_centavos",
        ],
        "campos_pessoais_a_conferir": missing,
        "observacao": (
            "Pré-cadastro preliminar. Salário de contribuição do CNIS não é "
            "salário contratual, proventos ou valor líquido de holerite. "
            "Vínculos e competências permanecem pendentes de conferência."
        ),
    }


def montar_snapshot_calculo_cnis(result: CNISResult) -> dict[str, Any]:
    """Converte a extração do CNIS em fotografia avulsa, sem cadastrar pessoa.

    Os IDs são locais à fotografia e servem somente para relacionar vínculos,
    remunerações e hipóteses. Nenhum dado é inserido em clientes, vínculos ou
    remunerações do banco do escritório.
    """
    if not isinstance(result, CNISResult):
        raise TypeError("O resultado da leitura do CNIS é inválido.")

    now = datetime.now().astimezone().isoformat(timespec="seconds")
    sequence_counts: dict[int, int] = {}
    for item in result.vinculos:
        if item.sequencia is not None:
            sequence_counts[item.sequencia] = sequence_counts.get(item.sequencia, 0) + 1

    links: list[dict[str, Any]] = []
    sequence_to_link_id: dict[int, int] = {}
    skipped_links_without_start = 0
    for item in result.vinculos:
        # Sem data inicial não existe período civil calculável. O dado original
        # continua em CNISResult/texto bruto e é sinalizado na prévia.
        if not item.data_inicio:
            skipped_links_without_start += 1
            continue
        link_id = len(links) + 1
        observations = {
            "documento_cnis_id": 1,
            "origem_documento": "CNIS_PREVIA_SEM_CADASTRO",
            "sha256_documento": result.sha256,
            "sequencia_cnis": item.sequencia,
            "natureza_registro": item.natureza_registro,
            "especie_beneficio": item.especie_beneficio,
            "situacao_beneficio": item.situacao_beneficio,
            "cargo_funcao": item.cargo_funcao,
            "cbo": item.cbo,
            "indicadores": list(item.indicadores or []),
            "texto_original": item.texto_original,
            "confianca_extracao": item.confianca,
            "avisos_validacao": list(item.avisos_validacao or []),
            "origem_ocr": bool(result.paginas_ocr),
        }
        links.append({
            "id": link_id,
            "cliente_id": None,
            "categoria": "COMUM" if item.natureza_registro == "VINCULO" else item.natureza_registro,
            "empregador": item.empregador,
            "cnpj": item.codigo_empregador,
            "nit_pis_pasep": item.nit,
            "cargo_funcao": item.cargo_funcao,
            "cbo": item.cbo,
            "data_inicio": item.data_inicio,
            "data_fim": item.data_fim,
            "tipo_filiado": item.tipo_filiado,
            "especie_beneficio": item.especie_beneficio,
            "situacao_beneficio": item.situacao_beneficio,
            "sequencia_cnis": item.sequencia,
            "confianca_extracao": item.confianca,
            "indicador_cnis": ", ".join(item.indicadores) if item.indicadores else None,
            "incluir_calculo": 0,
            "status_revisao": "PENDENTE_CONFERENCIA",
            "observacoes": json.dumps(observations, ensure_ascii=False),
            "especial_grau": None,
            "especial_conversao_confirmada": 0,
            "especial_reconhecimento_confirmado": 0,
            "criado_em": now,
            "atualizado_em": now,
        })
        if item.sequencia is not None and sequence_counts.get(item.sequencia) == 1:
            sequence_to_link_id[item.sequencia] = link_id

    salaries: list[dict[str, Any]] = []
    skipped_salaries_negative = 0
    for item in result.remuneracoes:
        amount = item.salario_contribuicao_centavos
        if amount is not None and amount < 0:
            skipped_salaries_negative += 1
            continue
        observations = {
            "documento_cnis_id": 1,
            "origem_documento": "CNIS_PREVIA_SEM_CADASTRO",
            "sha256_documento": result.sha256,
            "sequencia_cnis": item.sequencia_vinculo,
            "texto_original": item.texto_original,
            "confianca_extracao": item.confianca,
            "avisos_validacao": list(item.avisos_validacao or []),
            "codigos_alerta_validacao": [
                str(finding.get("codigo"))
                for finding in result.inconsistencias
                if finding.get("codigo")
                and finding.get("sequencia_cnis") == item.sequencia_vinculo
                and (
                    not finding.get("competencia")
                    or finding.get("competencia") == item.competencia
                )
            ],
            "indicadores": list(item.indicadores or []),
            "origem_ocr": bool(result.paginas_ocr),
        }
        salaries.append({
            "id": len(salaries) + 1,
            "cliente_id": None,
            "vinculo_id": sequence_to_link_id.get(item.sequencia_vinculo),
            "sequencia_cnis": item.sequencia_vinculo,
            "competencia": item.competencia,
            "valor_centavos": 0 if amount is None else int(amount),
            "indicador_cnis": ", ".join(item.indicadores) if item.indicadores else None,
            "origem": "CNIS_PDF_OCR" if result.paginas_ocr else "CNIS_PDF",
            "status_validacao": "PENDENTE_CONFERENCIA",
            "descartar": 0,
            "salario_contribuicao_ausente": int(amount is None),
            "carencia_confirmada": 0,
            "observacoes": json.dumps(observations, ensure_ascii=False),
            "data_pagamento": item.data_pagamento,
            "valor_contribuicao_centavos": item.valor_contribuicao_centavos,
            "tipo_lancamento": item.tipo_lancamento,
            "criado_em": now,
            "atualizado_em": now,
        })

    return {
        "cliente_id": None,
        "vinculos": links,
        "remuneracoes": salaries,
        "documentos_atividade_especial": [],
        "origem_extracao": "CNIS_PREVIA_SEM_CADASTRO",
        "hash_documento_origem": result.sha256,
        "arquivo_origem": Path(result.arquivo).name,
        "paginas_documento": result.paginas,
        "versao_leitor": result.versao_leitor,
        "vinculos_sem_data_inicial_ignorados_da_contagem": skipped_links_without_start,
        "remuneracoes_negativas_ignoradas": skipped_salaries_negative,
    }


def read_cnis(pdf_path: str | Path) -> CNISResult:
    path = Path(pdf_path).expanduser().resolve()
    text, pages, extraction_warnings, ocr_pages, ocr_requested_pages, ocr_rejected = _extract_pdf_text_details(path)
    sha256 = hashlib.sha256(path.read_bytes()).hexdigest()
    insured = _extract_insured(text)
    types = _detect_extract_types(text)
    vinculos = _parse_vinculos(text)
    sequences = {item.sequencia for item in vinculos if item.sequencia is not None}
    remuneracoes = _parse_remunerations(text, sequences)
    if ocr_pages:
        for item in vinculos:
            if item.confianca == "ALTA":
                item.confianca = "MEDIA"
        for item in remuneracoes:
            if item.confianca == "ALTA":
                item.confianca = "MEDIA"

    inconsistencias = _validate_extracted_records(vinculos, remuneracoes)
    inconsistencias.extend(_validate_relation_date_tokens(text, vinculos))
    warnings = list(extraction_warnings)
    if inconsistencias:
        warnings.append(
            f"A validação automática identificou {len(inconsistencias)} alerta(s) de consistência. "
            "Os valores originais foram preservados; confira os detalhes antes de revisar os registros."
        )
    if not insured.nome:
        warnings.append("Nome do segurado não identificado automaticamente; conferir a primeira página.")
    if not insured.cpf and not insured.nit:
        warnings.append("CPF e NIT não foram identificados; conferir os dados de identificação.")
    if not vinculos:
        warnings.append(
            "Nenhum vínculo estruturado foi reconhecido com segurança. O texto bruto foi preservado; "
            "o leiaute precisa de conferência antes de qualquer importação definitiva."
        )
    if not remuneracoes:
        warnings.append(
            "Nenhuma remuneração/contribuição foi reconhecida automaticamente. Verifique se foi emitido "
            "o extrato que contém remunerações ou contribuições."
        )
    missing_salary_competencies = [
        item.competencia for item in remuneracoes
        if item.salario_contribuicao_centavos is None
    ]
    if missing_salary_competencies:
        examples = ", ".join(missing_salary_competencies[:8])
        suffix = "…" if len(missing_salary_competencies) > 8 else ""
        warnings.append(
            f"{len(missing_salary_competencies)} competência(s) foram preservadas sem salário legível "
            f"e exigem conferência no documento original: {examples}{suffix}."
        )
    if len(vinculos) > 1 and any(item.sequencia_vinculo is None for item in remuneracoes):
        warnings.append(
            "Há remunerações sem sequência de vínculo identificada. Elas foram preservadas sem associação "
            "automática a um vínculo para evitar atribuição indevida."
        )
    if "ANO_CIVIL" in types:
        warnings.append(
            "Foi identificada seção Ano Civil. O formato pode diferir do Extrato Previdenciário tradicional; "
            "confira a extração e não presuma que todos os dados mensais estejam presentes."
        )
    if any(item.confianca == "BAIXA" for item in vinculos):
        warnings.append("Há vínculos com baixa confiança de extração; revise datas, empregador e sequência.")

    return CNISResult(
        arquivo=str(path),
        sha256=sha256,
        paginas=pages,
        tipo_extrato=types,
        segurado=insured,
        vinculos=vinculos,
        remuneracoes=remuneracoes,
        avisos=warnings,
        texto_extraido=text,
        paginas_ocr=ocr_pages,
        paginas_ocr_solicitadas=ocr_requested_pages,
        linhas_ocr_rejeitadas=ocr_rejected,
        inconsistencias=inconsistencias,
    )


def export_json(result: CNISResult, destination: str | Path, include_raw_text: bool = True) -> Path:
    target = Path(destination).expanduser().resolve()
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(
        json.dumps(result.to_dict(incluir_texto_bruto=include_raw_text), ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    return target


# ---------------------------------------------------------------------------
# Persistência opcional no banco da Etapa 1
# ---------------------------------------------------------------------------
def _ensure_db_columns(conn: Any) -> None:
    """Migração aditiva e segura para guardar campos existentes no CNIS novo."""
    columns = {row[1] for row in conn.execute("PRAGMA table_info(remuneracoes)").fetchall()}
    if "sequencia_cnis" not in columns:
        conn.execute("ALTER TABLE remuneracoes ADD COLUMN sequencia_cnis INTEGER")
    if "data_pagamento" not in columns:
        conn.execute("ALTER TABLE remuneracoes ADD COLUMN data_pagamento TEXT")
    if "valor_contribuicao_centavos" not in columns:
        conn.execute("ALTER TABLE remuneracoes ADD COLUMN valor_contribuicao_centavos INTEGER")
    if "tipo_lancamento" not in columns:
        conn.execute("ALTER TABLE remuneracoes ADD COLUMN tipo_lancamento TEXT NOT NULL DEFAULT 'REMUNERACAO'")
    if "salario_contribuicao_ausente" not in columns:
        conn.execute("ALTER TABLE remuneracoes ADD COLUMN salario_contribuicao_ausente INTEGER NOT NULL DEFAULT 0")


def _store_original_pdf(result: CNISResult, database: Any, cliente_id: int) -> tuple[Path, bool]:
    """Copia o CNIS para a área persistente do aplicativo e confere seu hash."""
    source = Path(result.arquivo).expanduser().resolve()
    if not source.is_file():
        raise CNISReaderError("O PDF original não foi encontrado no caminho informado; selecione novamente o arquivo CNIS.")

    digest = hashlib.sha256()
    with source.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    actual_hash = digest.hexdigest()
    if result.sha256 and actual_hash.lower() != result.sha256.lower():
        raise CNISReaderError("O PDF foi alterado depois da leitura. Faça a importação novamente para preservar o arquivo correto.")

    original_name = source.stem
    safe_stem = re.sub(r"[^A-Za-z0-9._-]+", "_", original_name).strip("._-") or "CNIS"
    extension = source.suffix.lower() if source.suffix.lower() == ".pdf" else ".pdf"
    target_dir = Path(database.db_path).parent / "documentos" / f"cliente_{int(cliente_id)}"
    target_dir.mkdir(parents=True, exist_ok=True)
    target = target_dir / f"CNIS_{actual_hash[:12]}_{safe_stem}{extension}"

    if target.exists():
        existing_hash = hashlib.sha256(target.read_bytes()).hexdigest()
        if existing_hash == actual_hash:
            return target, False
        raise CNISReaderError("Já existe um arquivo com o nome interno do documento, mas seu conteúdo diverge. Faça backup e contate o suporte.")

    temporary = target.with_suffix(target.suffix + ".copying")
    try:
        shutil.copy2(source, temporary)
        copied_hash = hashlib.sha256(temporary.read_bytes()).hexdigest()
        if copied_hash != actual_hash:
            raise CNISReaderError("A cópia de segurança do PDF não passou na conferência de integridade.")
        temporary.replace(target)
    finally:
        if temporary.exists():
            temporary.unlink()
    return target, True


def save_to_database(
    result: CNISResult,
    cliente_id: int,
    database: Optional[Any] = None,
) -> dict[str, Any]:
    """Grava uma importação pendente de conferência no banco do aplicativo.

    Quando `database` é informado, a persistência usa exatamente a mesma instância
    que a interface utiliza, inclusive quando o banco foi configurado por caminho.
    """
    try:
        from database import Database
    except ImportError as exc:
        raise CNISReaderError(
            "Não encontrei database.py. Coloque leitor_cnis.py na mesma pasta do projeto da Etapa 1."
        ) from exc

    if int(cliente_id) <= 0:
        raise CNISReaderError("O identificador do cliente deve ser um número inteiro positivo.")

    database = database or Database()
    database.initialize(seed=False)
    serialized = json.dumps(result.to_dict(incluir_texto_bruto=True), ensure_ascii=False)
    now = datetime.now().astimezone().isoformat(timespec="seconds")

    with database.connection() as conn:
        _ensure_db_columns(conn)
        client = conn.execute("SELECT id FROM clientes WHERE id = ?", (int(cliente_id),)).fetchone()
        if client is None:
            raise CNISReaderError(f"Não existe cliente com ID {cliente_id} no banco de dados.")

        existing = conn.execute(
            "SELECT id FROM documentos_cnis WHERE cliente_id = ? AND sha256 = ?",
            (int(cliente_id), result.sha256),
        ).fetchone()
        if existing:
            raise CNISReaderError(
                f"Este mesmo PDF já foi importado para o cliente (documento ID {existing['id']}). "
                "A importação duplicada foi bloqueada."
            )

        stored_pdf, copied_new_file = _store_original_pdf(result, database, int(cliente_id))
        cursor = conn.execute(
            """INSERT INTO documentos_cnis
               (cliente_id, nome_arquivo, caminho_arquivo, sha256, importado_em,
                status_leitura, mensagem_leitura, dados_extraidos_json)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                int(cliente_id),
                Path(result.arquivo).name,
                str(stored_pdf),
                result.sha256,
                now,
                "EXTRAIDO_PENDENTE_REVISAO",
                "Extração automática concluída. Campos e documentos precisam de conferência profissional.",
                serialized,
            ),
        )
        document_id = int(cursor.lastrowid)

        sequence_counts: dict[int, int] = {}
        for extracted_link in result.vinculos:
            if extracted_link.sequencia is not None:
                sequence_counts[extracted_link.sequencia] = (
                    sequence_counts.get(extracted_link.sequencia, 0) + 1
                )
        link_ids: dict[int, int] = {}
        inserted_links = 0
        skipped_links = 0
        for link in result.vinculos:
            if not link.data_inicio:
                skipped_links += 1
                continue
            observations = json.dumps(
                {
                    "documento_cnis_id": document_id,
                    "sequencia_cnis": link.sequencia,
                    "natureza_registro": link.natureza_registro,
                    "especie_beneficio": link.especie_beneficio,
                    "situacao_beneficio": link.situacao_beneficio,
                    "cargo_funcao": link.cargo_funcao,
                    "cbo": link.cbo,
                    "indicadores": link.indicadores,
                    "texto_original": link.texto_original,
                    "confianca_extracao": link.confianca,
                    "avisos_validacao": list(link.avisos_validacao or []),
                    "origem_ocr": bool(result.paginas_ocr),
                },
                ensure_ascii=False,
            )
            cursor = conn.execute(
                """INSERT INTO vinculos
                   (cliente_id, categoria, empregador, cnpj, nit_pis_pasep,
                    cargo_funcao, cbo, data_inicio, data_fim, tipo_filiado,
                    especie_beneficio, situacao_beneficio, sequencia_cnis,
                    confianca_extracao, indicador_cnis, incluir_calculo,
                    status_revisao, observacoes, criado_em, atualizado_em)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0,
                           'PENDENTE_CONFERENCIA', ?, ?, ?)""",
                (
                    int(cliente_id),
                    "COMUM" if link.natureza_registro == "VINCULO" else link.natureza_registro,
                    link.empregador,
                    link.codigo_empregador,
                    link.nit,
                    link.cargo_funcao,
                    link.cbo,
                    link.data_inicio,
                    link.data_fim,
                    link.tipo_filiado,
                    link.especie_beneficio,
                    link.situacao_beneficio,
                    link.sequencia,
                    link.confianca,
                    ", ".join(link.indicadores) if link.indicadores else None,
                    observations,
                    now,
                    now,
                ),
            )
            link_id = int(cursor.lastrowid)
            if link.sequencia is not None and sequence_counts.get(link.sequencia) == 1:
                link_ids[link.sequencia] = link_id
            inserted_links += 1

        inserted_remunerations = 0
        skipped_remunerations = 0
        for remuneration in result.remuneracoes:
            salary_cents = remuneration.salario_contribuicao_centavos
            contribution_cents = remuneration.valor_contribuicao_centavos
            salary_missing = salary_cents is None
            if salary_cents is not None and salary_cents < 0:
                skipped_remunerations += 1
                continue
            # SQLite mantém valor_centavos como NOT NULL por compatibilidade. O
            # flag dedicado evita mostrar o placeholder 0 como salário real.
            stored_salary_cents = 0 if salary_missing else int(salary_cents)
            link_id = link_ids.get(remuneration.sequencia_vinculo)
            obs = json.dumps(
                {
                    "documento_cnis_id": document_id,
                    "sequencia_cnis": remuneration.sequencia_vinculo,
                    "texto_original": remuneration.texto_original,
                    "confianca_extracao": remuneration.confianca,
                    "avisos_validacao": list(remuneration.avisos_validacao or []),
                    "codigos_alerta_validacao": [
                        str(finding.get("codigo"))
                        for finding in result.inconsistencias
                        if finding.get("codigo")
                        and finding.get("sequencia_cnis") == remuneration.sequencia_vinculo
                        and (
                            not finding.get("competencia")
                            or finding.get("competencia") == remuneration.competencia
                        )
                    ],
                    "indicadores": remuneration.indicadores,
                    "origem_ocr": bool(result.paginas_ocr),
                },
                ensure_ascii=False,
            )
            conn.execute(
                """INSERT INTO remuneracoes
                   (cliente_id, vinculo_id, competencia, valor_centavos, indicador_cnis,
                    origem, status_validacao, descartar, salario_contribuicao_ausente,
                    observacoes, criado_em, atualizado_em, data_pagamento,
                    valor_contribuicao_centavos, tipo_lancamento, sequencia_cnis)
                   VALUES (?, ?, ?, ?, ?, ?, 'PENDENTE_CONFERENCIA', 0, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    int(cliente_id),
                    link_id,
                    remuneration.competencia,
                    stored_salary_cents,
                    ", ".join(remuneration.indicadores) if remuneration.indicadores else None,
                    "CNIS_PDF_OCR" if result.paginas_ocr else "CNIS_PDF",
                    int(salary_missing),
                    obs,
                    now,
                    now,
                    remuneration.data_pagamento,
                    remuneration.valor_contribuicao_centavos,
                    remuneration.tipo_lancamento,
                    remuneration.sequencia_vinculo,
                ),
            )
            inserted_remunerations += 1

        conn.execute(
            """INSERT INTO historico_alteracoes
               (tabela, registro_id, acao, antes_json, depois_json, alterado_em, usuario)
               VALUES ('documentos_cnis', ?, 'IMPORTACAO_CNIS', NULL, ?, ?, 'IMPORTADOR_CNIS')""",
            (document_id, json.dumps({
                "cliente_id": int(cliente_id),
                "vinculos_inseridos": inserted_links,
                "vinculos_ignorados": skipped_links,
                "remuneracoes_inseridas": inserted_remunerations,
                "remuneracoes_ignoradas": skipped_remunerations,
                "paginas_ocr": result.paginas_ocr,
                "paginas_ocr_solicitadas": result.paginas_ocr_solicitadas,
                "linhas_ocr_rejeitadas_quantidade": len(result.linhas_ocr_rejeitadas),
                "inconsistencias_quantidade": len(result.inconsistencias),
                "inconsistencias": result.inconsistencias,
            }, ensure_ascii=False), now),
        )

    return {
        "documento_id": document_id,
        "arquivo_armazenado": str(stored_pdf),
        "banco": str(database.db_path),
        "vinculos_inseridos": inserted_links,
        "vinculos_ignorados": skipped_links,
        "remuneracoes_inseridas": inserted_remunerations,
        "remuneracoes_ignoradas": skipped_remunerations,
        "paginas_ocr": result.paginas_ocr,
        "paginas_ocr_solicitadas": result.paginas_ocr_solicitadas,
        "linhas_ocr_rejeitadas": len(result.linhas_ocr_rejeitadas),
        "inconsistencias_quantidade": len(result.inconsistencias),
        "status": "PENDENTE_CONFERENCIA",
    }


# ---------------------------------------------------------------------------
# Resumo e linha de comando
# ---------------------------------------------------------------------------
def _format_money(cents: Optional[int]) -> str:
    if cents is None:
        return "—"
    value = Decimal(cents) / Decimal(100)
    return f"R$ {value:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")


def print_summary(result: CNISResult) -> None:
    insured = result.segurado
    print("\n" + "=" * 68)
    print("LEITURA DO CNIS — RESULTADO PRELIMINAR")
    print("=" * 68)
    print(f"Arquivo: {Path(result.arquivo).name}")
    print(f"Páginas: {result.paginas}")
    if result.paginas_ocr:
        print(f"Páginas processadas por OCR local: {', '.join(map(str, result.paginas_ocr))}")
    print(f"Tipo(s) detectado(s): {', '.join(result.tipo_extrato)}")
    print(f"Segurado: {insured.nome or 'NÃO IDENTIFICADO'}")
    print(f"CPF: {insured.cpf or '—'} | NIT: {insured.nit or '—'}")
    print(f"Nascimento: {insured.data_nascimento or '—'}")
    print(f"Vínculos/registros identificados: {len(result.vinculos)}")
    print(f"Remunerações/contribuições identificadas: {len(result.remuneracoes)}")

    for item in result.vinculos:
        period = f"{item.data_inicio or 'sem início'} até {item.data_fim or 'em aberto'}"
        label = item.empregador or item.origem_vinculo or item.tipo_filiado or "Registro não classificado"
        print(f"  Seq. {item.sequencia or '?'} | {period} | {label} | confiança: {item.confianca}")

    if result.remuneracoes:
        totals = sum(item.salario_contribuicao_centavos or 0 for item in result.remuneracoes)
        print(f"Soma simples dos valores extraídos (não é cálculo de benefício): {_format_money(totals)}")

    if result.avisos:
        print("\nAVISOS PARA CONFERÊNCIA:")
        for warning in result.avisos:
            print(f"  - {warning}")
    print("\nAtenção: a leitura é preliminar. Revise o PDF original antes de usar os dados em qualquer cálculo.")
    print("=" * 68 + "\n")


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Extrai localmente dados de um Extrato Previdenciário CNIS em PDF pesquisável ou digitalizado."
    )
    parser.add_argument("pdf", help="Caminho do arquivo PDF do CNIS")
    parser.add_argument("--json", dest="json_path", help="Caminho para exportar os dados extraídos em JSON")
    parser.add_argument(
        "--sem-texto-bruto",
        action="store_true",
        help="Não incluir o texto completo extraído no arquivo JSON",
    )
    parser.add_argument("--cliente-id", type=int, help="ID do cliente já cadastrado no SQLite")
    parser.add_argument(
        "--salvar-banco",
        action="store_true",
        help="Grava a importação como pendente de conferência no banco da Etapa 1",
    )
    return parser


def main(argv: Optional[list[str]] = None) -> int:
    parser = build_arg_parser()
    args = parser.parse_args(argv)
    if args.salvar_banco and not args.cliente_id:
        parser.error("--salvar-banco exige também --cliente-id.")

    try:
        result = read_cnis(args.pdf)
        print_summary(result)

        if args.json_path:
            output = export_json(result, args.json_path, include_raw_text=not args.sem_texto_bruto)
            print(f"JSON salvo em: {output}")

        if args.salvar_banco:
            saved = save_to_database(result, args.cliente_id)
            print("\nIMPORTAÇÃO REGISTRADA NO BANCO:")
            print(json.dumps(saved, ensure_ascii=False, indent=2))
            print("\nTodos os vínculos e remunerações foram marcados para conferência. Nenhum vínculo foi ativado para cálculo.")

        return 0
    except CNISReaderError as exc:
        print(f"ERRO NA LEITURA DO CNIS: {exc}", file=sys.stderr)
        return 2
    except KeyboardInterrupt:
        print("Operação cancelada pelo usuário.", file=sys.stderr)
        return 130
    except Exception as exc:
        print(f"ERRO INESPERADO: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
