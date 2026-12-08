"""Interface desktop do Simulador Jurídico Previdenciário.

Etapa 4 — primeira interface integrada.

A interface não concede benefícios nem substitui análise profissional. Os dados
extraídos do CNIS ficam pendentes de revisão. Os módulos de cálculo ainda não são
apresentados como aptos a emitir RMI ou parecer definitivo.
"""
from __future__ import annotations

import json
from copy import deepcopy
import os
import re
import sqlite3
import subprocess
import tempfile
import threading
import sys
import tkinter as tk
import webbrowser
from datetime import date, datetime
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from pathlib import Path
from tkinter import filedialog, messagebox, simpledialog, ttk
from typing import Any, Optional
from types import SimpleNamespace

from database import Database, SCHEMA_VERSION
from leitor_cnis import CNISReaderError, read_cnis, save_to_database, montar_dados_pre_cadastro, montar_snapshot_calculo_cnis
from auditoria_cnis import auditar_cnis_cliente, exportar_auditoria_cnis_csv, exportar_auditoria_cnis_xlsx, interpretar_indicador_cnis
from cnis_analise import analisar_cnis
from cenarios_acerto_cnis import (
    capturar_snapshot_cnis, criar_cenario_acerto, aplicar_cenario_acerto,
    desvincular_snapshot_cnis,
)
from integracao_calculos import analisar_cliente
from comparador_cenarios import comparar_cenarios_por_data, formatar_detalhe_cenario
from motor_calculo import VERSAO_MOTOR, _years_days
from projecao_previdenciaria import projetar_aposentadoria_cliente
from gerador_pdf import gerar_relatorio_previdenciario, gerar_relatorio_comparacao_cenarios, gerar_relatorio_auditoria_cnis
from restauracao_backup import restaurar_backup
from importador_tabelas import importar_tabela_csv
from importador_tabua_ibge import (
    importar_tabua_mortalidade_rgps_xlsx,
    baixar_e_importar_tabua_ibge_rgps,
)
from atualizador_fatores_mps import consultar_links_mps, importar_fatores_mps
from atualizador_app import (
    baixar_instalador,
    carregar_metadados_build,
    verificar_ultima_atualizacao as verificar_atualizacao_remota,
)
from bases_oficiais import build_official_update_package
from pacote_bases import importar_pacote_bases, validar_pacote_bases, PackageValidationError
from base_juridica import initialize_base_juridica, listar_regras_juridicas, listar_jurisprudencia, listar_normas_juridicas
from catalogo_modulos import MODULES, MODULES_BY_KEY, MODULE_GROUPS

try:  # usa a janela CustomTkinter quando a dependência está instalada
    import customtkinter as ctk  # type: ignore
except Exception:  # permite desenvolvimento/testes em ambientes sem o pacote
    ctk = None

APP_NAME = "Simulador Jurídico Previdenciário"
APP_VERSION = "0.9.13-dev"
APP_BUILD_INFO = carregar_metadados_build()
PBC_MARCO_OPCOES = {
    "DER — Entrada do requerimento": "DER",
    "DAT — Afastamento do trabalho": "DAT",
    "DII — Início da incapacidade": "DII",
    "ACIDENTE — Data do acidente": "ACIDENTE",
    "Direito adquirido — EC 20/1998": "DIREITO_ADQUIRIDO_EC20",
    "Direito adquirido — Lei 9.876/1999": "DIREITO_ADQUIRIDO_LEI9876",
    "Direito adquirido — EC 103/2019": "DIREITO_ADQUIRIDO_EC103",
    "Direito adquirido — DICB": "DIREITO_ADQUIRIDO_DICB",
}
PBC_MARCO_ROTULOS = {value: label for label, value in PBC_MARCO_OPCOES.items()}


SEM_VINCULO_ASSOCIADO = "— Sem vínculo associado —"


def build_vinculo_association_options(
    vinculos: list[dict[str, Any]],
    selected_vinculo_id: Optional[int] = None,
) -> tuple[list[str], dict[str, Optional[int]], str]:
    """Monta opções de vínculo para uma remuneração sem perder associações antigas."""
    options = [SEM_VINCULO_ASSOCIADO]
    option_to_id: dict[str, Optional[int]] = {SEM_VINCULO_ASSOCIADO: None}
    selected = SEM_VINCULO_ASSOCIADO
    current_id = int(selected_vinculo_id) if selected_vinculo_id is not None else None

    for link in vinculos:
        link_id = int(link["id"])
        employer = str(link.get("empregador") or link.get("categoria") or "Vínculo sem identificação").strip()
        start_raw = str(link.get("data_inicio") or "")
        end_raw = str(link.get("data_fim") or "")
        try:
            start = date.fromisoformat(start_raw).strftime("%d/%m/%Y")
        except ValueError:
            start = start_raw or "início não informado"
        try:
            end = date.fromisoformat(end_raw).strftime("%d/%m/%Y") if end_raw else "em aberto"
        except ValueError:
            end = end_raw
        label = f"#{link_id} — {employer} ({start} a {end})"
        options.append(label)
        option_to_id[label] = link_id
        if link_id == current_id:
            selected = label

    if current_id is not None and selected == SEM_VINCULO_ASSOCIADO:
        missing_label = f"ID {current_id} — vínculo não localizado; corrija a associação"
        options.append(missing_label)
        option_to_id[missing_label] = current_id
        selected = missing_label

    return options, option_to_id, selected


REMUNERATION_FILTERS = (
    "Todas",
    "Sem vínculo associado",
    "Com vínculo associado",
    "Pendentes de revisão",
)


def remuneration_filter_clause(filter_name: str) -> str:
    """Retorna apenas fragmentos SQL estáticos e permitidos para filtrar competências."""
    clauses = {
        "Todas": "",
        "Sem vínculo associado": " AND r.vinculo_id IS NULL",
        "Com vínculo associado": " AND r.vinculo_id IS NOT NULL",
        "Pendentes de revisão": (
            " AND (COALESCE(r.status_validacao, 'PENDENTE') <> 'REVISADO'"
            " OR COALESCE(r.salario_contribuicao_ausente, 0) = 1)"
        ),
    }
    try:
        return clauses[str(filter_name)]
    except KeyError as exc:
        raise ValueError("Filtro de competências inválido.") from exc


def remuneration_review_update(status: str, updated_at: str) -> dict[str, str]:
    """Gera apenas campos de controle; não altera salário, vínculo ou indicadores."""
    allowed = {"REVISADO", "PENDENTE_CONFERENCIA"}
    normalized = str(status or "").strip()
    timestamp = str(updated_at or "").strip()
    if normalized not in allowed:
        raise ValueError("Situação de revisão da competência inválida.")
    if not timestamp:
        raise ValueError("Informe a data e hora da alteração de revisão.")
    return {"status_validacao": normalized, "atualizado_em": timestamp}


def codigo_marco_pbc(selecao: Any) -> str:
    """Converte rótulo da tela ou código interno para o valor estável do banco."""
    value = str(selecao or "").strip()
    code = PBC_MARCO_OPCOES.get(value, value)
    if code not in PBC_MARCO_ROTULOS:
        raise ValueError("Selecione um marco válido para o período básico de cálculo.")
    return code
BG = "#F3F6FA"
PANEL = "#FFFFFF"
NAV = "#14233F"
NAV_ACTIVE = "#243B61"
TEXT = "#18263D"
MUTED = "#65748B"
ACCENT = "#2463A6"
GREEN = "#1F7A56"
RED = "#B54747"
BORDER = "#DCE3EC"


def digits(value: Optional[str]) -> str:
    return re.sub(r"\D", "", value or "")


def money(cents: Optional[int]) -> str:
    if cents is None:
        return "—"
    validated = _ui_centavos_inteiros_nao_negativos(cents)
    if validated is None:
        return "VALOR INVÁLIDO"
    value = validated / 100
    return "R$ " + f"{value:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")

def _ui_centavos_inteiros_nao_negativos(value: Any) -> Optional[int]:
    """Valida centavos para exibição/edição sem truncar valores corrompidos."""
    if value is None or isinstance(value, bool):
        return None
    try:
        parsed = Decimal(str(value).strip())
    except (InvalidOperation, TypeError, ValueError):
        return None
    if not parsed.is_finite() or parsed < 0 or parsed != parsed.to_integral_value():
        return None
    return int(parsed)


def _texto_centavos_seguro(value: Any) -> str:
    cents = _ui_centavos_inteiros_nao_negativos(value)
    return money(cents) if cents is not None else "VALOR INVÁLIDO"


def _centavos_para_editor(value: Any) -> str:
    cents = _ui_centavos_inteiros_nao_negativos(value)
    if cents is None:
        return "VALOR INVÁLIDO — informe novamente"
    reais = Decimal(cents) / Decimal(100)
    return f"{reais:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")


def _texto_bps_seguro(value: Any) -> str:
    if value is None:
        return "—"
    basis_points = _ui_centavos_inteiros_nao_negativos(value)
    if basis_points is None:
        return "VALOR INVÁLIDO"
    return f"{Decimal(basis_points) / Decimal(100):.2f}%".replace(".", ",")


def _inteiro_ui_para_editor(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, bool):
        return "VALOR INVÁLIDO — informe novamente"
    try:
        parsed = Decimal(str(value).strip())
    except (InvalidOperation, TypeError, ValueError):
        return "VALOR INVÁLIDO — informe novamente"
    if not parsed.is_finite() or parsed < 0 or parsed != parsed.to_integral_value():
        return "VALOR INVÁLIDO — informe novamente"
    return f"{parsed / Decimal(100):.2f}".replace(".", ",")





CNIS_INDICATOR_GUIDANCE: dict[str, tuple[str, str]] = {
    "IREC-INDPEND": (
        "Indicador geral",
        "Sinaliza que há indicadores ou pendências no período de recolhimento. "
        "É necessário conferir o detalhamento de cada competência; esta sigla, sozinha, "
        "não identifica qual é o problema específico.",
    ),
    "IREC-LC123": (
        "Indicador de recolhimento",
        "Recolhimento pelo Plano Simplificado da LC 123/2006, com alíquotas reduzidas. "
        "Para uso em aposentadoria por tempo de contribuição ou CTC, pode ser necessária "
        "complementação para 20%, conforme a regra e a finalidade do período.",
    ),
    "IREC-LIM-SM": (
        "Indicador de recolhimento",
        "O Anexo V descreve recolhimento apropriado superior ao limite mínimo estabelecido "
        "na LC 123/2006: o CNIS exibe o salário de contribuição limitado ao piso. O segurado "
        "pode solicitar à Receita Federal a restituição do excedente, desde que não alcançado "
        "pela prescrição. Não confundir com PREC-MENOR-MIN, que indica recolhimento abaixo do mínimo.",
    ),
    "IREC-LC123-SUP": (
        "Indicador de recolhimento",
        "Recolhimento no Plano Simplificado da LC 123/2006 superior ao salário mínimo. "
        "O salário de contribuição é limitado ao mínimo; o Anexo V prevê possibilidade de "
        "solicitar à Receita Federal a restituição do excedente, desde que não alcançado pela prescrição.",
    ),
    "IREC-MEI": (
        "Indicador de recolhimento",
        "Recolhimento realizado com código de Microempreendedor Individual. "
        "Verificar a necessidade de complementação quando se pretende utilizar o período "
        "para finalidade que exija contribuição de 20%.",
    ),
    "PREC-FACULTCONC": (
        "Pendência",
        "Recolhimento ou período de segurado facultativo concomitante com outro vínculo. "
        "Não significa automaticamente perda do período: o Anexo V prevê que, se os vínculos "
        "estiverem corretos e a filiação obrigatória concomitante for confirmada, pode não haver "
        "impacto no reconhecimento. Conferir datas, categoria e código de pagamento.",
    ),
    "PREC-FBR": (
        "Pendência",
        "Recolhimento de facultativo de baixa renda ainda não validado. "
        "Conferir o subindicador FBR-AUT e os requisitos cadastrais/documentais aplicáveis.",
    ),
    "PREC-MENOR-MIN": (
        "Pendência",
        "Competência com salário de contribuição abaixo do mínimo. Verificar a possibilidade "
        "de complementação e as regras aplicáveis à época. Para competências alcançadas "
        "pelo art. 29 da EC 103/2019, conferir também PSC-MEN-SM-EC103 e PREM-BLOQ-EC103.",
    ),
    "PSC-MEN-SM-EC103": (
        "Pendência",
        "Competência posterior à Reforma com valor consolidado inferior ao mínimo, sujeita "
        "à análise dos ajustes de complementação, utilização ou agrupamento do art. 29 da EC 103/2019.",
    ),
    "PREM-BLOQ-EC103": (
        "Pendência",
        "Remuneração ou contribuição bloqueada para ajustes entre competências por existir "
        "outra pendência que impede sua participação no ajuste. Investigar a causa do bloqueio.",
    ),
}


def cnis_import_preview_text(result: Any, limit: int = 8) -> str:
    """Resume campos do CNIS e interpreta indicadores com contexto de competência/categoria."""
    remuneracoes = list(getattr(result, "remuneracoes", []) or [])
    vinculos = list(getattr(result, "vinculos", []) or [])
    with_salary = sum(item.salario_contribuicao_centavos is not None for item in remuneracoes)
    with_contribution = sum(item.valor_contribuicao_centavos is not None for item in remuneracoes)
    with_payment_date = sum(bool(item.data_pagamento) for item in remuneracoes)
    links_with_indicators = sum(bool(item.indicadores) for item in vinculos)
    remunerations_with_indicators = sum(bool(item.indicadores) for item in remuneracoes)
    links_with_identifier = sum(bool(getattr(item, "codigo_empregador", None)) for item in vinculos)

    link_indicator_counts: dict[str, int] = {}
    remuneration_indicator_counts: dict[str, int] = {}
    sequence_categories: dict[int, list[Optional[str]]] = {}
    category_by_sequence: dict[int, str] = {}
    contexts: list[tuple[str, Optional[str], Optional[str]]] = []

    for item in vinculos:
        sequence = getattr(item, "sequencia", None)
        category = getattr(item, "tipo_filiado", None)
        if sequence is not None:
            sequence_categories.setdefault(int(sequence), []).append(
                str(category) if category else None
            )
        codes = list(item.indicadores or [])
        for code in codes:
            link_indicator_counts[str(code)] = link_indicator_counts.get(str(code), 0) + 1
        subindicator = next((code for code in codes if str(code).startswith("FBR-AUT-")), None)
        for code in codes:
            normalized = str(code)
            if normalized.startswith("FBR-AUT-") and "PREC-FBR" in codes:
                continue
            if normalized == "PREC-FBR" and subindicator:
                normalized = f"PREC-FBR ({subindicator})"
            contexts.append((normalized, None, str(category) if category else None))

    # Só usa categoria quando a sequência aparece em exatamente um vínculo.
    # Sequências repetidas são ambíguas e nunca devem emprestar categoria de outro vínculo.
    category_by_sequence = {
        sequence: values[0]
        for sequence, values in sequence_categories.items()
        if len(values) == 1 and values[0]
    }

    for item in remuneracoes:
        codes = list(item.indicadores or [])
        sequence = getattr(item, "sequencia_vinculo", None)
        category = category_by_sequence.get(int(sequence)) if sequence is not None else None
        for code in codes:
            remuneration_indicator_counts[str(code)] = (
                remuneration_indicator_counts.get(str(code), 0) + 1
            )
        subindicator = next((code for code in codes if str(code).startswith("FBR-AUT-")), None)
        for code in codes:
            normalized = str(code)
            if normalized.startswith("FBR-AUT-") and "PREC-FBR" in codes:
                continue
            if normalized == "PREC-FBR" and subindicator:
                normalized = f"PREC-FBR ({subindicator})"
            contexts.append((
                normalized,
                str(item.competencia) if getattr(item, "competencia", None) else None,
                category,
            ))

    lines = [
        f"Vínculos identificados: {len(vinculos)}",
        f"Vínculos com CNPJ/CEI/CPF reconhecido: {links_with_identifier}",
        f"Competências/lançamentos identificados: {len(remuneracoes)}",
        f"Com salário de contribuição reconhecido: {with_salary}",
        f"Com valor de contribuição pago reconhecido: {with_contribution}",
        f"Com data de pagamento reconhecida: {with_payment_date}",
        f"Vínculos com indicador: {links_with_indicators}",
        f"Competências com indicador: {remunerations_with_indicators}",
    ]

    if link_indicator_counts:
        summary = ", ".join(
            f"{code} ({count})" for code, count in sorted(link_indicator_counts.items())
        )
        lines.append("Indicadores nos vínculos: " + summary)
    else:
        lines.append("Indicadores nos vínculos: nenhum reconhecido automaticamente.")

    if remuneration_indicator_counts:
        summary = ", ".join(
            f"{code} ({count})" for code, count in sorted(remuneration_indicator_counts.items())
        )
        lines.append("Indicadores nas competências: " + summary)
    else:
        lines.append(
            "Indicadores nas competências: nenhum reconhecido automaticamente; "
            "confira a coluna Indicadores no PDF original."
        )

    # Agrupa interpretações equivalentes e separa situações em que a competência
    # muda a regra aplicável (por exemplo, PREC-MENOR-MIN antes/depois da EC 103).
    interpretations: dict[tuple[str, str, str, str, str], int] = {}
    unknown_codes: dict[str, int] = {}
    for code, competence, category in contexts:
        parsed = interpretar_indicador_cnis(code, competence, category)
        if parsed:
            key = (
                code,
                str(parsed.get("classe") or "INDICADOR"),
                str(parsed.get("vigencia_regra") or ""),
                str(parsed.get("titulo") or ""),
                str(parsed.get("explicacao") or ""),
            )
            interpretations[key] = interpretations.get(key, 0) + 1
        else:
            unknown_codes[code] = unknown_codes.get(code, 0) + 1

    if contexts:
        lines.append("")
        lines.append("Interpretação inicial dos indicadores (Anexo V do INSS):")
        for (code, classification, rule_period, title_text, description), count in sorted(interpretations.items()):
            lines.append(
                f"{code} [{classification}; {count} ocorrência(s)] {title_text}: {description}"
            )
            friendly_guidance = CNIS_INDICATOR_GUIDANCE.get(code.split(" (", 1)[0])
            if friendly_guidance:
                lines.append(f"  Classificação do extrato: {code} [{friendly_guidance[0]}]")
            if rule_period:
                lines.append(f"  Contexto: {rule_period}")
        for code, count in sorted(unknown_codes.items()):
            base_code = code.split(" (", 1)[0]
            guidance = CNIS_INDICATOR_GUIDANCE.get(base_code)
            if guidance:
                kind, description = guidance
                lines.append(f"{code} [{kind}] ({count} ocorrência(s)): {description}")
            else:
                lines.append(
                    f"{code}: código reconhecido, mas sem descrição no catálogo local; "
                    "revisar no Anexo V antes de concluir o planejamento."
                )

    if vinculos:
        lines.append("")
        lines.append(f"Amostra dos primeiros {min(len(vinculos), max(1, limit))} vínculos e identificadores:")
        lines.append("Tipo de identificador estimado pelo formato/tamanho; os dígitos verificadores não são validados.")
        for item in vinculos[:max(1, limit)]:
            sequence = getattr(item, "sequencia", None)
            employer = (
                getattr(item, "empregador", None)
                or getattr(item, "origem_vinculo", None)
                or "Empregador/origem não identificado"
            )
            raw_identifier = str(getattr(item, "codigo_empregador", None) or "").strip()
            identifier_digits = digits(raw_identifier)
            identifier_type = {
                14: "CNPJ",
                12: "CEI",
                11: "CPF",
            }.get(len(identifier_digits), "Identificador") if raw_identifier else None
            identifier = (
                f"{identifier_type}: {raw_identifier}"
                if raw_identifier and identifier_type
                else "Identificador: não reconhecido"
            )
            start_date = formatar_data_br(getattr(item, "data_inicio", None), "não identificada")
            end_date = formatar_data_br(getattr(item, "data_fim", None), "em aberto/não identificada")
            category = getattr(item, "tipo_filiado", None) or "categoria não identificada"
            link_codes = ", ".join(getattr(item, "indicadores", None) or []) or "—"
            nature = getattr(item, "natureza_registro", None) or "VINCULO"
            confidence = getattr(item, "confianca", None) or "não classificada"
            lines.append(
                f"Seq. {sequence or '—'} | {employer} | {identifier}"
                f" | Período: {start_date} a {end_date}"
                f" | Categoria: {category} | Natureza: {nature}"
                f" | Indicadores: {link_codes} | Confiança: {confidence}"
            )
        if len(vinculos) > max(1, limit):
            lines.append(
                f"... e mais {len(vinculos) - max(1, limit)} vínculos na tabela completa."
            )

    if remuneracoes:
        lines.append("")
        lines.append(f"Amostra dos primeiros {min(len(remuneracoes), max(1, limit))} lançamentos:")
        for item in remuneracoes[:max(1, limit)]:
            codes = ", ".join(item.indicadores or []) or "—"
            lines.append(
                f"{item.competencia} | Contribuição: {money(item.valor_contribuicao_centavos)}"
                f" | Salário: {money(item.salario_contribuicao_centavos)}"
                f" | Pagamento: {formatar_data_br(item.data_pagamento)}"
                f" | Indicador(es): {codes}"
                f" | Seq. CNIS: {item.sequencia_vinculo or '—'}"
            )
        if len(remuneracoes) > max(1, limit):
            lines.append(f"... e mais {len(remuneracoes) - max(1, limit)} lançamentos na tabela completa.")
    return "\n".join(lines)


def remuneration_validation_label(status: str, salary_missing: bool) -> str:
    """Torna explícito quando a competência foi preservada sem salário legível."""
    label = str(status or "PENDENTE")
    return f"{label} — SALÁRIO AUSENTE" if salary_missing else label


def cnis_ocr_status_label(
    pages: list[int],
    warnings: list[str],
    requested_pages: Optional[list[int]] = None,
) -> str:
    """Distingue OCR concluído, parcial, falho ou desnecessário."""
    successful = list(pages or [])
    requested = list(requested_pages or [])
    if requested:
        requested_label = ", ".join(str(number) for number in requested)
        if successful:
            success_label = ", ".join(str(number) for number in successful)
            failed = sorted(set(requested) - set(successful))
            if failed:
                failed_label = ", ".join(str(number) for number in failed)
                return (
                    f"OCR concluído nas páginas {success_label}; "
                    f"não concluído nas páginas {failed_label}. Confira os avisos."
                )
            return f"OCR local concluído nas páginas: {success_label}"
        return (
            f"OCR local solicitado nas páginas {requested_label}, mas não concluído; "
            "confira os avisos da leitura."
        )
    if successful:
        return "OCR local executado nas páginas: " + ", ".join(str(number) for number in successful)
    warning_text = " ".join(str(item) for item in (warnings or [])).casefold()
    failure_markers = (
        "ocr local não está instalado",
        "não foi possível inicializar o ocr",
        "falha no ocr da página",
        "renderizar páginas para ocr",
        "mecanismo ocr local",
    )
    if any(marker in warning_text for marker in failure_markers):
        return "OCR local solicitado, mas não concluído; confira os avisos da leitura."
    return "OCR local: não necessário; texto extraível do PDF."


def cnis_validation_findings_text(findings: list[dict[str, Any]], limit: int = 80) -> str:
    """Formata alertas de extração para conferência humana, sem ocultar alternativas."""
    items = [item for item in (findings or []) if isinstance(item, dict)]
    if not items:
        return "Nenhum alerta adicional de consistência foi identificado."
    lines: list[str] = []
    for item in items[:max(1, int(limit))]:
        severity = str(item.get("severidade") or "CONFERIR")
        code = str(item.get("codigo") or "ALERTA")
        details = []
        if item.get("sequencia_cnis") is not None:
            details.append(f"seq. {item['sequencia_cnis']}")
        if item.get("competencia"):
            details.append(f"competência {item['competencia']}")
        values = item.get("valores_centavos")
        if isinstance(values, list) and values:
            details.append("valores preservados: " + ", ".join(money(value) for value in values))
        date_fields = item.get("campos")
        if isinstance(date_fields, list) and date_fields:
            details.append("campos: " + ", ".join(str(value) for value in date_fields))
        invalid_dates = item.get("datas_invalidas")
        if isinstance(invalid_dates, list) and invalid_dates:
            details.append("datas inválidas: " + ", ".join(str(value) for value in invalid_dates))
        context = " | ".join(details)
        prefix = f"[{severity}] {code}"
        if context:
            prefix += f" — {context}"
        description = str(item.get("descricao") or "Conferir o registro no documento original.")
        lines.append(prefix + "\n  " + description)
    if len(items) > limit:
        lines.append(f"... e mais {len(items) - limit} alerta(s).")
    return "\n".join(lines)


def formatar_data_br(value: Any, fallback: str = "—") -> str:
    """Mostra datas ISO ou brasileiras sempre como DD/MM/AAAA."""
    raw = str(value or "").strip()
    if not raw or raw in {"—", "None"}:
        return fallback
    candidate = raw[:10]
    try:
        if len(candidate) == 10 and candidate[4] == "-" and candidate[7] == "-":
            parsed = date.fromisoformat(candidate)
        elif len(candidate) == 10 and candidate[2] == "/" and candidate[5] == "/":
            parsed = datetime.strptime(candidate, "%d/%m/%Y").date()
        else:
            return raw
        return parsed.strftime("%d/%m/%Y")
    except ValueError:
        return raw


def iso_date_or_none(value: str, label: str, required: bool = False) -> Optional[str]:
    """Converte DD/MM/AAAA ou AAAA-MM-DD para ISO, formato interno do banco."""
    raw = str(value or "").strip()
    if not raw:
        if required:
            raise ValueError(f"Informe {label} no formato brasileiro DD/MM/AAAA.")
        return None
    try:
        if len(raw) == 10 and raw[2] == "/" and raw[5] == "/":
            parsed = datetime.strptime(raw, "%d/%m/%Y").date()
        elif len(raw) == 10 and raw[4] == "-" and raw[7] == "-":
            parsed = date.fromisoformat(raw)
        else:
            raise ValueError
        return parsed.isoformat()
    except ValueError as exc:
        raise ValueError(f"{label} deve ser uma data válida no formato DD/MM/AAAA.") from exc


def month_or_raise(value: str) -> str:
    raw = value.strip()
    if not re.fullmatch(r"\d{4}-\d{2}", raw):
        raise ValueError("A competência deve estar no formato AAAA-MM.")
    year, month = (int(part) for part in raw.split("-"))
    if month < 1 or month > 12:
        raise ValueError("Mês de competência inválido.")
    return raw


def formatar_impacto_indicador_cnis(item: dict[str, Any]) -> str:
    """Formata o escopo real do indicador CNIS para a prévia e o histórico."""
    indicator = str(item.get("indicador") or item.get("codigo") or "INDICADOR NÃO INFORMADO")
    title = str(item.get("titulo") or "Conferir indicador no Anexo V")
    competence = str(item.get("competencia") or "")
    remuneration_id = item.get("remuneracao_id")
    link_id = item.get("vinculo_id")
    if remuneration_id is not None:
        scope = f"remuneração #{remuneration_id}"
        if competence:
            scope += f", competência {competence}"
    elif link_id is not None:
        scope = f"vínculo #{link_id}"
    elif competence:
        scope = f"competência {competence}"
    else:
        scope = "registro CNIS sem associação segura"

    if item.get("bloqueia_previa"):
        effect = "bloqueia este registro na prévia automática"
    else:
        effect = "não bloqueia a prévia; exige conferência conforme o contexto"

    if item.get("bloqueia_ajustes_ec103"):
        effect += "; restringe operações de ajuste EC 103"
    if item.get("contexto_ambiguo") or item.get("catalogo_contexto_ambiguo"):
        effect += "; contexto ambíguo, revisão obrigatória"

    page = item.get("pagina_anexo_v")
    source = f" — Anexo V, p. {page}" if page else ""
    return f"{indicator} — {title} — {scope}: {effect}{source}"


def montar_snapshot_calculo(result: dict[str, Any]) -> dict[str, Any]:
    """Cria fotografia auditável da prévia sem duplicar CPF, nome ou outros dados pessoais."""
    rmi_snapshot_permitted = result.get("rmi_disponivel") is True
    rules = []
    for rule in result.get("regras", []):
        rules.append({
            "regra": str(rule.regra),
            "elegivel": bool(rule.elegivel),
            "data_implemento": rule.data_implemento,
            "tempo_dias": int(rule.tempo_dias),
            "idade_anos": int(rule.idade_anos),
            "pontos": str(rule.pontos),
            "media_centavos": rule.media_centavos,
            "coeficiente": str(rule.coeficiente) if rule.coeficiente is not None else None,
            "fator_previdenciario": str(rule.fator_previdenciario) if rule.fator_previdenciario is not None else None,
            "rmi_centavos": (
                rule.rmi_centavos
                if rmi_snapshot_permitted
                else None
            ),
            "observacoes": list(rule.observacoes or []),
        })
    idade = result.get("idade") or (None, None, None)
    return {
        "formato_snapshot": 1,
        "data_referencia": result.get("data_referencia"),
        "primeira_filiacao": result.get("primeira_filiacao"),
        "primeira_filiacao_confirmada": result.get("primeira_filiacao_confirmada"),
        "idade": list(idade),
        "tempo_dias": int(result.get("tempo_dias") or 0),
        "tempo_dias_sem_conversao_especial": int(result.get("tempo_dias_sem_conversao_especial") or 0),
        "dias_acrescidos_conversao_especial": int(result.get("dias_acrescidos_conversao_especial") or 0),
        "vinculos_especiais_com_conversao_confirmada": int(result.get("vinculos_especiais_com_conversao_confirmada") or 0),
        "vinculos_especiais_sem_conversao_confirmada": int(result.get("vinculos_especiais_sem_conversao_confirmada") or 0),
        "tempo_anos_decimal": str(result.get("tempo_anos_decimal") or "0"),
        "carencia_meses": int(result.get("carencia_meses") or 0),
        "vinculos_selecionados": int(result.get("vinculos_selecionados") or 0),
        "modo_analise": str(result.get("modo_analise") or "SOMENTE_REVISADOS"),
        "vinculos_cnis_automaticos": int(result.get("vinculos_cnis_automaticos") or 0),
        "vinculos_cnis_bloqueados": int(result.get("vinculos_cnis_bloqueados") or 0),
        "remuneracoes_cnis_automaticas": int(result.get("remuneracoes_cnis_automaticas") or 0),
        "remuneracoes_cnis_bloqueadas": int(result.get("remuneracoes_cnis_bloqueadas") or 0),
        "vinculos_pendentes": int(result.get("vinculos_pendentes") or 0),
        "remuneracoes_revisadas": int(result.get("remuneracoes_revisadas") or 0),
        "competencias_pendentes_revisao": int(result.get("competencias_pendentes_revisao") or 0),
        "competencias_sem_salario_identificado": int(result.get("competencias_sem_salario_identificado") or 0),
        "competencias_excluidas": int(result.get("competencias_excluidas") or 0),
        "mes_referencia_fatores": result.get("mes_referencia_fatores"),
        "fim_pbc": result.get("fim_pbc"),
        "pbc_marco": result.get("pbc_marco"),
        "pbc_marco_confirmado": bool(result.get("pbc_marco_confirmado")),
        "rmi_disponivel": bool(result.get("rmi_disponivel", False)),
        "avisos": list(result.get("avisos") or []),
        "indicadores_cnis_impacto": list(result.get("indicadores_cnis_impacto") or []),
        "auditoria_cnis": list(result.get("auditoria_cnis") or []),
        "memoria_media_100": result.get("memoria_media_100") or {},
        "memoria_media_80": result.get("memoria_media_80") or {},
        "divisor_minimo_108": result.get("divisor_minimo_108") or {},
        "regras": rules,
        "diagnostico_requisitos": result.get("diagnostico_requisitos") or {},
        "periodos_nao_urbanos": result.get("periodos_nao_urbanos") or [],
        "atividade_especial_documental": result.get("atividade_especial_documental") or [],
        "aposentadoria_especial": result.get("aposentadoria_especial") or {},
    }


def percentage_to_basis_points(value: str) -> Optional[int]:
    """Converte percentual digitado (ex.: 11 ou 11,00) em pontos-base."""
    raw = (value or "").strip()
    if not raw:
        return None
    try:
        percent = Decimal(raw.replace(".", "").replace(",", ".") if "," in raw else raw)
    except InvalidOperation as exc:
        raise ValueError("Alíquota inválida. Informe, por exemplo, 5, 11 ou 20.") from exc
    if percent < 0 or percent > 100:
        raise ValueError("A alíquota deve estar entre 0% e 100%.")
    return int((percent * Decimal(100)).quantize(Decimal("1"), rounding=ROUND_HALF_UP))


def estimate_completion_to_20(salary_cents: int, aliquota_bps: int) -> int:
    """Diferença nominal para 20%, sem juros/multa e sem validar elegibilidade."""
    if salary_cents <= 0:
        raise ValueError("Informe salário de contribuição positivo para simular o complemento.")
    if aliquota_bps < 0 or aliquota_bps > 2000:
        raise ValueError("A simulação de complemento só aceita alíquotas até 20%.")
    return int(
        (Decimal(salary_cents) * Decimal(2000 - aliquota_bps) / Decimal(10000))
        .quantize(Decimal("1"), rounding=ROUND_HALF_UP)
    )


class FormDialog(tk.Toplevel):
    """Diálogo simples de formulário; recebe campos definidos pelo chamador."""

    def __init__(self, parent: tk.Misc, title: str, fields: list[dict[str, Any]], initial: Optional[dict[str, Any]] = None):
        super().__init__(parent)
        self.title(title)
        self.configure(bg=BG)
        self.resizable(False, False)
        self.result: Optional[dict[str, Any]] = None
        self.vars: dict[str, tk.Variable] = {}
        initial = initial or {}

        outer = tk.Frame(self, bg=PANEL, padx=22, pady=20, highlightbackground=BORDER, highlightthickness=1)
        outer.pack(fill="both", expand=True, padx=14, pady=14)
        outer.grid_columnconfigure(1, weight=1)

        grid_row = 0
        for field in fields:
            key = field["key"]
            label = tk.Label(outer, text=field["label"], bg=PANEL, fg=TEXT, font=("Segoe UI", 9, "bold"))
            label.grid(row=grid_row, column=0, sticky="w", padx=(0, 16), pady=7)
            kind = field.get("type", "entry")
            default = initial.get(key, field.get("default", ""))
            if kind == "combo":
                var = tk.StringVar(value=str(default or ""))
                widget = ttk.Combobox(outer, textvariable=var, values=field.get("values", []), state="readonly", width=38)
            elif kind == "check":
                var = tk.BooleanVar(value=bool(default))
                widget = ttk.Checkbutton(outer, variable=var, text=field.get("check_text", "Sim"))
            elif kind == "text":
                var = tk.StringVar(value=str(default or ""))
                widget = tk.Text(outer, width=42, height=4, font=("Segoe UI", 9), relief="solid", bd=1)
                widget.insert("1.0", str(default or ""))
                self.vars[key] = var
                widget.grid(row=grid_row, column=1, sticky="ew", pady=5)
                setattr(self, f"_text_{key}", widget)
                grid_row += 1
                continue
            else:
                var = tk.StringVar(value=str(default or ""))
                widget = ttk.Entry(outer, textvariable=var, width=42)
            self.vars[key] = var
            widget.grid(row=grid_row, column=1, sticky="ew", pady=5)
            grid_row += 1
            if field.get("hint"):
                tk.Label(outer, text=field["hint"], bg=PANEL, fg=MUTED, font=("Segoe UI", 8)).grid(
                    row=grid_row, column=1, sticky="w", pady=(0, 3)
                )
                grid_row += 1

        buttons = tk.Frame(outer, bg=PANEL)
        buttons.grid(row=grid_row + 1, column=0, columnspan=2, sticky="e", pady=(18, 0))
        ttk.Button(buttons, text="Cancelar", command=self.destroy).pack(side="right", padx=(8, 0))
        ttk.Button(buttons, text="Salvar", command=self._save).pack(side="right")
        self.transient(parent)
        self.grab_set()
        self.update_idletasks()
        x = parent.winfo_rootx() + max(20, (parent.winfo_width() - self.winfo_width()) // 2)
        y = parent.winfo_rooty() + max(20, (parent.winfo_height() - self.winfo_height()) // 2)
        self.geometry(f"+{x}+{y}")

    def _save(self) -> None:
        result: dict[str, Any] = {}
        for key, var in self.vars.items():
            if hasattr(self, f"_text_{key}"):
                result[key] = getattr(self, f"_text_{key}").get("1.0", "end-1c").strip()
            else:
                result[key] = var.get()
        self.result = result
        self.destroy()


class PrevidenciarioApp:
    def __init__(self) -> None:
        self.db = Database()
        self.db.initialize(seed=True)
        initialize_base_juridica(self.db)
        self.root = ctk.CTk() if ctk else tk.Tk()
        if ctk:
            try:
                ctk.set_appearance_mode("light")
                ctk.set_default_color_theme("blue")
                self.root.configure(fg_color=BG)
            except Exception:
                pass
        else:
            self.root.configure(bg=BG)
        self.root.title(f"{APP_NAME}  |  {APP_VERSION}")
        self.root.geometry("1320x820")
        self.root.minsize(1120, 700)
        self.root.protocol("WM_DELETE_WINDOW", self._on_close)

        self.selected_client_id: Optional[int] = None
        self.selected_client: Optional[dict[str, Any]] = None
        self.current_view = "dashboard"
        self.active_module_key = "dashboard"
        self.content: Optional[tk.Frame] = None
        self._update_check_in_progress = False
        self._update_download_in_progress = False
        self.update_button: Optional[ttk.Button] = None
        self._style()
        self._build_shell()
        self._select_first_client()
        self.show_dashboard()
        # A checagem inicial é silenciosa e não bloqueia a abertura do sistema.
        if getattr(sys, "frozen", False) and sys.platform == "win32":
            self.root.after(3000, self._verificar_atualizacoes_automaticamente)

    def _style(self) -> None:
        style = ttk.Style(self.root)
        try:
            style.theme_use("clam")
        except tk.TclError:
            pass
        style.configure("Treeview", font=("Segoe UI", 9), rowheight=29, background="#FFFFFF", fieldbackground="#FFFFFF", foreground=TEXT)
        style.configure("Treeview.Heading", font=("Segoe UI", 9, "bold"), background="#EAF0F7", foreground=TEXT, relief="flat")
        style.map("Treeview", background=[("selected", "#DCEBFA")], foreground=[("selected", TEXT)])
        style.configure("TButton", font=("Segoe UI", 9), padding=(10, 7))
        style.configure("TEntry", padding=7)
        style.configure("TCombobox", padding=6)

    def _build_shell(self) -> None:
        self.root.grid_rowconfigure(0, weight=1)
        self.root.grid_columnconfigure(1, weight=1)

        self.sidebar = tk.Frame(self.root, bg=NAV, width=270)
        self.sidebar.grid(row=0, column=0, sticky="nsw")
        self.sidebar.grid_propagate(False)

        brand = tk.Frame(self.sidebar, bg=NAV)
        brand.pack(fill="x", padx=20, pady=(22, 16))
        tk.Label(
            brand, text="PREV", bg=NAV, fg="#FFFFFF",
            font=("Segoe UI", 24, "bold"),
        ).pack(anchor="w")
        tk.Label(
            brand, text="GESTÃO JURÍDICA PREVIDENCIÁRIA", bg=NAV, fg="#AFC2DF",
            font=("Segoe UI", 8, "bold"),
        ).pack(anchor="w", pady=(1, 0))

        nav_region = tk.Frame(self.sidebar, bg=NAV)
        nav_region.pack(fill="both", expand=True, padx=(8, 4), pady=(0, 8))
        nav_canvas = tk.Canvas(
            nav_region, bg=NAV, highlightthickness=0, bd=0,
            yscrollincrement=24,
        )
        nav_scroll = ttk.Scrollbar(nav_region, orient="vertical", command=nav_canvas.yview)
        nav_canvas.configure(yscrollcommand=nav_scroll.set)
        nav_scroll.pack(side="right", fill="y")
        nav_canvas.pack(side="left", fill="both", expand=True)

        nav_inner = tk.Frame(nav_canvas, bg=NAV)
        nav_window = nav_canvas.create_window((0, 0), window=nav_inner, anchor="nw")

        def update_nav_region(_event: Any = None) -> None:
            nav_canvas.configure(scrollregion=nav_canvas.bbox("all"))

        def resize_nav_inner(event: Any) -> None:
            nav_canvas.itemconfigure(nav_window, width=event.width)

        nav_inner.bind("<Configure>", update_nav_region)
        nav_canvas.bind("<Configure>", resize_nav_inner)
        nav_canvas.bind(
            "<MouseWheel>",
            lambda event: nav_canvas.yview_scroll(int(-event.delta / 120), "units"),
        )

        self.nav_buttons: dict[str, tk.Button] = {}
        for group_name, group_modules in MODULE_GROUPS:
            tk.Label(
                nav_inner, text=group_name, bg=NAV, fg="#8FA7C7",
                font=("Segoe UI", 8, "bold"),
            ).pack(anchor="w", padx=14, pady=(12, 5))
            for module in group_modules:
                if module.status == "PLANEJADO":
                    suffix = "  · futuro"
                    foreground = "#D5DFED"
                elif module.status == "PARCIAL":
                    suffix = "  · parcial"
                    foreground = "#F2E2BC"
                else:
                    suffix = ""
                    foreground = "#E8EFF8"
                button = tk.Button(
                    nav_inner,
                    text=f"  {module.title}{suffix}",
                    anchor="w",
                    command=lambda key=module.key: self.navigate(key),
                    bg=NAV, fg=foreground,
                    activebackground=NAV_ACTIVE, activeforeground="#FFFFFF",
                    relief="flat", bd=0, padx=12, pady=8,
                    font=("Segoe UI", 9), cursor="hand2",
                    wraplength=222, justify="left",
                )
                button.pack(fill="x", padx=4, pady=1)
                self.nav_buttons[module.key] = button

        footer = tk.Frame(self.sidebar, bg="#101D33", padx=16, pady=12)
        footer.pack(fill="x", side="bottom")
        tk.Label(
            footer, text="DADOS PROTEGIDOS NO COMPUTADOR", bg="#101D33",
            fg="#AFC2DF", font=("Segoe UI", 7, "bold"),
        ).pack(anchor="w")
        tk.Label(
            footer, text="Banco local • SQLite", bg="#101D33",
            fg="#FFFFFF", font=("Segoe UI", 9),
        ).pack(anchor="w", pady=(3, 0))
        tk.Label(
            footer, text=f"Versão {APP_VERSION}", bg="#101D33",
            fg="#AFC2DF", font=("Segoe UI", 8),
        ).pack(anchor="w", pady=(2, 0))

        right = tk.Frame(self.root, bg=BG)
        right.grid(row=0, column=1, sticky="nsew")
        right.grid_rowconfigure(1, weight=1)
        right.grid_columnconfigure(0, weight=1)

        self.header = tk.Frame(
            right, bg=PANEL, height=76,
            highlightbackground=BORDER, highlightthickness=1,
        )
        self.header.grid(row=0, column=0, sticky="ew")
        self.header.grid_columnconfigure(0, weight=1)
        self.page_title = tk.Label(
            self.header, text="Painel do escritório", bg=PANEL,
            fg=TEXT, font=("Segoe UI", 17, "bold"),
        )
        self.page_title.grid(row=0, column=0, sticky="w", padx=25, pady=(13, 0))
        self.client_context = tk.Label(
            self.header, text="Nenhum cliente selecionado", bg=PANEL,
            fg=MUTED, font=("Segoe UI", 9),
        )
        self.client_context.grid(row=1, column=0, sticky="w", padx=26, pady=(0, 12))
        self.header_actions = tk.Frame(self.header, bg=PANEL)
        self.header_actions.grid(row=0, column=1, rowspan=2, sticky="e", padx=20)
        if sys.platform == "win32":
            self.update_button = ttk.Button(
                self.header_actions, text="Verificar atualizações",
                command=self.verificar_atualizacoes,
            )
            self.update_button.pack(side="right", padx=(0, 8))
        ttk.Button(
            self.header_actions, text="Selecionar cliente",
            command=self._choose_client,
        ).pack(side="right")

        self.content_host = tk.Frame(right, bg=BG)
        self.content_host.grid(row=1, column=0, sticky="nsew")

    def _select_first_client(self) -> None:
        clients = self.db.list_clients()
        if clients:
            self._set_client(int(clients[0]["id"]))

    def _set_client(self, client_id: Optional[int]) -> None:
        previous_client_id = getattr(self, "selected_client_id", None)
        client = self.db.get_client(client_id) if client_id is not None else None
        if not client:
            self.selected_client_id = None
            self.selected_client = None
        else:
            self.selected_client_id = int(client_id)
            self.selected_client = client
        if previous_client_id != self.selected_client_id:
            self.last_calculation_result = None
            self.last_calculation_client_id = None
        if hasattr(self, "client_context"):
            if self.selected_client:
                self.client_context.configure(
                    text=f"Cliente: {self.selected_client['nome']}  •  CPF {self._mask_cpf(self.selected_client['cpf'])}"
                )
            else:
                self.client_context.configure(text="Nenhum cliente selecionado")

    @staticmethod
    def _mask_cpf(value: str) -> str:
        raw = digits(value)
        if len(raw) == 11:
            return f"{raw[:3]}.{raw[3:6]}.{raw[6:9]}-{raw[9:]}"
        return value or "—"

    def navigate(self, key: str) -> None:
        """Abre um módulo implementado ou sua especificação funcional."""
        module = MODULES_BY_KEY.get(str(key))
        if module is None:
            self.active_module_key = "dashboard"
            self.show_dashboard()
            return

        self.active_module_key = module.key
        if module.route is None:
            self.show_module_roadmap(module.key)
            return

        mapping = {
            "dashboard": self.show_dashboard,
            "clients": self.show_clients,
            "vinculos": self.show_vinculos,
            "remuneracoes": self.show_remuneracoes,
            "documentos": self.show_documentos,
            "regras": self.show_regras,
            "calculos": self.show_calculos,
        }
        mapping[module.route]()

    def _begin_view(self, key: str, title: str) -> tk.Frame:
        self.current_view = key
        self.page_title.configure(text=title)
        selected_module = MODULES_BY_KEY.get(getattr(self, "active_module_key", ""))
        if key in {"dashboard", "clients", "vinculos", "remuneracoes", "documentos", "regras", "calculos"}:
            if selected_module is None or selected_module.route != key:
                match = next((item for item in MODULES if item.route == key), None)
                if match:
                    self.active_module_key = match.key
        for nav_key, btn in self.nav_buttons.items():
            btn.configure(
                bg=NAV_ACTIVE if nav_key == getattr(self, "active_module_key", key) else NAV,
                activebackground=NAV_ACTIVE,
            )
        if self.content:
            self.content.destroy()
        self.content = tk.Frame(self.content_host, bg=BG)
        self.content.pack(fill="both", expand=True, padx=24, pady=22)
        return self.content

    @staticmethod
    def _section_title(parent: tk.Misc, title: str, subtitle: str = "") -> tk.Frame:
        frame = tk.Frame(parent, bg=BG)
        tk.Label(frame, text=title, bg=BG, fg=TEXT, font=("Segoe UI", 15, "bold")).pack(anchor="w")
        if subtitle:
            tk.Label(frame, text=subtitle, bg=BG, fg=MUTED, font=("Segoe UI", 9)).pack(anchor="w", pady=(4, 0))
        return frame

    @staticmethod
    def _card(parent: tk.Misc, title: str, value: str, detail: str = "") -> tk.Frame:
        frame = tk.Frame(parent, bg=PANEL, highlightbackground=BORDER, highlightthickness=1, padx=18, pady=16)
        tk.Label(frame, text=title.upper(), bg=PANEL, fg=MUTED, font=("Segoe UI", 8, "bold")).pack(anchor="w")
        tk.Label(frame, text=value, bg=PANEL, fg=TEXT, font=("Segoe UI", 21, "bold")).pack(anchor="w", pady=(7, 1))
        if detail:
            tk.Label(frame, text=detail, bg=PANEL, fg=MUTED, font=("Segoe UI", 8), wraplength=230, justify="left").pack(anchor="w")
        return frame

    @staticmethod
    def _tree(parent: tk.Misc, columns: list[tuple[str, str, int]], height: int = 13) -> ttk.Treeview:
        frame = tk.Frame(parent, bg=PANEL, highlightbackground=BORDER, highlightthickness=1)
        frame.pack(fill="both", expand=True)
        keys = [item[0] for item in columns]
        tree = ttk.Treeview(frame, columns=keys, show="headings", height=height, selectmode="browse")
        for key, title, width in columns:
            tree.heading(key, text=title)
            tree.column(key, width=width, minwidth=65, anchor="w", stretch=True)
        y = ttk.Scrollbar(frame, orient="vertical", command=tree.yview)
        x = ttk.Scrollbar(frame, orient="horizontal", command=tree.xview)
        tree.configure(yscrollcommand=y.set, xscrollcommand=x.set)
        tree.grid(row=0, column=0, sticky="nsew")
        y.grid(row=0, column=1, sticky="ns")
        x.grid(row=1, column=0, sticky="ew")
        frame.grid_rowconfigure(0, weight=1)
        frame.grid_columnconfigure(0, weight=1)
        return tree

    def show_dashboard(self) -> None:
        page = self._begin_view("dashboard", "Visão geral")
        clients = self.db.list_clients()
        with self.db.connection() as conn:
            docs = conn.execute("SELECT COUNT(*) AS n FROM documentos_cnis").fetchone()["n"]
            links = conn.execute("SELECT COUNT(*) AS n FROM vinculos").fetchone()["n"]
            pending = conn.execute("SELECT COUNT(*) AS n FROM vinculos WHERE status_revisao <> 'REVISADO'").fetchone()["n"]
            pending_remunerations = conn.execute(
                """SELECT COUNT(*) AS n FROM remuneracoes
                   WHERE COALESCE(status_validacao, 'PENDENTE') <> 'REVISADO'
                      OR COALESCE(salario_contribuicao_ausente, 0) = 1"""
            ).fetchone()["n"]
        intro = self._section_title(page, "Painel do escritório", "Resumo local dos clientes, documentos e conferências previdenciárias.")
        intro.pack(fill="x", pady=(0, 8))
        dashboard_actions = tk.Frame(page, bg=BG)
        dashboard_actions.pack(fill="x", pady=(0, 12))
        ttk.Button(dashboard_actions, text="Backup completo (banco + PDFs CNIS)", command=self._backup_database).pack(side="left")
        ttk.Button(dashboard_actions, text="Restaurar backup", command=self._restore_backup).pack(side="left", padx=(8, 0))
        tk.Label(dashboard_actions, text=f"Banco local: {self.db.db_path}", bg=BG, fg=MUTED, font=("Segoe UI", 8)).pack(side="left", padx=12)
        cards = tk.Frame(page, bg=BG)
        cards.pack(fill="x")
        for col in range(5):
            cards.grid_columnconfigure(col, weight=1)
        card_data = [
            ("Clientes cadastrados", str(len(clients)), "Base local de segurados"),
            ("PDFs CNIS importados", str(docs), "Documentos preservados localmente"),
            ("Vínculos extraídos", str(links), "Registros com origem no CNIS"),
            ("Vínculos pendentes", str(pending), "Exigem conferência do profissional"),
            ("Competências pendentes", str(pending_remunerations), "Sem revisão ou salário legível"),
        ]
        for idx, data in enumerate(card_data):
            self._card(cards, *data).grid(row=0, column=idx, sticky="nsew", padx=(0 if idx == 0 else 9, 0), pady=2)

        workbench = tk.Frame(
            page, bg=PANEL, highlightbackground=BORDER,
            highlightthickness=1, padx=16, pady=12,
        )
        workbench.pack(fill="x", pady=(14, 0))
        tk.Label(
            workbench, text="INICIAR UM TRABALHO",
            bg=PANEL, fg=MUTED, font=("Segoe UI", 8, "bold"),
        ).pack(anchor="w", pady=(0, 8))
        work_actions = tk.Frame(workbench, bg=PANEL)
        work_actions.pack(fill="x")
        ttk.Button(
            work_actions, text="Novo segurado",
            command=self._new_client,
        ).pack(side="left", padx=(0, 8))
        ttk.Button(
            work_actions, text="Analisar CNIS sem cadastro",
            command=self._preview_cnis_before_registration,
        ).pack(side="left", padx=(0, 8))
        ttk.Button(
            work_actions, text="Concessão e planejamento",
            command=lambda: self.navigate("concessao_rgps"),
        ).pack(side="left")

        lower = tk.Frame(page, bg=BG)
        lower.pack(fill="both", expand=True, pady=(20, 0))
        left = tk.Frame(lower, bg=PANEL, highlightbackground=BORDER, highlightthickness=1, padx=20, pady=18)
        left.pack(side="left", fill="both", expand=True, padx=(0, 10))
        tk.Label(left, text="Cliente em foco", bg=PANEL, fg=TEXT, font=("Segoe UI", 12, "bold")).pack(anchor="w")
        if self.selected_client:
            c = self.selected_client
            facts = [
                ("Nome", c["nome"]), ("CPF", self._mask_cpf(c["cpf"])), ("Nascimento", formatar_data_br(c["data_nascimento"])),
                ("Sexo cadastrado", c["sexo"]), ("DER", formatar_data_br(c.get("der"), "Não informada")),
            ]
            for label, value in facts:
                line = tk.Frame(left, bg=PANEL)
                line.pack(fill="x", pady=5)
                tk.Label(line, text=label, bg=PANEL, fg=MUTED, width=18, anchor="w", font=("Segoe UI", 9)).pack(side="left")
                tk.Label(line, text=value, bg=PANEL, fg=TEXT, font=("Segoe UI", 9, "bold")).pack(side="left")
            ttk.Button(left, text="Abrir cadastro de clientes", command=self.show_clients).pack(anchor="w", pady=(14, 0))
        else:
            tk.Label(left, text="Ainda não há cliente selecionado. Cadastre um cliente para iniciar a análise.", bg=PANEL, fg=MUTED, wraplength=380, justify="left").pack(anchor="w", pady=12)
            ttk.Button(left, text="Cadastrar primeiro cliente", command=self._new_client).pack(anchor="w")
        right = tk.Frame(lower, bg=PANEL, highlightbackground=BORDER, highlightthickness=1, padx=20, pady=18)
        right.pack(side="left", fill="both", expand=True, padx=(10, 0))
        tk.Label(right, text="Estado do desenvolvimento", bg=PANEL, fg=TEXT, font=("Segoe UI", 12, "bold")).pack(anchor="w")
        tk.Label(
            right,
            text=("• Cadastro local e documentos vinculados ao segurado\n"
                  "• Leitura de CNIS e revisão de vínculos, salários e indicadores\n"
                  "• Pré-análise sem cadastro e cenários separados do histórico original\n"
                  "• Catálogo jurídico e bases oficiais com cobertura registrada\n\n"
                  "A plataforma está sendo reconstruída por módulos. Concessão e planejamento "
                  "ainda têm cobertura parcial; módulos futuros só serão liberados após "
                  "validação jurídica e matemática."),
            bg=PANEL, fg=MUTED, justify="left", font=("Segoe UI", 9), wraplength=470,
        ).pack(anchor="w", pady=(12, 0))
        ttk.Button(right, text="Consultar tabelas e limitações da base", command=self.show_regras).pack(anchor="w", pady=(16, 0))

    def show_module_roadmap(self, module_key: str) -> None:
        """Mostra o escopo e os critérios de prontidão de módulos ainda não liberados."""
        module = MODULES_BY_KEY.get(str(module_key))
        if module is None:
            self.show_dashboard()
            return

        page = self._begin_view(module.key, module.title)
        status_panel = tk.Frame(
            page, bg="#FFF7E6", highlightbackground="#E8D7AE",
            highlightthickness=1, padx=20, pady=16,
        )
        status_panel.pack(fill="x", pady=(0, 16))
        tk.Label(
            status_panel, text="MÓDULO EM DESENVOLVIMENTO",
            bg="#FFF7E6", fg="#815B16", font=("Segoe UI", 9, "bold"),
        ).pack(anchor="w")
        tk.Label(
            status_panel, text=module.description,
            bg="#FFF7E6", fg=TEXT, font=("Segoe UI", 11),
            wraplength=920, justify="left",
        ).pack(anchor="w", pady=(7, 0))
        tk.Label(
            status_panel,
            text=f"Fase prevista: {module.phase}  •  Status: ainda não disponível para cálculo",
            bg="#FFF7E6", fg="#815B16", font=("Segoe UI", 8, "bold"),
        ).pack(anchor="w", pady=(9, 0))

        columns = tk.Frame(page, bg=BG)
        columns.pack(fill="both", expand=True)
        left = tk.Frame(
            columns, bg=PANEL, highlightbackground=BORDER,
            highlightthickness=1, padx=20, pady=18,
        )
        left.pack(side="left", fill="both", expand=True, padx=(0, 8))
        right = tk.Frame(
            columns, bg=PANEL, highlightbackground=BORDER,
            highlightthickness=1, padx=20, pady=18,
        )
        right.pack(side="left", fill="both", expand=True, padx=(8, 0))

        tk.Label(
            left, text="O que este módulo deverá entregar",
            bg=PANEL, fg=TEXT, font=("Segoe UI", 12, "bold"),
        ).pack(anchor="w", pady=(0, 10))
        for index, item in enumerate(module.deliverables, 1):
            row = tk.Frame(left, bg=PANEL)
            row.pack(fill="x", anchor="w", pady=5)
            tk.Label(
                row, text=f"{index:02d}", bg="#EAF0F7", fg=ACCENT,
                font=("Segoe UI", 8, "bold"), padx=7, pady=4,
            ).pack(side="left", anchor="n")
            tk.Label(
                row, text=item, bg=PANEL, fg=TEXT,
                font=("Segoe UI", 9), wraplength=390,
                justify="left", anchor="w",
            ).pack(side="left", padx=9, fill="x", expand=True)

        tk.Label(
            right, text="Condições para liberar o cálculo",
            bg=PANEL, fg=TEXT, font=("Segoe UI", 12, "bold"),
        ).pack(anchor="w", pady=(0, 10))
        for criterion in module.acceptance_criteria:
            row = tk.Frame(right, bg=PANEL)
            row.pack(fill="x", anchor="w", pady=6)
            tk.Label(
                row, text="•", bg=PANEL, fg=ACCENT,
                font=("Segoe UI", 12, "bold"),
            ).pack(side="left", anchor="n")
            tk.Label(
                row, text=criterion, bg=PANEL, fg=TEXT,
                font=("Segoe UI", 9), wraplength=390,
                justify="left", anchor="w",
            ).pack(side="left", padx=8, fill="x", expand=True)

        warning = tk.Frame(
            page, bg="#FDECEC", highlightbackground="#E7B6B6",
            highlightthickness=1, padx=14, pady=11,
        )
        warning.pack(fill="x", pady=(14, 0))
        tk.Label(
            warning,
            text=(
                "Este módulo ainda não executa cálculos nesta versão. "
                "A tela apresenta o escopo de desenvolvimento; não use este espaço "
                "como resultado, parecer ou simulação de um caso real."
            ),
            bg="#FDECEC", fg="#8A3030", font=("Segoe UI", 9, "bold"),
            wraplength=980, justify="left",
        ).pack(anchor="w")
        ttk.Button(
            page, text="Voltar ao painel do escritório",
            command=self.show_dashboard,
        ).pack(anchor="w", pady=(14, 0))

    def _export_report_pdf(self) -> None:
        if not self.selected_client_id or not self.selected_client:
            messagebox.showwarning("Selecione um cliente", "Selecione um cliente antes de exportar o relatório.", parent=self.root)
            return
        safe_name = re.sub(r"[^A-Za-z0-9_-]+", "_", self.selected_client.get("nome", "cliente")).strip("_") or "cliente"
        stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        path = filedialog.asksaveasfilename(
            parent=self.root,
            title="Exportar relatório preliminar em PDF",
            defaultextension=".pdf",
            initialfile=f"relatorio_previdenciario_{safe_name}_{stamp}.pdf",
            filetypes=[("Documento PDF", "*.pdf"), ("Todos os arquivos", "*.*")],
        )
        if not path:
            return
        try:
            saved = gerar_relatorio_previdenciario(self.db, self.selected_client_id, path)
            messagebox.showinfo(
                "Relatório exportado",
                f"Relatório preliminar criado em:\n{saved}\n\nA RMI não é calculada nesta versão.",
                parent=self.root,
            )
        except Exception as exc:
            messagebox.showerror(
                "Falha ao gerar relatório",
                f"Não foi possível gerar o PDF.\n\n{type(exc).__name__}: {exc}",
                parent=self.root,
            )

    def _backup_database(self) -> None:
        stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        path = filedialog.asksaveasfilename(
            parent=self.root,
            title="Salvar backup completo do Simulador",
            defaultextension=".zip",
            initialfile=f"simulador_previdenciario_backup_completo_{stamp}.zip",
            filetypes=[("Backup completo ZIP", "*.zip"), ("Todos os arquivos", "*.*")],
        )
        if not path:
            return
        try:
            saved = self.db.backup_complete(path)
            messagebox.showinfo(
                "Backup concluído",
                f"Backup completo criado em:\n{saved}\n\nO pacote inclui o banco SQLite, os PDFs CNIS encontrados e um manifesto de integridade. Guarde-o em local seguro.",
                parent=self.root,
            )
        except (OSError, sqlite3.Error, ValueError) as exc:
            messagebox.showerror("Falha no backup", str(exc), parent=self.root)

    def _restore_backup(self) -> None:
        path = filedialog.askopenfilename(
            parent=self.root,
            title="Selecionar backup completo para restauração",
            filetypes=[("Backup completo ZIP", "*.zip"), ("Todos os arquivos", "*.*")],
        )
        if not path:
            return

        try:
            from restauracao_backup import validar_backup, restaurar_backup, BackupValidationError
            check = validar_backup(path)
            if not check.get("valido"):
                raise BackupValidationError(
                    "O backup está incompleto ou tem documentos ausentes/divergentes. "
                    "Os dados atuais não foram alterados."
                )
        except Exception as exc:
            messagebox.showerror(
                "Backup não aprovado",
                f"O arquivo não passou na validação. Nada foi restaurado.\n\n{type(exc).__name__}: {exc}",
                parent=self.root,
            )
            return

        docs = int(check.get("documentos_verificados", 0))
        generated = check.get("gerado_em") or "data não identificada"
        confirmation = messagebox.askyesno(
            "Confirmar restauração",
            "ATENÇÃO: a restauração substituirá o banco de clientes e a pasta de documentos "
            "pela versão contida no backup.\n\n"
            f"Backup: {Path(path).name}\n"
            f"Gerado em: {generated}\n"
            f"Documentos íntegros: {docs}\n\n"
            "Antes da substituição, o programa criará automaticamente um backup de segurança "
            "dos dados atuais na pasta local 'backups'.\n\n"
            "Deseja continuar?",
            icon="warning",
            parent=self.root,
        )
        if not confirmation:
            return

        try:
            result = restaurar_backup(path, self.db, criar_backup_seguranca=True)
            # Recria migrações aditivas e o catálogo jurídico se o backup vier de versão antiga.
            self.db.initialize(seed=True)
            initialize_base_juridica(self.db)
            self._set_client(None)
            self._select_first_client()
            self.show_dashboard()
            messagebox.showinfo(
                "Restauração concluída",
                "O backup foi restaurado e o banco SQLite passou na verificação de integridade.\n\n"
                f"Documentos revinculados: {result['documentos_revinculados']}\n"
                f"Backup de segurança anterior: {result['backup_seguranca'] or 'não necessário'}\n\n"
                "Confira os clientes e os documentos antes de continuar os cálculos.",
                parent=self.root,
            )
        except Exception as exc:
            messagebox.showerror(
                "Falha na restauração",
                "A restauração não foi concluída. A rotina tentou preservar ou devolver os arquivos "
                "anteriores. Confira a pasta local de backups antes de tentar novamente.\n\n"
                f"{type(exc).__name__}: {exc}",
                parent=self.root,
            )

    def show_clients(self) -> None:
        page = self._begin_view("clients", "Clientes")
        head = tk.Frame(page, bg=BG)
        head.pack(fill="x", pady=(0, 12))
        tk.Label(head, text="Cadastro e seleção de segurados", bg=BG, fg=TEXT, font=("Segoe UI", 15, "bold")).pack(anchor="w")
        tk.Label(head, text="O banco é local ao computador. CPF é utilizado para evitar cadastros duplicados.", bg=BG, fg=MUTED, font=("Segoe UI", 9)).pack(anchor="w", pady=(4, 0))
        toolbar = tk.Frame(page, bg=BG)
        toolbar.pack(fill="x", pady=(0, 12))
        search_var = tk.StringVar()
        search = ttk.Entry(toolbar, textvariable=search_var, width=34)
        search.pack(side="left", padx=(0, 8))
        search.insert(0, "")
        ttk.Button(toolbar, text="Buscar", command=lambda: self._refresh_clients(tree, search_var.get())).pack(side="left")
        ttk.Button(toolbar, text="Cadastrar por CNIS", command=self._register_client_from_cnis).pack(side="right", padx=(8, 0))
        ttk.Button(toolbar, text="Calcular CNIS antes do cadastro", command=self._preview_cnis_before_registration).pack(side="right", padx=(8, 0))
        ttk.Button(toolbar, text="Novo cliente", command=self._new_client).pack(side="right", padx=(8, 0))
        ttk.Button(toolbar, text="Editar", command=lambda: self._edit_selected_client(tree)).pack(side="right")
        ttk.Button(toolbar, text="Excluir", command=lambda: self._delete_selected_client(tree)).pack(side="right", padx=(8, 8))
        ttk.Button(toolbar, text="Usar este cliente", command=lambda: self._open_selected_client(tree)).pack(side="right", padx=(8, 8))
        tree = self._tree(page, [("id", "ID", 45), ("nome", "Nome", 235), ("cpf", "CPF", 125), ("nit", "PIS/PASEP", 125), ("nascimento", "Nascimento", 110), ("sexo", "Sexo", 90), ("der", "DER", 110)], height=17)
        tree.bind("<Double-1>", lambda _e: self._open_selected_client(tree))
        self._refresh_clients(tree)

    def _refresh_clients(self, tree: ttk.Treeview, search: str = "") -> None:
        tree.delete(*tree.get_children())
        for c in self.db.list_clients(search):
            tree.insert("", "end", iid=str(c["id"]), values=(c["id"], c["nome"], self._mask_cpf(c["cpf"]), c.get("nit_pis_pasep") or "—", formatar_data_br(c["data_nascimento"]), c["sexo"], formatar_data_br(c.get("der"))))
        if self.selected_client_id and tree.exists(str(self.selected_client_id)):
            tree.selection_set(str(self.selected_client_id))

    def _client_dialog(
        self,
        client: Optional[dict[str, Any]] = None,
        initial_values: Optional[dict[str, Any]] = None,
    ) -> Optional[dict[str, Any]]:
        fields = [
            {"key": "nome", "label": "Nome completo"},
            {"key": "cpf", "label": "CPF", "hint": "Digite os 11 dígitos do CPF."},
            {"key": "nit_pis_pasep", "label": "PIS/PASEP/NIT (opcional)", "hint": "Preenchido quando identificado no CNIS."},
            {"key": "data_nascimento", "label": "Data de nascimento", "hint": "Formato brasileiro DD/MM/AAAA. Ex.: 23/04/1965."},
            {"key": "sexo", "label": "Sexo para regras previdenciárias", "type": "combo", "values": ["M", "F", "NAO_INFORMADO"], "default": "NAO_INFORMADO"},
            {"key": "der", "label": "DER (opcional)", "hint": "Data de entrada do requerimento: DD/MM/AAAA."},
            {"key": "dib", "label": "DIB (opcional)", "hint": "Data de início do benefício: DD/MM/AAAA."},
            {
                "key": "tipo_beneficio",
                "label": "Espécie para cálculo da média",
                "type": "combo",
                "values": [
                    "NAO_INFORMADO",
                    "APOSENTADORIA_PROGRAMADA",
                    "APOSENTADORIA_POR_IDADE",
                    "APOSENTADORIA_POR_TEMPO_CONTRIBUICAO",
                    "APOSENTADORIA_ESPECIAL",
                    "APOSENTADORIA_RURAL",
                    "APOSENTADORIA_INCAPACIDADE_PERMANENTE",
                    "OUTRA_APOSENTADORIA",
                ],
                "default": "NAO_INFORMADO",
                "hint": "Necessário para avaliar os divisores legais. Para fatos anteriores à EC 103, escolha a espécie histórica específica quando comprovada. O aplicativo não presume a espécie.",
            },
            {
                "key": "data_fato_gerador",
                "label": "Data do fato gerador (opcional)",
                "hint": "Data comprovada documentalmente (DD/MM/AAAA). Não é preenchida automaticamente pela DER ou DIB.",
            },
            {
                "key": "pbc_marco",
                "label": "Marco legal do PBC — IN 128/2022, art. 222",
                "type": "combo",
                "values": list(PBC_MARCO_OPCOES),
                "default": PBC_MARCO_ROTULOS["DER"],
                "hint": "Benefício por incapacidade: use DII; se segurado empregado e DII anterior à DAT, use DAT (IN 128/2022, art. 222, § 4º). Auxílio-acidente sem auxílio temporário anterior: use a data do acidente (§ 5º). A aplicação não infere esses eventos: confira as datas nos documentos. Para direito adquirido, selecione a data legal correspondente.",
            },
            {
                "key": "pbc_data",
                "label": "Data do marco do PBC (quando exigida)",
                "hint": "Informe DD/MM/AAAA para DAT, DII, acidente ou DICB. As datas da EC 20, Lei 9.876 e EC 103 são preenchidas automaticamente.",
            },
            {"key": "observacoes", "label": "Observações", "type": "text"},
        ]
        initial = dict(client or {})
        if initial_values:
            initial.update(initial_values)
        if client:
            initial["cpf"] = self._mask_cpf(client.get("cpf", ""))
            initial["pbc_marco"] = PBC_MARCO_ROTULOS.get(
                client.get("pbc_marco") or "DER", PBC_MARCO_ROTULOS["DER"]
            )
        elif initial.get("cpf"):
            initial["cpf"] = self._mask_cpf(str(initial["cpf"]))
        for date_key in ("data_nascimento", "der", "dib", "data_fato_gerador", "pbc_data"):
            if initial.get(date_key):
                initial[date_key] = formatar_data_br(initial[date_key])
        initial.setdefault("sexo", "NAO_INFORMADO")
        initial.setdefault("tipo_beneficio", "NAO_INFORMADO")
        dialog = FormDialog(self.root, "Editar cliente" if client else "Novo cliente", fields, initial)
        self.root.wait_window(dialog)
        return dialog.result

    def _new_client(self) -> None:
        data = self._client_dialog()
        if not data:
            return
        try:
            client_id = self.db.add_client(
                nome=str(data.get("nome", "")), cpf=str(data.get("cpf", "")),
                data_nascimento=str(iso_date_or_none(str(data.get("data_nascimento", "")), "Data de nascimento", required=True)), sexo=str(data.get("sexo", "NAO_INFORMADO")),
                nit_pis_pasep=str(data.get("nit_pis_pasep", "")) or None,
                der=iso_date_or_none(str(data.get("der", "")), "DER"),
                dib=iso_date_or_none(str(data.get("dib", "")), "DIB"),
                pbc_marco=codigo_marco_pbc(data.get("pbc_marco", "DER")),
                pbc_data=iso_date_or_none(str(data.get("pbc_data", "")), "Data do marco do PBC"),
                tipo_beneficio=str(data.get("tipo_beneficio", "NAO_INFORMADO")),
                data_fato_gerador=iso_date_or_none(str(data.get("data_fato_gerador", "")), "Data do fato gerador"),
                observacoes=str(data.get("observacoes", "")),
            )
            self._set_client(client_id)
            messagebox.showinfo("Cadastro concluído", "Cliente cadastrado com sucesso.", parent=self.root)
            self.navigate(self.current_view)
        except (ValueError, sqlite3.IntegrityError) as exc:
            messagebox.showerror("Não foi possível salvar", str(exc), parent=self.root)

    def _register_client_from_cnis(self) -> None:
        """Lê CNIS, pré-preenche o cadastro e importa os registros pendentes."""
        path = filedialog.askopenfilename(
            parent=self.root,
            title="Selecionar CNIS para cadastrar trabalhador",
            filetypes=[("PDF", "*.pdf"), ("Todos os arquivos", "*.*")],
        )
        if not path:
            return
        try:
            result = read_cnis(path)
            suggestion = montar_dados_pre_cadastro(result)
            personal = suggestion["dados_pessoais"]
            extracted_cpf = str(personal.get("cpf") or "")
            matches = []
            if extracted_cpf:
                matches = [
                    client for client in self.db.list_clients(search=extracted_cpf)
                    if digits(client.get("cpf")) == extracted_cpf
                ]

            if matches:
                existing_client = matches[0]
                use_existing = messagebox.askyesno(
                    "CPF já cadastrado",
                    f"O CNIS identifica o CPF {self._mask_cpf(extracted_cpf)}, "
                    f"já cadastrado para {existing_client['nome']} (ID {existing_client['id']}).\n\n"
                    "Deseja importar o documento para esse cadastro? "
                    "Os dados pessoais existentes não serão substituídos.",
                    parent=self.root,
                )
                if not use_existing:
                    return
                client_id = int(existing_client["id"])
            else:
                initial = {
                    "nome": personal.get("nome_completo") or "",
                    "cpf": extracted_cpf,
                    "nit_pis_pasep": personal.get("pis_pasep") or "",
                    "data_nascimento": personal.get("data_nascimento") or "",
                    "sexo": personal.get("sexo") or "NAO_INFORMADO",
                    "tipo_beneficio": "NAO_INFORMADO",
                    "observacoes": (
                        "Cadastro pré-preenchido pelo CNIS. Conferir os campos "
                        "pessoais e os documentos originais antes dos cálculos."
                    ),
                }
                data = self._client_dialog(initial_values=initial)
                if not data:
                    return
                cpf_manual = digits(data.get("cpf"))
                if cpf_manual:
                    duplicates = [
                        client for client in self.db.list_clients(search=cpf_manual)
                        if digits(client.get("cpf")) == cpf_manual
                    ]
                    if duplicates:
                        messagebox.showwarning(
                            "CPF já cadastrado",
                            f"Este CPF já pertence a {duplicates[0]['nome']} "
                            f"(ID {duplicates[0]['id']}). Abra esse cadastro e importe o CNIS nele.",
                            parent=self.root,
                        )
                        return
                client_id = self.db.add_client(
                    nome=str(data.get("nome", "")),
                    cpf=str(data.get("cpf", "")),
                    nit_pis_pasep=str(data.get("nit_pis_pasep", "")) or None,
                    data_nascimento=str(iso_date_or_none(str(data.get("data_nascimento", "")), "Data de nascimento", required=True)),
                    sexo=str(data.get("sexo", "NAO_INFORMADO")),
                    tipo_beneficio=str(data.get("tipo_beneficio", "NAO_INFORMADO")),
                    observacoes=str(data.get("observacoes", "")),
                )

            try:
                saved = save_to_database(result, client_id, database=self.db)
            except Exception as exc:
                if not matches:
                    messagebox.showerror(
                        "Cadastro criado; CNIS não importado",
                        f"O cadastro #{client_id} foi criado, mas o PDF não foi importado. "
                        "O perfil foi preservado e você poderá tentar importar o CNIS novamente.\n\n"
                        f"{type(exc).__name__}: {exc}",
                        parent=self.root,
                    )
                    self._set_client(client_id)
                    self.show_clients()
                    return
                raise

            self._set_client(client_id)
            detail = (
                f"Cliente: {self.selected_client.get('nome') if self.selected_client else client_id}\n"
                f"CPF: {self._mask_cpf(extracted_cpf) if extracted_cpf else 'não identificado no CNIS'}\n"
                f"PIS/PASEP/NIT: {personal.get('pis_pasep') or 'não identificado'}\n"
                f"Data de nascimento: {formatar_data_br(personal.get('data_nascimento'), 'não identificada')}\n"
                f"Vínculos importados: {saved['vinculos_inseridos']}\n"
                f"Competências importadas: {saved['remuneracoes_inseridas']}\n"
                f"Campos pessoais a conferir: {', '.join(suggestion.get('campos_pessoais_a_conferir', [])) or 'nenhum'}\n\n"
                "O CNIS não informa salário-base, proventos, descontos ou valor líquido. "
                "Salário de contribuição não é salário contratual ou líquido. "
                "Os registros importados permanecem pendentes de revisão."
            )
            if result.avisos:
                detail += "\n\nAvisos da leitura:\n• " + "\n• ".join(result.avisos[:8])
            messagebox.showinfo("Pré-cadastro CNIS concluído", detail, parent=self.root)
            self.show_clients()
            if result.remuneracoes:
                self.show_remuneracoes()
            else:
                self.show_vinculos()
            self._audit_selected_client_cnis()
        except (CNISReaderError, OSError, ValueError, sqlite3.Error) as exc:
            messagebox.showerror("Falha no cadastro pelo CNIS", str(exc), parent=self.root)
        except Exception as exc:
            messagebox.showerror(
                "Erro inesperado",
                f"O pré-cadastro pelo CNIS não foi concluído.\n\n{type(exc).__name__}: {exc}",
                parent=self.root,
            )

    def _tree_selected_id(self, tree: ttk.Treeview) -> Optional[int]:
        selection = tree.selection()
        if not selection:
            messagebox.showwarning("Selecione um registro", "Selecione uma linha da tabela primeiro.", parent=self.root)
            return None
        try:
            return int(selection[0])
        except ValueError:
            return None

    def _edit_selected_client(self, tree: ttk.Treeview) -> None:
        client_id = self._tree_selected_id(tree)
        if client_id is None:
            return
        client = self.db.get_client(client_id)
        if not client:
            return
        data = self._client_dialog(client)
        if not data:
            return
        try:
            self.db.update_client(
                client_id, nome=str(data.get("nome", "")), cpf=str(data.get("cpf", "")),
                data_nascimento=str(iso_date_or_none(str(data.get("data_nascimento", "")), "Data de nascimento", required=True)), sexo=str(data.get("sexo", "NAO_INFORMADO")),
                nit_pis_pasep=str(data.get("nit_pis_pasep", "")) or None,
                der=iso_date_or_none(str(data.get("der", "")), "DER"),
                dib=iso_date_or_none(str(data.get("dib", "")), "DIB"),
                pbc_marco=codigo_marco_pbc(data.get("pbc_marco", "DER")),
                pbc_data=iso_date_or_none(str(data.get("pbc_data", "")), "Data do marco do PBC"),
                tipo_beneficio=str(data.get("tipo_beneficio", "NAO_INFORMADO")),
                data_fato_gerador=iso_date_or_none(str(data.get("data_fato_gerador", "")), "Data do fato gerador"),
                observacoes=str(data.get("observacoes", "")),
            )
            if self.selected_client_id == client_id:
                self._set_client(client_id)
            self._refresh_clients(tree)
        except (ValueError, sqlite3.IntegrityError, LookupError) as exc:
            messagebox.showerror("Não foi possível atualizar", str(exc), parent=self.root)

    def _delete_selected_client(self, tree: ttk.Treeview) -> None:
        client_id = self._tree_selected_id(tree)
        if client_id is None:
            return
        client = self.db.get_client(client_id)
        if not client:
            return
        ok = messagebox.askyesno(
            "Excluir cliente", f"Excluir {client['nome']} e todos os vínculos, remunerações, documentos e cálculos associados?\n\nEsta ação não pode ser desfeita.", parent=self.root
        )
        if not ok:
            return
        self.db.delete_client(client_id)
        if self.selected_client_id == client_id:
            self._set_client(None)
            self._select_first_client()
        self._refresh_clients(tree)

    def _open_selected_client(self, tree: ttk.Treeview) -> None:
        client_id = self._tree_selected_id(tree)
        if client_id is None:
            return
        self._set_client(client_id)
        self.show_dashboard()

    def _choose_client(self) -> None:
        clients = self.db.list_clients()
        if not clients:
            messagebox.showinfo("Sem clientes", "Cadastre um cliente antes de selecionar.", parent=self.root)
            self.show_clients()
            return
        dialog = FormDialog(
            self.root, "Selecionar cliente",
            [{"key": "client", "label": "Cliente", "type": "combo", "values": [f"{c['id']} — {c['nome']} ({self._mask_cpf(c['cpf'])})" for c in clients]}],
            {"client": f"{clients[0]['id']} — {clients[0]['nome']} ({self._mask_cpf(clients[0]['cpf'])})"},
        )
        self.root.wait_window(dialog)
        if dialog.result:
            match = re.match(r"(\d+)", str(dialog.result.get("client", "")))
            if match:
                self._set_client(int(match.group(1)))
                self.navigate(self.current_view)

    def _require_client(self) -> bool:
        if self.selected_client_id is None:
            messagebox.showwarning("Selecione um cliente", "Escolha ou cadastre um cliente antes de trabalhar com o CNIS.", parent=self.root)
            self.show_clients()
            return False
        return True

    def show_vinculos(self) -> None:
        page = self._begin_view("vinculos", "Vínculos e CNIS")
        title = "Vínculos previdenciários"
        if self.selected_client:
            title += f" — {self.selected_client['nome']}"
        tk.Label(page, text=title, bg=BG, fg=TEXT, font=("Segoe UI", 15, "bold")).pack(anchor="w")
        tk.Label(page, text="Os dados importados começam fora do cálculo. Revise empregador, datas, categoria, espécie de benefício e indicadores antes de incluí-los.", bg=BG, fg=MUTED, font=("Segoe UI", 9)).pack(anchor="w", pady=(4, 12))
        toolbar = tk.Frame(page, bg=BG)
        toolbar.pack(fill="x", pady=(0, 10))
        ttk.Button(toolbar, text="Importar PDF CNIS", command=self._import_cnis).pack(side="left")
        ttk.Button(toolbar, text="Competências e salários", command=self.show_remuneracoes).pack(side="left", padx=7)
        ttk.Button(toolbar, text="Editar vínculo", command=self._edit_selected_vinculo).pack(side="left", padx=7)
        ttk.Button(toolbar, text="Auditar CNIS", command=self._audit_selected_client_cnis).pack(side="left", padx=7)
        ttk.Button(toolbar, text="PPP / LTCAT", command=self._manage_special_documents).pack(side="left", padx=7)
        ttk.Button(toolbar, text="Alternar C / E", command=self._toggle_vinculo).pack(side="left")
        ttk.Button(toolbar, text="Marcar revisado", command=self._mark_vinculo_reviewed).pack(side="left", padx=7)
        ttk.Button(toolbar, text="Excluir vínculo", command=self._delete_vinculo).pack(side="right")
        self.vinculo_tree = self._tree(page, [
            ("id", "ID", 45), ("categoria", "Categoria", 110), ("especie", "Espécie", 80),
            ("empregador", "Empregador / origem", 170), ("cnpj", "CNPJ / CEI / CPF", 130),
            ("cargo", "Cargo/função", 135), ("cbo", "CBO", 65), ("inicio", "Data início", 100),
            ("fim", "Data fim", 100), ("tipo", "Tipo filiado", 120),
            ("indicadores", "Indicadores", 145), ("calculo", "C/E", 50), ("status", "Revisão", 140),
        ], height=16)
        self.vinculo_tree.tag_configure("pending", background="#FFF7E6")
        self.vinculo_tree.tag_configure("included", background="#EAF7F0")
        self._refresh_vinculos()

    def _refresh_vinculos(self) -> None:
        if not hasattr(self, "vinculo_tree"):
            return
        tree = self.vinculo_tree
        tree.delete(*tree.get_children())
        if not self.selected_client_id:
            return
        with self.db.connection() as conn:
            rows = conn.execute("SELECT * FROM vinculos WHERE cliente_id = ? ORDER BY data_inicio, id", (self.selected_client_id,)).fetchall()
        for row in rows:
            included = bool(row["incluir_calculo"])
            status = row["status_revisao"] or "PENDENTE"
            tree.insert("", "end", iid=str(row["id"]), values=(
                row["id"], row["categoria"], row["especie_beneficio"] or "—",
                row["empregador"] or row["origem_vinculo"] if "origem_vinculo" in row.keys() else row["empregador"] or "—",
                row["cnpj"] or "—", row["cargo_funcao"] or "—", row["cbo"] or "—",
                formatar_data_br(row["data_inicio"]), formatar_data_br(row["data_fim"]),
                row["tipo_filiado"] or "—", row["indicador_cnis"] or "—",
                "C" if included else "E", status,
            ), tags=("included" if included else "pending",))

    def _import_cnis(self) -> None:
        if not self._require_client():
            return
        path = filedialog.askopenfilename(parent=self.root, title="Selecionar extrato CNIS em PDF", filetypes=[("PDF", "*.pdf"), ("Todos os arquivos", "*.*")])
        if not path:
            return
        try:
            result = read_cnis(path)
            insured_cpf = digits(result.segurado.cpf)
            selected_cpf = digits(self.selected_client.get("cpf") if self.selected_client else "")
            if insured_cpf and selected_cpf and insured_cpf != selected_cpf:
                raise CNISReaderError(
                    "O CPF identificado no PDF não corresponde ao cliente selecionado.\n"
                    f"CPF do cadastro: {self._mask_cpf(selected_cpf)}\nCPF do extrato: {self._mask_cpf(insured_cpf)}\n\n"
                    "A importação foi bloqueada para evitar misturar dados de pessoas diferentes."
                )
            saved = save_to_database(result, int(self.selected_client_id), database=self.db)
            self._set_client(int(self.selected_client_id))
            ocr_summary = ""
            requested_pages = saved.get("paginas_ocr_solicitadas", []) or []
            completed_pages = saved.get("paginas_ocr", []) or []
            if requested_pages:
                ocr_summary = (
                    "Páginas em que o OCR foi solicitado: "
                    + ", ".join(str(number) for number in requested_pages)
                    + "\nPáginas processadas com sucesso: "
                    + (", ".join(str(number) for number in completed_pages) if completed_pages else "nenhuma")
                    + "\nLinhas abaixo da confiança mínima, preservadas para auditoria: "
                    + str(saved.get("linhas_ocr_rejeitadas", 0))
                    + "\n"
                )
            detail = (
                f"Documento registrado como pendente de revisão.\n\n"
                f"Vínculos incluídos: {saved['vinculos_inseridos']}\n"
                f"Remunerações incluídas: {saved['remuneracoes_inseridas']}\n"
                f"Alertas adicionais de consistência: {saved.get('inconsistencias_quantidade', 0)}\n\n"
                f"RESUMO DOS DADOS RECONHECIDOS:\n{cnis_import_preview_text(result)}\n\n"
                f"PDF original copiado para a pasta de dados do aplicativo:\n{saved['arquivo_armazenado']}\n"
                f"Registros ignorados por falta de dados essenciais: {saved['vinculos_ignorados'] + saved['remuneracoes_ignoradas']}\n"
                f"Páginas lidas: {result.paginas}\n"
                f"{ocr_summary}\n"
                "Os registros originais permanecem pendentes no cadastro. A prévia automática usa apenas dados CNIS com confiança suficiente e sem bloqueios conhecidos."
            )
            if result.avisos:
                detail += "\n\nAvisos da leitura:\n• " + "\n• ".join(result.avisos[:8])
            if result.inconsistencias:
                detail += (
                    "\n\nDetalhes dos alertas para conferência (primeiros 8):\n"
                    + cnis_validation_findings_text(result.inconsistencias, limit=8)
                )
            messagebox.showinfo("Importação concluída", detail, parent=self.root)
            # Levar o usuário diretamente à grade que contém contribuição, salário e indicadores.
            if result.remuneracoes:
                self.show_remuneracoes()
            else:
                self.show_vinculos()
            self._audit_selected_client_cnis()
        except (CNISReaderError, OSError, ValueError, sqlite3.Error) as exc:
            messagebox.showerror("Falha na importação do CNIS", str(exc), parent=self.root)
        except Exception as exc:  # mantém erro técnico rastreável para suporte
            messagebox.showerror("Erro inesperado", f"A importação não foi concluída.\n\n{type(exc).__name__}: {exc}", parent=self.root)

    def _audit_selected_client_cnis(self) -> None:
        if not self.selected_client_id:
            pending = getattr(self, "pending_cnis_registration", None)
            if pending:
                active_result = pending.get("hypothetical_calculation") or pending.get("calculation") or {}
                active_snapshot = pending.get("hypothetical_snapshot") or pending.get("snapshot_cnis") or {}
                self._show_cnis_analysis_workspace(
                    pending["result"], active_result, active_snapshot
                )
                return
            messagebox.showwarning(
                "Selecione um cliente ou analise um CNIS",
                "Selecione um cliente ou use “Analisar CNIS sem cadastro” para consultar os problemas encontrados no PDF.",
                parent=self.root,
            )
            return
        try:
            self._show_selected_client_cnis_analysis(int(self.selected_client_id))
        except (ValueError, LookupError, sqlite3.Error, TypeError) as exc:
            messagebox.showerror(
                "Falha ao montar análise do CNIS",
                f"Não foi possível montar o painel com os dados cadastrados.\\n\\n{type(exc).__name__}: {exc}",
                parent=self.root,
            )
        except Exception as exc:
            messagebox.showerror(
                "Erro inesperado na análise do CNIS",
                f"{type(exc).__name__}: {exc}",
                parent=self.root,
            )

    def _show_selected_client_cnis_analysis(self, client_id: int) -> None:
        """Abre o mesmo painel operacional para CNIS já importado no cadastro."""
        client = self.db.get_client(int(client_id))
        if not client:
            raise LookupError("Cliente não encontrado.")

        with self.db.connection() as conn:
            links = [
                dict(row) for row in conn.execute(
                    "SELECT * FROM vinculos WHERE cliente_id=? ORDER BY data_inicio, id",
                    (int(client_id),),
                ).fetchall()
            ]
            salaries = [
                dict(row) for row in conn.execute(
                    "SELECT * FROM remuneracoes WHERE cliente_id=? ORDER BY competencia, id",
                    (int(client_id),),
                ).fetchall()
            ]

        findings = auditar_cnis_cliente(self.db, int(client_id))
        reference_date = str(client.get("der") or date.today().isoformat())
        try:
            calculation = analisar_cliente(
                self.db, int(client_id), data_referencia=reference_date
            )
        except (ValueError, LookupError, TypeError) as exc:
            calculation = {
                "data_referencia": reference_date,
                "tempo_dias": None,
                "tempo_anos_decimal": "não calculado",
                "carencia_meses": None,
                "avisos": [
                    "Prévia de tempo/carência não executada: "
                    f"{type(exc).__name__}: {exc}. Complete os dados pessoais mínimos."
                ],
            }
        calculation["auditoria_cnis"] = findings
        snapshot = {
            "cliente_id": int(client_id),
            "vinculos": links,
            "remuneracoes": salaries,
            "origem_extracao": "CNIS_CADASTRO_EXISTENTE",
        }
        insured = SimpleNamespace(
            nome=client.get("nome"),
            cpf=client.get("cpf"),
            nit=client.get("nit_pis_pasep"),
            data_nascimento=client.get("data_nascimento"),
            sexo=client.get("sexo"),
            nome_mae=client.get("nome_mae"),
        )
        parsed = SimpleNamespace(
            arquivo="CNIS já importado no cadastro",
            paginas=0,
            segurado=insured,
        )
        self._show_cnis_analysis_workspace(
            parsed, calculation, snapshot, cadastro_cliente_id=int(client_id)
        )

    def _export_cnis_audit_csv(
        self,
        findings: list[dict[str, Any]],
        *,
        parent: Optional[tk.Misc] = None,
    ) -> None:
        destination = filedialog.asksaveasfilename(
            parent=parent or self.root,
            title="Exportar auditoria do CNIS",
            initialfile="auditoria_cnis.csv",
            defaultextension=".csv",
            filetypes=[("Planilha CSV para Excel", "*.csv"), ("Todos os arquivos", "*.*")],
        )
        if not destination:
            return
        try:
            saved_path = exportar_auditoria_cnis_csv(findings, destination)
        except (OSError, TypeError, ValueError) as exc:
            messagebox.showerror(
                "Falha ao exportar auditoria",
                f"O relatório CSV não foi salvo.\n\n{type(exc).__name__}: {exc}",
                parent=parent or self.root,
            )
            return
        messagebox.showinfo(
            "Auditoria exportada",
            f"Foram exportados {len(findings)} achados.\n\nArquivo: {saved_path}",
            parent=parent or self.root,
        )

    def _export_cnis_audit_xlsx(
        self,
        findings: list[dict[str, Any]],
        *,
        parent: Optional[tk.Misc] = None,
    ) -> None:
        destination = filedialog.asksaveasfilename(
            parent=parent or self.root,
            title="Exportar auditoria do CNIS para Excel",
            initialfile="auditoria_cnis.xlsx",
            defaultextension=".xlsx",
            filetypes=[("Pasta de trabalho do Excel", "*.xlsx"), ("Todos os arquivos", "*.*")],
        )
        if not destination:
            return
        try:
            saved_path = exportar_auditoria_cnis_xlsx(findings, destination)
        except (OSError, RuntimeError, TypeError, ValueError) as exc:
            messagebox.showerror(
                "Falha ao exportar auditoria",
                f"A planilha Excel não foi salva.\n\n{type(exc).__name__}: {exc}",
                parent=parent or self.root,
            )
            return
        messagebox.showinfo(
            "Auditoria exportada",
            f"Foram exportados {len(findings)} achados para uma planilha Excel.\n\nArquivo: {saved_path}",
            parent=parent or self.root,
        )

    def _export_cnis_audit_pdf(
        self,
        findings: list[dict[str, Any]],
        *,
        parent: Optional[tk.Misc] = None,
    ) -> None:
        destination = filedialog.asksaveasfilename(
            parent=parent or self.root,
            title="Exportar relatório de auditoria do CNIS em PDF",
            initialfile="auditoria_cnis.pdf",
            defaultextension=".pdf",
            filetypes=[("Documento PDF", "*.pdf"), ("Todos os arquivos", "*.*")],
        )
        if not destination:
            return
        client_name = None
        if self.selected_client_id:
            try:
                client = self.db.get_client(int(self.selected_client_id))
                client_name = (client or {}).get("nome")
            except (ValueError, LookupError, sqlite3.Error):
                client_name = None
        try:
            saved_path = gerar_relatorio_auditoria_cnis(
                findings,
                destination,
                nome_cliente=client_name,
            )
        except (OSError, RuntimeError, TypeError, ValueError) as exc:
            messagebox.showerror(
                "Falha ao exportar auditoria",
                f"O relatório PDF não foi salvo.\\n\\n{type(exc).__name__}: {exc}",
                parent=parent or self.root,
            )
            return
        messagebox.showinfo(
            "Auditoria exportada",
            f"Foram exportados {len(findings)} achados para PDF.\\n\\nArquivo: {saved_path}",
            parent=parent or self.root,
        )

    def _show_cnis_audit_window(self, findings: list[dict[str, Any]]) -> None:
        window = tk.Toplevel(self.root)
        window.title("Auditoria automática do CNIS")
        window.geometry("1180x720")
        window.minsize(940, 560)
        window.configure(bg=BG)

        display_items = findings or [{
            "codigo": "SEM_ACHADOS_CATALOGADOS",
            "severidade": "INFORMATIVO",
            "titulo": "Nenhuma inconsistência reconhecida pelo catálogo atual",
            "descricao": (
                "O auditor não encontrou ocorrências nas regras implementadas. "
                "Isso não comprova que o CNIS esteja completo ou correto; compare com "
                "os documentos originais e confira eventuais indicadores não catalogados."
            ),
            "origem": "auditoria_local",
        }]
        counts: dict[str, int] = {}
        class_counts: dict[str, int] = {}
        for item in display_items:
            severity = str(item.get("severidade") or "CONFERIR")
            counts[severity] = counts.get(severity, 0) + 1
            official_class = str(item.get("classe_anexo_v") or "")
            if official_class:
                class_counts[official_class] = class_counts.get(official_class, 0) + 1
        summary = (
            f"Achados: {len(findings)} | Bloqueiam prévia: {counts.get('BLOQUEIA_PREVIA', 0)}"
            f" | Pendências oficiais: {counts.get('PENDENCIA_OFICIAL', 0)}"
            f" | Revisão obrigatória: {counts.get('REVISAO_OBRIGATORIA', 0)}"
            f" | Conferir: {counts.get('CONFERIR', 0)}"
            f" | Informativos: {counts.get('INFORMATIVO', 0)}"
            f" | Anexo V - pendências: {class_counts.get('CsPendencia', 0)}"
            f" | alertas: {class_counts.get('CsIndicador', 0)}"
            f" | acertos: {class_counts.get('CsAcerto', 0)}"
        )
        tk.Label(
            window, text="Auditoria automática — vínculos, competências e indicadores",
            bg=BG, fg=TEXT, font=("Segoe UI", 15, "bold"),
        ).pack(anchor="w", padx=18, pady=(16, 3))
        tk.Label(
            window,
            text=summary + "\nA auditoria não altera o CNIS nem corrige informações. Concomitância pode ser legítima; indicador não significa sempre erro. Confira o documento original antes de pedir acerto.",
            bg=BG, fg=MUTED, font=("Segoe UI", 9), wraplength=1120, justify="left",
        ).pack(anchor="w", padx=18, pady=(0, 12))

        frame = tk.Frame(window, bg=PANEL, highlightbackground=BORDER, highlightthickness=1)
        frame.pack(fill="both", expand=True, padx=18, pady=(0, 8))
        columns = ("severity", "code", "class", "page", "link", "competence", "indicator", "file", "title")
        tree = ttk.Treeview(frame, columns=columns, show="headings", height=14)
        for key, label, width in [
            ("severity", "Gravidade", 135), ("code", "Código", 185),
            ("class", "Classe", 95), ("page", "Pág. Anexo V", 88),
            ("link", "Vínculo", 65), ("competence", "Competência", 90),
            ("indicator", "Indicador", 130), ("file", "Arquivo CNIS", 145),
            ("title", "Ocorrência", 310),
        ]:
            tree.heading(key, text=label)
            tree.column(key, width=width, minwidth=55, anchor="w")
        scrollbar = ttk.Scrollbar(frame, orient="vertical", command=tree.yview)
        tree.configure(yscrollcommand=scrollbar.set)
        tree.pack(side="left", fill="both", expand=True, padx=(8, 0), pady=8)
        scrollbar.pack(side="right", fill="y", padx=(0, 8), pady=8)
        tree.tag_configure("block", background="#FDECEC")
        tree.tag_configure("pending", background="#FFF2D8")
        tree.tag_configure("info", background="#EDF4FB")

        details = tk.Text(window, height=7, wrap="word", bg=PANEL, fg=TEXT, relief="solid", bd=1, font=("Segoe UI", 9))
        details.pack(fill="x", padx=18, pady=(0, 10))
        details.insert("1.0", "Selecione um achado para consultar o motivo e a providência sugerida.")
        details.configure(state="disabled")
        by_iid: dict[str, dict[str, Any]] = {}

        for index, item in enumerate(display_items):
            iid = str(index)
            by_iid[iid] = item
            severity = str(item.get("severidade") or "CONFERIR")
            tag = "block" if severity == "BLOQUEIA_PREVIA" else "pending" if severity in {"PENDENCIA_OFICIAL", "REVISAO_OBRIGATORIA"} else "info"
            tree.insert(
                "", "end", iid=iid,
                values=(
                    severity, item.get("codigo") or "—",
                    item.get("classe_anexo_v") or "—",
                    item.get("pagina_anexo_v") or "—",
                    item.get("vinculo_id") or "—",
                    item.get("competencia") or "—",
                    item.get("indicador") or "—",
                    item.get("arquivo_origem") or "—",
                    item.get("titulo") or item.get("descricao") or "Achado sem título",
                ),
                tags=(tag,),
            )

        def show_detail(_event: Any = None) -> None:
            selection = tree.selection()
            if not selection:
                return
            item = by_iid.get(selection[0], {})
            body = [
                f"Gravidade: {item.get('severidade') or '—'}",
                f"Código: {item.get('codigo') or '—'}",
                f"Vínculo: {item.get('vinculo_id') or '—'} | Sequência CNIS: {item.get('sequencia_cnis') or '—'} | Competência: {item.get('competencia') or '—'}",
                f"Indicador: {item.get('indicador') or '—'}",
                f"Classe no Anexo V: {item.get('classe_anexo_v') or 'não identificada nesta ocorrência'}",
                f"Grupo no Anexo V: {item.get('grupo_anexo_v') or 'não identificado nesta ocorrência'}",
                f"Descrição oficial: {item.get('descricao_oficial_indicador') or 'não catalogada'}",
                f"Página do Anexo V: {item.get('pagina_anexo_v') or 'não catalogada'}",
                f"Bloqueia prévia automática: {'SIM' if item.get('bloqueia_previa') else 'NÃO / NÃO APLICÁVEL'}",
                f"Efeito preliminar: {item.get('efeito_preliminar') or 'conferir descrição e contexto'}",
                (
                    "Bloqueia ajustes entre competências EC 103: SIM (não significa, isoladamente, inválido para todos os fins)."
                    if item.get("bloqueia_ajustes_ec103") else ""
                ),
                (
                    "Contexto ambíguo: o código possui mais de uma ocorrência oficial. "
                    "Nenhuma delas foi escolhida automaticamente."
                    if item.get("catalogo_contexto_ambiguo") else ""
                ),
                (
                    "Ocorrências possíveis: "
                    + str(item.get("ocorrencias_catalogo_resumo"))
                    if item.get("ocorrencias_catalogo_resumo") else ""
                ),
                f"Documento: {item.get('arquivo_origem') or 'não associado a arquivo importado'}",
                f"Página(s): {', '.join(map(str, item.get('paginas_origem') or [])) if item.get('paginas_origem') else 'não identificada(s) na extração'}",
                "",
                str(item.get("descricao") or "Sem detalhes adicionais."),
                "",
                "Trecho capturado na origem:",
                str(item.get("trecho_origem") or "A extração não preservou um trecho específico para este achado. Consulte o documento original e os dados do vínculo/competência."),
                "",
                f"Origem: {item.get('origem') or 'auditoria local'}",
            ]
            details.configure(state="normal")
            details.delete("1.0", "end")
            details.insert("1.0", "\n".join(body))
            details.configure(state="disabled")

        tree.bind("<<TreeviewSelect>>", show_detail)
        actions = tk.Frame(window, bg=BG)
        actions.pack(fill="x", padx=18, pady=(0, 14))
        ttk.Button(
            actions, text="Exportar Excel",
            command=lambda: self._export_cnis_audit_xlsx(findings, parent=window),
        ).pack(side="left")
        ttk.Button(
            actions, text="Exportar PDF",
            command=lambda: self._export_cnis_audit_pdf(findings, parent=window),
        ).pack(side="left", padx=(8, 0))
        ttk.Button(
            actions, text="Exportar CSV",
            command=lambda: self._export_cnis_audit_csv(findings, parent=window),
        ).pack(side="left", padx=(8, 0))
        ttk.Button(
            actions, text="Atualizar auditoria",
            command=lambda: (window.destroy(), self._audit_selected_client_cnis()),
        ).pack(side="left", padx=(8, 0))
        ttk.Button(actions, text="Fechar", command=window.destroy).pack(side="right")

    def _selected_vinculo(self) -> Optional[dict[str, Any]]:
        if not hasattr(self, "vinculo_tree"):
            return None
        record_id = self._tree_selected_id(self.vinculo_tree)
        if record_id is None:
            return None
        with self.db.connection() as conn:
            row = conn.execute("SELECT * FROM vinculos WHERE id=? AND cliente_id=?", (record_id, self.selected_client_id)).fetchone()
        return dict(row) if row else None

    def _edit_selected_vinculo(
        self,
        row_override: Optional[dict[str, Any]] = None,
        *,
        refresh: bool = True,
    ) -> bool:
        row = row_override or self._selected_vinculo()
        if not row:
            return False
        fields = [
            {"key": "categoria", "label": "Categoria", "type": "combo", "values": ["COMUM", "ESPECIAL", "RURAL", "BENEFICIO", "RECOLHIMENTO", "NAO_CLASSIFICADO"]},
            {"key": "empregador", "label": "Empregador / origem"},
            {"key": "cargo_funcao", "label": "Cargo / função (quando o CNIS informar)"},
            {"key": "cbo", "label": "CBO (quando o CNIS informar)"},
            {"key": "data_inicio", "label": "Data início", "hint": "Formato brasileiro DD/MM/AAAA."},
            {"key": "data_fim", "label": "Data fim", "hint": "DD/MM/AAAA. Deixe vazio para período em aberto."},
            {"key": "tipo_filiado", "label": "Tipo de filiado"},
            {"key": "especie_beneficio", "label": "Espécie do benefício", "hint": "Ex.: 31, 32, 91 ou 92. Não classifique sem conferir a carta de concessão."},
            {"key": "situacao_beneficio", "label": "Situação do benefício", "type": "combo", "values": ["", "ATIVO", "CESSADO", "SUSPENSO", "ENCERRADO"]},
            {"key": "indicador_cnis", "label": "Indicadores CNIS"},
            {"key": "especial_grau", "label": "Grau especial", "type": "combo", "values": ["", "15", "20", "25"]},
            {"key": "especial_conversao_confirmada", "label": "Aplicar conversão especial nesta simulação", "type": "check", "check_text": "Sim, aplicar fator", "hint": "Marque somente após conferir o enquadramento e a prova. A conversão considera períodos até 13/11/2019; não significa reconhecimento automático do INSS."},
            {"key": "especial_reconhecimento_confirmado", "label": "Confirmar atividade especial para esta simulação", "type": "check", "check_text": "Reconheço o período como especial após análise", "hint": "Use somente após revisar PPP/LTCAT, agente nocivo, metodologia, habitualidade e demais requisitos. É uma premissa da simulação, não um reconhecimento do INSS ou do Judiciário."},
            {"key": "rural", "label": "Reconhecer como rural", "type": "check", "check_text": "Sim"},
            {"key": "magisterio", "label": "Reconhecer como magistério", "type": "check", "check_text": "Sim"},
            {"key": "pcd", "label": "Reconhecer como PcD", "type": "check", "check_text": "Sim"},
            {"key": "incluir_calculo", "label": "Incluir na simulação", "type": "check", "check_text": "C — incluir"},
            {"key": "observacoes", "label": "Observações da revisão", "type": "text"},
        ]
        initial = dict(row)
        initial["data_inicio"] = formatar_data_br(row.get("data_inicio"), "")
        initial["data_fim"] = formatar_data_br(row.get("data_fim"), "")
        initial["especial_grau"] = str(row.get("especial_grau") or "")
        initial["especial_conversao_confirmada"] = bool(row.get("especial_conversao_confirmada"))
        initial["especial_reconhecimento_confirmado"] = bool(row.get("especial_reconhecimento_confirmado"))
        initial["rural"] = bool(row.get("rural"))
        initial["magisterio"] = bool(row.get("magisterio"))
        initial["pcd"] = bool(row.get("pcd"))
        initial["incluir_calculo"] = bool(row.get("incluir_calculo"))
        dialog = FormDialog(self.root, "Revisar vínculo", fields, initial)
        self.root.wait_window(dialog)
        if not dialog.result:
            return False
        data = dialog.result
        try:
            start = iso_date_or_none(str(data.get("data_inicio", "")), "data início", required=True)
            end = iso_date_or_none(str(data.get("data_fim", "")), "data fim")
            if end and start and end < start:
                raise ValueError("A data fim não pode ser anterior à data início.")
            grade = str(data.get("especial_grau", "")).strip()
            if grade and grade not in {"15", "20", "25"}:
                raise ValueError("Grau especial inválido.")
            categoria = str(data.get("categoria", "COMUM")).strip().upper()
            conversion_selected = bool(data.get("especial_conversao_confirmada"))
            if conversion_selected and categoria != "ESPECIAL":
                raise ValueError("A conversão só pode ser selecionada em um vínculo da categoria ESPECIAL.")
            if conversion_selected and not grade:
                raise ValueError("Informe o grau especial (15, 20 ou 25 anos) antes de selecionar a conversão.")
            recognition_selected = bool(data.get("especial_reconhecimento_confirmado"))
            if recognition_selected and categoria != "ESPECIAL":
                raise ValueError("A confirmação de atividade especial só pode ser usada em vínculo da categoria ESPECIAL.")
            if recognition_selected and not grade:
                raise ValueError("Informe o grau especial (15, 20 ou 25 anos) antes de confirmar a atividade especial.")
            update = {
                "categoria": categoria,
                "empregador": str(data.get("empregador", "")).strip() or None,
                "cargo_funcao": str(data.get("cargo_funcao", "")).strip() or None,
                "cbo": str(data.get("cbo", "")).strip() or None,
                "data_inicio": start,
                "data_fim": end,
                "tipo_filiado": str(data.get("tipo_filiado", "")).strip() or None,
                "especie_beneficio": str(data.get("especie_beneficio", "")).strip() or None,
                "situacao_beneficio": str(data.get("situacao_beneficio", "")).strip() or None,
                "indicador_cnis": str(data.get("indicador_cnis", "")).strip() or None,
                "especial_grau": int(grade) if grade else None,
                "especial_conversao_confirmada": int(conversion_selected),
                "especial_reconhecimento_confirmado": int(recognition_selected),
                "rural": int(bool(data.get("rural"))),
                "magisterio": int(bool(data.get("magisterio"))),
                "pcd": int(bool(data.get("pcd"))),
                "incluir_calculo": int(bool(data.get("incluir_calculo"))),
                "status_revisao": "REVISADO",
                "observacoes": str(data.get("observacoes", "")).strip() or None,
                "atualizado_em": Database._now(),
            }
            self._update_audited("vinculos", int(row["id"]), update)
            if refresh:
                self._refresh_vinculos()
            return True
        except (ValueError, sqlite3.Error) as exc:
            messagebox.showerror("Revisão não salva", str(exc), parent=self.root)
            return False

    def _update_audited(self, table: str, record_id: int, update: dict[str, Any]) -> None:
        if table not in {"vinculos", "remuneracoes"}:
            raise ValueError("Tabela não autorizada para atualização pela interface.")
        with self.db.connection() as conn:
            before_row = conn.execute(f"SELECT * FROM {table} WHERE id=?", (record_id,)).fetchone()
            if before_row is None:
                raise LookupError("Registro não encontrado.")
            before = dict(before_row)
            assignments = ", ".join(f"{key}=?" for key in update)
            conn.execute(f"UPDATE {table} SET {assignments} WHERE id=?", [*update.values(), record_id])
            after_row = conn.execute(f"SELECT * FROM {table} WHERE id=?", (record_id,)).fetchone()
            after = dict(after_row) if after_row else update
            conn.execute(
                """INSERT INTO historico_alteracoes
                   (tabela, registro_id, acao, antes_json, depois_json, alterado_em, usuario)
                   VALUES (?, ?, 'REVISAO_MANUAL', ?, ?, ?, 'USUARIO_INTERFACE')""",
                (table, record_id, json.dumps(before, ensure_ascii=False), json.dumps(after, ensure_ascii=False), Database._now()),
            )

    def _toggle_vinculo(self) -> None:
        row = self._selected_vinculo()
        if not row:
            return
        new_value = 0 if row["incluir_calculo"] else 1
        update = {"incluir_calculo": new_value, "atualizado_em": Database._now()}
        self._update_audited("vinculos", int(row["id"]), update)
        self._refresh_vinculos()

    def _manage_special_documents(self) -> None:
        """Gerencia documentos técnicos por vínculo; não realiza enquadramento previdenciário."""
        row = self._selected_vinculo()
        if not row:
            messagebox.showinfo("Selecione um vínculo", "Selecione o vínculo que será relacionado aos documentos técnicos.", parent=self.root)
            return
        client_id = int(self.selected_client_id)
        vinculo_id = int(row["id"])
        employer = row.get("empregador") or row.get("categoria") or "origem não informada"

        window = tk.Toplevel(self.root)
        window.title(f"Documentos técnicos — vínculo #{vinculo_id}")
        window.geometry("1120x650")
        window.minsize(900, 540)
        window.configure(bg=BG)

        tk.Label(
            window, text=f"PPP / LTCAT e documentos de apoio — vínculo #{vinculo_id}",
            bg=BG, fg=TEXT, font=("Segoe UI", 15, "bold"),
        ).pack(anchor="w", padx=18, pady=(16, 3))
        tk.Label(
            window,
            text=(
                f"Origem: {employer}. Registre os dados que constam nos documentos. "
                "A conferência de metadados não reconhece exposição, atividade especial, tempo ou carência. "
                "PGR/PPRA são documentos de apoio e não substituem, por si sós, a análise do PPP/LTCAT."
            ),
            bg=BG, fg=MUTED, font=("Segoe UI", 9), wraplength=1060, justify="left",
        ).pack(anchor="w", padx=18, pady=(0, 12))

        tree = ttk.Treeview(
            window,
            columns=("id", "tipo", "identificacao", "periodo", "agente", "criterio", "status"),
            show="headings", height=15,
        )
        for key, label, width in [
            ("id", "ID", 45), ("tipo", "Documento", 125), ("identificacao", "Identificação", 210),
            ("periodo", "Período analisado", 170), ("agente", "Agente nocivo", 190),
            ("criterio", "Critério", 115), ("status", "Conferência documental", 175),
        ]:
            tree.heading(key, text=label)
            tree.column(key, width=width, anchor="w")
        tree.pack(fill="both", expand=True, padx=18, pady=(0, 10))
        tree.tag_configure("pending", background="#FFF7E6")
        tree.tag_configure("checked", background="#EAF7F0")
        tree.tag_configure("divergence", background="#FDECEC")

        def refresh() -> None:
            tree.delete(*tree.get_children())
            for document in self.db.list_special_documents(client_id, vinculo_id):
                start = formatar_data_br(document.get("periodo_inicio"))
                end = formatar_data_br(document.get("periodo_fim"))
                status = document.get("status_conferencia") or "PENDENTE"
                tag = "checked" if status == "METADADOS_CONFERIDOS" else "divergence" if status == "DIVERGENCIA" else "pending"
                tree.insert(
                    "", "end", iid=str(document["id"]),
                    values=(
                        document["id"], document["tipo_documento"], document["identificacao"],
                        f"{start} a {end}", document.get("agente_nocivo") or "—",
                        document.get("criterio_avaliacao") or "NAO_INFORMADO", status,
                    ),
                    tags=(tag,),
                )

        fields = [
            {"key": "tipo_documento", "label": "Tipo", "type": "combo",
             "values": ["PPP", "LTCAT", "FORMULARIO_ANTIGO", "LAUDO_JUDICIAL", "PGR", "PPRA", "OUTRO"]},
            {"key": "identificacao", "label": "Identificação / número"},
            {"key": "emissor", "label": "Empresa / emissor"},
            {"key": "data_emissao", "label": "Data de emissão", "hint": "Opcional. Formato DD/MM/AAAA."},
            {"key": "periodo_inicio", "label": "Início do período analisado", "hint": "Opcional. Formato DD/MM/AAAA."},
            {"key": "periodo_fim", "label": "Fim do período analisado", "hint": "Opcional. Formato DD/MM/AAAA."},
            {"key": "agente_nocivo", "label": "Agente nocivo indicado"},
            {"key": "criterio_avaliacao", "label": "Critério de avaliação", "type": "combo",
             "values": ["NAO_INFORMADO", "QUANTITATIVO", "QUALITATIVO"]},
            {"key": "intensidade_concentracao", "label": "Intensidade / concentração"},
            {"key": "unidade_medida", "label": "Unidade de medida"},
            {"key": "metodologia", "label": "Metodologia / técnica informada"},
            {"key": "exposicao_habitual_permanente", "label": "Habitualidade / permanência", "type": "combo",
             "values": ["NAO_INFORMADO", "SIM", "NAO"]},
            {"key": "epi_epc_resumo", "label": "EPI / EPC — informação do documento"},
            {"key": "responsavel_tecnico", "label": "Responsável técnico"},
            {"key": "registro_profissional", "label": "Registro profissional"},
            {"key": "status_conferencia", "label": "Conferência dos dados", "type": "combo",
             "values": ["PENDENTE", "METADADOS_CONFERIDOS", "DIVERGENCIA"],
             "hint": "METADADOS_CONFERIDOS confirma apenas a transcrição dos campos, não o enquadramento jurídico."},
            {"key": "observacoes", "label": "Observações", "type": "text"},
        ]

        def document_form(initial: Optional[dict[str, Any]] = None) -> Optional[dict[str, Any]]:
            defaults = dict(initial or {})
            defaults.setdefault("tipo_documento", "PPP")
            defaults.setdefault("criterio_avaliacao", "NAO_INFORMADO")
            defaults.setdefault("exposicao_habitual_permanente", "NAO_INFORMADO")
            defaults.setdefault("status_conferencia", "PENDENTE")
            for date_key in ("data_emissao", "periodo_inicio", "periodo_fim"):
                if defaults.get(date_key):
                    defaults[date_key] = formatar_data_br(defaults[date_key], "")
            dialog = FormDialog(window, "Dados técnicos do documento", fields, defaults)
            window.wait_window(dialog)
            if not dialog.result:
                return None
            result = dict(dialog.result)
            for date_key, label in (
                ("data_emissao", "Data de emissão"),
                ("periodo_inicio", "Início do período"),
                ("periodo_fim", "Fim do período"),
            ):
                result[date_key] = iso_date_or_none(str(result.get(date_key) or ""), label)
            return result

        def add_document() -> None:
            data = document_form()
            if data is None:
                return
            try:
                self.db.add_special_document(client_id, vinculo_id, **data)
                refresh()
            except (ValueError, LookupError, sqlite3.Error) as exc:
                messagebox.showerror("Documento não registrado", str(exc), parent=window)

        def edit_document() -> None:
            selection = tree.selection()
            if not selection:
                messagebox.showinfo("Selecione um documento", "Escolha um registro para editar.", parent=window)
                return
            document_id = int(selection[0])
            current = next((item for item in self.db.list_special_documents(client_id, vinculo_id)
                            if int(item["id"]) == document_id), None)
            if not current:
                messagebox.showerror("Documento não encontrado", "Atualize a lista e tente novamente.", parent=window)
                return
            data = document_form(current)
            if data is None:
                return
            try:
                self.db.update_special_document(client_id, vinculo_id, document_id, **data)
                refresh()
            except (ValueError, LookupError, sqlite3.Error) as exc:
                messagebox.showerror("Alteração não salva", str(exc), parent=window)

        def delete_document() -> None:
            selection = tree.selection()
            if not selection:
                messagebox.showinfo("Selecione um documento", "Escolha um registro para excluir.", parent=window)
                return
            document_id = int(selection[0])
            if not messagebox.askyesno(
                "Excluir registro documental",
                "Excluir somente este registro de metadados? A ação ficará registrada no histórico. "
                "Nenhum arquivo original será apagado.",
                parent=window,
            ):
                return
            try:
                self.db.delete_special_document(client_id, vinculo_id, document_id)
                refresh()
            except (ValueError, LookupError, sqlite3.Error) as exc:
                messagebox.showerror("Exclusão não concluída", str(exc), parent=window)

        toolbar = tk.Frame(window, bg=BG)
        toolbar.pack(fill="x", padx=18, pady=(0, 16))
        ttk.Button(toolbar, text="Adicionar documento", command=add_document).pack(side="left")
        ttk.Button(toolbar, text="Editar selecionado", command=edit_document).pack(side="left", padx=7)
        ttk.Button(toolbar, text="Excluir registro", command=delete_document).pack(side="left")
        ttk.Button(toolbar, text="Fechar", command=window.destroy).pack(side="right")
        refresh()

    def _mark_vinculo_reviewed(self) -> None:
        row = self._selected_vinculo()
        if not row:
            return
        self._update_audited("vinculos", int(row["id"]), {"status_revisao": "REVISADO", "atualizado_em": Database._now()})
        self._refresh_vinculos()

    def _delete_vinculo(self) -> None:
        row = self._selected_vinculo()
        if not row:
            return
        if not messagebox.askyesno("Excluir vínculo", "Excluir este vínculo? As remunerações associadas permanecerão no CNIS, mas perderão o vínculo associado.", parent=self.root):
            return
        with self.db.connection() as conn:
            conn.execute("INSERT INTO historico_alteracoes (tabela, registro_id, acao, antes_json, depois_json, alterado_em, usuario) VALUES ('vinculos', ?, 'EXCLUSAO_MANUAL', ?, NULL, ?, 'USUARIO_INTERFACE')", (row["id"], json.dumps(row, ensure_ascii=False), Database._now()))
            conn.execute("DELETE FROM vinculos WHERE id=?", (row["id"],))
        self._refresh_vinculos()

    def show_remuneracoes(self) -> None:
        page = self._begin_view("remuneracoes", "Competências e salários")
        title = f"Competências e recolhimentos — {self.selected_client['nome']}" if self.selected_client else "Competências e recolhimentos"
        tk.Label(page, text=title, bg=BG, fg=TEXT, font=("Segoe UI", 15, "bold")).pack(anchor="w")
        tk.Label(page, text="Confira competência, pagamento, contribuição, salário de contribuição e indicadores. E = descartar na simulação; C = manter.", bg=BG, fg=MUTED, font=("Segoe UI", 9)).pack(anchor="w", pady=(4, 12))
        toolbar = tk.Frame(page, bg=BG)
        toolbar.pack(fill="x", pady=(0, 10))
        ttk.Button(toolbar, text="Voltar aos vínculos", command=self.show_vinculos).pack(side="left")
        ttk.Button(toolbar, text="Adicionar competência", command=self._add_remuneracao).pack(side="left", padx=7)
        ttk.Button(toolbar, text="Editar", command=self._edit_remuneracao).pack(side="left", padx=7)
        ttk.Button(toolbar, text="Alternar C / E", command=self._toggle_remuneracao).pack(side="left")
        ttk.Button(toolbar, text="Marcar revisada", command=self._mark_remuneracao_reviewed).pack(side="left", padx=7)
        ttk.Button(toolbar, text="Reabrir revisão", command=self._reopen_remuneracao_review).pack(side="left", padx=7)
        ttk.Button(toolbar, text="Simular complemento até 20%", command=self._simulate_contribution_completion).pack(side="left")
        bulkbar = tk.Frame(page, bg=BG)
        bulkbar.pack(fill="x", pady=(0, 8))
        ttk.Button(
            bulkbar, text="Marcar seleção revisada",
            command=lambda: self._bulk_set_remuneracao_review_status("REVISADO"),
        ).pack(side="left")
        ttk.Button(
            bulkbar, text="Reabrir revisão da seleção",
            command=lambda: self._bulk_set_remuneracao_review_status("PENDENTE_CONFERENCIA"),
        ).pack(side="left", padx=7)
        ttk.Button(bulkbar, text="Selecionar visíveis", command=self._select_visible_remuneracoes).pack(side="left")
        ttk.Button(bulkbar, text="Limpar seleção", command=self._clear_remuneracao_selection).pack(side="left", padx=7)
        self.rem_selection_summary = tk.Label(
            bulkbar, text="0 competência(s) selecionada(s)", bg=BG, fg=MUTED,
            font=("Segoe UI", 8),
        )
        self.rem_selection_summary.pack(side="left", padx=12)
        filterbar = tk.Frame(page, bg=BG)
        filterbar.pack(fill="x", pady=(0, 8))
        if not hasattr(self, "rem_filter_var"):
            self.rem_filter_var = tk.StringVar(master=self.root, value="Todas")
        tk.Label(filterbar, text="Mostrar:", bg=BG, fg=TEXT, font=("Segoe UI", 9, "bold")).pack(side="left", padx=(0, 7))
        self.rem_filter_combo = ttk.Combobox(
            filterbar, textvariable=self.rem_filter_var, values=REMUNERATION_FILTERS,
            state="readonly", width=28,
        )
        self.rem_filter_combo.pack(side="left")
        self.rem_filter_combo.bind("<<ComboboxSelected>>", lambda _event: self._refresh_remuneracoes())
        self.rem_filter_summary = tk.Label(filterbar, text="", bg=BG, fg=MUTED, font=("Segoe UI", 8))
        self.rem_filter_summary.pack(side="left", padx=12)
        self.rem_tree = self._tree(page, [
            ("id", "ID", 45), ("competencia", "Competência", 95), ("vinculo", "Vínculo associado", 175),
            ("pagamento", "Data Pgto.", 100), ("contribuicao", "Contribuição", 115), ("aliquota", "Alíquota", 70),
            ("categoria", "Categoria", 125), ("salario", "Salário de contribuição", 145),
            ("indicadores", "Indicadores", 120), ("tipo", "Tipo", 105), ("ce", "C/E", 45), ("status", "Validação", 125),
        ], height=16)
        self.rem_tree.configure(selectmode="extended")
        self.rem_tree.bind("<<TreeviewSelect>>", self._update_remuneracao_selection_summary)
        self.rem_tree.tag_configure("pending", background="#FFF7E6")
        self.rem_tree.tag_configure("included", background="#EAF7F0")
        self._refresh_remuneracoes()

    def _refresh_remuneracoes(self) -> None:
        if not hasattr(self, "rem_tree"):
            return
        tree = self.rem_tree
        tree.delete(*tree.get_children())
        if not self.selected_client_id:
            return
        filter_name = self.rem_filter_var.get() if hasattr(self, "rem_filter_var") else "Todas"
        filter_clause = remuneration_filter_clause(filter_name)
        with self.db.connection() as conn:
            rows = conn.execute(
                f"""SELECT r.*, v.empregador AS associado_empregador, v.categoria AS associado_categoria
                    FROM remuneracoes r
                    LEFT JOIN vinculos v ON v.id=r.vinculo_id AND v.cliente_id=r.cliente_id
                    WHERE r.cliente_id=?{filter_clause} ORDER BY r.competencia, r.id""",
                (self.selected_client_id,),
            ).fetchall()
            totals = conn.execute(
                """SELECT
                       COUNT(*) AS total,
                       COALESCE(SUM(CASE WHEN COALESCE(status_validacao, 'PENDENTE')='REVISADO'
                                            AND COALESCE(salario_contribuicao_ausente, 0)=0
                                         THEN 1 ELSE 0 END), 0) AS revisadas,
                       COALESCE(SUM(CASE WHEN COALESCE(status_validacao, 'PENDENTE')<>'REVISADO'
                                            OR COALESCE(salario_contribuicao_ausente, 0)=1
                                         THEN 1 ELSE 0 END), 0) AS pendentes,
                       COALESCE(SUM(CASE WHEN COALESCE(salario_contribuicao_ausente, 0)=1
                                         THEN 1 ELSE 0 END), 0) AS sem_salario,
                       COALESCE(SUM(CASE WHEN vinculo_id IS NULL THEN 1 ELSE 0 END), 0) AS sem_vinculo,
                       COALESCE(SUM(CASE WHEN valor_contribuicao_centavos IS NOT NULL THEN 1 ELSE 0 END), 0) AS com_contribuicao,
                       COALESCE(SUM(CASE WHEN data_pagamento IS NOT NULL AND TRIM(data_pagamento)<>'' THEN 1 ELSE 0 END), 0) AS com_data_pagamento,
                       COALESCE(SUM(CASE WHEN indicador_cnis IS NOT NULL AND TRIM(indicador_cnis)<>'' THEN 1 ELSE 0 END), 0) AS com_indicador
                   FROM remuneracoes WHERE cliente_id=?""",
                (self.selected_client_id,),
            ).fetchone()
        if hasattr(self, "rem_filter_summary"):
            self.rem_filter_summary.config(
                text=(
                    f"{len(rows)} exibida(s) de {totals['total']} | "
                    f"{totals['revisadas']} revisadas | {totals['pendentes']} pendentes | "
                    f"{totals['sem_salario']} sem salário | {totals['sem_vinculo']} sem vínculo | "
                    f"{totals['com_contribuicao']} com valor pago | {totals['com_data_pagamento']} com data Pgto. | "
                    f"{totals['com_indicador']} com indicador"
                )
            )
        for row in rows:
            if row["vinculo_id"] is None:
                linked_label = "Não associado"
            elif row["associado_empregador"] or row["associado_categoria"]:
                linked_name = row["associado_empregador"] or row["associado_categoria"]
                linked_label = f"#{row['vinculo_id']} — {linked_name}"
            else:
                linked_label = f"Vínculo #{row['vinculo_id']} não localizado"
            keep = not bool(row["descartar"])
            salary_missing = bool(row["salario_contribuicao_ausente"])
            status_label = remuneration_validation_label(row["status_validacao"], salary_missing)
            is_fully_reviewed = row["status_validacao"] == "REVISADO" and not salary_missing
            row_tag = "included" if keep and is_fully_reviewed else "pending"
            tree.insert("", "end", iid=str(row["id"]), values=(
                row["id"], row["competencia"], linked_label, formatar_data_br(row["data_pagamento"]),
                (
                    "—" if row.get("valor_contribuicao_centavos") is None
                    else _texto_centavos_seguro(row.get("valor_contribuicao_centavos"))
                ),
                _texto_bps_seguro(row.get("aliquota_bps")),
                row["categoria_contribuicao"] or "—",
                "—" if salary_missing else _texto_centavos_seguro(row.get("valor_centavos")),
                row["indicador_cnis"] or "—", row["tipo_lancamento"], "C" if keep else "E", status_label,
            ), tags=(row_tag,))

    def _selected_remuneracao_ids(self) -> list[int]:
        if not hasattr(self, "rem_tree"):
            return []
        selected: list[int] = []
        for item in self.rem_tree.selection():
            try:
                value = int(item)
            except (TypeError, ValueError):
                continue
            if value > 0 and value not in selected:
                selected.append(value)
        return selected

    def _update_remuneracao_selection_summary(self, _event: Any = None) -> None:
        if hasattr(self, "rem_selection_summary"):
            count = len(self._selected_remuneracao_ids())
            self.rem_selection_summary.config(
                text=f"{count} competência(s) selecionada(s)"
            )

    def _select_visible_remuneracoes(self) -> None:
        if not hasattr(self, "rem_tree"):
            return
        visible = self.rem_tree.get_children("")
        if visible:
            self.rem_tree.selection_set(*visible)
        self._update_remuneracao_selection_summary()

    def _clear_remuneracao_selection(self) -> None:
        if not hasattr(self, "rem_tree"):
            return
        selected = self.rem_tree.selection()
        if selected:
            self.rem_tree.selection_remove(*selected)
        self._update_remuneracao_selection_summary()

    def _bulk_set_remuneracao_review_status(self, target_status: str) -> None:
        ids = self._selected_remuneracao_ids()
        if not ids:
            messagebox.showinfo(
                "Selecione as competências",
                "Use Ctrl ou Shift para selecionar várias competências, ou clique em Selecionar visíveis.",
                parent=self.root,
            )
            return
        if target_status == "REVISADO":
            action = "marcar como revisadas"
            detail = (
                "Competências sem salário de contribuição legível não serão marcadas como revisadas "
                "e continuarão pendentes."
            )
        elif target_status == "PENDENTE_CONFERENCIA":
            action = "reabrir para conferência"
            detail = "Os dados de salário, vínculo e indicadores serão preservados."
        else:
            messagebox.showerror("Operação inválida", "Situação de revisão não permitida.", parent=self.root)
            return
        if not messagebox.askyesno(
            "Confirmar revisão em lote",
            f"Deseja {action} {len(ids)} competência(s)?\n\n{detail}\n\n"
            "Cada alteração será registrada no histórico de auditoria.",
            parent=self.root,
        ):
            return
        try:
            result = self.db.update_remuneration_review_status(
                int(self.selected_client_id), ids, target_status,
            )
        except (ValueError, LookupError, sqlite3.Error) as exc:
            messagebox.showerror("Revisão em lote não aplicada", str(exc), parent=self.root)
            return
        self._refresh_remuneracoes()
        summary = (
            f"Alteradas: {result['atualizadas']}\n"
            f"Sem alteração: {result['sem_alteracao']}\n"
            f"Não marcadas por salário ausente: {result['ignoradas_salario_ausente']}"
        )
        messagebox.showinfo("Revisão em lote concluída", summary, parent=self.root)

    def _selected_remuneracao(self) -> Optional[dict[str, Any]]:
        if not hasattr(self, "rem_tree"):
            return None
        record_id = self._tree_selected_id(self.rem_tree)
        if record_id is None:
            return None
        with self.db.connection() as conn:
            row = conn.execute("SELECT * FROM remuneracoes WHERE id=? AND cliente_id=?", (record_id, self.selected_client_id)).fetchone()
        return dict(row) if row else None

    def _remuneracao_dialog(self, initial: Optional[dict[str, Any]] = None) -> Optional[dict[str, Any]]:
        if not self.selected_client_id:
            return None
        client_id = int(self.selected_client_id)
        with self.db.connection() as conn:
            link_rows = conn.execute(
                """SELECT id, empregador, categoria, data_inicio, data_fim
                   FROM vinculos WHERE cliente_id=? ORDER BY data_inicio, id""",
                (client_id,),
            ).fetchall()
        options, option_to_id, selected_option = build_vinculo_association_options(
            [dict(row) for row in link_rows],
            (initial or {}).get("vinculo_id"),
        )
        fields = [
            {"key": "competencia", "label": "Competência", "hint": "Formato AAAA-MM."},
            {"key": "vinculo_opcao", "label": "Vínculo associado", "type": "combo", "values": options,
             "hint": "Associe manualmente somente após conferir a origem desta competência."},
            {"key": "data_pagamento", "label": "Data de pagamento", "hint": "Formato brasileiro DD/MM/AAAA, se disponível."},
            {"key": "valor_contribuicao", "label": "Valor da contribuição", "hint": "Ex.: 165,00"},
            {"key": "aliquota_percentual", "label": "Alíquota (%)", "hint": "Ex.: 5, 11 ou 20. A alíquota válida depende da categoria e da competência."},
            {"key": "categoria_contribuicao", "label": "Categoria do recolhimento", "type": "combo", "values": ["", "CONTRIBUINTE_INDIVIDUAL", "CONTRIBUINTE_INDIVIDUAL_PRESTADOR_EMPRESA", "CONTRIBUINTE_INDIVIDUAL_PRESTADOR_COOPERATIVA", "FACULTATIVO", "MEI", "EMPREGADO", "DOMESTICO", "AVULSO", "SEGURADO_ESPECIAL", "SEGURADO_ESPECIAL_FACULTATIVO", "NAO_IDENTIFICADA"]},
            {"key": "carencia_confirmada", "label": "Confirmar uso desta contribuição na carência", "type": "check", "check_text": "Conferi a tempestividade do primeiro recolhimento e a regularidade aplicável (art. 27, II, Lei 8.213/91)", "hint": "Validação separada da revisão do valor. Necessária para CI/facultativo e segurado especial que recolhe facultativamente. Marque somente após conferir datas de pagamento, primeira contribuição sem atraso e regularidade das competências."},
            {"key": "plano_contribuicao", "label": "Plano/categoria de contribuição", "type": "combo", "values": ["", "NORMAL_20", "SIMPLIFICADO_11", "BAIXA_RENDA_5", "CONTRIBUINTE_INDIVIDUAL_PRESTADOR_EMPRESA", "CONTRIBUINTE_INDIVIDUAL_PRESTADOR_COOPERATIVA", "OUTRO_OU_NAO_IDENTIFICADO"]},
            {"key": "salario_contribuicao", "label": "Salário de contribuição", "hint": "Ex.: 1.500,00"},
            {"key": "indicador_cnis", "label": "Indicadores CNIS"},
            {"key": "tipo_lancamento", "label": "Tipo de lançamento", "type": "combo", "values": ["REMUNERACAO", "CONTRIBUICAO"]},
            {"key": "descartar", "label": "Descartar na simulação", "type": "check", "check_text": "E — excluir da simulação"},
            {"key": "observacoes", "label": "Observações", "type": "text"},
        ]
        form_initial = dict(initial or {"tipo_lancamento": "REMUNERACAO"})
        form_initial["carencia_confirmada"] = bool(form_initial.get("carencia_confirmada"))
        if form_initial.get("data_pagamento"):
            form_initial["data_pagamento"] = formatar_data_br(form_initial["data_pagamento"], "")
        form_initial["vinculo_opcao"] = selected_option
        dialog = FormDialog(self.root, "Editar competência" if initial else "Adicionar competência", fields, form_initial)
        self.root.wait_window(dialog)
        if not dialog.result:
            return None
        selected_label = str(dialog.result.pop("vinculo_opcao", SEM_VINCULO_ASSOCIADO))
        if selected_label not in option_to_id:
            messagebox.showerror("Associação inválida", "Selecione um vínculo da lista ou deixe a competência sem associação.", parent=self.root)
            return None
        try:
            dialog.result["vinculo_id"] = self.db.validate_client_vinculo(client_id, option_to_id[selected_label])
        except ValueError as exc:
            messagebox.showerror("Associação inválida", str(exc), parent=self.root)
            return None
        return dialog.result

    def _add_remuneracao(self) -> None:
        if not self._require_client():
            return
        data = self._remuneracao_dialog()
        if not data:
            return
        try:
            comp = month_or_raise(str(data.get("competencia", "")))
            payment = iso_date_or_none(str(data.get("data_pagamento", "")), "data de pagamento")
            salary_raw = str(data.get("salario_contribuicao", "")).strip()
            if not salary_raw:
                raise ValueError("Informe o salário de contribuição. Para registro sem esse dado, importe o CNIS e deixe a revisão pendente.")
            salary = Database.money_to_cents(salary_raw)
            contribution_raw = str(data.get("valor_contribuicao", "")).strip()
            contribution = Database.money_to_cents(contribution_raw) if contribution_raw else None
            aliquota_bps = percentage_to_basis_points(str(data.get("aliquota_percentual", "")))
            now = Database._now()
            vinculo_id = self.db.validate_client_vinculo(self.selected_client_id, data.get("vinculo_id"))
            with self.db.connection() as conn:
                cursor = conn.execute(
                    """INSERT INTO remuneracoes
                       (cliente_id, vinculo_id, competencia, valor_centavos, indicador_cnis, origem,
                        status_validacao, descartar, salario_contribuicao_ausente, observacoes,
                        criado_em, atualizado_em, data_pagamento, valor_contribuicao_centavos, tipo_lancamento,
                        aliquota_bps, categoria_contribuicao, plano_contribuicao, carencia_confirmada)
                       VALUES (?, ?, ?, ?, ?, 'MANUAL', 'PENDENTE_CONFERENCIA', ?, 0, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                    (self.selected_client_id, vinculo_id, comp, salary, str(data.get("indicador_cnis", "")).strip() or None,
                     int(bool(data.get("descartar"))), str(data.get("observacoes", "")).strip() or None,
                     now, now, payment, contribution, str(data.get("tipo_lancamento", "REMUNERACAO")),
                     aliquota_bps, str(data.get("categoria_contribuicao", "")).strip() or None,
                     str(data.get("plano_contribuicao", "")).strip() or None,
                     int(bool(data.get("carencia_confirmada")))),
                )
                record_id = int(cursor.lastrowid)
                after = conn.execute("SELECT * FROM remuneracoes WHERE id=?", (record_id,)).fetchone()
                conn.execute(
                    """INSERT INTO historico_alteracoes (tabela, registro_id, acao, antes_json, depois_json, alterado_em, usuario)
                       VALUES ('remuneracoes', ?, 'INSERCAO_MANUAL', NULL, ?, ?, 'USUARIO_INTERFACE')""",
                    (record_id, json.dumps(dict(after), ensure_ascii=False), now),
                )
            self._refresh_remuneracoes()
        except (ValueError, sqlite3.Error) as exc:
            messagebox.showerror("Competência não salva", str(exc), parent=self.root)

    def _edit_remuneracao(
        self,
        row_override: Optional[dict[str, Any]] = None,
        *,
        refresh: bool = True,
    ) -> bool:
        row = row_override or self._selected_remuneracao()
        if not row:
            return False
        initial = dict(row)
        initial["valor_contribuicao"] = (
            "" if row.get("valor_contribuicao_centavos") is None
            else _centavos_para_editor(row.get("valor_contribuicao_centavos"))
        )
        initial["aliquota_percentual"] = _inteiro_ui_para_editor(row.get("aliquota_bps"))
        initial["salario_contribuicao"] = (
            "" if row.get("salario_contribuicao_ausente")
            else _centavos_para_editor(row.get("valor_centavos"))
        )
        initial["descartar"] = bool(row["descartar"])
        dialog = self._remuneracao_dialog(initial)
        if not dialog:
            return False
        data = dialog
        try:
            comp = month_or_raise(str(data.get("competencia", "")))
            payment = iso_date_or_none(str(data.get("data_pagamento", "")), "data de pagamento")
            salary_raw = str(data.get("salario_contribuicao", "")).strip()
            salary_missing = not bool(salary_raw)
            salary = Database.money_to_cents(salary_raw) if salary_raw else 0
            contribution_raw = str(data.get("valor_contribuicao", "")).strip()
            contribution = Database.money_to_cents(contribution_raw) if contribution_raw else None
            aliquota_bps = percentage_to_basis_points(str(data.get("aliquota_percentual", "")))
            update = {
                "competencia": comp,
                "vinculo_id": self.db.validate_client_vinculo(self.selected_client_id, data.get("vinculo_id")),
                "data_pagamento": payment,
                "valor_centavos": salary,
                "salario_contribuicao_ausente": int(salary_missing),
                "valor_contribuicao_centavos": contribution,
                "aliquota_bps": aliquota_bps,
                "categoria_contribuicao": str(data.get("categoria_contribuicao", "")).strip() or None,
                "carencia_confirmada": int(bool(data.get("carencia_confirmada"))),
                "plano_contribuicao": str(data.get("plano_contribuicao", "")).strip() or None,
                "indicador_cnis": str(data.get("indicador_cnis", "")).strip() or None,
                "tipo_lancamento": str(data.get("tipo_lancamento", "REMUNERACAO")),
                "descartar": int(bool(data.get("descartar"))),
                "observacoes": str(data.get("observacoes", "")).strip() or None,
                "status_validacao": "REVISADO",
                "atualizado_em": Database._now(),
            }
            self._update_audited("remuneracoes", int(row["id"]), update)
            if refresh:
                self._refresh_remuneracoes()
            return True
        except (ValueError, sqlite3.Error) as exc:
            messagebox.showerror("Competência não atualizada", str(exc), parent=self.root)
            return False

    def _toggle_remuneracao(self) -> None:
        row = self._selected_remuneracao()
        if not row:
            return
        update = {"descartar": 0 if row["descartar"] else 1, "atualizado_em": Database._now()}
        self._update_audited("remuneracoes", int(row["id"]), update)
        self._refresh_remuneracoes()

    def _mark_remuneracao_reviewed(self) -> None:
        row = self._selected_remuneracao()
        if not row:
            return
        try:
            result = self.db.update_remuneration_review_status(
                int(self.selected_client_id), [int(row["id"])], "REVISADO",
            )
        except (ValueError, LookupError, sqlite3.Error) as exc:
            messagebox.showerror("Revisão não aplicada", str(exc), parent=self.root)
            return
        self._refresh_remuneracoes()
        if result["ignoradas_salario_ausente"]:
            messagebox.showwarning(
                "Salário ausente",
                "A competência continua pendente porque não há salário de contribuição legível. "
                "Edite os dados somente após conferir o documento original.",
                parent=self.root,
            )
        elif result["sem_alteracao"]:
            messagebox.showinfo("Competência já revisada", "Esta competência já estava marcada como revisada.", parent=self.root)

    def _reopen_remuneracao_review(self) -> None:
        row = self._selected_remuneracao()
        if not row:
            return
        try:
            result = self.db.update_remuneration_review_status(
                int(self.selected_client_id), [int(row["id"])], "PENDENTE_CONFERENCIA",
            )
        except (ValueError, LookupError, sqlite3.Error) as exc:
            messagebox.showerror("Reabertura não aplicada", str(exc), parent=self.root)
            return
        self._refresh_remuneracoes()
        if result["sem_alteracao"]:
            messagebox.showinfo("Revisão já pendente", "Esta competência já estava pendente de conferência.", parent=self.root)

    def _simulate_contribution_completion(self) -> None:
        row = self._selected_remuneracao()
        if not row:
            messagebox.showinfo("Selecione uma competência", "Escolha uma competência para simular o complemento.", parent=self.root)
            return
        if row.get("descartar"):
            messagebox.showwarning("Competência excluída", "Esta competência está marcada E. Reative-a ou selecione outra antes de simular.", parent=self.root)
            return
        rate = row.get("aliquota_bps")
        category = (row.get("categoria_contribuicao") or "").upper()
        plan = (row.get("plano_contribuicao") or "").upper()
        if rate is None:
            messagebox.showwarning("Alíquota ausente", "Informe e confira a alíquota original antes de simular.", parent=self.root)
            return
        rate_bps = _ui_centavos_inteiros_nao_negativos(rate)
        if rate_bps is None or rate_bps <= 0:
            messagebox.showwarning("Alíquota inválida", "A alíquota cadastrada está inválida. Corrija-a antes de simular.", parent=self.root)
            return
        if category not in {"CONTRIBUINTE_INDIVIDUAL", "FACULTATIVO", "MEI", "SEGURADO_ESPECIAL"}:
            messagebox.showwarning(
                "Categoria exige análise",
                "A simulação de complemento para 20% está restrita nesta tela a categorias individuais/facultativas. "
                "Para empregado, doméstico ou avulso, a contribuição e as alíquotas seguem outra sistemática.",
                parent=self.root,
            )
            return
        if plan not in {"SIMPLIFICADO_11", "BAIXA_RENDA_5"}:
            messagebox.showwarning(
                "Plano não identificado",
                "Selecione o plano simplificado de 11% ou baixa renda/MEI de 5% após conferir os documentos e a competência.",
                parent=self.root,
            )
            return
        expected_rate = 1100 if plan == "SIMPLIFICADO_11" else 500
        if rate_bps != expected_rate:
            messagebox.showwarning(
                "Alíquota e plano divergentes",
                "A alíquota informada não corresponde ao plano selecionado. Corrija os dados antes de simular.",
                parent=self.root,
            )
            return
        salary_cents = _ui_centavos_inteiros_nao_negativos(row.get("valor_centavos"))
        if salary_cents is None:
            messagebox.showwarning(
                "Base inválida",
                "O valor armazenado não é um número inteiro válido em centavos. Corrija a remuneração antes de simular qualquer complementação.",
                parent=self.root,
            )
            return
        if row.get("salario_contribuicao_ausente") or salary_cents <= 0:
            messagebox.showwarning("Base ausente", "Informe o salário de contribuição da competência antes de simular.", parent=self.root)
            return
        try:
            amount = estimate_completion_to_20(salary_cents, rate_bps)
        except ValueError as exc:
            messagebox.showerror("Simulação indisponível", str(exc), parent=self.root)
            return

        messagebox.showinfo(
            "Complemento nominal estimado para 20%",
            f"Competência: {row['competencia']}\n"
            f"Salário de contribuição informado: {money(salary_cents)}\n"
            f"Alíquota original cadastrada: {Decimal(rate_bps) / Decimal(100):.2f}%\n"
            f"Complemento aritmético estimado: {money(amount)}\n\n"
            "ATENÇÃO: este valor é apenas a diferença nominal entre a alíquota cadastrada e 20% sobre a base informada. "
            "Não inclui juros, multa, atualização, vencimento ou eventuais regras específicas da competência. "
            "Também não confirma que o segurado tinha direito ao plano ou à complementação. "
            "Confira categoria, código de pagamento, legislação da época e cálculo oficial antes de orientar recolhimento.",
            parent=self.root,
        )

    def show_documentos(self) -> None:
        page = self._begin_view("documentos", "Documentos importados")
        tk.Label(page, text="Documentos CNIS", bg=BG, fg=TEXT, font=("Segoe UI", 15, "bold")).pack(anchor="w")
        tk.Label(page, text="O arquivo original, seu hash e os dados extraídos são preservados para conferência.", bg=BG, fg=MUTED, font=("Segoe UI", 9)).pack(anchor="w", pady=(4, 12))
        toolbar = tk.Frame(page, bg=BG)
        toolbar.pack(fill="x", pady=(0, 10))
        ttk.Button(toolbar, text="Importar outro PDF CNIS", command=self._import_cnis).pack(side="left")
        ttk.Button(toolbar, text="Ver detalhes da leitura", command=self._show_document_details).pack(side="left", padx=7)
        ttk.Button(toolbar, text="Abrir PDF original", command=self._open_selected_document).pack(side="left", padx=7)
        self.doc_tree = self._tree(page, [("id", "ID", 55), ("arquivo", "Arquivo", 300), ("importado", "Importado em", 160), ("status", "Status", 180), ("mensagem", "Mensagem", 400)], height=16)
        self._refresh_documents()

    def _refresh_documents(self) -> None:
        if not hasattr(self, "doc_tree"):
            return
        self.doc_tree.delete(*self.doc_tree.get_children())
        if not self.selected_client_id:
            return
        with self.db.connection() as conn:
            rows = conn.execute("SELECT * FROM documentos_cnis WHERE cliente_id=? ORDER BY id DESC", (self.selected_client_id,)).fetchall()
        for row in rows:
            self.doc_tree.insert("", "end", iid=str(row["id"]), values=(row["id"], row["nome_arquivo"], row["importado_em"], row["status_leitura"], row["mensagem_leitura"] or "—"))

    def _open_selected_document(self) -> None:
        if not hasattr(self, "doc_tree"):
            return
        doc_id = self._tree_selected_id(self.doc_tree)
        if doc_id is None:
            messagebox.showinfo("Selecione um documento", "Selecione um PDF CNIS na lista.", parent=self.root)
            return
        with self.db.connection() as conn:
            row = conn.execute(
                "SELECT caminho_arquivo, nome_arquivo FROM documentos_cnis WHERE id=? AND cliente_id=?",
                (doc_id, self.selected_client_id),
            ).fetchone()
        if not row:
            messagebox.showerror("Documento não encontrado", "O registro do documento não está disponível.", parent=self.root)
            return
        path = Path(row["caminho_arquivo"] or "")
        if not path.is_file():
            messagebox.showwarning(
                "Arquivo ausente",
                f"O PDF armazenado não foi encontrado:\n{path}\n\nUse o backup ou importe novamente o documento.",
                parent=self.root,
            )
            return
        try:
            if sys.platform == "win32":
                os.startfile(str(path))  # type: ignore[attr-defined]
            elif sys.platform == "darwin":
                subprocess.Popen(["open", str(path)])
            else:
                subprocess.Popen(["xdg-open", str(path)])
        except (OSError, subprocess.SubprocessError) as exc:
            messagebox.showerror("Não foi possível abrir o PDF", str(exc), parent=self.root)

    def _show_document_details(self) -> None:
        if not hasattr(self, "doc_tree"):
            return
        doc_id = self._tree_selected_id(self.doc_tree)
        if doc_id is None:
            return
        with self.db.connection() as conn:
            row = conn.execute("SELECT * FROM documentos_cnis WHERE id=? AND cliente_id=?", (doc_id, self.selected_client_id)).fetchone()
        if not row:
            return
        data = json.loads(row["dados_extraidos_json"] or "{}")
        insured = data.get("segurado", {})
        ocr_pages = data.get("paginas_ocr", []) or []
        ocr_rejected = data.get("linhas_ocr_rejeitadas", []) or []
        ocr_requested_pages = data.get("paginas_ocr_solicitadas", []) or []
        inconsistencies = data.get("inconsistencias", []) or []
        validation_summary = cnis_validation_findings_text(inconsistencies)
        ocr_summary = cnis_ocr_status_label(
            ocr_pages, data.get("avisos", []), ocr_requested_pages
        )
        if ocr_pages:
            ocr_summary += f"\nLinhas abaixo de 90% de confiança técnica: {len(ocr_rejected)}"
            if ocr_rejected:
                rejected_details = [
                    f"  Página {item.get('pagina', '?')}: {item.get('texto', '')} "
                    f"(confiança {float(item.get('confianca', 0)):.0%})"
                    for item in ocr_rejected[:80]
                ]
                ocr_summary += "\n" + "\n".join(rejected_details)
                if len(ocr_rejected) > 80:
                    ocr_summary += f"\n  ... e mais {len(ocr_rejected) - 80} linha(s)"
        text = (
            f"Arquivo: {row['nome_arquivo']}\nCaminho: {row['caminho_arquivo']}\nSHA-256: {row['sha256']}\n"
            f"Importado em: {row['importado_em']}\nPáginas: {data.get('paginas', '—')}\n"
            f"Tipos de extrato: {', '.join(data.get('tipo_extrato', []))}\n"
            f"{ocr_summary}\n\n"
            f"Segurado identificado: {insured.get('nome') or 'não identificado'}\n"
            f"CPF: {insured.get('cpf') or 'não identificado'}\nNIT: {insured.get('nit') or 'não identificado'}\n\n"
            f"Vínculos extraídos: {len(data.get('vinculos', []))}\nRemunerações extraídas: {len(data.get('remuneracoes', []))}\n"
            f"Alertas adicionais de consistência: {len(inconsistencies)}\n{validation_summary}\n\n"
            "Avisos:\n• " + "\n• ".join(data.get("avisos", []))
        )
        win = tk.Toplevel(self.root)
        win.title("Detalhes da importação CNIS")
        win.geometry("760x580")
        txt = tk.Text(win, wrap="word", font=("Consolas", 9), padx=14, pady=14)
        txt.pack(fill="both", expand=True)
        txt.insert("1.0", text)
        txt.configure(state="disabled")

    def show_regras(self) -> None:
        page = self._begin_view("regras", "Bases e regras")
        tk.Label(page, text="Bases de referência registradas", bg=BG, fg=TEXT, font=("Segoe UI", 15, "bold")).pack(anchor="w")
        tk.Label(page, text="Cada conjunto exibe sua cobertura real. Amostras incompletas não podem fundamentar cálculo integral.", bg=BG, fg=MUTED, font=("Segoe UI", 9)).pack(anchor="w", pady=(4, 12))
        rows = self.db.reference_data_status()
        frame = tk.Frame(page, bg=PANEL, highlightbackground=BORDER, highlightthickness=1)
        frame.pack(fill="both", expand=True)
        tree = ttk.Treeview(frame, columns=("tipo", "versao", "inicio", "fim", "status", "completo", "fonte"), show="headings", height=12)
        for key, title, width in [("tipo", "Tipo", 150), ("versao", "Versão", 150), ("inicio", "Início", 90), ("fim", "Fim", 90), ("status", "Status", 220), ("completo", "Completa?", 85), ("fonte", "Fonte registrada", 350)]:
            tree.heading(key, text=title); tree.column(key, width=width, anchor="w")
        tree.pack(fill="both", expand=True, padx=8, pady=8)
        self.reference_sources = {}
        for idx, row in enumerate(rows):
            iid = str(idx)
            self.reference_sources[iid] = row.get("fonte_url")
            tree.insert("", "end", iid=iid, values=(row["tipo"], row["versao"], row["periodo_inicio"] or "—", row["periodo_fim"] or "—", row["status"], "Sim" if row["completo"] else "Não", row.get("fonte_titulo") or "—"))
        source_bar = tk.Frame(page, bg=BG)
        source_bar.pack(fill="x", pady=(8, 0))
        ttk.Button(source_bar, text="Abrir fonte oficial selecionada", command=lambda: self._open_reference_source(tree)).pack(side="left")
        ttk.Button(source_bar, text="Importar tabela oficial CSV", command=self._import_reference_table_csv).pack(side="left", padx=(8, 0))
        ttk.Button(source_bar, text="Baixar tábua IBGE 2025 (oficial)", command=self._download_ibge_mortality_table).pack(side="left", padx=(8, 0))
        ttk.Button(source_bar, text="Importar tábua IBGE 2025 (XLSX)", command=self._import_ibge_mortality_table_xlsx).pack(side="left", padx=(8, 0))
        ttk.Button(source_bar, text="Atualizar séries oficiais (ZIP)", command=self._import_official_package).pack(side="left", padx=(8, 0))
        ttk.Button(source_bar, text="Baixar e atualizar bases oficiais", command=self._download_and_apply_official_bases).pack(side="left", padx=(8, 0))
        ttk.Button(source_bar, text="Atualizar fatores oficiais MPS", command=self._update_mps_factors).pack(side="left", padx=(8, 0))
        ttk.Button(source_bar, text="Catálogo jurídico", command=self._show_legal_catalog).pack(side="left", padx=(8, 0))
        tree.bind("<Double-1>", lambda _event: self._open_reference_source(tree))
        warning = tk.Frame(page, bg="#FFF7E6", highlightbackground="#F0D69B", highlightthickness=1, padx=16, pady=14)
        warning.pack(fill="x", pady=(14, 0))
        tk.Label(warning, text="ATENÇÃO — COBERTURA E HOMOLOGAÇÃO", bg="#FFF7E6", fg="#7A5612", font=("Segoe UI", 9, "bold")).pack(anchor="w")
        tk.Label(
            warning,
            text=("O banco contém teto RGPS mensal de 07/1994 a 12/2026 e salário mínimo mensal de 11/2019 a 12/2026, com vigências intranuais preservadas. "
                  "O pacote oficial ZIP permite atualizar INPC, salário mínimo e teto, mantendo a cobertura declarada de cada conjunto. Ainda faltam fatores oficiais "
                  "mensais de atualização dos salários por mês da DIB, tábua integral de mortalidade e homologação dos módulos de cálculo. Por isso, RMI e fator previdenciário "
                  "continuam bloqueados como resultado definitivo."),
            bg="#FFF7E6", fg="#7A5612", font=("Segoe UI", 9), wraplength=980, justify="left",
        ).pack(anchor="w", pady=(6, 0))

    def _download_and_apply_official_bases(self) -> None:
        """Consulta as fontes oficiais, monta o ZIP e importa com backup sem expor dados de clientes."""
        approved = messagebox.askyesno(
            "Baixar bases oficiais",
            "O aplicativo consultará o IBGE/SIDRA e o Banco Central para atualizar INPC e salário mínimo, "
            "além de montar a série histórica do teto RGPS com as fontes oficiais cadastradas.\n\n"
            "Somente dados públicos serão baixados. Nenhum CPF, CNIS, banco de clientes ou documento será enviado. "
            "É necessária conexão com a internet. Antes de aplicar as novas tabelas, será criado um backup local.\n\n"
            "Deseja continuar?",
            parent=self.root,
        )
        if not approved:
            return

        progress = tk.Toplevel(self.root)
        progress.title("Atualização das bases oficiais")
        progress.geometry("520x170")
        progress.resizable(False, False)
        progress.transient(self.root)
        progress.configure(bg=BG)
        progress.protocol("WM_DELETE_WINDOW", lambda: None)
        tk.Label(
            progress,
            text="Consultando fontes oficiais e preparando a atualização…",
            bg=BG, fg=TEXT, font=("Segoe UI", 11, "bold"),
            wraplength=470, justify="center",
        ).pack(fill="x", padx=22, pady=(28, 12))
        tk.Label(
            progress,
            text="IBGE/SIDRA • Banco Central/SGS • tabelas oficiais do teto RGPS\n"
                 "Os dados dos clientes permanecem somente neste computador.",
            bg=BG, fg=MUTED, font=("Segoe UI", 9),
            wraplength=470, justify="center",
        ).pack(fill="x", padx=22)
        progress.grab_set()

        payload: dict[str, Any] | None = None
        error: str | None = None

        def finish() -> None:
            try:
                progress.grab_release()
            except tk.TclError:
                pass
            try:
                if progress.winfo_exists():
                    progress.destroy()
            except tk.TclError:
                pass

            if error:
                messagebox.showerror(
                    "Atualização não concluída",
                    "Não foi possível baixar e aplicar as bases oficiais. "
                    "A base atual foi preservada.\n\n"
                    f"{error}",
                    parent=self.root,
                )
                return

            assert payload is not None
            result = payload["importacao"]
            generated = payload["geracao"]
            if not result.get("importacao_executada"):
                messagebox.showinfo(
                    "Bases já atualizadas",
                    "O pacote foi gerado e validado, mas seus conjuntos já estão aplicados. "
                    "Nenhuma alteração foi necessária.",
                    parent=self.root,
                )
                return

            self.show_regras()
            period_text = "\n".join(result.get("periodos", []))
            messagebox.showinfo(
                "Bases oficiais atualizadas",
                f"Conjuntos importados: {result['conjuntos_importados']}\n"
                f"Registros importados: {result['registros_importados']}\n\n"
                f"INPC: {generated['periodo_inicio']} a {generated['periodo_fim_inpc']} "
                f"({generated['registros_inpc']} competências)\n"
                f"Salário mínimo: {generated['periodo_inicio']} a {generated['periodo_fim_salario_minimo']} "
                f"({generated['registros_salario_minimo']} competências)\n"
                f"Teto RGPS: {generated['periodo_inicio']} a {generated['periodo_fim_teto']} "
                f"({generated['registros_teto']} competências)\n\n"
                f"Cobertura importada:\n{period_text}\n\n"
                f"Backup de segurança:\n{result.get('backup_seguranca') or 'Não foi necessário.'}\n\n"
                "A série INPC é estatística e não substitui os fatores mensais MPS. "
                "A atualização não libera RMI automaticamente.",
                parent=self.root,
            )

        def worker() -> None:
            nonlocal payload, error
            try:
                with tempfile.TemporaryDirectory(prefix="simprev_bases_") as temp_dir:
                    package_path = Path(temp_dir) / "BasesOficiais_SimuladorPrevidenciario.zip"
                    generated = build_official_update_package(package_path)
                    validation = validar_pacote_bases(package_path)
                    imported = importar_pacote_bases(
                        self.db, package_path, criar_backup_seguranca=True
                    )
                    payload = {
                        "geracao": generated,
                        "validacao": validation,
                        "importacao": imported,
                    }
            except Exception as exc:
                error = f"{type(exc).__name__}: {exc}"
            try:
                self.root.after(0, finish)
            except tk.TclError:
                pass

        threading.Thread(
            target=worker,
            name="simprev-update-official-datasets",
            daemon=True,
        ).start()

    def _import_official_package(self) -> None:
        """Valida e aplica, em lote, um pacote offline de séries oficiais."""
        path = filedialog.askopenfilename(
            parent=self.root,
            title="Selecionar pacote de séries oficiais",
            filetypes=[("Pacote de atualização ZIP", "*.zip"), ("Todos os arquivos", "*.*")],
        )
        if not path:
            return

        try:
            validation = validar_pacote_bases(path)
        except (PackageValidationError, OSError, ValueError) as exc:
            messagebox.showerror(
                "Pacote recusado",
                f"O pacote não passou pela validação. Nenhuma tabela foi alterada.\n\n{exc}",
                parent=self.root,
            )
            return

        manifest = validation["manifesto"]
        datasets = manifest.get("conjuntos", [])
        summary = "\n".join(
            f"• {item.get('tipo')}: {item.get('periodo_inicio')} a {item.get('periodo_fim')} "
            f"({item.get('registros')} registros)"
            for item in datasets
        )
        approved = messagebox.askyesno(
            "Confirmar atualização das bases oficiais",
            "O pacote passou pela validação de fontes HTTPS, estrutura e SHA-256.\n\n"
            f"Conjuntos: {validation['conjuntos']}\n"
            f"Registros declarados: {validation['registros_declarados']}\n\n"
            f"{summary}\n\n"
            "A importação será realizada primeiro em uma cópia temporária do banco. "
            "Antes de substituir a base local será criado um backup de segurança com banco e documentos CNIS. "
            "Os dados dos clientes não serão enviados à internet.\n\n"
            "Deseja aplicar este pacote?",
            icon="warning",
            parent=self.root,
        )
        if not approved:
            return

        try:
            result = importar_pacote_bases(self.db, path, criar_backup_seguranca=True)
        except Exception as exc:
            messagebox.showerror(
                "Atualização não aplicada",
                "A atualização foi interrompida. A rotina tenta preservar ou devolver o banco anterior.\n\n"
                f"{type(exc).__name__}: {exc}",
                parent=self.root,
            )
            return

        self.show_regras()
        if not result.get("importacao_executada"):
            messagebox.showinfo(
                "Bases já atualizadas",
                "Este pacote já está aplicado nesta base. Nenhuma alteração foi realizada.",
                parent=self.root,
            )
            return

        backup = result.get("backup_seguranca") or "Não foi necessário criar backup anterior."
        period_text = "\n".join(result.get("periodos", []))
        messagebox.showinfo(
            "Bases oficiais atualizadas",
            f"Conjuntos importados: {result['conjuntos_importados']}\n"
            f"Conjuntos já existentes: {result['conjuntos_ja_presentes']}\n"
            f"Registros importados: {result['registros_importados']}\n\n"
            f"Coberturas:\n{period_text}\n\n"
            f"Backup de segurança:\n{backup}\n\n"
            "A atualização não libera RMI automaticamente. Fatores MPS, tetos de cada período e "
            "homologação das fórmulas ainda precisam ser conferidos.",
            parent=self.root,
        )

    def _update_mps_factors(self) -> None:
        """Baixa a planilha mais recente do MPS e importa snapshot por mês da DER."""
        approved = messagebox.askyesno(
            "Atualizar fatores oficiais do MPS",
            "O aplicativo consultará somente o portal oficial do Ministério da Previdência "
            "e permitirá escolher o mês de referência da planilha de fatores do salário-de-benefício. "
            "Nenhum dado de cliente, CNIS ou documento será enviado.\n\n"
            "A atualização depende de conexão com a internet. Deseja continuar?",
            parent=self.root,
        )
        if not approved:
            return

        try:
            links = consultar_links_mps()
            if not links:
                raise ValueError("O portal oficial não disponibilizou planilhas mensais reconhecíveis.")
            available_months = sorted(links, reverse=True)
            dialog = FormDialog(
                self.root,
                "Escolher mês de referência dos fatores",
                [{
                    "key": "referencia",
                    "label": "Mês de início do benefício (DIB)",
                    "type": "combo",
                    "values": available_months,
                    "default": available_months[0],
                }],
            )
            self.root.wait_window(dialog)
            if not dialog.result:
                return
            reference = dialog.result["referencia"]
            url = links[reference]
            with self.db.connection() as conn:
                existing = int(conn.execute(
                    "SELECT COUNT(*) FROM fatores_correcao_salarios WHERE data_referencia=?",
                    (reference,),
                ).fetchone()[0])

            replace = False
            if existing:
                replace = messagebox.askyesno(
                    "Revisar fatores já cadastrados",
                    f"Já existem {existing} fatores para a referência {reference}. "
                    "Deseja substituir integralmente essa referência pela planilha oficial mais recente?",
                    icon="warning",
                    parent=self.root,
                )
                if not replace:
                    return

            backup_dir = self.db.db_path.parent / "backups"
            backup_dir.mkdir(parents=True, exist_ok=True)
            stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
            backup_path = backup_dir / f"pre_fatores_mps_{reference}_{stamp}.sqlite3"
            self.db.backup_database(backup_path)

            result = importar_fatores_mps(
                self.db,
                reference,
                url_fonte=url,
                substituir=replace,
            )
        except Exception as exc:
            messagebox.showerror(
                "Atualização dos fatores não concluída",
                f"Nenhuma atualização foi confirmada. Confira a conexão e a estrutura da planilha oficial.\n\n"
                f"{type(exc).__name__}: {exc}",
                parent=self.root,
            )
            return

        self.show_regras()
        messagebox.showinfo(
            "Fatores oficiais MPS importados",
            f"Referência da tabela: {result['data_referencia']}\n"
            f"Competências: {result['registros_importados']}\n"
            f"Período coberto: {result['periodo_inicio']} a {result['periodo_fim']}\n"
            f"SHA-256: {result['sha256']}\n\n"
            f"Backup anterior: {backup_path}\n\n"
            "A tabela importada vale para o mês de referência indicado. "
            "Outras DERs exigem a planilha do respectivo mês, e a RMI continua sujeita "
            "à conferência dos demais requisitos e fórmulas.",
            parent=self.root,
        )

    def _download_ibge_mortality_table(self) -> None:
        approved = messagebox.askyesno(
            "Baixar tábua oficial do IBGE",
            "O aplicativo fará o download da planilha 'ambos os sexos' diretamente "
            "do endereço HTTPS fixo do IBGE, verificará o destino, o formato XLSX e "
            "as 81 idades de 0 a 80. Nenhum dado de cliente será enviado. A importação "
            "não libera RMI automaticamente. Deseja continuar?",
            parent=self.root,
        )
        if not approved:
            return
        try:
            result = baixar_e_importar_tabua_ibge_rgps(self.db)
        except Exception as exc:
            messagebox.showerror(
                "Download/importação recusados",
                f"{type(exc).__name__}: {exc}",
                parent=self.root,
            )
            return
        messagebox.showinfo(
            "Tábua oficial importada",
            f"Fonte HTTPS oficial confirmada. Foram gravadas {result['registros_importados']} "
            f"idades da tábua IBGE {result['ano_tabu']}.\nSHA-256: {result['sha256']}\n\n"
            "A metodologia de idade no fator previdenciário e a homologação da modalidade "
            "ainda precisam ser concluídas; a RMI continua bloqueada.",
            parent=self.root,
        )
        self.navigate("regras")

    def _import_ibge_mortality_table_xlsx(self) -> None:
        path = filedialog.askopenfilename(
            parent=self.root,
            title="Selecionar tábua IBGE 2025 — ambos os sexos",
            filetypes=[("Planilha Excel", "*.xlsx"), ("Todos os arquivos", "*.*")],
        )
        if not path:
            return
        try:
            result = importar_tabua_mortalidade_rgps_xlsx(
                self.db, path, ano_tabu=2025, fonte_verificada=False
            )
        except Exception as exc:
            messagebox.showerror(
                "Importação recusada",
                f"{type(exc).__name__}: {exc}",
                parent=self.root,
            )
            return
        messagebox.showwarning(
            "Tábua importada — fonte pendente",
            f"Foram lidas {result['registros_importados']} idades e registrado o "
            f"SHA-256 {result['sha256']}.\n\n"
            "Como o arquivo foi escolhido manualmente, a origem não foi confirmada "
            "pelo aplicativo. Essa série fica pendente e NÃO pode ser usada no fator. "
            "Use a opção de download direto do IBGE para verificar a fonte.",
            parent=self.root,
        )
        self.navigate("regras")

    def _import_reference_table_csv(self) -> None:
        path = filedialog.askopenfilename(
            parent=self.root,
            title="Selecionar tabela oficial em CSV",
            filetypes=[("Planilha CSV", "*.csv"), ("Todos os arquivos", "*.*")],
        )
        if not path:
            return

        fields = [
            {"key": "tipo", "label": "Tipo de tabela", "type": "combo",
             "values": ["INPC_MENSAL", "SALARIO_MINIMO", "TETO_RGPS", "TABUA_MORTALIDADE", "FATOR_CORRECAO_SALARIOS"],
             "default": "INPC_MENSAL"},
            {"key": "codigo_conjunto", "label": "Código do conjunto"},
            {"key": "versao", "label": "Versão (ex.: 2026-v1)"},
            {"key": "descricao", "label": "Descrição"},
            {"key": "periodo_inicio", "label": "Período inicial (AAAA-MM ou ano)"},
            {"key": "periodo_fim", "label": "Período final (AAAA-MM ou ano)"},
            {"key": "data_referencia", "label": "Mês de referência do fator (AAAA-MM; só para fatores)"},
            {"key": "orgao", "label": "Órgão oficial"},
            {"key": "titulo_fonte", "label": "Título da publicação"},
            {"key": "url_fonte", "label": "URL oficial HTTPS"},
            {"key": "data_publicacao", "label": "Data publicação (opcional)", "hint": "Formato DD/MM/AAAA."},
            {"key": "fundamento_legal", "label": "Fundamento legal (opcional)"},
        ]
        dialog = FormDialog(self.root, "Identificação e procedência da tabela", fields)
        self.root.wait_window(dialog)
        if not dialog.result:
            return

        metadata = dict(dialog.result)
        metadata["data_publicacao"] = iso_date_or_none(
            str(metadata.get("data_publicacao") or ""),
            "Data de publicação",
        )
        metadata["oficial"] = True  # o importador também exige domínio gov.br
        try:
            result = importar_tabela_csv(self.db, path, **metadata)
        except ValueError as exc:
            message = str(exc)
            if "já existem" in message:
                replace = messagebox.askyesno(
                    "Competências já cadastradas",
                    message + "\n\nDeseja substituir os valores dessas competências pelo CSV selecionado? "
                    "A fonte, a versão e o checksum ficarão registrados no histórico do conjunto.",
                    icon="warning",
                    parent=self.root,
                )
                if not replace:
                    return
                try:
                    result = importar_tabela_csv(self.db, path, substituir_competencias=True, **metadata)
                except Exception as retry_exc:
                    messagebox.showerror("Importação recusada", str(retry_exc), parent=self.root)
                    return
            else:
                messagebox.showerror("Importação recusada", message, parent=self.root)
                return
        except Exception as exc:
            messagebox.showerror(
                "Falha ao importar tabela",
                f"{type(exc).__name__}: {exc}",
                parent=self.root,
            )
            return

        self.show_regras()
        messagebox.showinfo(
            "Tabela importada",
            f"Tipo: {result['tipo']}\n"
            f"Registros: {result['registros_importados']}\n"
            f"Período/faixa: {result['periodo_inicio']} a {result['periodo_fim']}\n"
            f"Status: {result['status']}\n"
            f"SHA-256: {result['sha256']}\n\n"
            "A indicação de cobertura vale somente para o período/faixa declarado; "
            "não significa que toda a história necessária para calcular RMI esteja completa.",
            parent=self.root,
        )

    def _show_legal_catalog(self) -> None:
        rows = listar_regras_juridicas(self.db)
        window = tk.Toplevel(self.root)
        window.title("Catálogo jurídico previdenciário")
        window.geometry("1120x620")
        window.minsize(900, 500)
        window.configure(bg=BG)

        tk.Label(
            window,
            text="Normas e regras cadastradas",
            bg=BG, fg=TEXT, font=("Segoe UI", 15, "bold"),
        ).pack(anchor="w", padx=18, pady=(16, 3))
        tk.Label(
            window,
            text=("As referências abaixo são estruturais. Todas estão pendentes de homologação "
                  "e bloqueadas para uso no motor até revisão jurídica documentada."),
            bg=BG, fg=MUTED, font=("Segoe UI", 9), wraplength=1050, justify="left",
        ).pack(anchor="w", padx=18, pady=(0, 12))

        frame = tk.Frame(window, bg=PANEL, highlightbackground=BORDER, highlightthickness=1)
        frame.pack(fill="both", expand=True, padx=18, pady=(0, 12))
        columns = ("codigo", "nome", "modalidade", "dispositivo", "status", "motor")
        tree = ttk.Treeview(frame, columns=columns, show="headings", height=16)
        headings = [
            ("codigo", "Código", 210), ("nome", "Regra", 250), ("modalidade", "Modalidade", 150),
            ("dispositivo", "Fundamento", 220), ("status", "Homologação", 150), ("motor", "No motor?", 90),
        ]
        for key, label, width in headings:
            tree.heading(key, text=label)
            tree.column(key, width=width, minwidth=70, anchor="w")
        scrollbar = ttk.Scrollbar(frame, orient="vertical", command=tree.yview)
        tree.configure(yscrollcommand=scrollbar.set)
        tree.pack(side="left", fill="both", expand=True, padx=(8, 0), pady=8)
        scrollbar.pack(side="right", fill="y", padx=(0, 8), pady=8)

        self.legal_rule_sources = {}
        for row in rows:
            tree.insert(
                "", "end", iid=str(row["id"]),
                values=(
                    row["codigo"], row["nome"], row["modalidade"], row["dispositivo"],
                    row["status_validacao"], "Sim" if row["usar_no_motor"] else "Não",
                ),
            )
            self.legal_rule_sources[str(row["id"])] = row["url_oficial"]

        def open_selected() -> None:
            selected = tree.selection()
            if not selected:
                messagebox.showinfo("Selecione uma regra", "Escolha uma regra para abrir sua norma.", parent=window)
                return
            url = self.legal_rule_sources.get(selected[0])
            if url:
                webbrowser.open(url)

        actions = tk.Frame(window, bg=BG)
        actions.pack(fill="x", padx=18, pady=(0, 16))
        ttk.Button(actions, text="Abrir norma oficial", command=open_selected).pack(side="left")
        ttk.Button(actions, text="Ver jurisprudência", command=self._show_legal_precedents).pack(side="left", padx=(8, 0))
        ttk.Button(actions, text="Ver normas e versões", command=self._show_legal_norms).pack(side="left", padx=(8, 0))
        tk.Label(
            actions,
            text=f"{len(rows)} regras cadastradas • nenhuma regra habilitada para cálculo automático",
            bg=BG, fg=MUTED, font=("Segoe UI", 8),
        ).pack(side="left", padx=12)
        tree.bind("<Double-1>", lambda _event: open_selected())

    def _show_legal_norms(self) -> None:
        rows = listar_normas_juridicas(self.db)
        window = tk.Toplevel(self.root)
        window.title("Normas previdenciárias e versões")
        window.geometry("1120x620")
        window.minsize(900, 500)
        window.configure(bg=BG)

        tk.Label(
            window, text="Normas, vigência e redações cadastradas",
            bg=BG, fg=TEXT, font=("Segoe UI", 15, "bold"),
        ).pack(anchor="w", padx=18, pady=(16, 3))
        tk.Label(
            window,
            text=("A data de publicação não é necessariamente a data de início da vigência. "
                  "Confira a versão e o marco temporal antes de aplicar uma regra."),
            bg=BG, fg=MUTED, font=("Segoe UI", 9), wraplength=1050, justify="left",
        ).pack(anchor="w", padx=18, pady=(0, 12))

        frame = tk.Frame(window, bg=PANEL, highlightbackground=BORDER, highlightthickness=1)
        frame.pack(fill="both", expand=True, padx=18, pady=(0, 10))
        columns = ("tipo", "numero", "ano", "titulo", "publicacao", "inicio", "status")
        tree = ttk.Treeview(frame, columns=columns, show="headings", height=15)
        headings = [
            ("tipo", "Tipo", 95), ("numero", "Número", 85), ("ano", "Ano", 65),
            ("titulo", "Norma", 300), ("publicacao", "Publicação", 105),
            ("inicio", "Início vigência", 110), ("status", "Situação", 210),
        ]
        for key, label, width in headings:
            tree.heading(key, text=label)
            tree.column(key, width=width, minwidth=55, anchor="w")
        scroll = ttk.Scrollbar(frame, orient="vertical", command=tree.yview)
        tree.configure(yscrollcommand=scroll.set)
        tree.pack(side="left", fill="both", expand=True, padx=(8, 0), pady=8)
        scroll.pack(side="right", fill="y", padx=(0, 8), pady=8)

        index = {}
        for item in rows:
            key = str(item["id"])
            index[key] = item
            tree.insert(
                "", "end", iid=key,
                values=(item["tipo_norma"], item["numero"], item["ano"], item["titulo"],
                        item.get("data_publicacao") or "—", item.get("inicio_vigencia") or "—",
                        item["status_vigencia"]),
            )

        def open_norm() -> None:
            selection = tree.selection()
            if not selection:
                messagebox.showinfo("Selecione uma norma", "Escolha uma norma para abrir o texto oficial.", parent=window)
                return
            webbrowser.open(index[selection[0]]["url_oficial"])

        actions = tk.Frame(window, bg=BG)
        actions.pack(fill="x", padx=18, pady=(0, 14))
        ttk.Button(actions, text="Abrir texto oficial", command=open_norm).pack(side="left")
        tk.Label(
            actions, text=f"{len(rows)} normas/versões cadastradas",
            bg=BG, fg=MUTED, font=("Segoe UI", 8),
        ).pack(side="left", padx=12)
        tree.bind("<Double-1>", lambda _event: open_norm())

    def _show_legal_precedents(self) -> None:
        rows = listar_jurisprudencia(self.db)
        window = tk.Toplevel(self.root)
        window.title("Jurisprudência previdenciária cadastrada")
        window.geometry("1120x680")
        window.minsize(900, 520)
        window.configure(bg=BG)

        tk.Label(
            window, text="Precedentes e força jurídica",
            bg=BG, fg=TEXT, font=("Segoe UI", 15, "bold"),
        ).pack(anchor="w", padx=18, pady=(16, 3))
        tk.Label(
            window,
            text=("O Tema 1.125 do STF está identificado como repercussão geral transitada em julgado. "
                  "A ADI 6.309 declarou inconstitucionais as alíneas de idade mínima da regra especial permanente do art. 19, § 1º, I, da EC 103/2019; "
                  "há embargos de declaração pendentes no último andamento cadastrado. "
                  "A transição especial por pontos do art. 21 está separada. "
                  "O acórdão do STJ é referência persuasiva de caso concreto, não tema repetitivo."),
            bg=BG, fg=MUTED, font=("Segoe UI", 9), wraplength=1050, justify="left",
        ).pack(anchor="w", padx=18, pady=(0, 12))

        frame = tk.Frame(window, bg=PANEL, highlightbackground=BORDER, highlightthickness=1)
        frame.pack(fill="both", expand=True, padx=18, pady=(0, 8))
        columns = ("tribunal", "tipo", "identificador", "processo", "forca", "situacao")
        tree = ttk.Treeview(frame, columns=columns, show="headings", height=9)
        headings = [
            ("tribunal", "Tribunal", 70), ("tipo", "Tipo", 170),
            ("identificador", "Identificação", 190), ("processo", "Processo", 220),
            ("forca", "Força jurídica", 190), ("situacao", "Situação", 150),
        ]
        for key, label, width in headings:
            tree.heading(key, text=label)
            tree.column(key, width=width, minwidth=65, anchor="w")
        scroll = ttk.Scrollbar(frame, orient="vertical", command=tree.yview)
        tree.configure(yscrollcommand=scroll.set)
        tree.pack(side="left", fill="both", expand=True, padx=(8, 0), pady=8)
        scroll.pack(side="right", fill="y", padx=(0, 8), pady=8)

        index = {}
        for item in rows:
            key = str(item["id"])
            index[key] = item
            tree.insert(
                "", "end", iid=key,
                values=(item["tribunal"], item["tipo_precedente"], item["identificador"],
                        item.get("processo") or "—", item["nivel_forca"], item["situacao"]),
            )

        detail = tk.Text(window, height=7, wrap="word", font=("Segoe UI", 9), relief="solid", bd=1)
        detail.pack(fill="x", padx=18, pady=(0, 8))
        detail.configure(state="disabled")

        def show_detail(_event=None) -> None:
            selection = tree.selection()
            if not selection:
                return
            item = index[selection[0]]
            body = (
                f"Tese/ementa:\n{item['tese']}\n\n"
                f"Julgamento: {item.get('data_julgamento') or '—'}  |  "
                f"Publicação: {item.get('data_publicacao') or '—'}  |  "
                f"Trânsito: {item.get('data_transito') or '—'}\n\n"
                f"Observações: {item.get('observacoes') or '—'}"
            )
            detail.configure(state="normal")
            detail.delete("1.0", "end")
            detail.insert("1.0", body)
            detail.configure(state="disabled")

        def open_precedent() -> None:
            selection = tree.selection()
            if not selection:
                messagebox.showinfo("Selecione um precedente", "Escolha um precedente para abrir a fonte oficial.", parent=window)
                return
            webbrowser.open(index[selection[0]]["url_oficial"])

        tree.bind("<<TreeviewSelect>>", show_detail)
        tree.bind("<Double-1>", lambda _event: open_precedent())
        actions = tk.Frame(window, bg=BG)
        actions.pack(fill="x", padx=18, pady=(0, 14))
        ttk.Button(actions, text="Abrir decisão oficial", command=open_precedent).pack(side="left")
        tk.Label(
            actions,
            text=f"{len(rows)} precedentes registrados • força e alcance identificados separadamente",
            bg=BG, fg=MUTED, font=("Segoe UI", 8),
        ).pack(side="left", padx=12)

    def _open_reference_source(self, tree: ttk.Treeview) -> None:
        selection = tree.selection()
        if not selection:
            messagebox.showinfo("Selecione uma base", "Escolha uma linha para abrir a fonte registrada.", parent=self.root)
            return
        url = self.reference_sources.get(selection[0])
        if not url:
            messagebox.showwarning("Fonte indisponível", "Esta base não possui endereço de fonte registrado.", parent=self.root)
            return
        webbrowser.open(url)

    def show_calculos(self) -> None:
        page = self._begin_view("calculos", "Planejamento e cálculos")
        tk.Label(page, text="Prévia de requisitos e histórico contributivo", bg=BG, fg=TEXT, font=("Segoe UI", 15, "bold")).pack(anchor="w")
        tk.Label(
            page,
            text="A prévia automática usa registros CNIS de confiança ALTA/MÉDIA que não tenham bloqueios conhecidos. Eles continuam pendentes no cadastro; o resultado é preliminar e deve ser conferido.",
            bg=BG, fg=MUTED, font=("Segoe UI", 9), wraplength=1000, justify="left",
        ).pack(anchor="w", pady=(4, 12))
        toolbar = tk.Frame(page, bg=BG)
        toolbar.pack(fill="x", pady=(0, 12))
        ttk.Button(toolbar, text="Novo estudo independente", command=self._create_calculation_study).pack(side="left")
        ttk.Button(toolbar, text="Estudos salvos", command=self._show_calculation_studies).pack(side="left", padx=(8, 0))
        ttk.Button(toolbar, text="Calcular automaticamente", command=self._run_calculation_preview).pack(side="left", padx=(8, 0))
        ttk.Button(toolbar, text="Analisar CNIS sem cadastro", command=self._preview_cnis_before_registration).pack(side="left", padx=(8, 0))
        self.cnis_register_pending_button = ttk.Button(
            toolbar,
            text="Cadastrar pessoa e importar CNIS",
            command=self._complete_registration_from_cnis_preview,
            state="normal" if getattr(self, "pending_cnis_registration", None) else "disabled",
        )
        self.cnis_register_pending_button.pack(side="left", padx=(8, 0))
        ttk.Button(toolbar, text="Problemas do CNIS", command=self._audit_selected_client_cnis).pack(side="left", padx=(8, 0))
        ttk.Button(toolbar, text="Simular acerto CNIS e recalcular", command=self._simulate_cnis_correction).pack(side="left", padx=(8, 0))
        pending_preview = getattr(self, "pending_cnis_registration", None)
        self.cnis_reset_pending_button = None
        if pending_preview:
            self.cnis_reset_pending_button = ttk.Button(
                toolbar,
                text="Voltar ao CNIS original",
                command=self._reset_pre_registration_cnis_corrections,
                state="normal" if pending_preview.get("correction_operations") else "disabled",
            )
            self.cnis_reset_pending_button.pack(side="left", padx=(8, 0))
        ttk.Button(toolbar, text="Salvar versão", command=self._save_calculation_snapshot).pack(side="left", padx=(8, 0))
        ttk.Button(toolbar, text="Histórico", command=self._show_calculation_history).pack(side="left", padx=(8, 0))
        ttk.Button(toolbar, text="Exportar relatório PDF", command=self._export_report_pdf).pack(side="left", padx=(8, 0))
        ttk.Button(toolbar, text="Triagem de benefícios por incapacidade", command=self._show_benefit_intercalation).pack(side="left", padx=(8, 0))
        ttk.Button(toolbar, text="Comparar cenários", command=self._compare_calculation_scenarios).pack(side="left", padx=(8, 0))
        ttk.Button(toolbar, text="Projetar aposentadoria", command=self._project_retirement_scenarios).pack(side="left", padx=(8, 0))
        if getattr(self, "pending_cnis_registration", None):
            tk.Label(
                toolbar,
                text=f"Estudo CNIS #{pending_preview.get('study_id')} — sem cadastro de cliente",
                bg=BG, fg=TEXT, font=("Segoe UI", 9, "bold"),
            ).pack(side="left", padx=12)
        elif self.selected_client:
            tk.Label(toolbar, text=f"Cliente: {self.selected_client['nome']}", bg=BG, fg=TEXT, font=("Segoe UI", 9, "bold")).pack(side="left", padx=12)

        summary = tk.Frame(page, bg=BG)
        summary.pack(fill="x", pady=(0, 14))
        summary.grid_columnconfigure((0, 1, 2, 3, 4), weight=1)
        self.calc_summary_vars = [tk.StringVar(value="—") for _ in range(5)]
        summary_items = [
            ("DATA DE REFERÊNCIA", "data"),
            ("PRIMEIRA FILIAÇÃO", "filiacao"),
            ("TEMPO CONTADO", "tempo"),
            ("IDADE", "idade"),
            ("CARÊNCIA", "carencia"),
        ]
        for idx, (caption, _key) in enumerate(summary_items):
            card = tk.Frame(summary, bg=PANEL, highlightbackground=BORDER, highlightthickness=1, padx=13, pady=12)
            card.grid(row=0, column=idx, sticky="nsew", padx=(0 if idx == 0 else 7, 0))
            tk.Label(card, text=caption, bg=PANEL, fg=MUTED, font=("Segoe UI", 8, "bold")).pack(anchor="w")
            tk.Label(card, textvariable=self.calc_summary_vars[idx], bg=PANEL, fg=TEXT, font=("Segoe UI", 13, "bold")).pack(anchor="w", pady=(7, 0))

        tk.Label(page, text="Regras urbanas gerais — resultado preliminar", bg=BG, fg=TEXT, font=("Segoe UI", 11, "bold")).pack(anchor="w", pady=(3, 8))
        self.calc_tree = self._tree(page, [
            ("regra", "Regra", 355), ("resultado", "Resultado preliminar", 180),
            ("tempo", "Tempo apurado", 115), ("idade", "Idade", 90),
            ("pontos", "Pontos", 90), ("rmi", "RMI", 120),
        ], height=8)
        self.calc_tree.tag_configure("yes", background="#EAF7F0")
        self.calc_tree.tag_configure("no", background="#FFF7E6")
        self.calc_tree.bind("<<TreeviewSelect>>", self._show_calculation_rule_detail)

        lower = tk.Frame(page, bg=BG)
        lower.pack(fill="both", expand=True, pady=(12, 0))
        warnings_panel = tk.Frame(lower, bg="#FFF7E6", highlightbackground="#F0D69B", highlightthickness=1, padx=13, pady=10)
        warnings_panel.pack(side="left", fill="both", expand=True, padx=(0, 7))
        tk.Label(warnings_panel, text="Limitações e dados pendentes", bg="#FFF7E6", fg="#7A5612", font=("Segoe UI", 9, "bold")).pack(anchor="w")
        self.calc_warnings = tk.Text(warnings_panel, height=7, wrap="word", bg="#FFF7E6", fg="#7A5612", relief="flat", font=("Segoe UI", 8), padx=2, pady=5)
        self.calc_warnings.pack(fill="both", expand=True)
        self.calc_warnings.insert("1.0", "Clique em Calcular automaticamente para examinar o CNIS e os registros revisados.")
        self.calc_warnings.configure(state="disabled")

        detail_panel = tk.Frame(lower, bg=PANEL, highlightbackground=BORDER, highlightthickness=1, padx=13, pady=10)
        detail_panel.pack(side="left", fill="both", expand=True, padx=(7, 0))
        tk.Label(detail_panel, text="Fundamentos e observações da regra", bg=PANEL, fg=TEXT, font=("Segoe UI", 9, "bold")).pack(anchor="w")
        self.calc_detail = tk.Text(detail_panel, height=7, wrap="word", bg=PANEL, fg=MUTED, relief="flat", font=("Segoe UI", 8), padx=2, pady=5)
        self.calc_detail.pack(fill="both", expand=True)
        self.calc_detail.insert("1.0", "Selecione uma regra para consultar as observações.")
        self.calc_detail.configure(state="disabled")
        self.calc_rule_objects: dict[str, Any] = {}
        pending_preview = getattr(self, "pending_cnis_registration", None)
        if pending_preview:
            active_result = pending_preview.get("hypothetical_calculation") or pending_preview["calculation"]
            self._render_calculation_result(
                active_result,
                client_id=None,
                extra_warnings=pending_preview.get("warnings") or [],
            )
        elif self.selected_client_id:
            self._run_calculation_preview()
        else:
            self.calc_warnings.configure(state="normal")
            self.calc_warnings.delete("1.0", "end")
            self.calc_warnings.insert(
                "1.0",
                "Nenhum cliente selecionado. Você pode analisar o CNIS primeiro, conferir os cálculos preliminares "
                "e só depois cadastrar a pessoa, sem gravar os dados no banco principal durante a prévia.",
            )
            self.calc_warnings.configure(state="disabled")

    def _create_calculation_study(self) -> None:
        """Cria um estudo próprio, ligado ao cliente ou iniciado sem cadastro."""
        use_selected_client = False
        if self.selected_client_id and self.selected_client:
            choice = messagebox.askyesnocancel(
                "Novo estudo previdenciário",
                f"Usar uma fotografia dos dados atuais de {self.selected_client['nome']}?\n\n"
                "SIM — criar estudo vinculado ao cliente, copiando vínculos, salários e documentos "
                "para uma fotografia independente.\n\n"
                "NÃO — iniciar um estudo avulso, sem associar a um cadastro.\n\n"
                "CANCELAR — voltar.",
                parent=self.root,
            )
            if choice is None:
                return
            use_selected_client = bool(choice)

        today_iso = date.today().isoformat()
        if use_selected_client:
            try:
                snapshot = self.db.capture_calculation_snapshot(int(self.selected_client_id))
            except (LookupError, sqlite3.Error, ValueError) as exc:
                messagebox.showerror(
                    "Não foi possível capturar os dados",
                    f"A fotografia do cliente não foi criada.\n\n{type(exc).__name__}: {exc}",
                    parent=self.root,
                )
                return
            client = self.selected_client or {}
            reference = client.get("der") or today_iso
            title = f"Concessão RGPS — {date.fromisoformat(reference).strftime('%d/%m/%Y')}"
            parameters = {
                "tipo_beneficio": client.get("tipo_beneficio") or "NAO_INFORMADO",
                "pbc_marco": client.get("pbc_marco") or "DER",
                "pbc_data": client.get("pbc_data"),
                "modo_analise_inicial": "AUTOMATICA_COM_REVISAO",
                "registros_cnis": "FOTOGRAFIA_INDEPENDENTE",
            }
            try:
                study_id = self.db.create_calculation_study(
                    titulo=title,
                    cliente_id=int(self.selected_client_id),
                    tipo_calculo="CONCESSAO_RGPS",
                    data_referencia=reference,
                    der=client.get("der"),
                    versao_motor=VERSAO_MOTOR,
                    parametros=parameters,
                    snapshot=snapshot,
                )
            except (ValueError, LookupError, sqlite3.Error) as exc:
                messagebox.showerror(
                    "Não foi possível criar o estudo",
                    f"Nenhum estudo foi salvo.\n\n{type(exc).__name__}: {exc}",
                    parent=self.root,
                )
                return
            messagebox.showinfo(
                "Estudo criado",
                f"Estudo #{study_id} criado com fotografia própria.\n\n"
                f"Vínculos copiados: {len(snapshot['vinculos'])}\n"
                f"Competências copiadas: {len(snapshot['remuneracoes'])}\n"
                f"Documentos técnicos: {len(snapshot['documentos_atividade_especial'])}\n\n"
                "Alterações futuras no CNIS do cadastro não reescrevem esta fotografia.",
                parent=self.root,
            )
            self._show_calculation_studies(select_study_id=study_id)
            return

        fields = [
            {"key": "titulo", "label": "Título do estudo", "hint": "Ex.: Planejamento inicial — segurado sem cadastro."},
            {"key": "data_nascimento", "label": "Data de nascimento", "hint": "Formato DD/MM/AAAA."},
            {"key": "sexo", "label": "Sexo para regras previdenciárias", "type": "combo", "values": ["F", "M", "NAO_INFORMADO"], "default": "NAO_INFORMADO"},
            {"key": "data_referencia", "label": "Data de referência", "hint": "Data até a qual o estudo será estruturado (DD/MM/AAAA)."},
            {"key": "der", "label": "DER (se já definida)", "hint": "Opcional. Formato DD/MM/AAAA."},
        ]
        initial = {
            "titulo": f"Estudo previdenciário — {date.today().strftime('%d/%m/%Y')}",
            "data_referencia": date.today().strftime("%d/%m/%Y"),
            "sexo": "NAO_INFORMADO",
        }
        dialog = FormDialog(self.root, "Criar estudo sem cadastro", fields, initial)
        self.root.wait_window(dialog)
        if not dialog.result:
            return
        try:
            birth = iso_date_or_none(
                str(dialog.result.get("data_nascimento") or ""),
                "Data de nascimento",
                required=True,
            )
            reference = iso_date_or_none(
                str(dialog.result.get("data_referencia") or ""),
                "Data de referência",
                required=True,
            )
            der = iso_date_or_none(str(dialog.result.get("der") or ""), "DER")
            sexo = str(dialog.result.get("sexo") or "NAO_INFORMADO").upper()
            if sexo not in {"M", "F", "NAO_INFORMADO"}:
                raise ValueError("Selecione M, F ou NAO_INFORMADO para o sexo.")
            snapshot = {
                "formato_snapshot": 1,
                "origem": "ESTUDO_AVULSO",
                "cliente_id": None,
                "capturado_em": Database._now(),
                "segurado": {
                    "data_nascimento": birth,
                    "sexo": sexo,
                    "der": der,
                    "dib": None,
                    "pbc_marco": "DER",
                    "pbc_data": None,
                    "tipo_beneficio": "NAO_INFORMADO",
                    "data_fato_gerador": None,
                },
                "vinculos": [],
                "remuneracoes": [],
                "documentos_atividade_especial": [],
            }
            study_id = self.db.create_calculation_study(
                titulo=str(dialog.result.get("titulo") or ""),
                tipo_calculo="ESTUDO_AVULSO",
                data_referencia=str(reference),
                der=der,
                versao_motor=VERSAO_MOTOR,
                parametros={
                    "tipo_beneficio": "NAO_INFORMADO",
                    "pbc_marco": "DER",
                    "modo_analise_inicial": "AGUARDANDO_IMPORTACAO_OU_LANCAMENTO",
                },
                snapshot=snapshot,
            )
        except (ValueError, LookupError, sqlite3.Error) as exc:
            messagebox.showerror(
                "Estudo não criado",
                f"Confira os dados informados.\n\n{type(exc).__name__}: {exc}",
                parent=self.root,
            )
            return
        messagebox.showinfo(
            "Estudo avulso criado",
            f"Estudo #{study_id} criado sem CPF e sem cadastro definitivo.\n\n"
            "A fotografia inicial contém os dados pessoais previdenciários informados, "
            "mas ainda não contém vínculos ou salários. Importe os documentos ou lance "
            "os períodos antes de executar qualquer cálculo.",
            parent=self.root,
        )
        self._show_calculation_studies(select_study_id=study_id)

    def _show_calculation_studies(self, select_study_id: Optional[int] = None) -> None:
        """Lista estudos independentes e mostra integridade e conteúdo da fotografia."""
        try:
            records = self.db.list_calculation_studies()
        except (sqlite3.Error, ValueError, json.JSONDecodeError) as exc:
            messagebox.showerror(
                "Não foi possível listar os estudos",
                f"{type(exc).__name__}: {exc}",
                parent=self.root,
            )
            return
        window = tk.Toplevel(self.root)
        window.title("Estudos e cálculos independentes")
        window.geometry("1120x690")
        window.minsize(900, 560)
        window.configure(bg=BG)

        tk.Label(
            window, text="Estudos previdenciários",
            bg=BG, fg=TEXT, font=("Segoe UI", 16, "bold"),
        ).pack(anchor="w", padx=18, pady=(16, 3))
        tk.Label(
            window,
            text=(
                "Cada estudo mantém sua própria fotografia dos dados. Alterações futuras no cadastro "
                "não modificam o material já capturado; o hash permite detectar alteração indevida."
            ),
            bg=BG, fg=MUTED, font=("Segoe UI", 9), wraplength=1050, justify="left",
        ).pack(anchor="w", padx=18, pady=(0, 12))

        table_frame = tk.Frame(
            window, bg=PANEL, highlightbackground=BORDER, highlightthickness=1,
        )
        table_frame.pack(fill="both", expand=True, padx=18, pady=(0, 10))
        columns = ("id", "titulo", "cliente", "tipo", "referencia", "status", "integridade")
        tree = ttk.Treeview(table_frame, columns=columns, show="headings", height=11)
        headings = [
            ("id", "ID", 50), ("titulo", "Título do estudo", 300),
            ("cliente", "Vínculo com cadastro", 170), ("tipo", "Tipo", 135),
            ("referencia", "Referência", 110), ("status", "Situação", 105),
            ("integridade", "Fotografia", 105),
        ]
        for key, label, width in headings:
            tree.heading(key, text=label)
            tree.column(key, width=width, minwidth=55, anchor="w")
        y_scroll = ttk.Scrollbar(table_frame, orient="vertical", command=tree.yview)
        x_scroll = ttk.Scrollbar(table_frame, orient="horizontal", command=tree.xview)
        tree.configure(yscrollcommand=y_scroll.set, xscrollcommand=x_scroll.set)
        tree.grid(row=0, column=0, sticky="nsew", padx=(8, 0), pady=(8, 0))
        y_scroll.grid(row=0, column=1, sticky="ns", pady=(8, 0))
        x_scroll.grid(row=1, column=0, sticky="ew", padx=(8, 0))
        table_frame.grid_rowconfigure(0, weight=1)
        table_frame.grid_columnconfigure(0, weight=1)

        detail = tk.Text(
            window, height=9, wrap="word", bg=PANEL, fg=TEXT,
            relief="solid", bd=1, font=("Segoe UI", 9),
        )
        detail.pack(fill="x", padx=18, pady=(0, 10))
        by_id = {str(item["id"]): item for item in records}

        def client_label(item: dict[str, Any]) -> str:
            client_id = item.get("cliente_id")
            if client_id is None:
                return "Estudo avulso / desvinculado"
            try:
                client = self.db.get_client(int(client_id))
            except (LookupError, sqlite3.Error, ValueError):
                client = None
            return str((client or {}).get("nome") or "Cadastro removido")

        def refresh(select_id: Optional[int] = None) -> None:
            tree.delete(*tree.get_children())
            by_id.clear()
            current = self.db.list_calculation_studies()
            for item in current:
                key = str(item["id"])
                by_id[key] = item
                integrity = "Íntegra" if item["snapshot_integrity_ok"] else "DIVERGENTE"
                tree.insert(
                    "", "end", iid=key,
                    values=(
                        item["id"], item["titulo"], client_label(item),
                        item["tipo_calculo"],
                        formatar_data_br(item["data_referencia"]),
                        item["status"], integrity,
                    ),
                    tags=("bad",) if not item["snapshot_integrity_ok"] else (),
                )
            if select_id is not None and tree.exists(str(select_id)):
                tree.selection_set(str(select_id))
                tree.focus(str(select_id))
                tree.see(str(select_id))
                show_detail()

        def show_detail(_event: Any = None) -> None:
            selection = tree.selection()
            if not selection:
                return
            item = by_id.get(selection[0])
            if not item:
                return
            snapshot = item["snapshot"]
            insured = snapshot.get("segurado") or {}
            lines = [
                f"Estudo #{item['id']} — {item['titulo']}",
                f"Origem: {snapshot.get('origem') or 'não informada'} | Cliente vinculado: {item.get('cliente_id') or 'nenhum'}",
                f"Data de referência: {formatar_data_br(item['data_referencia'])} | DER: {formatar_data_br(item.get('der'), 'não informada')}",
                f"Segurado: nascimento {formatar_data_br(insured.get('data_nascimento'))} | sexo: {insured.get('sexo') or 'não informado'}",
                f"Vínculos: {len(snapshot.get('vinculos') or [])} | Competências/salários: {len(snapshot.get('remuneracoes') or [])} | Documentos técnicos: {len(snapshot.get('documentos_atividade_especial') or [])}",
                f"Motor registrado: {item['versao_motor']} | Situação: {item['status']} | Criado em: {item['criado_em']}",
                f"SHA-256 da fotografia e parâmetros: {item['snapshot_sha256']}",
                f"Integridade: {'OK' if item['snapshot_integrity_ok'] else 'FALHA — NÃO UTILIZAR ESTA FOTOGRAFIA'}",
                "",
                "PARÂMETROS DO ESTUDO:",
                json.dumps(item["parametros"], ensure_ascii=False, indent=2),
            ]
            if item.get("resultado") is not None:
                lines.extend(["", "ÚLTIMO RESULTADO REGISTRADO:", json.dumps(item["resultado"], ensure_ascii=False, indent=2)])
            else:
                lines.extend([
                    "",
                    "RESULTADO: ainda não existe.",
                    "Este estudo possui fotografia independente e histórico de versões. "
                    "Edite vínculos e remunerações antes de executar uma nova prévia. "
                    "A RMI definitiva continua bloqueada até homologação específica.",
                ])
            detail.configure(state="normal")
            detail.delete("1.0", "end")
            detail.insert("1.0", "\n".join(lines))
            detail.configure(state="disabled")

        def execute_selected() -> None:
            selection = tree.selection()
            if not selection:
                messagebox.showinfo(
                    "Selecione um estudo",
                    "Escolha um estudo com fotografia íntegra para executar a prévia.",
                    parent=window,
                )
                return
            study_id = int(selection[0])
            item = by_id.get(selection[0])
            if not item:
                return
            if not item.get("snapshot_integrity_ok"):
                messagebox.showerror(
                    "Fotografia divergente",
                    "O SHA-256 da fotografia não confere. O estudo foi bloqueado para evitar "
                    "cálculo com dados alterados.",
                    parent=window,
                )
                return
            client_id = item.get("cliente_id")
            snapshot = item["snapshot"]
            frozen_profile = snapshot.get("segurado") or {}
            frozen_links = [dict(row) for row in snapshot.get("vinculos") or []]
            frozen_salaries = [dict(row) for row in snapshot.get("remuneracoes") or []]
            # Um estudo sem cadastro (inclusive após desvinculação por exclusão
            # do cliente) não transporta chaves pessoais para o motor.
            if client_id is None:
                for row in frozen_links + frozen_salaries:
                    row["cliente_id"] = None
            frozen_cnis = {
                "cliente_id": int(client_id) if client_id is not None else None,
                "vinculos": frozen_links,
                "remuneracoes": frozen_salaries,
                "documentos_atividade_especial": list(
                    snapshot.get("documentos_atividade_especial") or []
                ),
                "cenario": {
                    "origem": "ESTUDO_INDEPENDENTE",
                    "id_estudo": study_id,
                    "titulo": item["titulo"],
                    "snapshot_sha256": item["snapshot_sha256"],
                },
            }
            try:
                result = analisar_cliente(
                    self.db,
                    int(client_id) if client_id is not None else None,
                    str(item["data_referencia"]),
                    modo_automatico=True,
                    snapshot_cnis=frozen_cnis,
                    snapshot_segurado=frozen_profile,
                )
                stored_result = montar_snapshot_calculo(result)
                stored_result["id_estudo"] = study_id
                stored_result["hash_fotografia_entrada"] = item["snapshot_sha256"]
                stored_result["natureza_resultado"] = "PREVIA_AUTOMATICA_INDEPENDENTE"
                self.db.save_calculation_study_result(
                    study_id,
                    stored_result,
                    status="EM_ANALISE",
                )
            except (ValueError, LookupError, sqlite3.Error, TypeError) as exc:
                messagebox.showerror(
                    "Prévia não executada",
                    f"O estudo foi preservado e nenhum dado original foi alterado.\n\n"
                    f"{type(exc).__name__}: {exc}",
                    parent=window,
                )
                return

            # Evita deixar o cabeçalho apontando para outro segurado ao
            # abrir o resultado de um estudo avulso/desvinculado.
            self._set_client(int(client_id) if client_id is not None else None)
            window.destroy()
            self._render_calculation_result(
                result,
                client_id=int(client_id) if client_id is not None else None,
            )
            source_note = (
                "O resultado usa a fotografia congelada, sem consultar alterações posteriores do cadastro."
                if client_id is not None
                else "O resultado usa somente a fotografia avulsa; nenhum cadastro fictício foi criado."
            )
            messagebox.showinfo(
                "Prévia do estudo salva",
                f"A prévia preliminar do estudo #{study_id} foi executada.\n\n"
                f"{source_note}\n\n"
                "O resultado permanece em análise. A RMI não é liberada por este fluxo e "
                "depende da homologação específica da modalidade.",
                parent=self.root,
            )

        def delete_selected() -> None:
            selection = tree.selection()
            if not selection:
                messagebox.showinfo("Selecione um estudo", "Escolha o estudo que deseja excluir.", parent=window)
                return
            study_id = int(selection[0])
            item = by_id.get(selection[0], {})
            if not messagebox.askyesno(
                "Excluir estudo",
                f"Deseja excluir somente o estudo #{study_id} — {item.get('titulo') or ''}?\n\n"
                "O cadastro do cliente, o CNIS e os documentos originais não serão excluídos.",
                icon="warning",
                parent=window,
            ):
                return
            try:
                self.db.delete_calculation_study(study_id)
            except (LookupError, sqlite3.Error) as exc:
                messagebox.showerror("Estudo não excluído", str(exc), parent=window)
                return
            detail.configure(state="normal")
            detail.delete("1.0", "end")
            detail.configure(state="disabled")
            refresh()

        tree.bind("<<TreeviewSelect>>", show_detail)
        tree.bind("<Double-1>", show_detail)
        tree.tag_configure("bad", background="#FDECEC")
        actions = tk.Frame(window, bg=BG)
        actions.pack(fill="x", padx=18, pady=(0, 16))
        def open_editor(editor: Any) -> None:
            selection = tree.selection()
            if not selection:
                messagebox.showinfo("Selecione um estudo", "Escolha um estudo para editar.", parent=window)
                return
            study_id = int(selection[0])
            item = by_id.get(selection[0])
            if not item:
                return
            if not item.get("snapshot_integrity_ok"):
                messagebox.showerror(
                    "Fotografia divergente",
                    "O hash não confere. O estudo foi bloqueado para evitar sobrescrever dados alterados.",
                    parent=window,
                )
                return
            editor(study_id, window, lambda: refresh(study_id))

        ttk.Button(
            actions, text="Editar vínculos",
            command=lambda: open_editor(self._edit_study_links),
        ).pack(side="left")
        ttk.Button(
            actions, text="Editar remunerações",
            command=lambda: open_editor(self._edit_study_remunerations),
        ).pack(side="left", padx=(7, 0))
        ttk.Button(
            actions, text="Histórico de versões",
            command=lambda: open_editor(self._show_calculation_study_versions),
        ).pack(side="left", padx=(7, 0))
        ttk.Button(
            actions, text="Executar prévia",
            command=execute_selected,
        ).pack(side="left", padx=(7, 0))
        ttk.Button(
            actions, text="Excluir estudo selecionado",
            command=delete_selected,
        ).pack(side="right")
        ttk.Button(
            actions, text="Fechar", command=window.destroy,
        ).pack(side="right", padx=(0, 8))
        refresh(select_study_id)
        if not records:
            detail.configure(state="normal")
            detail.insert(
                "1.0",
                "Ainda não há estudos. Use 'Novo estudo independente' para iniciar "
                "um caso vinculado a um cliente ou sem cadastro definitivo.",
            )
            detail.configure(state="disabled")

    def _study_snapshot_for_edit(self, study_id: int) -> dict[str, Any]:
        study = self.db.get_calculation_study(int(study_id))
        if not study.get("snapshot_integrity_ok"):
            raise ValueError("A fotografia do estudo está divergente e não pode ser editada.")
        return study

    def _edit_study_links(self, study_id: int, parent: tk.Misc, on_change: Any) -> None:
        """Edita períodos somente na fotografia versionada do estudo."""
        try:
            study = self._study_snapshot_for_edit(study_id)
        except (LookupError, ValueError, sqlite3.Error) as exc:
            messagebox.showerror("Estudo bloqueado", str(exc), parent=parent)
            return
        snapshot = json.loads(json.dumps(study["snapshot"], ensure_ascii=False))
        rows = snapshot.setdefault("vinculos", [])
        window = tk.Toplevel(parent)
        window.title(f"Vínculos do estudo #{study_id}")
        window.geometry("1040x600")
        window.minsize(850, 480)
        window.configure(bg=BG)
        tk.Label(
            window, text="Períodos e vínculos deste estudo",
            bg=BG, fg=TEXT, font=("Segoe UI", 15, "bold"),
        ).pack(anchor="w", padx=16, pady=(14, 3))
        tk.Label(
            window,
            text=("As alterações ficam somente nesta fotografia. O CNIS e o cadastro do cliente "
                  "não são modificados. COMUM e RECOLHIMENTO são as categorias atendidas pela prévia urbana atual; "
                  "outras categorias ficam registradas para análise específica."),
            bg=BG, fg=MUTED, wraplength=980, justify="left", font=("Segoe UI", 9),
        ).pack(anchor="w", padx=16, pady=(0, 10))
        frame = tk.Frame(window, bg=PANEL, highlightbackground=BORDER, highlightthickness=1)
        frame.pack(fill="both", expand=True, padx=16, pady=(0, 10))
        columns=("id","empregador","categoria","inicio","fim","status","calculo")
        tree=ttk.Treeview(frame,columns=columns,show="headings",height=13)
        for key,label,width in [
            ("id","ID",55),("empregador","Empregador / descrição",270),
            ("categoria","Categoria",150),("inicio","Início",105),
            ("fim","Fim",105),("status","Revisão",145),("calculo","Incluir",75)
        ]:
            tree.heading(key,text=label); tree.column(key,width=width,anchor="w")
        sy=ttk.Scrollbar(frame,orient="vertical",command=tree.yview)
        tree.configure(yscrollcommand=sy.set)
        tree.grid(row=0,column=0,sticky="nsew",padx=(8,0),pady=8)
        sy.grid(row=0,column=1,sticky="ns",pady=8)
        frame.grid_rowconfigure(0,weight=1); frame.grid_columnconfigure(0,weight=1)
        by_id: dict[str,dict[str,Any]] = {}

        def refresh() -> None:
            tree.delete(*tree.get_children()); by_id.clear()
            for row in sorted(rows,key=lambda x:(str(x.get("data_inicio") or ""),int(x.get("id") or 0))):
                key=str(row["id"]); by_id[key]=row
                tree.insert("", "end", iid=key, values=(
                    key, row.get("empregador") or row.get("cargo_funcao") or "—",
                    row.get("categoria") or "—", formatar_data_br(row.get("data_inicio")),
                    formatar_data_br(row.get("data_fim"), "em aberto"),
                    row.get("status_revisao") or "PENDENTE",
                    "Sim" if row.get("incluir_calculo") else "Não",
                ))

        def selected() -> Optional[dict[str,Any]]:
            selection=tree.selection()
            return by_id.get(selection[0]) if selection else None

        def edit(current: Optional[dict[str,Any]]=None) -> None:
            initial = dict(current or {})
            categories = [
                "COMUM", "RECOLHIMENTO", "ESPECIAL", "RURAL",
                "BENEFICIO", "PCD", "MAGISTERIO", "SERVIDOR_PUBLICO"
            ]
            fields=[
                {"key":"empregador","label":"Empregador / descrição"},
                {"key":"cnpj","label":"CNPJ / CEI / identificador do empregador"},
                {"key":"categoria","label":"Categoria de período","type":"combo","values":categories,"default":"COMUM",
                 "hint":"COMUM/RECOLHIMENTO entram na prévia urbana. ESPECIAL conta de data a data; pode-se selecionar conversão até 13/11/2019 após conferência. RURAL, BENEFÍCIO, PcD e MAGISTÉRIO exigem regras próprias."},
                {"key":"data_inicio","label":"Data inicial","hint":"Formato DD/MM/AAAA."},
                {"key":"data_fim","label":"Data final (opcional)","hint":"Deixe em branco para período em aberto."},
                {"key":"tipo_filiado","label":"Tipo de filiado / natureza",
                 "hint":"Ex.: empregado, doméstico, avulso, contribuinte individual, facultativo ou segurado especial."},
                {"key":"cargo_funcao","label":"Cargo / função"},
                {"key":"cbo","label":"CBO"},
                {"key":"indicador_cnis","label":"Indicadores CNIS (preserve o código exato)"},
                {"key":"confianca_extracao","label":"Confiança da extração","type":"combo","values":["ALTA","MEDIA","BAIXA","NAO_INFORMADA"],"default":"NAO_INFORMADA"},
                {"key":"especial_grau","label":"Grau especial","type":"combo","values":["","15","20","25"],"default":""},
                {"key":"especial_conversao_confirmada","label":"Aplicar conversão especial nesta simulação","type":"check","check_text":"Sim, aplicar fator","hint":"Exige conferência do enquadramento e da prova. Só converte o período até 13/11/2019; não equivale a reconhecimento do INSS."},
                {"key":"especial_reconhecimento_confirmado","label":"Confirmar atividade especial para esta simulação","type":"check","check_text":"Reconheço o período como especial após análise","hint":"Marque somente após revisar o PPP/LTCAT, agente nocivo, metodologia, habitualidade e demais requisitos. É premissa da simulação, não reconhecimento do INSS/Judiciário."},
                {"key":"rural","label":"Atividade rural","type":"check","check_text":"Sim"},
                {"key":"magisterio","label":"Magistério","type":"check","check_text":"Sim"},
                {"key":"pcd","label":"Pessoa com deficiência","type":"check","check_text":"Sim"},
                {"key":"incluir_calculo","label":"Revisão e inclusão","type":"check","check_text":"Confirmo que conferi este vínculo e desejo incluí-lo na prévia"},
                {"key":"observacoes","label":"Observações e origem documental","type":"text"},
            ]
            initial_values={
                "empregador":initial.get("empregador") or "",
                "cnpj":initial.get("cnpj") or "",
                "categoria":initial.get("categoria") or "COMUM",
                "data_inicio":formatar_data_br(initial.get("data_inicio"), ""),
                "data_fim":formatar_data_br(initial.get("data_fim"), ""),
                "tipo_filiado":initial.get("tipo_filiado") or "",
                "cargo_funcao":initial.get("cargo_funcao") or "",
                "cbo":initial.get("cbo") or "",
                "indicador_cnis":initial.get("indicador_cnis") or "",
                "confianca_extracao":initial.get("confianca_extracao") or "NAO_INFORMADA",
                "especial_grau":str(initial.get("especial_grau") or ""),
                "especial_conversao_confirmada":bool(initial.get("especial_conversao_confirmada")),
                "especial_reconhecimento_confirmado":bool(initial.get("especial_reconhecimento_confirmado")),
                "rural":bool(initial.get("rural")),
                "magisterio":bool(initial.get("magisterio")),
                "pcd":bool(initial.get("pcd")),
                "incluir_calculo":bool(initial.get("incluir_calculo")) and initial.get("status_revisao")=="REVISADO",
                "observacoes":initial.get("observacoes") or "",
            }
            dialog=FormDialog(window,"Editar vínculo do estudo" if current else "Adicionar vínculo ao estudo",fields,initial_values)
            window.wait_window(dialog)
            if not dialog.result: return
            values=dialog.result
            try:
                start=iso_date_or_none(str(values.get("data_inicio") or ""),"Data inicial",required=True)
                end=iso_date_or_none(str(values.get("data_fim") or ""),"Data final")
                if end and start and end < start:
                    raise ValueError("A data final não pode anteceder a data inicial.")
                degree=int(values["especial_grau"]) if values.get("especial_grau") else None
                if degree not in (None,15,20,25):
                    raise ValueError("O grau especial deve ser 15, 20 ou 25.")
                category=str(values.get("categoria") or "COMUM").strip().upper()
                conversion_selected=bool(values.get("especial_conversao_confirmada"))
                if conversion_selected and category != "ESPECIAL":
                    raise ValueError("A conversão só pode ser selecionada em um vínculo da categoria ESPECIAL.")
                if conversion_selected and degree not in (15,20,25):
                    raise ValueError("Informe o grau especial (15, 20 ou 25 anos) antes de selecionar a conversão.")
                recognition_selected=bool(values.get("especial_reconhecimento_confirmado"))
                if recognition_selected and category != "ESPECIAL":
                    raise ValueError("A confirmação de atividade especial só pode ser usada em vínculo da categoria ESPECIAL.")
                if recognition_selected and degree not in (15,20,25):
                    raise ValueError("Informe o grau especial (15, 20 ou 25 anos) antes de confirmar a atividade especial.")
                included=bool(values.get("incluir_calculo"))
                if current:
                    record=dict(current)
                else:
                    negative_ids=[int(x.get("id")) for x in rows if int(x.get("id") or 0)<0]
                    local_id=min(negative_ids+[0])-1
                    record={
                        "id":local_id,
                        "cliente_id":snapshot.get("cliente_id"),
                        "nit_pis_pasep":None,"especie_beneficio":None,"situacao_beneficio":None,
                        "sequencia_cnis":None,"rural":0,"magisterio":0,"pcd":0,
                        "criado_em":self.db._now(),
                    }
                record.update({
                    "empregador":str(values.get("empregador") or "").strip() or None,
                    "cnpj":str(values.get("cnpj") or "").strip() or None,
                    "categoria":category,
                    "data_inicio":start,"data_fim":end,
                    "tipo_filiado":str(values.get("tipo_filiado") or "").strip() or None,
                    "cargo_funcao":str(values.get("cargo_funcao") or "").strip() or None,
                    "cbo":str(values.get("cbo") or "").strip() or None,
                    "indicador_cnis":str(values.get("indicador_cnis") or "").strip() or None,
                    "confianca_extracao":str(values.get("confianca_extracao") or "NAO_INFORMADA"),
                    "especial_grau":degree,
                    "especial_conversao_confirmada":1 if conversion_selected else 0,
                    "especial_reconhecimento_confirmado":1 if recognition_selected else 0,
                    "rural":1 if values.get("rural") else 0,
                    "magisterio":1 if values.get("magisterio") else 0,
                    "pcd":1 if values.get("pcd") else 0,
                    "incluir_calculo":1 if included else 0,
                    "status_revisao":"REVISADO" if included else "PENDENTE_CONFERENCIA",
                    "observacoes":str(values.get("observacoes") or "").strip() or None,
                    "atualizado_em":self.db._now(),
                })
                if current:
                    rows[rows.index(current)]=record
                else:
                    rows.append(record)
                new_hash=self.db.update_calculation_study_inputs(
                    study_id,snapshot,expected_sha256=study["snapshot_sha256"],
                    motivo="Edição de vínculo/período no editor do estudo",
                )
                study["snapshot_sha256"]=new_hash
                messagebox.showinfo("Vínculo salvo","A alteração foi salva em uma nova versão do estudo. O CNIS original permaneceu intacto.",parent=window)
                refresh(); on_change()
            except (ValueError,RuntimeError,LookupError,sqlite3.Error,TypeError) as exc:
                messagebox.showerror("Vínculo não salvo",str(exc),parent=window)
                # Recarrega a versão persistida para não manter uma edição local divergente.
                latest=self._study_snapshot_for_edit(study_id)
                snapshot.clear(); snapshot.update(latest["snapshot"])
                rows=snapshot.setdefault("vinculos",[])
                study["snapshot_sha256"]=latest["snapshot_sha256"]
                refresh()

        def delete() -> None:
            current=selected()
            if not current:
                messagebox.showinfo("Selecione um vínculo","Escolha um vínculo para excluir.",parent=window); return
            link_id=int(current["id"])
            salary_count=sum(1 for item in snapshot.get("remuneracoes",[]) if item.get("vinculo_id") is not None and int(item["vinculo_id"])==link_id)
            document_count=sum(1 for item in snapshot.get("documentos_atividade_especial",[]) if int(item.get("link_id") or item.get("vinculo_id") or 0)==link_id)
            message=(f"Excluir o vínculo #{link_id} desta fotografia? "
                     f"Também serão removidas {salary_count} remuneração(ões) associada(s) "
                     f"e {document_count} documento(s) técnico(s) ligado(s). "
                     "O cadastro e o CNIS originais não serão alterados.")
            if not messagebox.askyesno("Excluir vínculo do estudo",message,icon="warning",parent=window): return
            old=list(rows); old_docs=list(snapshot.get("documentos_atividade_especial") or [])
            rows[:]=[x for x in rows if int(x.get("id") or 0)!=link_id]
            snapshot["remuneracoes"]=[x for x in snapshot.get("remuneracoes",[]) if x.get("vinculo_id") is None or int(x.get("vinculo_id"))!=link_id]
            snapshot["documentos_atividade_especial"]=[x for x in old_docs if int(x.get("link_id") or x.get("vinculo_id") or 0)!=link_id]
            try:
                new_hash=self.db.update_calculation_study_inputs(
                    study_id,snapshot,expected_sha256=study["snapshot_sha256"],
                    motivo="Exclusão de vínculo e registros associados no estudo",
                )
                study["snapshot_sha256"]=new_hash
                messagebox.showinfo("Vínculo excluído","Uma nova versão foi criada; os registros originais continuam intactos.",parent=window)
                refresh(); on_change()
            except (ValueError,RuntimeError,LookupError,sqlite3.Error,TypeError) as exc:
                rows[:]=old
                snapshot["remuneracoes"]=list(study["snapshot"].get("remuneracoes") or [])
                snapshot["documentos_atividade_especial"]=old_docs
                messagebox.showerror("Vínculo não excluído",str(exc),parent=window)
                latest=self._study_snapshot_for_edit(study_id)
                snapshot.clear(); snapshot.update(latest["snapshot"])
                rows=snapshot.setdefault("vinculos",[])
                study["snapshot_sha256"]=latest["snapshot_sha256"]
                refresh()

        bar=tk.Frame(window,bg=BG)
        bar.pack(fill="x",padx=16,pady=(0,14))
        ttk.Button(bar,text="Adicionar vínculo",command=lambda:edit()).pack(side="left")
        ttk.Button(bar,text="Editar selecionado",command=lambda:edit(selected()) if selected() else messagebox.showinfo("Selecione um vínculo","Escolha um vínculo.",parent=window)).pack(side="left",padx=(7,0))
        ttk.Button(bar,text="Excluir selecionado",command=delete).pack(side="left",padx=(7,0))
        ttk.Button(bar,text="Fechar",command=window.destroy).pack(side="right")
        refresh()

    def _edit_study_remunerations(self, study_id: int, parent: tk.Misc, on_change: Any) -> None:
        """Edita salários por competência na fotografia versionada do estudo."""
        try:
            study=self._study_snapshot_for_edit(study_id)
        except (LookupError,ValueError,sqlite3.Error) as exc:
            messagebox.showerror("Estudo bloqueado",str(exc),parent=parent); return
        snapshot=json.loads(json.dumps(study["snapshot"],ensure_ascii=False))
        rows=snapshot.setdefault("remuneracoes",[])
        window=tk.Toplevel(parent)
        window.title(f"Remunerações do estudo #{study_id}")
        window.geometry("1060x600"); window.minsize(900,480); window.configure(bg=BG)
        tk.Label(window,text="Remunerações e competências deste estudo",bg=BG,fg=TEXT,font=("Segoe UI",15,"bold")).pack(anchor="w",padx=16,pady=(14,3))
        tk.Label(window,text=("Cadastre ou corrija competências e salários nesta fotografia. "
                              "O valor é armazenado em centavos; competência usa AAAA-MM. "
                              "O histórico preserva cada versão e não altera o CNIS original."),
                 bg=BG,fg=MUTED,wraplength=1000,justify="left",font=("Segoe UI",9)).pack(anchor="w",padx=16,pady=(0,10))
        frame=tk.Frame(window,bg=PANEL,highlightbackground=BORDER,highlightthickness=1); frame.pack(fill="both",expand=True,padx=16,pady=(0,10))
        columns=("id","competencia","valor","vinculo","indicador","status","descartar")
        tree=ttk.Treeview(frame,columns=columns,show="headings",height=13)
        for key,label,width in [
            ("id","ID",50),("competencia","Competência",105),("valor","Salário",125),
            ("vinculo","Vínculo",250),("indicador","Indicador CNIS",180),
            ("status","Validação",120),("descartar","Descartar",85)
        ]:
            tree.heading(key,text=label); tree.column(key,width=width,anchor="w")
        sy=ttk.Scrollbar(frame,orient="vertical",command=tree.yview); tree.configure(yscrollcommand=sy.set)
        tree.grid(row=0,column=0,sticky="nsew",padx=(8,0),pady=8); sy.grid(row=0,column=1,sticky="ns",pady=8)
        frame.grid_rowconfigure(0,weight=1); frame.grid_columnconfigure(0,weight=1)
        by_id:dict[str,dict[str,Any]]={}

        def link_options() -> tuple[list[str],dict[str,Optional[int]]]:
            values=["— Sem vínculo —"]; mapping={values[0]:None}
            for link in snapshot.get("vinculos",[]):
                label=f"#{link.get('id')} — {link.get('empregador') or link.get('categoria') or 'Vínculo'} ({formatar_data_br(link.get('data_inicio'))})"
                values.append(label); mapping[label]=int(link["id"])
            return values,mapping

        def refresh() -> None:
            tree.delete(*tree.get_children()); by_id.clear()
            for row in sorted(rows,key=lambda x:(str(x.get("competencia") or ""),int(x.get("id") or 0))):
                key=str(row["id"]); by_id[key]=row
                link=next((x for x in snapshot.get("vinculos",[]) if row.get("vinculo_id") is not None and int(x.get("id") or 0)==int(row["vinculo_id"])),None)
                label=(link or {}).get("empregador") or (f"#{link['id']}" if link else "—")
                salary_label = (
                    "salário não identificado"
                    if row.get("salario_contribuicao_ausente")
                    else _texto_centavos_seguro(row.get("valor_centavos"))
                )
                tree.insert("", "end", iid=key, values=(
                    key,row.get("competencia") or "—",
                    salary_label,
                    label,row.get("indicador_cnis") or "—",
                    row.get("status_validacao") or "PENDENTE",
                    "Sim" if row.get("descartar") else "Não",
                ))

        def selected() -> Optional[dict[str,Any]]:
            selection=tree.selection()
            return by_id.get(selection[0]) if selection else None

        def edit(current: Optional[dict[str,Any]]=None) -> None:
            options,mapping=link_options()
            initial=dict(current or {})
            selected_link=next((label for label,value in mapping.items() if value==initial.get("vinculo_id")),options[0])
            fields=[
                {"key":"competencia","label":"Competência","hint":"Formato AAAA-MM (ex.: 03/2018 = 2018-03)."},
                {"key":"valor","label":"Salário de contribuição","hint":"Informe em reais, ex.: 1.650,00; não use zero para salário ilegível."},
                {"key":"vinculo","label":"Vínculo associado","type":"combo","values":options,"default":options[0]},
                {"key":"indicador_cnis","label":"Indicador CNIS (código exato)"},
                {"key":"categoria_contribuicao","label":"Categoria do recolhimento","type":"combo","values":["","CONTRIBUINTE_INDIVIDUAL","CONTRIBUINTE_INDIVIDUAL_PRESTADOR_EMPRESA","CONTRIBUINTE_INDIVIDUAL_PRESTADOR_COOPERATIVA","FACULTATIVO","MEI","EMPREGADO","DOMESTICO","AVULSO","SEGURADO_ESPECIAL","SEGURADO_ESPECIAL_FACULTATIVO","NAO_IDENTIFICADA"]},
                {"key":"plano_contribuicao","label":"Plano/categoria de contribuição","type":"combo","values":["","CONTRIBUINTE_INDIVIDUAL_20","CONTRIBUINTE_INDIVIDUAL_11","CONTRIBUINTE_INDIVIDUAL_PRESTADOR_EMPRESA","CONTRIBUINTE_INDIVIDUAL_PRESTADOR_COOPERATIVA","FACULTATIVO_20","FACULTATIVO_11","FACULTATIVO_BAIXA_RENDA_5","MEI_5","OUTRO_OU_NAO_IDENTIFICADO"]},
                {"key":"carencia_confirmada","label":"Confirmar carência para CI/facultativo após conferir tempestividade","type":"check","check_text":"Conferi a primeira contribuição tempestiva e a regularidade legal aplicável"},
                {"key":"origem","label":"Origem do registro","type":"combo","values":["MANUAL","CNIS","DOCUMENTO","IMPORTADO","OUTRO"],"default":"MANUAL"},
                {"key":"status_validacao","label":"Conferência","type":"combo","values":["PENDENTE","REVISADO","DIVERGENTE","BLOQUEADO"],"default":"PENDENTE"},
                {"key":"descartar","label":"Descarte","type":"check","check_text":"Excluir esta competência da média"},
                {"key":"salario_contribuicao_ausente","label":"Salário ausente","type":"check","check_text":"O documento não informa salário legível"},
                {"key":"observacoes","label":"Observações / documento de origem","type":"text"},
            ]
            initial_values={
                "competencia":initial.get("competencia") or "",
                "valor":(
                    "" if initial.get("salario_contribuicao_ausente")
                    else _centavos_para_editor(initial.get("valor_centavos"))
                ),
                "vinculo":selected_link,
                "indicador_cnis":initial.get("indicador_cnis") or "",
                "categoria_contribuicao":initial.get("categoria_contribuicao") or "",
                "plano_contribuicao":initial.get("plano_contribuicao") or "",
                "carencia_confirmada":bool(initial.get("carencia_confirmada")),
                "origem":initial.get("origem") or "MANUAL",
                "status_validacao":initial.get("status_validacao") or "PENDENTE",
                "descartar":bool(initial.get("descartar")),
                "salario_contribuicao_ausente":bool(initial.get("salario_contribuicao_ausente")),
                "observacoes":initial.get("observacoes") or "",
            }
            dialog=FormDialog(window,"Editar remuneração do estudo" if current else "Adicionar remuneração ao estudo",fields,initial_values)
            window.wait_window(dialog)
            if not dialog.result:return
            values=dialog.result
            try:
                competence=month_or_raise(str(values.get("competencia") or ""))
                salary_missing=bool(values.get("salario_contribuicao_ausente"))
                cents=(
                    0 if salary_missing
                    else self.db.money_to_cents(str(values.get("valor") or ""))
                )
                link_id=mapping.get(str(values.get("vinculo") or options[0]))
                if current:
                    record=dict(current)
                else:
                    negative_ids=[int(x.get("id")) for x in rows if int(x.get("id") or 0)<0]
                    local_id=min(negative_ids+[0])-1
                    record={
                        "id":local_id,"cliente_id":snapshot.get("cliente_id"),
                        "sequencia_cnis":None,"criado_em":self.db._now(),
                    }
                record.update({
                    "competencia":competence,"valor_centavos":cents,
                    "vinculo_id":link_id,
                    "indicador_cnis":str(values.get("indicador_cnis") or "").strip() or None,
                    "categoria_contribuicao":str(values.get("categoria_contribuicao") or "").strip() or None,
                    "plano_contribuicao":str(values.get("plano_contribuicao") or "").strip() or None,
                    "carencia_confirmada":1 if values.get("carencia_confirmada") else 0,
                    "origem":str(values.get("origem") or "MANUAL").upper(),
                    "status_validacao":str(values.get("status_validacao") or "PENDENTE").upper(),
                    "descartar":1 if values.get("descartar") else 0,
                    "salario_contribuicao_ausente":1 if salary_missing else 0,
                    "observacoes":str(values.get("observacoes") or "").strip() or None,
                    "atualizado_em":self.db._now(),
                })
                if current: rows[rows.index(current)]=record
                else: rows.append(record)
                new_hash=self.db.update_calculation_study_inputs(
                    study_id,snapshot,expected_sha256=study["snapshot_sha256"],
                    motivo="Edição de remuneração/competência no editor do estudo",
                )
                study["snapshot_sha256"]=new_hash
                messagebox.showinfo("Remuneração salva","A competência foi salva em uma nova versão. O CNIS original permaneceu intacto.",parent=window)
                refresh(); on_change()
            except (ValueError,RuntimeError,LookupError,sqlite3.Error,TypeError) as exc:
                messagebox.showerror("Remuneração não salva",str(exc),parent=window)
                latest=self._study_snapshot_for_edit(study_id)
                snapshot.clear(); snapshot.update(latest["snapshot"])
                rows=snapshot.setdefault("remuneracoes",[])
                study["snapshot_sha256"]=latest["snapshot_sha256"]
                refresh()

        def delete() -> None:
            current=selected()
            if not current:
                messagebox.showinfo("Selecione uma remuneração","Escolha uma competência.",parent=window); return
            if not messagebox.askyesno(
                "Excluir remuneração do estudo",
                f"Excluir a remuneração #{current.get('id')} da fotografia deste estudo? "
                "A competência continuará no cadastro/CNIS original.",
                icon="warning",parent=window,
            ):return
            old=list(rows); rows[:]=[x for x in rows if int(x.get("id") or 0)!=int(current["id"])]
            try:
                new_hash=self.db.update_calculation_study_inputs(
                    study_id,snapshot,expected_sha256=study["snapshot_sha256"],
                    motivo="Exclusão de remuneração no estudo",
                )
                study["snapshot_sha256"]=new_hash
                messagebox.showinfo("Remuneração excluída","Uma nova versão foi criada; o registro original continua intacto.",parent=window)
                refresh(); on_change()
            except (ValueError,RuntimeError,LookupError,sqlite3.Error,TypeError) as exc:
                rows[:]=old
                messagebox.showerror("Remuneração não excluída",str(exc),parent=window)
                latest=self._study_snapshot_for_edit(study_id)
                snapshot.clear(); snapshot.update(latest["snapshot"])
                rows=snapshot.setdefault("remuneracoes",[])
                study["snapshot_sha256"]=latest["snapshot_sha256"]
                refresh()

        bar=tk.Frame(window,bg=BG); bar.pack(fill="x",padx=16,pady=(0,14))
        ttk.Button(bar,text="Adicionar remuneração",command=lambda:edit()).pack(side="left")
        ttk.Button(bar,text="Editar selecionada",command=lambda:edit(selected()) if selected() else messagebox.showinfo("Selecione uma remuneração","Escolha uma competência.",parent=window)).pack(side="left",padx=(7,0))
        ttk.Button(bar,text="Excluir selecionada",command=delete).pack(side="left",padx=(7,0))
        ttk.Button(bar,text="Fechar",command=window.destroy).pack(side="right")
        refresh()

    def _show_calculation_study_versions(self, study_id: int, parent: tk.Misc, on_change: Any) -> None:
        """Exibe as versões anteriores e o estado atual da fotografia do estudo."""
        try:
            versions=self.db.list_calculation_study_versions(study_id)
        except (LookupError,sqlite3.Error,ValueError,json.JSONDecodeError) as exc:
            messagebox.showerror("Histórico indisponível",str(exc),parent=parent); return
        window=tk.Toplevel(parent); window.title(f"Histórico do estudo #{study_id}")
        window.geometry("960x560"); window.minsize(800,440); window.configure(bg=BG)
        tk.Label(window,text=f"Histórico de versões — estudo #{study_id}",bg=BG,fg=TEXT,font=("Segoe UI",15,"bold")).pack(anchor="w",padx=16,pady=(14,4))
        tk.Label(window,text="Cada salvamento cria uma fotografia imutável. Versões anteriores permanecem guardadas para auditoria.",bg=BG,fg=MUTED,font=("Segoe UI",9)).pack(anchor="w",padx=16,pady=(0,10))
        frame=tk.Frame(window,bg=PANEL,highlightbackground=BORDER,highlightthickness=1); frame.pack(fill="both",expand=True,padx=16,pady=(0,10))
        columns=("versao","criado","motivo","vinculos","salarios","hash","integridade")
        tree=ttk.Treeview(frame,columns=columns,show="headings",height=12)
        for key,label,width in [
            ("versao","Versão",70),("criado","Criada em",155),("motivo","Motivo",250),
            ("vinculos","Vínculos",80),("salarios","Remunerações",100),
            ("hash","SHA-256",190),("integridade","Integridade",90)
        ]:
            tree.heading(key,text=label); tree.column(key,width=width,anchor="w")
        sy=ttk.Scrollbar(frame,orient="vertical",command=tree.yview); tree.configure(yscrollcommand=sy.set)
        tree.grid(row=0,column=0,sticky="nsew",padx=(8,0),pady=8); sy.grid(row=0,column=1,sticky="ns",pady=8)
        frame.grid_rowconfigure(0,weight=1); frame.grid_columnconfigure(0,weight=1)
        versions_by_id={}
        for item in versions:
            key=str(item["numero_versao"]); versions_by_id[key]=item
            snap=item["snapshot"]
            tree.insert("", "end",iid=key,values=(
                key,item["criado_em"],item["motivo"],
                len(snap.get("vinculos") or []),len(snap.get("remuneracoes") or []),
                str(item["snapshot_sha256"])[:18]+"…",
                "OK" if item["integridade_ok"] else "FALHA",
            ))
        detail=tk.Text(window,height=6,wrap="word",bg=PANEL,fg=TEXT,relief="solid",bd=1,font=("Segoe UI",9))
        detail.pack(fill="x",padx=16,pady=(0,10))
        def show_version(_event:Any=None)->None:
            selection=tree.selection()
            if not selection:return
            item=versions_by_id.get(selection[0])
            if not item:return
            snap=item["snapshot"]
            details=[
                f"Versão {item['numero_versao']} — {item['motivo']}",
                f"Vínculos: {len(snap.get('vinculos') or [])}; remunerações: {len(snap.get('remuneracoes') or [])}; documentos técnicos: {len(snap.get('documentos_atividade_especial') or [])}",
                f"Hash: {item['snapshot_sha256']}",
                "Integridade: "+("OK" if item["integridade_ok"] else "FALHA"),
            ]
            detail.configure(state="normal"); detail.delete("1.0","end"); detail.insert("1.0","\n".join(details)); detail.configure(state="disabled")
        tree.bind("<<TreeviewSelect>>",show_version)
        ttk.Button(window,text="Fechar",command=window.destroy).pack(anchor="e",padx=16,pady=(0,14))
        if versions and tree.get_children():
            first=tree.get_children()[0]; tree.selection_set(first); show_version()

    def _simulate_pre_registration_cnis_correction(self) -> None:
        """Acumula correções hipotéticas e recalcula o estudo CNIS sem cadastro."""
        pending = getattr(self, "pending_cnis_registration", None)
        if not pending:
            messagebox.showinfo("Prévia indisponível", "Analise um CNIS antes de simular correções.", parent=self.root)
            return

        base_snapshot = pending["snapshot_cnis"]
        existing_operations = list(pending.get("correction_operations") or [])
        target_options = ["NOVO — adicionar registro hipotético"]
        target_map = {target_options[0]: {"alvo_tipo": "NOVO", "alvo_id": None}}
        # Use a fotografia hipotética ativa para exibir também os registros
        # incluídos em operações anteriores. Os IDs negativos são estáveis,
        # pois o cenário cumulativo é reaplicado sempre a partir da base original.
        active_snapshot = pending.get("hypothetical_snapshot") or base_snapshot

        for row in active_snapshot["vinculos"]:
            hypothetical_label = " HIPOTÉTICO" if row.get("origem_cenario") else ""
            label = (
                f"VÍNCULO{hypothetical_label} #{row['id']} — {row.get('empregador') or row.get('categoria') or 'Vínculo'} "
                f"({formatar_data_br(row.get('data_inicio'), 'sem início')} a "
                f"{formatar_data_br(row.get('data_fim'), 'em aberto')})"
            )
            target_options.append(label)
            target_map[label] = {"alvo_tipo": "VINCULO", "alvo_id": int(row["id"])}
        for row in active_snapshot["remuneracoes"]:
            amount = (
                "salário não identificado"
                if row.get("salario_contribuicao_ausente")
                else _texto_centavos_seguro(row.get("valor_centavos"))
            )
            hypothetical_label = " HIPOTÉTICA" if row.get("origem_cenario") else ""
            label = f"REMUNERAÇÃO{hypothetical_label} #{row['id']} — {row.get('competencia') or 'sem competência'} ({amount})"
            target_options.append(label)
            target_map[label] = {"alvo_tipo": "REMUNERACAO", "alvo_id": int(row["id"])}

        action_labels = {
            "Adicionar vínculo hipotético informado pelo segurado": "INCLUIR_VINCULO_HIPOTETICO",
            "Adicionar competência/salário hipotético": "INCLUIR_REMUNERACAO_HIPOTETICA",
            "Excluir vínculo apenas da hipótese": "EXCLUIR_VINCULO_DO_CENARIO",
            "Corrigir data inicial do vínculo": "CORRIGIR_DATA_INICIO_VINCULO",
            "Corrigir data final do vínculo": "CORRIGIR_DATA_FIM_VINCULO",
            "Corrigir categoria do vínculo": "CORRIGIR_CATEGORIA_VINCULO",
            "Corrigir tipo de filiado (empregado/CI/facultativo etc.)": "CORRIGIR_TIPO_FILIADO",
            "Corrigir grau de atividade especial (15/20/25)": "CORRIGIR_GRAU_ESPECIAL",
            "Considerar vínculo revisado nesta hipótese": "REVISAR_VINCULO",
            "Excluir remuneração apenas da hipótese": "EXCLUIR_REMUNERACAO_DO_CENARIO",
            "Corrigir salário de contribuição": "CORRIGIR_VALOR_REMUNERACAO",
            "Corrigir competência da remuneração": "CORRIGIR_COMPETENCIA_REMUNERACAO",
            "Reassociar remuneração a outro vínculo": "REASSOCIAR_REMUNERACAO",
            "Considerar remuneração revisada nesta hipótese": "REVISAR_REMUNERACAO",
            "Confirmar carência da competência (hipótese)": "CONFIRMAR_CARENCIA_REMUNERACAO",
            "Classificar plano de contribuição da competência (hipótese)": "CORRIGIR_PLANO_CONTRIBUICAO",
            "Retirar indicador exato somente da hipótese": "REMOVER_INDICADOR_CNIS",
        }
        fields = [
            {"key": "acao", "label": "O que deseja simular?", "type": "combo", "values": list(action_labels),
             "hint": "A operação altera apenas o cenário, nunca o CNIS original."},
            {"key": "alvo", "label": "Registro do CNIS", "type": "combo", "values": target_options,
             "hint": "Para adicionar um registro novo, escolha a primeira opção."},
            {"key": "valor", "label": "Novo valor / data / categoria / indicador",
             "hint": "Data DD/MM/AAAA; salário em R$; competência AAAA-MM; grau 15/20/25."},
            {"key": "nome", "label": "Nome do cenário", "default": "CNIS corrigido — hipótese do advogado"},
            {"key": "responsavel", "label": "Responsável", "default": "Advogado responsável"},
            {"key": "justificativa", "label": "Justificativa", "type": "text",
             "hint": "Explique o que foi informado ou qual problema deseja simular."},
            {"key": "fundamento", "label": "Fundamento normativo (opcional)", "type": "text"},
            {"key": "prova", "label": "Prova / referência (opcional)", "type": "text",
             "hint": "Não precisa anexar outro documento para esta prévia. Sem referência, ficará pendente de comprovação."},
        ]
        dialog = FormDialog(self.root, "Acerto hipotético — recalcular sem alterar o CNIS", fields)
        self.root.wait_window(dialog)
        if not dialog.result:
            return

        values = dialog.result
        action = action_labels.get(str(values.get("acao") or ""))
        target = target_map.get(str(values.get("alvo") or ""))
        if not action or not target:
            messagebox.showerror("Dados incompletos", "Escolha a operação e o registro.", parent=self.root)
            return

        target_type = str(target["alvo_tipo"])
        target_id = target.get("alvo_id")
        add_target = action in {"INCLUIR_VINCULO_HIPOTETICO", "INCLUIR_REMUNERACAO_HIPOTETICA"}
        if add_target and target_type != "NOVO":
            messagebox.showerror("Registro incompatível", "Para adicionar, escolha a opção NOVO.", parent=self.root)
            return
        if not add_target:
            required = {
                "EXCLUIR_VINCULO_DO_CENARIO": "VINCULO",
                "CORRIGIR_DATA_INICIO_VINCULO": "VINCULO",
                "CORRIGIR_DATA_FIM_VINCULO": "VINCULO",
                "CORRIGIR_CATEGORIA_VINCULO": "VINCULO",
                "CORRIGIR_TIPO_FILIADO": "VINCULO",
                "CORRIGIR_GRAU_ESPECIAL": "VINCULO",
                "REVISAR_VINCULO": "VINCULO",
                "EXCLUIR_REMUNERACAO_DO_CENARIO": "REMUNERACAO",
                "CORRIGIR_VALOR_REMUNERACAO": "REMUNERACAO",
                "CORRIGIR_COMPETENCIA_REMUNERACAO": "REMUNERACAO",
                "REASSOCIAR_REMUNERACAO": "REMUNERACAO",
                "REVISAR_REMUNERACAO": "REMUNERACAO",
                "CONFIRMAR_CARENCIA_REMUNERACAO": "REMUNERACAO",
                "CORRIGIR_PLANO_CONTRIBUICAO": "REMUNERACAO",
            }.get(action)
            if required and target_type != required:
                messagebox.showerror("Registro incompatível", "A operação não corresponde ao tipo do registro.", parent=self.root)
                return

        raw = str(values.get("valor") or "").strip()
        try:
            parsed_value: Any = raw or None
            if action in {"CORRIGIR_DATA_INICIO_VINCULO", "CORRIGIR_DATA_FIM_VINCULO"}:
                parsed_value = iso_date_or_none(raw, "Data do vínculo") if raw else None
                if action == "CORRIGIR_DATA_INICIO_VINCULO" and not parsed_value:
                    raise ValueError("Informe a data inicial.")
            elif action == "CORRIGIR_VALOR_REMUNERACAO":
                parsed_value = self.db.money_to_cents(raw)
            elif action == "CORRIGIR_GRAU_ESPECIAL":
                parsed_value = int(raw)
            elif action == "REASSOCIAR_REMUNERACAO":
                parsed_value = int(raw.replace("#", "").strip())
            elif action == "CORRIGIR_COMPETENCIA_REMUNERACAO":
                parsed_value = raw
            elif action in {"CORRIGIR_CATEGORIA_VINCULO", "CORRIGIR_TIPO_FILIADO"}:
                parsed_value = raw.upper()
            elif action == "CONFIRMAR_CARENCIA_REMUNERACAO":
                parsed_value = True
            elif action == "CORRIGIR_PLANO_CONTRIBUICAO":
                plan_options = {
                    "Empregado": "EMPREGADO",
                    "Empregado doméstico": "EMPREGADO_DOMESTICO",
                    "Trabalhador avulso": "TRABALHADOR_AVULSO",
                    "Contribuinte individual — normal (20%)": "CONTRIBUINTE_INDIVIDUAL_20",
                    "Contribuinte individual — simplificado (11%)": "CONTRIBUINTE_INDIVIDUAL_11",
                    "Contribuinte individual — prestador de serviço à empresa": "CONTRIBUINTE_INDIVIDUAL_PRESTADOR_EMPRESA",
                    "Contribuinte individual — associado/prestador por cooperativa": "CONTRIBUINTE_INDIVIDUAL_PRESTADOR_COOPERATIVA",
                    "Facultativo — normal (20%)": "FACULTATIVO_20",
                    "Facultativo — simplificado (11%)": "FACULTATIVO_11",
                    "Facultativo baixa renda (5%)": "FACULTATIVO_BAIXA_RENDA_5",
                    "MEI (5%)": "MEI_5",
                    "Segurado especial": "SEGURADO_ESPECIAL",
                }
                plan_dialog = FormDialog(
                    self.root,
                    "Classificar plano da competência — hipótese",
                    [{
                        "key": "plano",
                        "label": "Enquadramento previdenciário informado",
                        "type": "combo",
                        "values": list(plan_options),
                        "hint": (
                            "Selecione somente após conferir a categoria e o código de recolhimento. "
                            "A escolha altera apenas a hipótese e não comprova pagamento nem enquadramento administrativo."
                        ),
                    }],
                )
                self.root.wait_window(plan_dialog)
                if not plan_dialog.result:
                    return
                selected_label = str(plan_dialog.result.get("plano") or "")
                if selected_label not in plan_options:
                    raise ValueError("Selecione um plano de contribuição válido.")
                parsed_value = plan_options[selected_label]
            elif action == "REMOVER_INDICADOR_CNIS":
                parsed_value = raw.upper()
            elif action in {
                "EXCLUIR_VINCULO_DO_CENARIO", "REVISAR_VINCULO",
                "EXCLUIR_REMUNERACAO_DO_CENARIO", "REVISAR_REMUNERACAO",
            }:
                parsed_value = None
            elif action == "INCLUIR_VINCULO_HIPOTETICO":
                add_fields = [
                    {"key": "descricao", "label": "Empregador / descrição do período"},
                    {"key": "categoria", "label": "Categoria", "type": "combo",
                     "values": ["COMUM", "RECOLHIMENTO", "ESPECIAL", "RURAL", "PCD", "MAGISTERIO"]},
                    {"key": "data_inicio", "label": "Data inicial", "hint": "DD/MM/AAAA"},
                    {"key": "data_fim", "label": "Data final (opcional)", "hint": "DD/MM/AAAA"},
                    {
                        "key": "tipo_filiado",
                        "label": "Tipo de filiado (quando conhecido)",
                        "type": "combo",
                        "values": [
                            "NAO_INFORMADO", "EMPREGADO", "EMPREGADO_DOMESTICO",
                            "CONTRIBUINTE_INDIVIDUAL", "FACULTATIVO",
                            "TRABALHADOR_AVULSO", "SEGURADO_ESPECIAL",
                        ],
                        "default": "NAO_INFORMADO",
                    },
                    {"key": "especial_grau", "label": "Grau especial 15/20/25 (se especial)"},
                ]
                add_dialog = FormDialog(self.root, "Adicionar período hipotético", add_fields)
                self.root.wait_window(add_dialog)
                if not add_dialog.result:
                    return
                data_add = add_dialog.result
                start_date = iso_date_or_none(str(data_add.get("data_inicio") or ""), "Data inicial", required=True)
                end_date = iso_date_or_none(str(data_add.get("data_fim") or ""), "Data final")
                grade_raw = str(data_add.get("especial_grau") or "").strip()
                parsed_value = {
                    "descricao": str(data_add.get("descricao") or "").strip() or "Período informado pelo segurado",
                    "categoria": str(data_add.get("categoria") or "COMUM").upper(),
                    "data_inicio": str(start_date),
                    "data_fim": end_date,
                    "tipo_filiado": (
                        str(data_add.get("tipo_filiado") or "").strip().upper()
                        if str(data_add.get("tipo_filiado") or "").strip().upper() not in {"", "NAO_INFORMADO"}
                        else None
                    ),
                    "especial_grau": int(grade_raw) if grade_raw else None,
                }
            elif action == "INCLUIR_REMUNERACAO_HIPOTETICA":
                link_options = ["Sem vínculo específico"]
                link_option_ids: dict[str, Optional[int]] = {link_options[0]: None}
                for link_row in active_snapshot["vinculos"]:
                    label = (
                        f"#{link_row['id']} — {link_row.get('empregador') or link_row.get('categoria') or 'Vínculo'} "
                        f"({formatar_data_br(link_row.get('data_inicio'), 'sem início')})"
                    )
                    if link_row.get("origem_cenario"):
                        label += " [HIPOTÉTICO]"
                    link_options.append(label)
                    link_option_ids[label] = int(link_row["id"])
                add_fields = [
                    {"key": "competencia", "label": "Competência", "hint": "AAAA-MM"},
                    {"key": "valor", "label": "Salário de contribuição", "hint": "R$ 1.500,00"},
                    {
                        "key": "vinculo_id",
                        "label": "Vínculo associado (opcional)",
                        "type": "combo",
                        "values": link_options,
                        "default": link_options[0],
                        "hint": "Selecione inclusive um vínculo hipotético adicionado nesta mesma simulação.",
                    },
                ]
                add_dialog = FormDialog(self.root, "Adicionar competência hipotética", add_fields)
                self.root.wait_window(add_dialog)
                if not add_dialog.result:
                    return
                data_add = add_dialog.result
                month = str(data_add.get("competencia") or "").strip()
                amount = self.db.money_to_cents(str(data_add.get("valor") or ""))
                link_choice = str(data_add.get("vinculo_id") or link_options[0])
                if link_choice not in link_option_ids:
                    raise ValueError("Selecione um vínculo válido para associar a competência.")
                parsed_value = {
                    "competencia": month,
                    "valor_centavos": amount,
                    "vinculo_id": link_option_ids[link_choice],
                }

            operation = {
                "acao": action,
                "alvo_tipo": "NOVO" if add_target else target_type,
                "alvo_id": None if add_target else target_id,
                "valor": parsed_value,
                "justificativa": values.get("justificativa") or "Hipótese preliminar informada pelo segurado para medir o impacto no cálculo.",
                "fundamento_normativo": values.get("fundamento") or "",
                "documento_prova": values.get("prova") or "",
            }
            operations = existing_operations + [operation]
            scenario = criar_cenario_acerto(
                base_snapshot,
                nome=str(values.get("nome") or "CNIS corrigido — hipótese do advogado"),
                responsavel=str(values.get("responsavel") or "Advogado responsável"),
                operacoes=operations,
                descricao="Cenário hipotético cumulativo; cada operação exige conferência profissional.",
            )
            hypothetical = aplicar_cenario_acerto(base_snapshot, scenario)
            hypothetical["origem_extracao"] = "CNIS_PREVIA_SEM_CADASTRO"

            hypothetical_snapshot = deepcopy(pending["study_snapshot_original"])
            hypothetical_snapshot["vinculos"] = deepcopy(hypothetical["vinculos"])
            hypothetical_snapshot["remuneracoes"] = deepcopy(hypothetical["remuneracoes"])
            hypothetical_snapshot["documentos_atividade_especial"] = []
            hypothetical_snapshot["origem_extracao"] = "CNIS_PREVIA_SEM_CADASTRO"
            hypothetical_snapshot["cenario"] = deepcopy(hypothetical["cenario"])
            hypothetical_snapshot["alteracoes"] = deepcopy(hypothetical["alteracoes"])

            hypothetical_result = analisar_cliente(
                self.db, None, pending["data_referencia"],
                modo_automatico=True,
                snapshot_cnis=hypothetical_snapshot,
                snapshot_segurado=pending["snapshot_segurado"],
            )

            study_id = int(pending["study_id"])
            current_study = self.db.get_calculation_study(study_id)
            new_hash = self.db.update_calculation_study_inputs(
                study_id, hypothetical_snapshot,
                expected_sha256=str(current_study["snapshot_sha256"]),
                motivo=f"Hipóteses de acerto CNIS — {len(operations)} operação(ões)",
            )
            result_snapshot = montar_snapshot_calculo(hypothetical_result)
            result_snapshot["id_estudo"] = study_id
            result_snapshot["hash_fotografia_entrada"] = new_hash
            result_snapshot["natureza_resultado"] = "PREVIA_HIPOTETICA_CNIS"
            self.db.save_calculation_study_result(study_id, result_snapshot, status="EM_ANALISE")
        except (ValueError, LookupError, sqlite3.Error, TypeError, RuntimeError) as exc:
            messagebox.showerror(
                "Não foi possível recalcular a hipótese",
                f"Nenhum dado do CNIS original foi alterado.\n\n{type(exc).__name__}: {exc}",
                parent=self.root,
            )
            return

        pending["correction_operations"] = deepcopy(operations)
        pending["scenario"] = deepcopy(scenario)
        pending["hypothetical_snapshot"] = deepcopy(hypothetical_snapshot)
        pending["hypothetical_calculation"] = hypothetical_result
        pending["study_snapshot"] = deepcopy(hypothetical_snapshot)
        pending["study_snapshot_sha256"] = new_hash
        if getattr(self, "cnis_reset_pending_button", None):
            self.cnis_reset_pending_button.configure(state="normal")
        extra = list(pending.get("warnings") or [])
        extra.extend(hypothetical_result.get("avisos") or [])
        extra.append(
            "CENÁRIO HIPOTÉTICO DO ADVOGADO: o resultado usa as alterações informadas. "
            "O CNIS original permanece preservado e as hipóteses não são fatos comprovados."
        )
        self._render_calculation_result(hypothetical_result, client_id=None, extra_warnings=extra)
        self._show_pre_registration_cnis_comparison(pending["calculation"], hypothetical_result, scenario)
        self._show_cnis_analysis_workspace(
            pending["result"], hypothetical_result, hypothetical_snapshot
        )

    def _show_pre_registration_cnis_comparison(
        self,
        original_result: dict[str, Any],
        hypothetical_result: dict[str, Any],
        scenario: dict[str, Any],
    ) -> None:
        """Mostra o impacto das hipóteses no cálculo preliminar."""
        window = tk.Toplevel(self.root)
        window.title("CNIS original x CNIS hipoteticamente corrigido")
        window.geometry("1020x700")
        window.minsize(840, 540)
        window.configure(bg=BG)
        tk.Label(
            window, text="Comparação — CNIS original x cenário ajustado",
            bg=BG, fg=TEXT, font=("Segoe UI", 15, "bold"),
        ).pack(anchor="w", padx=18, pady=(16, 4))
        tk.Label(
            window,
            text="O cenário ajustado representa hipóteses do advogado. Não altera o PDF original, não cria cliente e não comprova o acerto.",
            bg=BG, fg=MUTED, font=("Segoe UI", 9), wraplength=960, justify="left",
        ).pack(anchor="w", padx=18, pady=(0, 12))

        frame = tk.Frame(window, bg=PANEL, highlightbackground=BORDER, highlightthickness=1, padx=12, pady=12)
        frame.pack(fill="x", padx=18, pady=(0, 10))
        headings = ["Indicador", "CNIS original", "Hipótese ajustada", "Diferença"]
        for col, heading in enumerate(headings):
            tk.Label(frame, text=heading, bg=PANEL, fg=MUTED, font=("Segoe UI", 8, "bold")).grid(
                row=0, column=col, sticky="w", padx=6, pady=(0, 8)
            )
        frame.grid_columnconfigure((1, 2, 3), weight=1)
        metrics = [
            ("Tempo contado", original_result.get("tempo_anos_decimal", 0), hypothetical_result.get("tempo_anos_decimal", 0), "anos"),
            ("Carência", original_result.get("carencia_meses", 0), hypothetical_result.get("carencia_meses", 0), "meses"),
            ("Vínculos selecionados", original_result.get("vinculos_selecionados", 0), hypothetical_result.get("vinculos_selecionados", 0), ""),
            ("Remunerações consideradas", original_result.get("remuneracoes_revisadas", 0), hypothetical_result.get("remuneracoes_revisadas", 0), ""),
        ]
        for row_index, (label, before, after, suffix) in enumerate(metrics, start=1):
            a, b = Decimal(str(before or 0)), Decimal(str(after or 0))
            before_text = f"{a:.2f}".replace(".", ",") if suffix == "anos" else str(int(a))
            after_text = f"{b:.2f}".replace(".", ",") if suffix == "anos" else str(int(b))
            delta = b - a
            delta_text = (f"{delta:+.2f}".replace(".", ",") + " " + suffix) if suffix == "anos" else f"{int(delta):+d} {suffix}".strip()
            for col, value in enumerate((label, before_text, after_text, delta_text)):
                tk.Label(
                    frame, text=value, bg=PANEL, fg=ACCENT if col == 3 else TEXT,
                    font=("Segoe UI", 9, "bold" if col == 0 else "normal"),
                ).grid(row=row_index, column=col, sticky="w", padx=6, pady=5)

        original_rules = {r.regra for r in original_result.get("regras", []) if r.elegivel}
        adjusted_rules = {r.regra for r in hypothetical_result.get("regras", []) if r.elegivel}
        lines = [
            f"Cenário: {scenario.get('nome')}",
            f"Responsável: {scenario.get('responsavel')}",
            "",
            "ALTERAÇÕES SIMULADAS",
        ]
        for idx, op in enumerate(scenario.get("operacoes") or [], start=1):
            lines.extend([
                f"{idx}. {op.get('acao')}",
                f"   Alvo: {op.get('alvo_tipo')} #{op.get('alvo_id') or 'novo'}",
                f"   Valor aplicado: {json.dumps(op.get('valor'), ensure_ascii=False, default=str)}",
                f"   Justificativa: {op.get('justificativa')}",
                f"   Fundamento: {op.get('fundamento_normativo')}",
                f"   Prova: {op.get('documento_prova')}",
                f"   Situação da prova: {op.get('situacao_prova') or 'REFERENCIA_INFORMADA'}",
            ])
        lines.extend([
            "",
            "REGRAS COM REQUISITOS ATENDIDOS",
            "Passaram a atender: " + (", ".join(sorted(adjusted_rules - original_rules)) or "nenhuma"),
            "Deixaram de atender: " + (", ".join(sorted(original_rules - adjusted_rules)) or "nenhuma"),
            "",
            "RMI: continua indisponível/não homologada para uso profissional definitivo nesta versão.",
            f"Hash do cenário: {scenario.get('hash_cenario')}",
            "As hipóteses podem ser acumuladas, recalculadas ou descartadas voltando à fotografia original.",
        ])
        detail = tk.Text(window, height=20, wrap="word", bg=PANEL, fg=TEXT, relief="solid", bd=1, font=("Segoe UI", 9), padx=10, pady=8)
        detail.pack(fill="both", expand=True, padx=18, pady=(0, 12))
        detail.insert("1.0", "\n".join(lines))
        detail.configure(state="disabled")
        ttk.Button(window, text="Fechar", command=window.destroy).pack(anchor="e", padx=18, pady=(0, 16))

    def _reset_pre_registration_cnis_corrections(self) -> None:
        """Restaura a fotografia original do CNIS em nova versão do estudo."""
        pending = getattr(self, "pending_cnis_registration", None)
        if not pending or not pending.get("study_id"):
            return
        if not pending.get("correction_operations"):
            messagebox.showinfo("CNIS original", "Não há hipóteses de acerto para desfazer.", parent=self.root)
            return
        try:
            study_id = int(pending["study_id"])
            current = self.db.get_calculation_study(study_id)
            original_snapshot = deepcopy(pending["study_snapshot_original"])
            new_hash = self.db.update_calculation_study_inputs(
                study_id, original_snapshot,
                expected_sha256=str(current["snapshot_sha256"]),
                motivo="Retorno à fotografia original do CNIS",
            )
            result_snapshot = montar_snapshot_calculo(pending["calculation"])
            result_snapshot["id_estudo"] = study_id
            result_snapshot["hash_fotografia_entrada"] = new_hash
            result_snapshot["natureza_resultado"] = "PREVIA_AUTOMATICA_CNIS_SEM_CADASTRO"
            self.db.save_calculation_study_result(study_id, result_snapshot, status="EM_ANALISE")
        except (ValueError, LookupError, sqlite3.Error, TypeError, RuntimeError) as exc:
            messagebox.showerror(
                "Não foi possível restaurar o CNIS original",
                f"O estudo foi preservado e o CNIS original não foi alterado.\n\n{type(exc).__name__}: {exc}",
                parent=self.root,
            )
            return

        pending["study_snapshot"] = original_snapshot
        pending["study_snapshot_sha256"] = new_hash
        pending["correction_operations"] = []
        pending["hypothetical_snapshot"] = None
        pending["hypothetical_calculation"] = None
        pending["scenario"] = None
        self.show_calculos()

    def _simulate_cnis_correction(self) -> None:
        """Compara uma hipótese documentada sem alterar o CNIS nem o banco original."""
        pending = getattr(self, "pending_cnis_registration", None)
        if pending and not self.selected_client_id:
            self._simulate_pre_registration_cnis_correction()
            return
        if not self.selected_client_id or not self.selected_client:
            messagebox.showwarning(
                "Selecione um cliente",
                "Selecione um cliente antes de simular o acerto do CNIS.",
                parent=self.root,
            )
            return

        client_id = int(self.selected_client_id)
        try:
            snapshot = capturar_snapshot_cnis(self.db, client_id)
        except (ValueError, LookupError, sqlite3.Error) as exc:
            messagebox.showerror("Não foi possível ler o CNIS", str(exc), parent=self.root)
            return

        target_options: list[str] = []
        target_map: dict[str, dict[str, Any]] = {}
        for row in snapshot["vinculos"]:
            employer = str(row.get("empregador") or row.get("categoria") or "Vínculo")
            label = (
                f"VÍNCULO #{row['id']} — {employer} "
                f"({formatar_data_br(row.get('data_inicio'), 'sem início')} a {formatar_data_br(row.get('data_fim'), 'em aberto')})"
            )
            target_options.append(label)
            target_map[label] = {"alvo_tipo": "VINCULO", "alvo_id": int(row["id"])}
        for row in snapshot["remuneracoes"]:
            amount_label = (
                "salário não identificado"
                if row.get("salario_contribuicao_ausente")
                else _texto_centavos_seguro(row.get("valor_centavos"))
            )
            label = (
                f"REMUNERAÇÃO #{row['id']} — {row.get('competencia') or 'sem competência'} "
                f"({amount_label})"
            )
            target_options.append(label)
            target_map[label] = {"alvo_tipo": "REMUNERACAO", "alvo_id": int(row["id"])}

        if not target_options:
            messagebox.showinfo(
                "CNIS sem registros",
                "Não há vínculos ou remunerações cadastrados para criar uma hipótese de acerto.",
                parent=self.root,
            )
            return

        action_labels = {
            "Excluir vínculo somente neste cenário": "EXCLUIR_VINCULO_DO_CENARIO",
            "Corrigir data inicial do vínculo": "CORRIGIR_DATA_INICIO_VINCULO",
            "Corrigir data final do vínculo": "CORRIGIR_DATA_FIM_VINCULO",
            "Corrigir categoria do vínculo": "CORRIGIR_CATEGORIA_VINCULO",
            "Corrigir tipo de filiado": "CORRIGIR_TIPO_FILIADO",
            "Corrigir grau de atividade especial (15/20/25)": "CORRIGIR_GRAU_ESPECIAL",
            "Marcar vínculo como revisado nesta hipótese": "REVISAR_VINCULO",
            "Excluir remuneração somente neste cenário": "EXCLUIR_REMUNERACAO_DO_CENARIO",
            "Corrigir valor da remuneração": "CORRIGIR_VALOR_REMUNERACAO",
            "Corrigir competência da remuneração": "CORRIGIR_COMPETENCIA_REMUNERACAO",
            "Reassociar remuneração a outro vínculo": "REASSOCIAR_REMUNERACAO",
            "Marcar remuneração como revisada nesta hipótese": "REVISAR_REMUNERACAO",
            "Confirmar carência da competência (hipótese)": "CONFIRMAR_CARENCIA_REMUNERACAO",
            "Retirar indicador exato somente neste cenário": "REMOVER_INDICADOR_CNIS",
        }
        fields = [
            {
                "key": "acao", "label": "Hipótese de acerto", "type": "combo",
                "values": list(action_labels),
                "hint": "A ação altera somente a cópia deste cenário. O cadastro original permanece preservado.",
            },
            {
                "key": "alvo", "label": "Registro de origem", "type": "combo",
                "values": target_options,
                "hint": "Escolha vínculo para ações de vínculo e remuneração para ações de remuneração.",
            },
            {
                "key": "valor", "label": "Novo valor / data / indicador",
                "hint": "Data AAAA-MM-DD; salário em R$; competência AAAA-MM; categoria; ID do vínculo ou indicador exato.",
            },
            {
                "key": "nome", "label": "Nome deste cenário",
                "default": "Hipótese de acerto CNIS",
            },
            {
                "key": "responsavel", "label": "Responsável pela hipótese",
            },
            {
                "key": "justificativa", "label": "Justificativa", "type": "text",
            },
            {
                "key": "fundamento", "label": "Fundamento normativo", "type": "text",
            },
            {
                "key": "prova", "label": "Documento / referência da prova", "type": "text",
                "hint": "Ex.: CTPS, página 12; PPP emitido em 2024; GPS da competência 03/2018.",
            },
        ]
        dialog = FormDialog(self.root, "Simular acerto — cenário do advogado", fields)
        self.root.wait_window(dialog)
        if not dialog.result:
            return

        values = dialog.result
        action = action_labels.get(str(values.get("acao") or ""))
        target = target_map.get(str(values.get("alvo") or ""))
        if not action or not target:
            messagebox.showerror(
                "Dados incompletos",
                "Escolha uma hipótese e o registro de origem.",
                parent=self.root,
            )
            return

        target_type = target["alvo_tipo"]
        action_target = {
            "EXCLUIR_VINCULO_DO_CENARIO": "VINCULO",
            "CORRIGIR_DATA_INICIO_VINCULO": "VINCULO",
            "CORRIGIR_DATA_FIM_VINCULO": "VINCULO",
            "CORRIGIR_CATEGORIA_VINCULO": "VINCULO",
            "CORRIGIR_TIPO_FILIADO": "VINCULO",
            "CORRIGIR_GRAU_ESPECIAL": "VINCULO",
            "REVISAR_VINCULO": "VINCULO",
            "EXCLUIR_REMUNERACAO_DO_CENARIO": "REMUNERACAO",
            "CORRIGIR_VALOR_REMUNERACAO": "REMUNERACAO",
            "CORRIGIR_COMPETENCIA_REMUNERACAO": "REMUNERACAO",
            "REASSOCIAR_REMUNERACAO": "REMUNERACAO",
            "REVISAR_REMUNERACAO": "REMUNERACAO",
            "CONFIRMAR_CARENCIA_REMUNERACAO": "REMUNERACAO",
        }
        required_target = action_target.get(action)
        if required_target and target_type != required_target:
            messagebox.showerror(
                "Registro incompatível",
                "A ação selecionada não corresponde ao tipo de registro escolhido.",
                parent=self.root,
            )
            return

        raw_value = str(values.get("valor") or "").strip()
        try:
            parsed_value: Any = raw_value or None
            if action == "CORRIGIR_VALOR_REMUNERACAO":
                parsed_value = self.db.money_to_cents(raw_value)
            elif action == "CORRIGIR_GRAU_ESPECIAL":
                parsed_value = int(raw_value)
            elif action in {"CORRIGIR_CATEGORIA_VINCULO", "CORRIGIR_TIPO_FILIADO"}:
                parsed_value = raw_value.upper()
            elif action == "CONFIRMAR_CARENCIA_REMUNERACAO":
                parsed_value = True
            elif action == "REASSOCIAR_REMUNERACAO":
                parsed_value = int(raw_value.replace("#", "").strip())
            if action in {
                "EXCLUIR_VINCULO_DO_CENARIO", "REVISAR_VINCULO",
                "EXCLUIR_REMUNERACAO_DO_CENARIO", "REVISAR_REMUNERACAO",
            }:
                parsed_value = None
            operation = {
                "acao": action,
                "alvo_tipo": target_type,
                "alvo_id": target["alvo_id"],
                "valor": parsed_value,
                "justificativa": values.get("justificativa"),
                "fundamento_normativo": values.get("fundamento"),
                "documento_prova": values.get("prova"),
            }
            scenario = criar_cenario_acerto(
                snapshot,
                nome=str(values.get("nome") or ""),
                responsavel=str(values.get("responsavel") or ""),
                operacoes=[operation],
            )
            hypothetical = aplicar_cenario_acerto(snapshot, scenario)
            reference_date = self.selected_client.get("der") or None
            original_result = analisar_cliente(
                self.db, client_id, data_referencia=reference_date, modo_automatico=True
            )
            hypothetical_result = analisar_cliente(
                self.db, client_id, data_referencia=reference_date,
                modo_automatico=True, snapshot_cnis=hypothetical,
            )
        except (ValueError, LookupError, sqlite3.Error, TypeError) as exc:
            messagebox.showerror(
                "Não foi possível simular o acerto",
                f"{type(exc).__name__}: {exc}",
                parent=self.root,
            )
            return

        result_window = tk.Toplevel(self.root)
        result_window.title("Comparação — CNIS original x hipótese do advogado")
        result_window.geometry("1050x700")
        result_window.minsize(860, 560)
        result_window.configure(bg=BG)
        tk.Label(
            result_window,
            text="Comparação de cenário hipotético",
            bg=BG, fg=TEXT, font=("Segoe UI", 15, "bold"),
        ).pack(anchor="w", padx=18, pady=(16, 4))
        tk.Label(
            result_window,
            text=(
                "A coluna hipotética utiliza uma cópia temporária. Nenhum vínculo, salário, "
                "indicador ou documento foi alterado no cadastro original. O cenário exige "
                "conferência profissional e não representa acerto já reconhecido pelo INSS."
            ),
            bg=BG, fg=MUTED, font=("Segoe UI", 9),
            wraplength=990, justify="left",
        ).pack(anchor="w", padx=18, pady=(0, 12))

        comparison = tk.Frame(
            result_window, bg=PANEL,
            highlightbackground=BORDER, highlightthickness=1, padx=12, pady=12,
        )
        comparison.pack(fill="x", padx=18, pady=(0, 10))
        headers = ["Indicador", "CNIS original", "Hipótese do advogado", "Diferença"]
        for col, label in enumerate(headers):
            tk.Label(
                comparison, text=label, bg=PANEL, fg=MUTED,
                font=("Segoe UI", 8, "bold"),
            ).grid(row=0, column=col, sticky="w", padx=6, pady=(0, 8))
        comparison.grid_columnconfigure((1, 2, 3), weight=1)

        def format_years(value: Any) -> str:
            return f"{Decimal(str(value)):.2f}".replace(".", ",") + " anos"

        rows = [
            (
                "Tempo contado",
                original_result["tempo_anos_decimal"],
                hypothetical_result["tempo_anos_decimal"],
                lambda a, b: f"{(Decimal(str(b)) - Decimal(str(a))):+.2f}".replace(".", ",") + " anos",
            ),
            (
                "Carência registrada",
                original_result["carencia_meses"],
                hypothetical_result["carencia_meses"],
                lambda a, b: f"{int(b) - int(a):+d} meses",
            ),
            (
                "Vínculos selecionados",
                original_result["vinculos_selecionados"],
                hypothetical_result["vinculos_selecionados"],
                lambda a, b: f"{int(b) - int(a):+d}",
            ),
            (
                "Remunerações consideradas",
                original_result["remuneracoes_revisadas"],
                hypothetical_result["remuneracoes_revisadas"],
                lambda a, b: f"{int(b) - int(a):+d}",
            ),
        ]
        for row_index, (label, before, after, delta_fn) in enumerate(rows, start=1):
            before_text = format_years(before) if label == "Tempo contado" else str(before)
            after_text = format_years(after) if label == "Tempo contado" else str(after)
            values_text = (label, before_text, after_text, delta_fn(before, after))
            for col, value in enumerate(values_text):
                tk.Label(
                    comparison, text=value, bg=PANEL,
                    fg=TEXT if col < 3 else ACCENT,
                    font=("Segoe UI", 9, "bold" if col == 0 else "normal"),
                ).grid(row=row_index, column=col, sticky="w", padx=6, pady=5)

        change_lines = [
            "ALTERAÇÃO HIPOTÉTICA REGISTRADA",
            f"Ação: {action}",
            f"Responsável: {scenario['responsavel']}",
            f"Justificativa: {operation['justificativa']}",
            f"Fundamento: {operation['fundamento_normativo']}",
            f"Prova indicada: {operation['documento_prova']}",
            "",
            "EFEITO SOBRE AS REGRAS URBANAS GERAIS",
        ]
        original_eligible = {rule.regra for rule in original_result["regras"] if rule.elegivel}
        hypothetical_eligible = {rule.regra for rule in hypothetical_result["regras"] if rule.elegivel}
        gained = sorted(hypothetical_eligible - original_eligible)
        lost = sorted(original_eligible - hypothetical_eligible)
        change_lines.append("Regras que passaram a atender aos requisitos identificados: " + (", ".join(gained) if gained else "nenhuma"))
        change_lines.append("Regras que deixaram de atender aos requisitos identificados: " + (", ".join(lost) if lost else "nenhuma"))
        change_lines.extend([
            "",
            "A RMI numérica continua indisponível/não homologada nesta versão.",
            "Indicadores e vínculos hipotéticos não alteram o arquivo CNIS nem as tabelas originais.",
            f"Identificador do cenário: {scenario['id']}",
            f"Hash da base original: {scenario['hash_base']}",
            f"Hash do cenário: {scenario['hash_cenario']}",
        ])
        details = tk.Text(
            result_window, height=18, wrap="word", bg=PANEL, fg=TEXT,
            relief="solid", bd=1, font=("Segoe UI", 9), padx=10, pady=8,
        )
        details.pack(fill="both", expand=True, padx=18, pady=(0, 12))
        details.insert("1.0", "\n".join(change_lines))
        details.configure(state="disabled")
        ttk.Button(
            result_window, text="Fechar", command=result_window.destroy
        ).pack(anchor="e", padx=18, pady=(0, 16))

    def _compare_calculation_scenarios(self) -> None:
        if not self.selected_client_id or not self.selected_client:
            messagebox.showwarning("Selecione um cliente", "Selecione um cliente antes de comparar cenários.", parent=self.root)
            return
        fields = [
            {"key": "data_1", "label": "Data do cenário 1", "hint": "Formato DD/MM/AAAA"},
            {"key": "data_2", "label": "Data do cenário 2", "hint": "Formato DD/MM/AAAA"},
            {"key": "data_3", "label": "Data do cenário 3 (opcional)", "hint": "DD/MM/AAAA. Deixe em branco para comparar duas datas."},
            {"key": "data_4", "label": "Data do cenário 4 (opcional)", "hint": "DD/MM/AAAA. Máximo de cinco cenários."},
            {"key": "data_5", "label": "Data do cenário 5 (opcional)", "hint": "DD/MM/AAAA. Máximo de cinco cenários."},
        ]
        dialog = FormDialog(self.root, "Comparar datas de aposentadoria", fields)
        self.root.wait_window(dialog)
        if not dialog.result:
            return
        dates = [
            str(dialog.result.get(key) or "").strip()
            for key in ("data_1", "data_2", "data_3", "data_4", "data_5")
        ]
        dates = [value for value in dates if value]
        try:
            dates = [
                str(iso_date_or_none(value, f"Data do cenário {index}", required=True))
                for index, value in enumerate(dates, start=1)
            ]
            result = comparar_cenarios_por_data(self.db, int(self.selected_client_id), dates)
        except (ValueError, LookupError, sqlite3.Error) as exc:
            messagebox.showerror("Não foi possível comparar", str(exc), parent=self.root)
            return

        window = tk.Toplevel(self.root)
        window.title("Comparação de cenários previdenciários")
        window.geometry("1120x700")
        window.minsize(900, 560)
        window.configure(bg=BG)
        tk.Label(
            window,
            text=f"Comparação de cenários — {self.selected_client.get('nome', '')}",
            bg=BG, fg=TEXT, font=("Segoe UI", 15, "bold"),
        ).pack(anchor="w", padx=18, pady=(16, 5))
        tk.Label(
            window,
            text="A comparação considera os dados existentes. Vínculos revisados e sem data final podem contar tempo até cada data; salários e carência futuros não são inventados.",
            bg=BG, fg=MUTED, font=("Segoe UI", 9), wraplength=1060, justify="left",
        ).pack(anchor="w", padx=18, pady=(0, 12))

        table_frame = tk.Frame(window, bg=PANEL, highlightbackground=BORDER, highlightthickness=1)
        table_frame.pack(fill="both", expand=True, padx=18, pady=(0, 10))
        columns = ("data", "idade", "tempo", "carencia", "regras")
        tree = ttk.Treeview(table_frame, columns=columns, show="headings", height=8)
        for key, label, width in [
            ("data", "Data de cenário", 125), ("idade", "Idade", 125),
            ("tempo", "Tempo contado", 145), ("carencia", "Carência registrada", 150),
            ("regras", "Regras com requisitos identificados", 470),
        ]:
            tree.heading(key, text=label)
            tree.column(key, width=width, minwidth=90, anchor="w")
        scrollbar = ttk.Scrollbar(table_frame, orient="vertical", command=tree.yview)
        tree.configure(yscrollcommand=scrollbar.set)
        tree.pack(side="left", fill="both", expand=True, padx=(8, 0), pady=8)
        scrollbar.pack(side="right", fill="y", padx=(0, 8), pady=8)

        scenario_by_id: dict[str, dict[str, Any]] = {}
        for index, scenario in enumerate(result["cenarios"]):
            iid = str(index)
            age = scenario["idade"]
            eligible_names = [item["regra"] for item in scenario["regras_elegiveis_na_data"]]
            tree.insert(
                "", "end", iid=iid,
                values=(
                    date.fromisoformat(scenario["data_referencia"]).strftime("%d/%m/%Y"),
                    f"{age[0]}a {age[1]}m {age[2]}d",
                    f"{scenario['tempo_anos_decimal'].replace('.', ',')} anos",
                    f"{scenario['carencia_meses_registrados']} meses",
                    "; ".join(eligible_names) if eligible_names else "Nenhuma regra com requisitos identificados",
                ),
            )
            scenario_by_id[iid] = scenario

        detail = tk.Text(window, height=12, wrap="word", bg=PANEL, fg=TEXT, relief="solid", bd=1, font=("Segoe UI", 9))
        detail.pack(fill="both", expand=True, padx=18, pady=(0, 10))

        def show_scenario(_event: Any = None) -> None:
            selection = tree.selection()
            if not selection:
                return
            scenario = scenario_by_id.get(selection[0])
            if not scenario:
                return
            detail.configure(state="normal")
            detail.delete("1.0", "end")
            detail.insert("1.0", formatar_detalhe_cenario(scenario))
            detail.configure(state="disabled")

        tree.bind("<<TreeviewSelect>>", show_scenario)
        if tree.get_children():
            tree.selection_set(tree.get_children()[0])
            show_scenario()

        notes = tk.Text(window, height=5, wrap="word", bg="#FFF7E6", fg="#7A5612", relief="flat", font=("Segoe UI", 8))
        notes.pack(fill="x", padx=18, pady=(0, 16))
        notes.insert("1.0", "PREMISSAS DA COMPARAÇÃO:\n" + "\n".join("• " + item for item in result["premissas"]))
        notes.configure(state="disabled")

        actions = tk.Frame(window, bg=BG)
        actions.pack(fill="x", padx=18, pady=(0, 16))

        def export_comparison_pdf() -> None:
            safe_name = re.sub(
                r"[^A-Za-z0-9_-]+", "_",
                self.selected_client.get("nome", "cliente"),
            ).strip("_") or "cliente"
            stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
            path = filedialog.asksaveasfilename(
                parent=window,
                title="Exportar comparação de cenários em PDF",
                defaultextension=".pdf",
                initialfile=f"comparacao_cenarios_{safe_name}_{stamp}.pdf",
                filetypes=[("Documento PDF", "*.pdf"), ("Todos os arquivos", "*.*")],
            )
            if not path:
                return
            try:
                saved = gerar_relatorio_comparacao_cenarios(
                    result, path, str(self.selected_client.get("nome", ""))
                )
                messagebox.showinfo(
                    "Comparação exportada",
                    f"Relatório comparativo preliminar criado em:\n{saved}\n\nA média/RMI não é projetada nesta comparação.",
                    parent=window,
                )
            except Exception as exc:
                messagebox.showerror(
                    "Falha ao exportar comparação",
                    f"Não foi possível gerar o PDF.\n\n{type(exc).__name__}: {exc}",
                    parent=window,
                )

        ttk.Button(
            actions, text="Exportar comparação em PDF",
            command=export_comparison_pdf,
        ).pack(side="left")
        ttk.Button(actions, text="Fechar", command=window.destroy).pack(side="right")

    def _project_retirement_scenarios(self) -> None:
        if not self.selected_client_id or not self.selected_client:
            messagebox.showwarning(
                "Selecione um cliente",
                "Selecione um cliente antes de projetar a aposentadoria.",
                parent=self.root,
            )
            return
        reference_competence = date.today().strftime("%Y-%m")
        try:
            current_minimum = self.db.get_salario_minimo(reference_competence)
            current_ceiling = self.db.get_teto_rgps(reference_competence)
        except Exception as exc:
            messagebox.showerror(
                "Bases oficiais indisponíveis",
                (
                    f"Não foi possível validar o salário mínimo e/ou o teto RGPS "
                    f"da competência {reference_competence}. Corrija ou atualize "
                    "as bases oficiais antes de projetar a aposentadoria.\n\n"
                    f"Detalhe: {exc}"
                ),
                parent=self.root,
            )
            return
        missing_bases = []
        if current_minimum is None:
            missing_bases.append("salário mínimo")
        if current_ceiling is None:
            missing_bases.append("teto RGPS")
        if missing_bases:
            messagebox.showwarning(
                "Bases oficiais ausentes",
                (
                    f"Faltam as seguintes bases oficiais para {reference_competence}: "
                    f"{' e '.join(missing_bases)}. A projeção foi interrompida; "
                    "nenhum valor presumido será usado. Atualize as bases oficiais "
                    "e tente novamente."
                ),
                parent=self.root,
            )
            return
        minimum_text = money(current_minimum).replace("R$ ", "")
        modality_labels = {
            "Contribuinte individual — plano normal (20%)": "CONTRIBUINTE_INDIVIDUAL_20",
            "Facultativo — plano normal (20%)": "FACULTATIVO_20",
            "Contribuinte individual por conta própria — simplificado (11%)": "CONTRIBUINTE_INDIVIDUAL_11",
            "Facultativo — plano simplificado (11%)": "FACULTATIVO_11",
            "Facultativo baixa renda — 5%": "FACULTATIVO_BAIXA_RENDA_5",
            "MEI — componente previdenciário de 5%": "MEI_5",
        }
        fields = [
            {
                "key": "modalidade",
                "label": "Tipo de contribuição futura",
                "type": "combo",
                "values": list(modality_labels),
                "default": "Facultativo — plano normal (20%)",
                "hint": "A projeção contempla 20%, 11% e 5%, com restrições legais para as alíquotas reduzidas.",
            },
            {
                "key": "salario",
                "label": "Salário de contribuição mensal (R$ de hoje)",
                "default": minimum_text,
                "hint": "Nos planos de 5% e 11%, a base é obrigatoriamente o salário mínimo; no plano de 20%, respeita piso e teto.",
            },
            {
                "key": "declaracao_enquadramento",
                "label": "Enquadramento legal (quando aplicável)",
                "type": "check",
                "check_text": "Declaro que cumpro os requisitos da modalidade reduzida selecionada",
                "default": False,
                "hint": (
                    "11%: CI por conta própria sem vínculo de trabalho com empresa/equiparada, ou facultativo sem atividade remunerada. "
                    "5% facultativo baixa renda: sem renda própria ou atividade remunerada, trabalho doméstico exclusivo na própria residência, "
                    "renda familiar de até 2 salários mínimos e CadÚnico atualizado nos últimos 2 anos. "
                    "5% MEI: inscrição/enquadramento ativo como microempreendedor individual. O INSS pode exigir validação documental."
                ),
            },
            {
                "key": "crescimento",
                "label": "Crescimento real anual (%)",
                "default": "0",
                "hint": "0 mantém o poder de compra; inflação não é presumida.",
            },
            {
                "key": "horizonte",
                "label": "Horizonte máximo (anos)",
                "default": "40",
                "hint": "A projeção aceita de 1 a 50 anos.",
            },
        ]
        dialog = FormDialog(
            self.root,
            "Premissas da projeção previdenciária",
            fields,
        )
        self.root.wait_window(dialog)
        if not dialog.result:
            return
        try:
            salary_cents = self.db.money_to_cents(dialog.result.get("salario", ""))
            growth = str(dialog.result.get("crescimento", "0")).strip().replace(",", ".")
            horizon = int(str(dialog.result.get("horizonte", "40")).strip())
            mode = modality_labels[str(dialog.result.get("modalidade") or "")]
            result = projetar_aposentadoria_cliente(
                self.db,
                int(self.selected_client_id),
                salario_contribuicao_centavos=salary_cents,
                crescimento_real_anual_percentual=growth,
                horizonte_anos=horizon,
                modalidade=mode,
                declaracao_enquadramento=bool(dialog.result.get("declaracao_enquadramento")),
            )
        except (ValueError, LookupError, sqlite3.Error, KeyError) as exc:
            messagebox.showerror(
                "Não foi possível projetar",
                str(exc),
                parent=self.root,
            )
            return

        window = tk.Toplevel(self.root)
        window.title("Projeção de aposentadoria — cenários hipotéticos")
        window.geometry("1240x760")
        window.minsize(980, 620)
        window.configure(bg=BG)
        tk.Label(
            window,
            text=f"Projeção previdenciária — {self.selected_client.get('nome', '')}",
            bg=BG, fg=TEXT, font=("Segoe UI", 15, "bold"),
        ).pack(anchor="w", padx=18, pady=(16, 3))
        tk.Label(
            window,
            text="As contribuições futuras são hipóteses de planejamento, não pagamentos realizados. A projeção não altera o CNIS nem grava competências futuras.",
            bg=BG, fg=MUTED, font=("Segoe UI", 9),
            wraplength=1180, justify="left",
        ).pack(anchor="w", padx=18, pady=(0, 12))

        cards = tk.Frame(window, bg=BG)
        cards.pack(fill="x", padx=18, pady=(0, 12))
        cards.grid_columnconfigure((0, 1, 2), weight=1)

        def summary_card(column: int, title: str, value: str, background: str) -> None:
            card = tk.Frame(
                cards, bg=background, padx=12, pady=10,
                highlightbackground=BORDER, highlightthickness=1,
            )
            card.grid(row=0, column=column, sticky="nsew", padx=(0 if column == 0 else 8, 0))
            tk.Label(card, text=title, bg=background, fg=MUTED, font=("Segoe UI", 8, "bold")).pack(anchor="w")
            tk.Label(card, text=value, bg=background, fg=TEXT, font=("Segoe UI", 11, "bold"), wraplength=340, justify="left").pack(anchor="w", pady=(5, 0))

        fastest = result.get("mais_rapida")
        highest = result.get("maior_rmi")
        payback = result.get("menor_recuperacao_simples")

        def option_text(item: Optional[dict[str, Any]], key: str) -> str:
            if not item:
                return "Não identificado no horizonte"
            date_text = date.fromisoformat(item["data_dib_estimada"]).strftime("%m/%Y")
            if key == "rmi":
                amount = money(item.get("rmi_estimada_centavos_valores_atuais"))
                return f"{amount} em {date_text}"
            if key == "payback":
                months = item.get("recuperacao_simples_meses_de_beneficio")
                return f"{months} meses de benefício" if months is not None else "RMI indisponível"
            return f"{item['regra']} — {date_text}"

        summary_card(0, "CAMINHO MAIS RÁPIDO", option_text(fastest, "fast"), "#EAF7F0")
        summary_card(1, "MAIOR RMI ESTIMADA", option_text(highest, "rmi"), "#EDF4FF")
        summary_card(2, "RECUPERAÇÃO SIMPLES MAIS CURTA", option_text(payback, "payback"), "#FFF6E5")

        table_frame = tk.Frame(window, bg=PANEL, highlightbackground=BORDER, highlightthickness=1)
        table_frame.pack(fill="both", expand=True, padx=18, pady=(0, 10))
        columns = ("tipo", "regra", "dib", "meses", "custo", "rmi", "recuperacao")
        tree = ttk.Treeview(table_frame, columns=columns, show="headings", height=11)
        for key, label, width in [
            ("tipo", "Alternativa", 155),
            ("regra", "Regra previdenciária", 300),
            ("dib", "DIB estimada", 105),
            ("meses", "Meses projetados", 110),
            ("custo", "Custo futuro", 125),
            ("rmi", "RMI estimada (R$ atuais)", 150),
            ("recuperacao", "Recuperação simples", 145),
        ]:
            tree.heading(key, text=label)
            tree.column(key, width=width, minwidth=75, anchor="w")
        scroll = ttk.Scrollbar(table_frame, orient="vertical", command=tree.yview)
        tree.configure(yscrollcommand=scroll.set)
        tree.pack(side="left", fill="both", expand=True, padx=(8, 0), pady=8)
        scroll.pack(side="right", fill="y", padx=(0, 8), pady=8)
        tree.tag_configure("fastest", background="#EAF7F0")
        tree.tag_configure("highest", background="#EDF4FF")
        tree.tag_configure("payback", background="#FFF6E5")

        options = result.get("alternativas") or []
        option_by_id: dict[str, dict[str, Any]] = {}
        fastest_id = fastest.get("id_alternativa") if fastest else None
        highest_id = highest.get("id_alternativa") if highest else None
        payback_id = payback.get("id_alternativa") if payback else None
        for index, item in enumerate(options):
            iid = str(index)
            option_by_id[iid] = item
            tags = []
            if item.get("id_alternativa") == fastest_id:
                tags.append("fastest")
            elif item.get("id_alternativa") == highest_id:
                tags.append("highest")
            elif item.get("id_alternativa") == payback_id:
                tags.append("payback")
            dib_label = date.fromisoformat(item["data_dib_estimada"]).strftime("%d/%m/%Y")
            payback_months = item.get("recuperacao_simples_meses_de_beneficio")
            tree.insert(
                "", "end", iid=iid,
                values=(
                    "Mais cedo" if item["tipo_alternativa"] == "PRIMEIRA_DATA" else "Maior renda",
                    item["regra"],
                    dib_label,
                    item["meses_contribuicoes_futuras"],
                    money(item["custo_contribuicoes_futuras_centavos"]),
                    money(item["rmi_estimada_centavos_valores_atuais"]),
                    f"{payback_months} meses" if payback_months is not None else "Não calculável",
                ),
                tags=tuple(tags),
            )

        detail = tk.Text(
            window, height=7, wrap="word", bg=PANEL, fg=TEXT,
            relief="solid", bd=1, font=("Segoe UI", 9),
        )
        detail.pack(fill="x", padx=18, pady=(0, 8))

        def show_option(_event: Any = None) -> None:
            selected = tree.selection()
            if not selected:
                return
            item = option_by_id.get(selected[0])
            if not item:
                return
            body = [
                item["regra"],
                f"Tipo: {'primeira data possível' if item['tipo_alternativa'] == 'PRIMEIRA_DATA' else 'maior RMI observada no horizonte'}",
                f"DIB estimada: {item['data_dib_estimada']}",
                f"Tempo apurado: {item['tempo_dias']} dias",
                f"Idade: {item['idade_anos']} anos",
                f"Pontos: {item['pontos']}",
                f"Média estimada: {money(item['media_estimada_centavos'])}",
                f"Coeficiente: {item['coeficiente_estimado'] or 'não informado'}",
                f"Contribuições futuras simuladas: {item['meses_contribuicoes_futuras']} meses",
                f"Custo futuro estimado: {money(item['custo_contribuicoes_futuras_centavos'])}",
                f"RMI estimada em reais de hoje: {money(item['rmi_estimada_centavos_valores_atuais'])}",
                f"Recuperação simples: {item['recuperacao_simples_meses_de_beneficio']} meses de benefício"
                if item["recuperacao_simples_meses_de_beneficio"] is not None
                else "Recuperação simples: não calculável sem RMI estimada",
                "",
                "Observações da regra:",
                *(item.get("observacoes_regra") or []),
            ]
            detail.configure(state="normal")
            detail.delete("1.0", "end")
            detail.insert("1.0", "\n".join(body))
            detail.configure(state="disabled")

        tree.bind("<<TreeviewSelect>>", show_option)
        if tree.get_children():
            tree.selection_set(tree.get_children()[0])
            show_option()
        else:
            detail.insert("1.0", "Nenhuma regra urbana geral foi identificada no horizonte informado.")
            detail.configure(state="disabled")

        assumptions = tk.Text(
            window, height=7, wrap="word", bg="#F4F7FB", fg=MUTED,
            relief="flat", font=("Segoe UI", 8),
        )
        assumptions.pack(fill="x", padx=18, pady=(0, 14))
        assumption_lines = [
            f"Modalidade: {result['modalidade_titulo']} — alíquota {result['aliquota_percentual']}%.",
            (
                "Atenção: esta modalidade reduzida foi limitada às regras de aposentadoria por idade. Não use esta simulação para projetar aposentadoria por tempo de contribuição ou CTC sem a complementação legal."
                if result.get("regras_limitadas_a_aposentadoria_por_idade") else
                "O cenário considera plano normal de 20%."
            ),
            f"Base inicial: {money(result['salario_contribuicao_inicial_centavos'])}; crescimento real anual: {result['crescimento_real_anual_percentual']}%.",
            f"Período projetado: {formatar_data_br(result['data_inicio_contribuicao_projetada'])} a {formatar_data_br(result['data_fim_projecao'])}.",
            f"Competências históricas aproveitadas: {result['competencias_historicas_utilizadas']}; competências futuras hipotéticas: {result['competencias_futuras_simuladas']}.",
            f"Desembolsos futuros no horizonte: {money(result['custo_total_contribuicoes_futuras_centavos_no_horizonte'])}. Investimento contributivo histórico não estimado por ausência de registro completo de pagamentos.",
            "Legenda: verde = primeira data mais rápida; azul = maior renda estimada; amarelo = menor recuperação simples.",
            *result.get("premissas", []),
            *result.get("fundamentos_modalidade", []),
            *result.get("avisos", []),
        ]
        assumptions.insert("1.0", "\n".join("• " + str(item) for item in assumption_lines))
        assumptions.configure(state="disabled")

    def _run_calculation_preview(self) -> None:
        if not self.selected_client_id:
            pending = getattr(self, "pending_cnis_registration", None)
            if pending:
                displayed = pending.get("hypothetical_calculation") or pending["calculation"]
                self._render_calculation_result(
                    displayed,
                    client_id=None,
                    extra_warnings=pending.get("warnings") or [],
                )
                return
            messagebox.showwarning("Selecione um cliente", "Selecione um cliente antes de atualizar a prévia. Para analisar um CNIS antes do cadastro, use o botão específico.", parent=self.root)
            return
        if getattr(self, "pending_cnis_registration", None):
            self.pending_cnis_registration = None
            if hasattr(self, "cnis_register_pending_button"):
                self.cnis_register_pending_button.configure(state="disabled")
        try:
            result = analisar_cliente(self.db, self.selected_client_id, modo_automatico=True)
        except (ValueError, LookupError, sqlite3.Error) as exc:
            messagebox.showerror("Não foi possível avaliar", str(exc), parent=self.root)
            return
        self._render_calculation_result(result, client_id=self.selected_client_id)

    def _render_calculation_result(
        self,
        result: dict[str, Any],
        *,
        client_id: Optional[int],
        extra_warnings: Optional[list[str]] = None,
    ) -> None:
        self.last_calculation_result = result
        self.last_calculation_client_id = client_id
        age_y, age_m, age_d = result["idade"]
        first = result["primeira_filiacao"] or "Não identificada"
        if first != "Não identificada":
            try:
                first = date.fromisoformat(first).strftime("%d/%m/%Y")
            except ValueError:
                pass
        self.calc_summary_vars[0].set(date.fromisoformat(result["data_referencia"]).strftime("%d/%m/%Y"))
        self.calc_summary_vars[1].set(first)
        self.calc_summary_vars[2].set(f"{result['tempo_anos_decimal']:.2f}".replace(".", ",") + " anos")
        self.calc_summary_vars[3].set(f"{age_y}a {age_m}m {age_d}d")
        self.calc_summary_vars[4].set(f"{result['carencia_meses']} meses")

        self.calc_tree.delete(*self.calc_tree.get_children())
        self.calc_rule_objects = {}
        diagnostics = result.get("diagnostico_requisitos") or {}
        self.calc_rule_diagnostics = {
            item.get("regra"): item
            for item in diagnostics.get("regras", [])
            if isinstance(item, dict) and item.get("regra")
        }
        for index, rule in enumerate(result["regras"]):
            iid = str(index)
            diagnostic = self.calc_rule_diagnostics.get(rule.regra, {})
            if rule.elegivel:
                status = "Requisitos atendidos"
            else:
                pending = int(diagnostic.get("quantidade_pendencias", 0))
                status = f"{pending} pendência(s)" if diagnostic else "Conferir dados"
            points = f"{rule.pontos:.2f}".replace(".", ",")
            time_years = f"{_years_days(rule.tempo_dias):.2f}".replace(".", ",")
            self.calc_tree.insert("", "end", iid=iid, values=(
                rule.regra, status, time_years + " anos", f"{rule.idade_anos} anos", points, "Não calculada",
            ), tags=("yes" if rule.elegivel else "no",))
            self.calc_rule_objects[iid] = rule

        indicator_impact = result.get("indicadores_cnis_impacto") or []
        indicator_warnings = []
        if indicator_impact:
            indicator_warnings.append("IMPACTO INDIVIDUAL DOS INDICADORES CNIS:")
            indicator_warnings.extend(
                formatar_impacto_indicador_cnis(item)
                for item in indicator_impact[:40]
            )
            if len(indicator_impact) > 40:
                indicator_warnings.append(
                    f"... e mais {len(indicator_impact) - 40} indicador(es); consulte a auditoria CNIS completa."
                )
        special_coverage = result.get("atividade_especial_documental") or []
        special_messages = []
        if special_coverage:
            special_messages.append("COBERTURA DOCUMENTAL — ATIVIDADE ESPECIAL:")
            for item in special_coverage[:30]:
                special_messages.append(
                    f"Vínculo #{item.get('vinculo_id')}: "
                    f"{item.get('dias_potencialmente_cobertos_por_documentos', 0)} dia(s) potencialmente cobertos; "
                    f"{item.get('dias_potencialmente_cobertos_ate_12_11_2019', 0)} até 12/11/2019; "
                    f"{item.get('dias_potencialmente_cobertos_a_partir_13_11_2019', 0)} desde 13/11/2019; "
                    f"documentos pendentes {len(item.get('documentos_primarios_pendentes') or [])}, "
                    f"divergentes {len(item.get('documentos_primarios_com_divergencia') or [])}, "
                    f"incompletos {len(item.get('documentos_primarios_incompletos') or [])}. "
                    "Não equivale a tempo especial reconhecido."
                )
            if len(special_coverage) > 30:
                special_messages.append(
                    f"... e mais {len(special_coverage) - 30} vínculo(s) na análise documental especial."
                )
        special_retirement = result.get("aposentadoria_especial") or {}
        special_time = special_retirement.get("tempo_especial") or {}
        special_retirement_messages = []
        if special_retirement:
            special_retirement_messages.append("MÓDULO AUTÔNOMO — APOSENTADORIA ESPECIAL:")
            special_retirement_messages.append(
                f"Apuração do tempo especial: {special_time.get('status', 'PENDENTE')}."
            )
            grade_used = (
                special_time.get("grau_enquadramento")
                or special_time.get("grau_preponderante")
            )
            if grade_used:
                special_retirement_messages.append(
                    f"Grau considerado: {grade_used} anos; método: "
                    f"{special_time.get('metodo_apuracao') or 'não informado'}."
                )
            if special_time.get("dias_equivalentes") is not None:
                special_retirement_messages.append(
                    f"Dias especiais equivalentes: {special_time.get('dias_equivalentes')}."
                )
            qualified_grades = special_time.get("graus_individuais_qualificados") or []
            if len(qualified_grades) > 1:
                special_retirement_messages.append(
                    "Tempos mínimos individuais atingidos nos graus: "
                    + ", ".join(str(value) for value in qualified_grades)
                    + "."
                )
            for title, key in (
                ("Direito adquirido até 12/11/2019", "direito_adquirido"),
                ("Transição do art. 21", "regra_transicao_art21"),
                ("Regra permanente do art. 19", "regra_permanente_art19"),
            ):
                item = special_retirement.get(key) or {}
                if item:
                    special_retirement_messages.append(
                        f"{title}: {item.get('status', 'PENDENTE')} — {item.get('motivo', '')}"
                    )
                    if item.get("carencia_meses") is not None:
                        minimum = item.get("carencia_minima_meses")
                        carency_label = (
                            f"{item.get('carencia_meses')}/{minimum} contribuição(ões)"
                            if minimum is not None
                            else f"{item.get('carencia_meses')} contribuição(ões)"
                        )
                        if item.get("ano_requisitos_cumpridos"):
                            carency_label += (
                                f"; requisitos completados em {item.get('ano_requisitos_cumpridos')}"
                            )
                        special_retirement_messages.append(
                            f"  Carência da hipótese: {carency_label}."
                        )
            individual_options = special_time.get("opcoes_individuais") or []
            for option in individual_options:
                special_retirement_messages.append(
                    f"Enquadramento individual possível para revisão: grau {option.get('grau')} anos, "
                    f"{option.get('dias')} dia(s) de {option.get('dias_minimos')} exigidos."
                )
            special_retirement_messages.append(
                "A RMI da aposentadoria especial não é calculada nesta etapa."
            )
        warnings = [
            "Esta tela é uma prévia de requisitos; não é parecer jurídico nem cálculo oficial do INSS.",
            f"Vínculos usados na contagem urbana geral: {result['vinculos_selecionados']} (CNIS preliminares: {result.get('vinculos_cnis_automaticos', 0)}).",
            f"Remunerações usadas na prévia: {result['remuneracoes_revisadas']} (inclui {result.get('remuneracoes_cnis_automaticas', 0)} CNIS preliminares).",
            f"Competências pendentes de revisão: {result.get('competencias_pendentes_revisao', 0)}.",
            f"Competências sem salário de contribuição identificado: {result.get('competencias_sem_salario_identificado', 0)}; não entram na carência nem na média.",
            "Para conferir mês a mês a carência, selecione uma regra na tabela; o painel de detalhes mostra competências contadas, abaixo do mínimo e sem tabela mínima.",
            "RMI indisponível nesta versão: mesmo com fatores importados, tetos, ajustes posteriores a 2019 e regras de cálculo ainda exigem homologação integral.",
        ] + result["avisos"] + indicator_warnings + special_messages + special_retirement_messages + list(extra_warnings or [])
        self.calc_warnings.configure(state="normal")
        self.calc_warnings.delete("1.0", "end")
        self.calc_warnings.insert("1.0", "\n".join("• " + item for item in warnings))
        self.calc_warnings.configure(state="disabled")
        self.calc_detail.configure(state="normal")
        self.calc_detail.delete("1.0", "end")
        self.calc_detail.insert("1.0", "Selecione uma regra para consultar seus critérios e observações.")
        self.calc_detail.configure(state="disabled")


    def _preview_cnis_before_registration(self) -> None:
        """Lê, audita e calcula o CNIS sem criar pessoa no cadastro de clientes."""
        path = filedialog.askopenfilename(
            parent=self.root,
            title="Selecionar CNIS para prévia, diagnóstico e planejamento",
            filetypes=[("PDF", "*.pdf"), ("Todos os arquivos", "*.*")],
        )
        if not path:
            return
        self.pending_cnis_registration = None
        if hasattr(self, "cnis_register_pending_button"):
            self.cnis_register_pending_button.configure(state="disabled")

        created_study_id: Optional[int] = None
        try:
            parsed = read_cnis(path)
            suggestion = montar_dados_pre_cadastro(parsed)
            personal = dict(suggestion.get("dados_pessoais") or {})
            fields = [
                {
                    "key": "data_nascimento",
                    "label": "Data de nascimento",
                    "hint": "Extraída do CNIS quando disponível. Se estiver ausente, informe aqui; não é necessário anexar CTPS ou outro documento para executar a prévia.",
                },
                {
                    "key": "sexo",
                    "label": "Sexo para avaliação das regras",
                    "type": "combo",
                    "values": ["M", "F", "NAO_INFORMADO"],
                    "default": "NAO_INFORMADO",
                    "hint": "O dado é usado nas regras que têm requisitos diferentes para homens e mulheres. Se não estiver no CNIS, informe para liberar a análise completa.",
                },
                {
                    "key": "data_referencia",
                    "label": "Data-base da prévia",
                    "hint": "Data até a qual o CNIS será analisado (DD/MM/AAAA). Não significa DER protocolada.",
                },
            ]
            initial = {
                "data_nascimento": formatar_data_br(personal.get("data_nascimento"), ""),
                "sexo": personal.get("sexo") or "NAO_INFORMADO",
                "data_referencia": date.today().strftime("%d/%m/%Y"),
            }
            dialog = FormDialog(
                self.root,
                "Dados mínimos para calcular somente com o CNIS",
                fields,
                initial,
            )
            self.root.wait_window(dialog)
            if not dialog.result:
                return

            birth_iso = iso_date_or_none(
                str(dialog.result.get("data_nascimento") or ""),
                "Data de nascimento",
                required=True,
            )
            sex = str(dialog.result.get("sexo") or "").strip().upper()
            if sex not in {"M", "F"}:
                raise ValueError(
                    "Informe M ou F para calcular as regras previdenciárias dependentes do sexo. "
                    "Não é necessário anexar outro documento."
                )
            reference_iso = iso_date_or_none(
                str(dialog.result.get("data_referencia") or ""),
                "Data-base da prévia",
                required=True,
            )
            assert reference_iso is not None

            # Cria uma fotografia local e avulsa diretamente dos dados extraídos.
            # Não cria cliente temporário, não copia o banco do escritório e não
            # grava dados pessoais nas tabelas de clientes.
            snapshot_cnis = desvincular_snapshot_cnis(
                montar_snapshot_calculo_cnis(parsed)
            )
            snapshot_cnis["origem_extracao"] = "CNIS_PREVIA_SEM_CADASTRO"
            snapshot_segurado = {
                "data_nascimento": str(birth_iso),
                "sexo": sex,
                "der": None,
                "dib": None,
                "pbc_marco": "DER",
                "pbc_data": None,
                "tipo_beneficio": "NAO_INFORMADO",
                "data_fato_gerador": None,
            }
            calculation = analisar_cliente(
                self.db,
                None,
                str(reference_iso),
                modo_automatico=True,
                snapshot_cnis=snapshot_cnis,
                snapshot_segurado=snapshot_segurado,
            )

            study_snapshot = {
                "formato_snapshot": 1,
                "origem": "CNIS_PREVIA_SEM_CADASTRO",
                "cliente_id": None,
                "capturado_em": Database._now(),
                "segurado": deepcopy(snapshot_segurado),
                "vinculos": deepcopy(snapshot_cnis["vinculos"]),
                "remuneracoes": deepcopy(snapshot_cnis["remuneracoes"]),
                "documentos_atividade_especial": [],
                "cnis_origem": {
                    "nome_arquivo": Path(path).name,
                    "caminho_original": str(Path(path).expanduser().resolve()),
                    "sha256": parsed.sha256,
                    "paginas": parsed.paginas,
                    "tipo_extrato": list(parsed.tipo_extrato or []),
                    "versao_leitor": parsed.versao_leitor,
                },
            }
            person_label = str(personal.get("nome_completo") or "Segurado sem cadastro").strip()
            title = f"Prévia CNIS — {person_label} — {date.fromisoformat(reference_iso).strftime('%d/%m/%Y')}"
            created_study_id = self.db.create_calculation_study(
                titulo=title[:160],
                cliente_id=None,
                tipo_calculo="ESTUDO_AVULSO",
                data_referencia=str(reference_iso),
                der=None,
                versao_motor=VERSAO_MOTOR,
                parametros={
                    "origem": "CNIS_PDF",
                    "modo_analise_inicial": "AUTOMATICA_COM_REVISAO",
                    "arquivo_cnis": Path(path).name,
                    "hash_cnis": parsed.sha256,
                    "paginas_cnis": parsed.paginas,
                    "data_referencia": str(reference_iso),
                    "sem_cadastro_de_cliente": True,
                    "documentos_adicionais_exigidos_para_previa": [],
                },
                snapshot=study_snapshot,
            )
            study = self.db.get_calculation_study(created_study_id)
            stored_result = montar_snapshot_calculo(calculation)
            stored_result["id_estudo"] = created_study_id
            stored_result["hash_fotografia_entrada"] = study["snapshot_sha256"]
            stored_result["natureza_resultado"] = "PREVIA_AUTOMATICA_CNIS_SEM_CADASTRO"
            self.db.save_calculation_study_result(
                created_study_id,
                stored_result,
                status="EM_ANALISE",
            )

            warnings = [
                "PRÉVIA AUTOMÁTICA SOMENTE COM O CNIS: o sistema leu o PDF, estruturou vínculos e competências, aplicou os bloqueios conhecidos e calculou o cenário inicial.",
                "Nenhuma pessoa ou cliente fictício foi criado. O estudo foi salvo como avulso, sem CPF/NIT no cadastro e sem alterar o CNIS original.",
                "Não é necessário anexar CTPS, carnês, PPP ou outros documentos para executar esta primeira prévia. Dados ausentes ou duvidosos aparecem como pendências para o advogado avaliar.",
                "A prévia utiliza registros de confiança suficiente e sem bloqueio conhecido. Registros não utilizados permanecem identificados na auditoria e não são inventados.",
                f"CNIS analisado: {Path(path).name} | {parsed.paginas} página(s) | {len(snapshot_cnis['vinculos'])} vínculo(s) | {len(snapshot_cnis['remuneracoes'])} competência(s).",
                f"Estudo avulso salvo: #{created_study_id}. As hipóteses posteriores serão guardadas em novas versões da fotografia, sem tocar no cadastro de clientes.",
            ]
            if snapshot_cnis.get("vinculos_sem_data_inicial_ignorados_da_contagem"):
                warnings.append(
                    f"{snapshot_cnis['vinculos_sem_data_inicial_ignorados_da_contagem']} vínculo(s) sem data inicial não entraram na contagem; permanecem para conferência no CNIS original."
                )
            warnings.extend(parsed.avisos[:8])
            warnings.extend(calculation.get("avisos") or [])
            profile = {
                "nome": person_label,
                "cpf": digits(personal.get("cpf")),
                "nit_pis_pasep": personal.get("pis_pasep"),
                "data_nascimento": str(birth_iso),
                "sexo": sex,
            }
            self.pending_cnis_registration = {
                "result": parsed,
                "suggestion": suggestion,
                "personal": profile,
                "calculation": calculation,
                "snapshot_cnis": snapshot_cnis,
                "snapshot_segurado": snapshot_segurado,
                "study_snapshot": study_snapshot,
                "study_snapshot_original": deepcopy(study_snapshot),
                "study_snapshot_sha256": study["snapshot_sha256"],
                "study_id": created_study_id,
                "data_referencia": str(reference_iso),
                "correction_operations": [],
                "hypothetical_calculation": None,
                "warnings": warnings,
            }
            created_study_id = None  # O estudo foi concluído e deve ser preservado.
            if getattr(self, "current_view", None) != "calculos":
                self.show_calculos()
            else:
                self.cnis_register_pending_button.configure(state="normal")
                self._render_calculation_result(
                    calculation,
                    client_id=None,
                    extra_warnings=warnings,
                )
            self._show_cnis_analysis_workspace(parsed, calculation, snapshot_cnis)
        except (CNISReaderError, OSError, ValueError, sqlite3.Error, LookupError, TypeError) as exc:
            if created_study_id is not None:
                try:
                    self.db.delete_calculation_study(created_study_id)
                except Exception:
                    pass
            messagebox.showerror("Não foi possível calcular o CNIS", str(exc), parent=self.root)
        except Exception as exc:
            if created_study_id is not None:
                try:
                    self.db.delete_calculation_study(created_study_id)
                except Exception:
                    pass
            messagebox.showerror(
                "Erro inesperado na prévia do CNIS",
                f"A prévia não foi concluída. Nenhum cliente foi cadastrado.\n\n{type(exc).__name__}: {exc}",
                parent=self.root,
            )

    def _show_cnis_analysis_workspace(
        self,
        parsed: Any,
        calculation: dict[str, Any],
        snapshot_cnis: dict[str, Any],
        *,
        cadastro_cliente_id: int | None = None,
    ) -> None:
        """Abre o painel operacional do CNIS com dados, indicadores e salários."""
        minimums: dict[str, int] = {}
        for item in snapshot_cnis.get("remuneracoes", []):
            competence = str(item.get("competencia") or "")
            if not competence or competence in minimums:
                continue
            try:
                amount = self.db.get_salario_minimo(competence)
            except Exception:
                amount = None
            if amount is not None:
                minimums[competence] = amount

        analysis = analisar_cnis(
            snapshot_cnis.get("vinculos", []),
            snapshot_cnis.get("remuneracoes", []),
            minimums,
            calculation.get("auditoria_cnis") or [],
            data_referencia=calculation.get("data_referencia"),
        )
        summary = analysis["resumo"]
        below_rows = [
            item for item in analysis["abaixo_minimo"]
            if item.get("status") not in {"NO_MINIMO", "ACIMA_DO_MINIMO"}
        ]

        window = tk.Toplevel(self.root)
        window.title("Análise Previdenciária do CNIS")
        window.geometry("1450x900")
        window.minsize(1120, 720)
        window.configure(bg=BG)

        title_bar = tk.Frame(window, bg=BG)
        title_bar.pack(fill="x", padx=18, pady=(14, 4))
        insured = parsed.segurado
        person = insured.nome or "Segurado sem nome identificado"
        tk.Label(
            title_bar,
            text=f"Análise do CNIS — {person}",
            bg=BG, fg=TEXT, font=("Segoe UI", 17, "bold"),
        ).pack(anchor="w")
        profile_text = (
            f"CPF: {insured.cpf or 'não identificado'}  •  "
            f"NIT/PIS/PASEP: {insured.nit or 'não identificado'}  •  "
            f"Nascimento: {formatar_data_br(insured.data_nascimento, 'não identificado')}  •  "
            f"Sexo: {insured.sexo or 'não identificado'}  •  "
            f"Nome da mãe: {insured.nome_mae or 'não identificado'}"
        )
        tk.Label(
            title_bar,
            text=profile_text,
            bg=BG, fg=TEXT, font=("Segoe UI", 9, "bold"), wraplength=1380, justify="left",
        ).pack(anchor="w", pady=(3, 0))
        source_description = (
            f"Cliente cadastrado #{cadastro_cliente_id}"
            if cadastro_cliente_id is not None
            else f"Estudo avulso #{getattr(self, 'pending_cnis_registration', {}).get('study_id', '—')}"
        )
        page_description = (
            f"{parsed.paginas} página(s)" if parsed.paginas else "dados já importados"
        )
        tk.Label(
            title_bar,
            text=(
                f"Arquivo: {Path(parsed.arquivo).name}  •  "
                f"{page_description}  •  "
                f"Data-base: {formatar_data_br(calculation.get('data_referencia'))}  •  "
                f"{source_description}"
            ),
            bg=BG, fg=MUTED, font=("Segoe UI", 9),
        ).pack(anchor="w", pady=(3, 0))

        cards = tk.Frame(window, bg=BG)
        cards.pack(fill="x", padx=18, pady=(8, 12))
        confirmed_below_minimum = sum(
            1 for item in below_rows
            if item.get("diferenca_base_centavos") is not None
            and item.get("diferenca_base_centavos") > 0
        )
        card_data = [
            ("Vínculos", str(summary["quantidade_vinculos"]), "períodos e fontes"),
            ("Competências", str(summary["quantidade_competencias"]), "registros encontrados"),
            ("Meses sem lançamento", str(summary.get("quantidade_lacunas_remuneracao", 0)), "lacunas documentais para conferência em vínculos ativos e encerrados"),
            ("Indicadores", str(summary["quantidade_indicadores"]), "siglas para conferir"),
            ("Com diferença ao mínimo", str(confirmed_below_minimum), "somente meses com salário legível e base oficial"),
            ("Diferença de base", money(summary["soma_diferencas_base_centavos"]), "valor que falta na base salarial, não é guia"),
            ("Complemento principal estimado", money(summary["soma_complementacao_estimadas_centavos"]), "sem juros, multa ou agrupamentos"),
        ]
        for index, (label, value, note) in enumerate(card_data):
            card = tk.Frame(
                cards, bg=PANEL, highlightbackground=BORDER,
                highlightthickness=1, padx=12, pady=10,
            )
            card.grid(row=0, column=index, sticky="nsew", padx=(0 if index == 0 else 7, 0))
            cards.grid_columnconfigure(index, weight=1)
            tk.Label(card, text=label, bg=PANEL, fg=MUTED, font=("Segoe UI", 8, "bold")).pack(anchor="w")
            tk.Label(card, text=value, bg=PANEL, fg=TEXT, font=("Segoe UI", 16, "bold")).pack(anchor="w", pady=(3, 0))
            tk.Label(card, text=note, bg=PANEL, fg=MUTED, font=("Segoe UI", 8), wraplength=180).pack(anchor="w", pady=(2, 0))

        overview = tk.Frame(window, bg=PANEL, highlightbackground=BORDER, highlightthickness=1, padx=12, pady=8)
        overview.pack(fill="x", padx=18, pady=(0, 10))
        time_days = calculation.get("tempo_dias")
        time_text = (
            f"Tempo preliminar: {calculation.get('tempo_anos_decimal') or 'não calculado'} "
            + (f"({time_days} dias)" if time_days is not None else "")
        )
        grace_period = calculation.get("carencia_meses")
        overview_text = (
            f"{time_text}   •   Carência preliminar: "
            f"{grace_period if grace_period is not None else 'não calculada'} competência(s)   •   "
            f"Vínculos pendentes: {calculation.get('vinculos_pendentes', '—')}   •   "
            f"Salários pendentes: {calculation.get('competencias_pendentes_revisao', '—')}   •   "
            f"Salários sem valor legível: {calculation.get('competencias_sem_salario_identificado', '—')}"
        )
        tk.Label(
            overview, text=overview_text, bg=PANEL, fg=TEXT,
            font=("Segoe UI", 9, "bold"), wraplength=1370, justify="left",
        ).pack(anchor="w")
        tk.Label(
            overview,
            text=(
                "A contagem é preliminar e usa somente dados com confiança suficiente e sem bloqueios conhecidos. "
                "A complementação é estimativa documental: não inclui juros/multa, não emite guia e não significa "
                "reconhecimento do INSS. O CNIS original permanece preservado."
            ),
            bg=PANEL, fg=MUTED, font=("Segoe UI", 8), wraplength=1370, justify="left",
        ).pack(anchor="w", pady=(4, 0))

        # Área única e rolável: a análise do mesmo CNIS não deve ficar fragmentada
        # em várias abas. Cada seção aparece em sequência e mantém seus detalhes/ações.
        content_shell = tk.Frame(window, bg=BG)
        content_shell.pack(fill="both", expand=True, padx=18, pady=(0, 12))
        content_canvas = tk.Canvas(content_shell, bg=BG, highlightthickness=0, borderwidth=0)
        content_scrollbar = ttk.Scrollbar(content_shell, orient="vertical", command=content_canvas.yview)
        content_canvas.configure(yscrollcommand=content_scrollbar.set)
        content_scrollbar.pack(side="right", fill="y")
        content_canvas.pack(side="left", fill="both", expand=True)
        content_frame = tk.Frame(content_canvas, bg=BG)
        content_window_id = content_canvas.create_window((0, 0), window=content_frame, anchor="nw")

        def _sync_cnis_scroll_region(_event: Any = None) -> None:
            content_canvas.configure(scrollregion=content_canvas.bbox("all"))

        def _fit_cnis_content_width(event: Any) -> None:
            content_canvas.itemconfigure(content_window_id, width=event.width)

        content_frame.bind("<Configure>", _sync_cnis_scroll_region)
        content_canvas.bind("<Configure>", _fit_cnis_content_width)

        def build_table_tab(
            tab_title: str,
            columns: list[tuple[str, str, int]],
            rows: list[dict[str, Any]],
            values_builder: Any,
            detail_builder: Any,
            tags_builder: Any = None,
            empty_text: str = "Nenhum registro encontrado.",
            tab_frame: tk.Misc | None = None,
        ) -> tuple[ttk.Treeview, tk.Text, dict[str, dict[str, Any]]]:
            tab = tab_frame or tk.Frame(content_frame, bg=BG)
            tab.pack(fill="both", expand=True, padx=0, pady=5)
            section_heading = tk.Label(
                tab, text=tab_title, bg=BG, fg=TEXT,
                font=("Segoe UI", 11, "bold"), anchor="w",
            )
            section_heading.pack(fill="x", padx=7, pady=(4, 2))
            table_frame = tk.Frame(tab, bg=PANEL, highlightbackground=BORDER, highlightthickness=1)
            table_frame.pack(fill="both", expand=True, padx=7, pady=7)
            column_ids = [item[0] for item in columns]
            tree = ttk.Treeview(table_frame, columns=column_ids, show="headings", height=14)
            for key, label, width in columns:
                tree.heading(key, text=label)
                tree.column(key, width=width, minwidth=60, anchor="w", stretch=True)
            vertical = ttk.Scrollbar(table_frame, orient="vertical", command=tree.yview)
            horizontal = ttk.Scrollbar(table_frame, orient="horizontal", command=tree.xview)
            tree.configure(yscrollcommand=vertical.set, xscrollcommand=horizontal.set)
            tree.grid(row=0, column=0, sticky="nsew", padx=(7, 0), pady=(7, 0))
            vertical.grid(row=0, column=1, sticky="ns", padx=(0, 7), pady=(7, 0))
            horizontal.grid(row=1, column=0, sticky="ew", padx=(7, 0), pady=(0, 7))
            table_frame.grid_rowconfigure(0, weight=1)
            table_frame.grid_columnconfigure(0, weight=1)
            tree.tag_configure("problem", background="#FFF0E8")
            tree.tag_configure("block", background="#FDECEC")
            tree.tag_configure("ok", background="#EAF7F0")
            detail = tk.Text(tab, height=6, wrap="word", bg=PANEL, fg=TEXT, relief="solid", bd=1, font=("Segoe UI", 9))
            detail.pack(fill="x", padx=7, pady=(0, 7))
            by_iid: dict[str, dict[str, Any]] = {}
            if not rows:
                tree.insert("", "end", values=tuple("—" for _ in columns))
                detail.insert("1.0", empty_text)
            else:
                for index, item in enumerate(rows):
                    iid = str(index)
                    by_iid[iid] = item
                    tag = tags_builder(item) if tags_builder else ""
                    tree.insert(
                        "", "end", iid=iid,
                        values=values_builder(item),
                        tags=(tag,) if tag else (),
                    )

            def show_detail(_event: Any = None) -> None:
                selected = tree.selection()
                if not selected or selected[0] not in by_iid:
                    return
                body = detail_builder(by_iid[selected[0]])
                detail.configure(state="normal")
                detail.delete("1.0", "end")
                detail.insert("1.0", body)
                detail.configure(state="disabled")

            tree.bind("<<TreeviewSelect>>", show_detail)
            if rows:
                first = tree.get_children()
                if first:
                    tree.selection_set(first[0])
                    show_detail()
            detail.configure(state="disabled")
            return tree, detail, by_iid

        def text_money(value: Any) -> str:
            return money(value) if value is not None else "—"

        def salary_amount_text(item: dict[str, Any]) -> str:
            if item.get("salario_valor_invalido"):
                return "VALOR INVÁLIDO"
            if item.get("salario_ausente"):
                return "SALÁRIO AUSENTE"
            return text_money(item.get("salario_cents_validado"))

        def contribution_amount_text(item: dict[str, Any]) -> str:
            if item.get("contribuicao_valor_invalido"):
                return "VALOR INVÁLIDO"
            return text_money(item.get("contribuicao_cents_validada"))

        def row_observations(item: dict[str, Any]) -> dict[str, Any]:
            raw = item.get("observacoes")
            if isinstance(raw, dict):
                return raw
            try:
                payload = json.loads(str(raw or "{}"))
            except (TypeError, ValueError, json.JSONDecodeError):
                return {}
            return payload if isinstance(payload, dict) else {}

        def link_detail(item: dict[str, Any]) -> str:
            return "\n".join([
                f"Empregador/origem: {item.get('empregador') or 'não identificado'}",
                f"Sequência CNIS: {item.get('sequencia_cnis') or '—'}  •  Vínculo: {item.get('id') or '—'}",
                f"Categoria: {item.get('tipo_filiado') or 'não identificada'}  •  Natureza: {item.get('categoria') or '—'}",
                f"Período: {formatar_data_br(item.get('data_inicio'))} a {formatar_data_br(item.get('data_fim'), 'em aberto/não informada')}",
                f"Identificador do empregador: {item.get('identificador_empregador_legivel') or item.get('cnpj') or 'não identificado'}",
                f"Cargo/função: {item.get('cargo_funcao') or '—'}  •  CBO: {item.get('cbo') or '—'}",
                f"Confiança da extração: {item.get('confianca_extracao') or 'não classificada'}",
                f"Indicadores: {', '.join(item.get('indicadores_lista') or []) or 'nenhum extraído'}",
                f"Texto original do CNIS: {str(row_observations(item).get('texto_original') or '')[:500] or 'não preservado nesta linha'}",
                f"Alertas de extração: {'; '.join(row_observations(item).get('avisos_validacao') or []) or 'nenhum alerta associado'}",
                "Conferir os dados com a página do CNIS antes de confirmar o período.",
            ])

        links_rows = analysis["vinculos"]
        link_tree, _link_detail_box, link_by_iid = build_table_tab(
            "Vínculos e períodos",
            [
                ("sequence", "Seq.", 55), ("employer", "Empregador / origem", 230),
                ("employer_id", "CNPJ / identificador", 175),
                ("category", "Categoria", 140), ("start", "Início", 95),
                ("end", "Fim", 95), ("nature", "Natureza", 115),
                ("confidence", "Confiança", 100), ("indicators", "Indicadores", 180),
            ],
            links_rows,
            lambda item: (
                item.get("sequencia_cnis") or "—",
                item.get("empregador") or "Não identificado",
                item.get("identificador_empregador_legivel") or "Não informado",
                item.get("tipo_filiado") or "Não identificada",
                formatar_data_br(item.get("data_inicio")),
                formatar_data_br(item.get("data_fim"), "Em aberto"),
                item.get("categoria") or "—",
                item.get("confianca_extracao") or "—",
                ", ".join(item.get("indicadores_lista") or []) or "—",
            ),
            link_detail,
            lambda item: "problem" if item.get("quantidade_indicadores") else "",
            "O leitor não identificou vínculos neste PDF.",
        )
        if cadastro_cliente_id is not None:
            link_actions = tk.Frame(link_tree.master.master, bg=BG)
            link_actions.pack(fill="x", padx=7, pady=(0, 7))

            def edit_registered_link() -> None:
                selection = link_tree.selection()
                row = link_by_iid.get(selection[0]) if selection else None
                if not row:
                    messagebox.showwarning(
                        "Selecione um vínculo",
                        "Selecione a linha do vínculo que deseja revisar.",
                        parent=window,
                    )
                    return
                previous_client_id = self.selected_client_id
                self.selected_client_id = int(cadastro_cliente_id)
                try:
                    saved = self._edit_selected_vinculo(row_override=row, refresh=False)
                finally:
                    self.selected_client_id = previous_client_id
                if saved:
                    window.destroy()
                    self._show_selected_client_cnis_analysis(int(cadastro_cliente_id))

            ttk.Button(
                link_actions,
                text="Editar vínculo selecionado",
                command=edit_registered_link,
            ).pack(side="left")
            tk.Label(
                link_actions,
                text="A edição fica registrada no histórico de alterações.",
                bg=BG, fg=MUTED, font=("Segoe UI", 8),
            ).pack(side="left", padx=10)

        link_by_id = {str(item.get("id")): item for item in links_rows}
        indicator_rows = analysis["indicadores"]

        def indicator_detail(item: dict[str, Any]) -> str:
            code = str(item.get("indicador") or "")
            link = link_by_id.get(str(item.get("vinculo_id"))) or {}
            metadata = interpretar_indicador_cnis(
                code,
                competencia=item.get("competencia"),
                categoria=link.get("tipo_filiado"),
            )
            body = [
                f"Indicador: {code}",
                f"Origem: {item.get('origem_registro') or '—'}  •  Vínculo: {item.get('vinculo') or '—'}",
                f"Sequência: {item.get('sequencia_cnis') or '—'}  •  Competência: {item.get('competencia') or '—'}",
            ]
            if metadata:
                body.extend([
                    f"Descrição: {metadata.get('titulo') or metadata.get('descricao_oficial') or '—'}",
                    f"Explicação: {metadata.get('explicacao') or metadata.get('esclarecimentos') or '—'}",
                    f"Efeito preliminar: {metadata.get('efeito_preliminar') or '—'}",
                    f"Severidade: {metadata.get('severidade') or metadata.get('severidade_padrao') or '—'}",
                    f"Fundamento: {metadata.get('fundamento') or 'Anexo V da Portaria DIRBEN/INSS nº 990/2022'}",
                    f"Bloqueia a prévia: {'SIM' if metadata.get('bloqueia_previa') else 'não identificado como bloqueio'}",
                    f"Providência sugerida: {metadata.get('providencia') or metadata.get('esclarecimentos') or 'Conferir o Anexo V e a página original do CNIS.'}",
                ])
            else:
                body.extend([
                    "Descrição: código ainda sem explicação única no catálogo local desta versão.",
                    "Providência: conferir a legenda do CNIS e o Anexo V vigente; o código foi preservado sem interpretação presumida.",
                ])
            return "\n".join(str(part) for part in body if part is not None)

        build_table_tab(
            "Indicadores",
            [
                ("code", "Código", 180), ("origin", "Origem", 155),
                ("sequence", "Seq. CNIS", 85), ("employer", "Vínculo / empregador", 260),
                ("competence", "Competência", 100), ("link", "ID vínculo", 75),
            ],
            indicator_rows,
            lambda item: (
                item.get("indicador") or "—", item.get("origem_registro") or "—",
                item.get("sequencia_cnis") or "—", item.get("vinculo") or "—",
                item.get("competencia") or "—", item.get("vinculo_id") or "—",
            ),
            indicator_detail,
            lambda _item: "problem",
            "Nenhum indicador foi extraído. Isso não significa que o CNIS esteja livre de pendências.",
        )

        salary_rows = analysis["salarios"]

        def salary_detail(item: dict[str, Any]) -> str:
            return "\n".join([
                f"Competência: {item.get('competencia') or '—'}  •  Sequência: {item.get('sequencia_cnis') or '—'}",
                f"Empregador/vínculo: {item.get('empregador') or '—'}  •  Categoria: {item.get('categoria') or '—'}",
                f"Data do pagamento: {formatar_data_br(item.get('data_pagamento'), 'não informada')}",
                f"Salário de contribuição: {salary_amount_text(item)}",
                f"Valor de contribuição informado: {contribution_amount_text(item)}",
                f"Indicadores: {', '.join(item.get('indicadores_lista') or []) or 'nenhum'}",
                f"Confiança: {item.get('confianca_extracao') or 'não classificada'}  •  Status: {item.get('status_validacao') or 'pendente de conferência'}",
                f"Observações: {', '.join(row_observations(item).get('avisos_validacao') or []) or '—'}",
                f"Texto original do CNIS: {str(row_observations(item).get('texto_original') or '')[:500] or 'não preservado nesta linha'}",
                "Salário de contribuição não é salário líquido nem valor de contribuição paga.",
            ])

        salary_tree, _salary_detail_box, salary_by_iid = build_table_tab(
            "Salários e contribuições",
            [
                ("competence", "Competência", 100), ("sequence", "Seq.", 55),
                ("paid_date", "Pagamento", 95),
                ("employer", "Vínculo / empregador", 240), ("category", "Categoria", 140),
                ("salary", "Salário de contribuição", 150), ("paid", "Contribuição paga", 140),
                ("type", "Tipo de lançamento", 125), ("confidence", "Confiança", 100),
                ("indicators", "Indicadores", 180),
            ],
            salary_rows,
            lambda item: (
                item.get("competencia") or "—", item.get("sequencia_cnis") or "—",
                formatar_data_br(item.get("data_pagamento")),
                item.get("empregador") or "—", item.get("categoria") or "—",
                salary_amount_text(item),
                contribution_amount_text(item),
                item.get("tipo_lancamento") or "—",
                item.get("confianca_extracao") or "—",
                ", ".join(item.get("indicadores_lista") or []) or "—",
            ),
            salary_detail,
            lambda item: (
                "block" if item.get("salario_valor_invalido") or item.get("contribuicao_valor_invalido")
                else "problem" if item.get("salario_ausente") else ""
            ),
            "Nenhuma competência de salário/contribuição foi extraída.",
        )
        if cadastro_cliente_id is not None:
            salary_actions = tk.Frame(salary_tree.master.master, bg=BG)
            salary_actions.pack(fill="x", padx=7, pady=(0, 7))

            def edit_registered_salary() -> None:
                selection = salary_tree.selection()
                row = salary_by_iid.get(selection[0]) if selection else None
                if not row:
                    messagebox.showwarning(
                        "Selecione uma competência",
                        "Selecione a linha da remuneração/contribuição que deseja revisar.",
                        parent=window,
                    )
                    return
                previous_client_id = self.selected_client_id
                self.selected_client_id = int(cadastro_cliente_id)
                try:
                    saved = self._edit_remuneracao(row_override=row, refresh=False)
                finally:
                    self.selected_client_id = previous_client_id
                if saved:
                    window.destroy()
                    self._show_selected_client_cnis_analysis(int(cadastro_cliente_id))

            ttk.Button(
                salary_actions,
                text="Editar salário/contribuição selecionado",
                command=edit_registered_salary,
            ).pack(side="left")
            tk.Label(
                salary_actions,
                text="A revisão é gravada no cadastro e no histórico de alterações.",
                bg=BG, fg=MUTED, font=("Segoe UI", 8),
            ).pack(side="left", padx=10)

        def below_detail(item: dict[str, Any]) -> str:
            body = [
                f"Competência: {item.get('competencia')}",
                f"Salário consolidado: {text_money(item.get('total_salario_centavos'))}",
                f"Salário mínimo oficial: {text_money(item.get('salario_minimo_centavos'))}",
                f"Diferença de base até o mínimo: {text_money(item.get('diferenca_base_centavos'))}",
                f"Alíquota estimada: {item.get('aliquota_complementacao_percentual') or 'não definida'}",
                f"Complemento estimado: {text_money(item.get('complementacao_estimada_centavos'))}",
                f"Situação: {item.get('situacao_legivel') or item.get('status_label') or 'Revisar enquadramento'}",
                f"O que fazer agora: {item.get('providencia_sugerida') or 'Confira os dados e a regra aplicável antes de concluir.'}",
                f"Código interno para auditoria: {item.get('status') or '—'}",
                f"Indicadores do CNIS: {', '.join(item.get('indicadores_cnis') or []) or 'nenhum identificado'}",
                "",
                str(item.get("explicacao") or ""),
                "",
                "A diferença de base não é o valor da guia. A estimativa de complemento é apenas para as categorias com enquadramento identificado, não inclui juros/multa e não substitui o cálculo oficial no Meu INSS/GPS.",
            ]
            if item.get("achados_impeditivos"):
                body.extend(["", "Pendências que impedem a estimativa: " + "; ".join(item["achados_impeditivos"])])
            return "\n".join(body)

        annual_plan_rows = (
            analysis.get("planejamento_ajustes_ec103", {}).get("anos") or []
        )
        annual_plan_shell = tk.Frame(content_frame, bg=BG)
        annual_plan_note = tk.Label(
            annual_plan_shell,
            text=(
                "Planejamento preliminar por ano civil (art. 29 da EC 103/2019). "
                "O quadro compara alternativas: usar excedente de outro mês, agrupar salários abaixo do mínimo "
                "ou complementar individualmente. Não some as três estratégias: são alternativas. "
                "O 13º salário fica fora do planejamento. O sistema não executa o ajuste nem emite guia; "
                "após processadas pelo INSS, as opções de ajuste são irreversíveis e devem ser conferidas antes."
            ),
            bg=BG, fg=MUTED, font=("Segoe UI", 9), wraplength=1380, justify="left",
        )
        annual_plan_note.pack(anchor="w", padx=8, pady=(8, 4))

        def annual_plan_detail(item: dict[str, Any]) -> str:
            usage = item.get("uso_excedentes") or {}
            transfers = usage.get("transferencias") or []
            complete = usage.get("competencias_totalmente_completadas") or []
            partial = usage.get("competencias_parcialmente_completadas") or []
            groupings = item.get("agrupamentos_exatos") or []
            blocked = item.get("competencias_bloqueadas") or []
            body = [
                f"Ano civil: {item.get('ano')}",
                f"Excedentes disponíveis: {text_money(item.get('total_excedentes_disponiveis_centavos'))}",
                f"Diferenças de base nos meses elegíveis: {text_money(item.get('total_diferencas_abaixo_minimo_centavos'))}",
                f"Valor proposto para transferência: {text_money(usage.get('valor_transferido_centavos'))}",
                f"Complementação individual isolada (sem excedentes/agrupamento): {text_money(item.get('complementacao_individual_estimada_centavos'))}",
                "",
                "TRANSFERÊNCIAS DE EXCEDENTE",
            ]
            if transfers:
                for transfer in transfers:
                    body.append(
                        f"{transfer.get('competencia_origem')} → {transfer.get('competencia_destino')}: "
                        f"{text_money(transfer.get('valor_transferido_centavos'))}"
                    )
            else:
                body.append("Nenhuma transferência completa ou parcial foi sugerida com os dados elegíveis.")
            body.extend([
                "Competências que alcançariam o mínimo pelo excedente: " + (", ".join(complete) or "nenhuma"),
                "Transferências parciais: " + (
                    "; ".join(
                        f"{row.get('competencia')} — transferido {text_money(row.get('valor_transferido_centavos'))}, "
                        f"restante {text_money(row.get('valor_ainda_faltante_centavos'))}"
                        for row in partial
                    ) or "nenhuma"
                ),
                "",
                "AGRUPAMENTOS EXATOS",
            ])
            if groupings:
                for group in groupings:
                    body.append(
                        f"{', '.join(group.get('competencias_origem') or [])} → "
                        f"destino sugerido {group.get('competencia_destino_sugerida')}: "
                        f"{text_money(group.get('salario_agrupado_centavos'))}"
                    )
            else:
                body.append("Nenhum grupo exato, sem ultrapassar o mínimo, foi encontrado.")
            if blocked:
                body.extend(["", "COMPETÊNCIAS NÃO INCLUÍDAS NO PLANEJAMENTO"])
                for row in blocked:
                    body.append(f"{row.get('competencia')}: {row.get('motivo')}")
            body.extend(["", str(item.get("observacao") or "")])
            body.append(
                "Importante: é uma simulação de possibilidades. Não foi feita alteração no CNIS, "
                "não foi emitida DARF/GPS e não foi declarada regularizada nenhuma competência."
            )
            return "\\n".join(body)

        build_table_tab(
            "Planejamento de regularização — alternativas por ano civil",
            [
                ("year", "Ano", 70),
                ("surplus", "Excedentes disponíveis", 150),
                ("deficit", "Diferenças elegíveis", 145),
                ("transferred", "Transferido", 120),
                ("completed", "Meses completados", 120),
                ("groups", "Agrupamentos exatos", 120),
                ("complement", "Complemento individual estimado", 175),
            ],
            annual_plan_rows,
            lambda item: (
                item.get("ano") or "—",
                text_money(item.get("total_excedentes_disponiveis_centavos")),
                text_money(item.get("total_diferencas_abaixo_minimo_centavos")),
                text_money((item.get("uso_excedentes") or {}).get("valor_transferido_centavos")),
                len((item.get("uso_excedentes") or {}).get("competencias_totalmente_completadas") or []),
                len(item.get("agrupamentos_exatos") or []),
                text_money(item.get("complementacao_individual_estimada_centavos")),
            ),
            annual_plan_detail,
            lambda item: "problem" if item.get("competencias_bloqueadas") else "ok",
            "Não há competências elegíveis suficientes para montar um plano anual.",
            tab_frame=annual_plan_shell,
        )

        below_tab = tk.Frame(content_frame, bg=BG)
        below_note = tk.Label(
            below_tab,
            text=(
                "O sistema consolida salários por competência e mostra as diferenças em relação ao mínimo. "
                "A complementação individual é estimativa de principal, sem juros ou multa. "
                "O planejamento anual apresenta cenários alternativos, sem executar ajustes ou gerar guias."
            ),
            bg=BG, fg=MUTED, font=("Segoe UI", 9), wraplength=1380, justify="left",
        )
        below_note.pack(anchor="w", padx=8, pady=(8, 4))
        _, below_detail_box, _ = build_table_tab(
            "Diferenças e registros pendentes",
            [
                ("competence", "Competência", 100), ("total", "Salário consolidado", 145),
                ("minimum", "Mínimo oficial", 135), ("gap", "Diferença de base", 140),
                ("rate", "Alíquota", 80), ("estimated", "Complemento estimado", 160),
                ("status", "Situação / próximo passo", 270),
            ],
            below_rows,
            lambda item: (
                item.get("competencia") or "—",
                text_money(item.get("total_salario_centavos")),
                text_money(item.get("salario_minimo_centavos")),
                text_money(item.get("diferenca_base_centavos")),
                (str(item.get("aliquota_complementacao_percentual")) + "%") if item.get("aliquota_complementacao_percentual") else "—",
                text_money(item.get("complementacao_estimada_centavos")),
                item.get("status_label") or item.get("status") or "—",
            ),
            below_detail,
            lambda item: (
                "ok" if item.get("status") in {"ACIMA_DO_MINIMO", "NO_MINIMO"}
                else "block" if item.get("status") in {
                    "BASE_OFICIAL_AUSENTE", "CONFERENCIA_OBRIGATORIA",
                    "SALARIO_NAO_IDENTIFICADO", "CONFIRMAR_PLANO_CI",
                    "CONFIRMAR_CONCOMITANCIA", "CONFIRMAR_CATEGORIA",
                    "CATEGORIA_NAO_IDENTIFICADA", "REGULARIZACAO_ESPECIFICA",
                    "REVISAR_REGRA_ANTERIOR",
                }
                else "problem" if item.get("status") == "ESTIMATIVA_POR_CATEGORIA"
                else ""
            ),
            "Nenhuma competência abaixo do mínimo foi identificada com as bases oficiais disponíveis.",
            tab_frame=below_tab,
        )
        below_actions = tk.Frame(below_tab, bg=BG)
        below_actions.pack(fill="x", padx=8, pady=(0, 8))
        if cadastro_cliente_id is None:
            ttk.Button(
                below_actions,
                text="Abrir correções hipotéticas do CNIS",
                command=lambda: (window.destroy(), self._simulate_pre_registration_cnis_correction()),
            ).pack(side="left")
            correction_note = (
                "As correções são cenários: não alteram o PDF original nem registram pagamento."
            )
        else:
            correction_note = (
                "Este painel consulta o cadastro sem alterá-lo. Para gravar uma correção real, "
                "use os editores do vínculo/remuneração; a hipótese avulsa não é promovida automaticamente."
            )
        tk.Label(
            below_actions,
            text=correction_note,
            bg=BG, fg=MUTED, font=("Segoe UI", 8), wraplength=1050, justify="left",
        ).pack(side="left", padx=10)

        finding_rows = analysis["achados"]
        warning_rows = [
            {"codigo": "AVISO_PREVIA", "titulo": "Aviso da prévia", "descricao": item, "severidade": "CONFERIR"}
            for item in (calculation.get("avisos") or [])
        ]
        all_issues = finding_rows + warning_rows

        def issue_detail(item: dict[str, Any]) -> str:
            return "\n".join([
                f"Gravidade: {item.get('severidade') or '—'}",
                f"Código: {item.get('codigo') or '—'}",
                f"Vínculo: {item.get('vinculo_id') or '—'}  •  Competência: {item.get('competencia') or '—'}",
                f"Indicador: {item.get('indicador') or '—'}",
                "",
                str(item.get("descricao") or item.get("titulo") or ""),
                "",
                f"Página de origem: {', '.join(map(str, item.get('paginas_origem') or [])) or 'conferir PDF original'}",
            ])

        build_table_tab(
            "Pendências e oportunidades",
            [
                ("severity", "Gravidade", 130), ("code", "Código", 230),
                ("competence", "Competência", 100), ("indicator", "Indicador", 130),
                ("title", "Ocorrência / aviso", 430),
            ],
            all_issues,
            lambda item: (
                item.get("severidade") or "CONFERIR", item.get("codigo") or "—",
                item.get("competencia") or "—", item.get("indicador") or "—",
                item.get("titulo") or item.get("descricao") or "Aviso",
            ),
            issue_detail,
            lambda item: "block" if item.get("severidade") == "BLOQUEIA_PREVIA" else "problem",
            "Nenhuma pendência catalogada. Confira o documento original mesmo assim.",
        )

        footer = tk.Frame(window, bg=BG)
        footer.pack(fill="x", padx=18, pady=(0, 12))
        ttk.Button(
            footer,
            text="Recalcular após correções",
            command=lambda: (window.destroy(), self._simulate_pre_registration_cnis_correction()),
        ).pack(side="left")
        ttk.Button(footer, text="Fechar painel", command=window.destroy).pack(side="right")

    def _complete_registration_from_cnis_preview(self) -> None:
        """Grava o cadastro e o CNIS somente após a prévia ser conferida pelo usuário."""
        pending = getattr(self, "pending_cnis_registration", None)
        if not pending:
            messagebox.showinfo("Prévia não disponível", "Analise um CNIS antes de iniciar o cadastro.", parent=self.root)
            return
        parsed = pending["result"]
        personal = dict(pending.get("personal") or {})
        extracted_cpf = digits(personal.get("cpf"))
        matches = []
        if len(extracted_cpf) == 11:
            matches = [
                client for client in self.db.list_clients(search=extracted_cpf)
                if digits(client.get("cpf")) == extracted_cpf
            ]

        if matches:
            existing = matches[0]
            use_existing = messagebox.askyesno(
                "CPF já cadastrado",
                f"O CPF {self._mask_cpf(extracted_cpf)} já pertence a {existing['nome']} (ID {existing['id']}).\n\n"
                "Importar o CNIS nesse cadastro? Os dados pessoais existentes não serão substituídos.",
                parent=self.root,
            )
            if not use_existing:
                return
            client_id = int(existing["id"])
        else:
            initial = {
                "nome": personal.get("nome") or personal.get("nome_completo") or "",
                "cpf": extracted_cpf,
                "nit_pis_pasep": personal.get("nit_pis_pasep") or personal.get("pis_pasep") or "",
                "data_nascimento": personal.get("data_nascimento") or "",
                "sexo": personal.get("sexo") or "NAO_INFORMADO",
                "tipo_beneficio": "NAO_INFORMADO",
                "observacoes": "Cadastro iniciado após prévia automática do CNIS. Conferir dados pessoais e documentos originais.",
            }
            data = self._client_dialog(initial_values=initial)
            if not data:
                return
            cpf = digits(data.get("cpf"))
            if len(cpf) != 11:
                messagebox.showwarning("CPF obrigatório", "Informe os 11 dígitos do CPF para cadastrar a pessoa.", parent=self.root)
                return
            duplicates = [
                client for client in self.db.list_clients(search=cpf)
                if digits(client.get("cpf")) == cpf
            ]
            if duplicates:
                messagebox.showwarning(
                    "CPF já cadastrado",
                    f"Este CPF já pertence a {duplicates[0]['nome']} (ID {duplicates[0]['id']}). Abra esse cadastro para importar o CNIS.",
                    parent=self.root,
                )
                return
            try:
                client_id = self.db.add_client(
                    nome=str(data.get("nome", "")),
                    cpf=str(data.get("cpf", "")),
                    nit_pis_pasep=str(data.get("nit_pis_pasep", "")) or None,
                    data_nascimento=str(iso_date_or_none(str(data.get("data_nascimento", "")), "Data de nascimento", required=True)),
                    sexo=str(data.get("sexo", "NAO_INFORMADO")),
                    der=iso_date_or_none(str(data.get("der", "")), "DER"),
                    dib=iso_date_or_none(str(data.get("dib", "")), "DIB"),
                    pbc_marco=codigo_marco_pbc(data.get("pbc_marco", "DER")),
                    pbc_data=iso_date_or_none(str(data.get("pbc_data", "")), "Data do marco do PBC"),
                    tipo_beneficio=str(data.get("tipo_beneficio", "NAO_INFORMADO")),
                    data_fato_gerador=iso_date_or_none(str(data.get("data_fato_gerador", "")), "Data do fato gerador"),
                    observacoes=str(data.get("observacoes", "")),
                )
            except (ValueError, sqlite3.IntegrityError) as exc:
                messagebox.showerror("Não foi possível cadastrar", str(exc), parent=self.root)
                return

        try:
            imported = save_to_database(parsed, client_id, database=self.db)
        except Exception as exc:
            messagebox.showerror(
                "Cadastro criado; CNIS não importado",
                f"O cadastro foi preservado, mas a importação deve ser repetida.\n\n{type(exc).__name__}: {exc}",
                parent=self.root,
            )
            self._set_client(client_id)
            self.show_clients()
            return

        self.pending_cnis_registration = None
        self._set_client(client_id)
        self.last_calculation_client_id = None
        messagebox.showinfo(
            "Cadastro concluído",
            f"Pessoa cadastrada e CNIS importado.\nVínculos: {imported['vinculos_inseridos']}\n"
            f"Competências: {imported['remuneracoes_inseridas']}\n\n"
            "Os registros continuam pendentes de revisão; a prévia não substitui a conferência do documento original.",
            parent=self.root,
        )
        if imported["remuneracoes_inseridas"]:
            self.show_remuneracoes()
        else:
            self.show_vinculos()
        self._audit_selected_client_cnis()

    def _save_calculation_snapshot(self) -> None:
        result = getattr(self, "last_calculation_result", None)
        if (
            not result
            or not self.selected_client_id
            or not self.selected_client
            or getattr(self, "last_calculation_client_id", None) != self.selected_client_id
        ):
            messagebox.showinfo(
                "Atualize a prévia",
                "Selecione um cliente e atualize a prévia deste cliente antes de salvar uma versão.",
                parent=self.root,
            )
            return

        default_name = f"Planejamento - {datetime.now().strftime('%d/%m/%Y %H:%M')}"
        name = simpledialog.askstring(
            "Salvar planejamento",
            "Nome desta versão do planejamento:",
            initialvalue=default_name,
            parent=self.root,
        )
        if name is None:
            return
        try:
            snapshot = montar_snapshot_calculo(result)
            calculation_id = self.db.save_calculation(
                client_id=self.selected_client_id,
                nome_calculo=name,
                der=self.selected_client.get("der"),
                data_referencia=result["data_referencia"],
                versao_motor=VERSAO_MOTOR,
                resultado=snapshot,
            )
        except (ValueError, LookupError, sqlite3.Error) as exc:
            messagebox.showerror("Não foi possível salvar", str(exc), parent=self.root)
            return

        messagebox.showinfo(
            "Planejamento salvo",
            f"A versão foi registrada no histórico local (registro {calculation_id}).",
            parent=self.root,
        )

    def _show_calculation_history(self) -> None:
        if not self.selected_client_id or not self.selected_client:
            messagebox.showinfo("Selecione um cliente", "Selecione um cliente para consultar o histórico.", parent=self.root)
            return
        history_client_id = int(self.selected_client_id)
        history_client_name = str(self.selected_client["nome"])
        try:
            records = self.db.list_calculations(history_client_id)
        except (ValueError, sqlite3.Error, json.JSONDecodeError) as exc:
            messagebox.showerror("Não foi possível abrir o histórico", str(exc), parent=self.root)
            return
        if not records:
            messagebox.showinfo("Histórico vazio", "Ainda não há versões salvas para este cliente.", parent=self.root)
            return

        window = tk.Toplevel(self.root)
        window.title("Histórico de planejamentos")
        window.geometry("980x620")
        window.minsize(780, 480)
        window.configure(bg=BG)
        tk.Label(
            window, text=f"Versões salvas — {history_client_name}",
            bg=BG, fg=TEXT, font=("Segoe UI", 15, "bold"),
        ).pack(anchor="w", padx=18, pady=(16, 8))
        tk.Label(
            window,
            text="Cada registro preserva a fotografia da prévia e a versão do motor usada naquele momento. Os dados cadastrais e documentos não são copiados para o histórico.",
            bg=BG, fg=MUTED, font=("Segoe UI", 9), wraplength=930, justify="left",
        ).pack(anchor="w", padx=18, pady=(0, 10))

        actions = tk.Frame(window, bg=BG)
        actions.pack(fill="x", padx=18, pady=(0, 8))
        ttk.Button(
            actions,
            text="Excluir versão selecionada",
            command=lambda: delete_selected_version(),
        ).pack(side="right")

        table_frame = tk.Frame(window, bg=PANEL, highlightbackground=BORDER, highlightthickness=1)
        table_frame.pack(fill="both", expand=True, padx=18, pady=(0, 10))
        columns = ("id", "nome", "referencia", "der", "motor", "criado")
        tree = ttk.Treeview(table_frame, columns=columns, show="headings", height=9)
        for key, label, width in [
            ("id", "ID", 55), ("nome", "Nome da versão", 270),
            ("referencia", "Data de referência", 125), ("der", "DER", 105),
            ("motor", "Motor", 100), ("criado", "Salvo em", 175),
        ]:
            tree.heading(key, text=label)
            tree.column(key, width=width, minwidth=65, anchor="w")
        scrollbar = ttk.Scrollbar(table_frame, orient="vertical", command=tree.yview)
        tree.configure(yscrollcommand=scrollbar.set)
        tree.pack(side="left", fill="both", expand=True, padx=(8, 0), pady=8)
        scrollbar.pack(side="right", fill="y", padx=(0, 8), pady=8)

        by_id = {str(item["id"]): item for item in records}
        for item in records:
            tree.insert(
                "", "end", iid=str(item["id"]),
                values=(
                    item["id"], item["nome_calculo"], item["data_referencia"],
                    item["der"] or "—", item["versao_motor"], item["criado_em"],
                ),
            )

        detail = tk.Text(window, height=10, wrap="word", bg=PANEL, fg=TEXT, relief="solid", bd=1, font=("Segoe UI", 9))
        detail.pack(fill="x", padx=18, pady=(0, 16))
        detail.insert("1.0", "Selecione uma versão para consultar a fotografia salva.")
        detail.configure(state="disabled")

        def show_saved_version(_event: Any = None) -> None:
            selection = tree.selection()
            if not selection:
                return
            item = by_id.get(selection[0])
            if not item:
                return
            snapshot = item["resultado"]
            age = snapshot.get("idade") or [None, None, None]
            lines = [
                f"Versão: {item['nome_calculo']}",
                f"Data de referência: {formatar_data_br(item['data_referencia'])} | DER: {formatar_data_br(item['der'], 'não informada')}",
                f"Motor: {item['versao_motor']} | Salvo em: {item['criado_em']}",
                f"Tempo: {snapshot.get('tempo_dias', 0)} dias ({snapshot.get('tempo_anos_decimal', '0')} anos)",
                f"Tempo sem conversão especial: {snapshot.get('tempo_dias_sem_conversao_especial', snapshot.get('tempo_dias', 0))} dias | Acréscimo por conversão: {snapshot.get('dias_acrescidos_conversao_especial', 0)} dias | Vínculos com conversão selecionada: {snapshot.get('vinculos_especiais_com_conversao_confirmada', 0)}",
                f"Idade: {age[0]}a {age[1]}m {age[2]}d | Carência: {snapshot.get('carencia_meses', 0)} meses",
                f"Vínculos selecionados: {snapshot.get('vinculos_selecionados', 0)} | Pendentes: {snapshot.get('vinculos_pendentes', 0)}",
                f"Modo da análise: {snapshot.get('modo_analise', 'SOMENTE_REVISADOS')} | CNIS usados automaticamente: {snapshot.get('vinculos_cnis_automaticos', 0)} vínculos e {snapshot.get('remuneracoes_cnis_automaticas', 0)} remunerações | bloqueados: {snapshot.get('vinculos_cnis_bloqueados', 0)} vínculos e {snapshot.get('remuneracoes_cnis_bloqueadas', 0)} remunerações",
                f"Competências revisadas: {snapshot.get('remuneracoes_revisadas', 0)} | Pendentes: {snapshot.get('competencias_pendentes_revisao', 0)} | Sem salário identificado: {snapshot.get('competencias_sem_salario_identificado', 0)} | Excluídas: {snapshot.get('competencias_excluidas', 0)}",
                "",
                "REGRAS:",
            ]
            for rule in snapshot.get("regras", []):
                status = "requisitos identificados" if rule.get("elegivel") else "não identificados"
                lines.append(f"• {rule.get('regra')}: {status}; pontos {rule.get('pontos', '—')}; RMI: não calculada.")
                for warning in rule.get("observacoes", []):
                    lines.append(f"  - {warning}")
            if snapshot.get("avisos"):
                lines.extend(["", "PENDÊNCIAS GERAIS:"] + [f"• {warning}" for warning in snapshot["avisos"]])
            if snapshot.get("indicadores_cnis_impacto"):
                impacts = snapshot["indicadores_cnis_impacto"]
                lines.extend(
                    ["", "IMPACTO INDIVIDUAL DOS INDICADORES CNIS:"]
                    + [f"• {formatar_impacto_indicador_cnis(item)}" for item in impacts[:40]]
                )
                if len(impacts) > 40:
                    lines.append(f"... e mais {len(impacts) - 40} indicador(es).")
            if snapshot.get("atividade_especial_documental"):
                lines.extend(["", "COBERTURA DOCUMENTAL — ATIVIDADE ESPECIAL:"])
                for item in snapshot["atividade_especial_documental"]:
                    lines.append(
                        f"• Vínculo #{item.get('vinculo_id')}: "
                        f"{item.get('dias_potencialmente_cobertos_por_documentos', 0)} dia(s) potencialmente cobertos; "
                        f"até 12/11/2019: {item.get('dias_potencialmente_cobertos_ate_12_11_2019', 0)}; "
                        f"desde 13/11/2019: {item.get('dias_potencialmente_cobertos_a_partir_13_11_2019', 0)}. "
                        "Não equivale a tempo especial reconhecido."
                    )
            detail.configure(state="normal")
            detail.delete("1.0", "end")
            detail.insert("1.0", "\n".join(lines))
            detail.configure(state="disabled")

        tree.bind("<<TreeviewSelect>>", show_saved_version)
        tree.bind("<Double-1>", show_saved_version)

        def delete_selected_version() -> None:
            selection = tree.selection()
            if not selection:
                messagebox.showwarning(
                    "Selecione uma versão",
                    "Selecione o planejamento que deseja excluir.",
                    parent=window,
                )
                return

            record_id = selection[0]
            item = by_id.get(record_id)
            if item is None:
                messagebox.showwarning(
                    "Versão não encontrada",
                    "Atualize o histórico e selecione uma versão válida.",
                    parent=window,
                )
                return

            name = str(item.get("nome_calculo") or "planejamento selecionado")
            confirmed = messagebox.askyesno(
                "Excluir versão do planejamento",
                f"Excluir somente a versão \"{name}\"?\n\n"
                "Serão preservados o cadastro do cliente, vínculos, remunerações, "
                "PDFs do CNIS, documentos e as demais versões do histórico. "
                "Esta exclusão não pode ser desfeita.",
                parent=window,
            )
            if not confirmed:
                return

            try:
                self.db.delete_calculation(history_client_id, int(record_id))
            except (LookupError, sqlite3.Error, ValueError) as exc:
                messagebox.showerror(
                    "Não foi possível excluir a versão",
                    str(exc),
                    parent=window,
                )
                return

            tree.delete(record_id)
            by_id.pop(record_id, None)
            if tree.get_children():
                next_id = tree.get_children()[0]
                tree.selection_set(next_id)
                show_saved_version()
            else:
                detail.configure(state="normal")
                detail.delete("1.0", "end")
                detail.insert("1.0", "Não há mais versões salvas para este cliente.")
                detail.configure(state="disabled")

            messagebox.showinfo(
                "Versão excluída",
                "Somente a fotografia selecionada foi removida. Os dados e documentos do cliente foram preservados.",
                parent=window,
            )

    def _show_benefit_intercalation(self) -> None:
        result = getattr(self, "last_calculation_result", None)
        if not result:
            messagebox.showinfo("Atualize a prévia", "Clique em Atualizar prévia antes de abrir a triagem.", parent=self.root)
            return
        benefits = result.get("beneficios_incapacidade", [])
        periods = result.get("periodos_nao_urbanos", [])
        window = tk.Toplevel(self.root)
        window.title("Triagem de benefícios por incapacidade e períodos especiais")
        window.geometry("1080x680")
        window.minsize(850, 500)
        window.configure(bg=BG)

        tk.Label(
            window, text="Intercalamento — somente triagem documental",
            bg=BG, fg=TEXT, font=("Segoe UI", 15, "bold"),
        ).pack(anchor="w", padx=18, pady=(16, 3))
        tk.Label(
            window,
            text=("A tela não reconhece tempo ou carência automaticamente. O possível intercalamento exige "
                  "conferência de datas, espécie, retorno à atividade e documentos. Recolhimento facultativo isolado "
                  "não é tratado como atividade laborativa."),
            bg=BG, fg=MUTED, font=("Segoe UI", 9), wraplength=1020, justify="left",
        ).pack(anchor="w", padx=18, pady=(0, 12))

        tk.Label(window, text="Benefícios por incapacidade", bg=BG, fg=TEXT, font=("Segoe UI", 11, "bold")).pack(anchor="w", padx=18)
        frame = tk.Frame(window, bg=PANEL, highlightbackground=BORDER, highlightthickness=1)
        frame.pack(fill="both", expand=True, padx=18, pady=(6, 12))
        columns = ("id", "especie", "inicio", "fim", "status", "antes", "depois", "tempo", "carencia")
        tree = ttk.Treeview(frame, columns=columns, show="headings", height=10)
        headings = [
            ("id", "Vínculo", 65), ("especie", "Espécie", 75), ("inicio", "Início", 90),
            ("fim", "Fim", 90), ("status", "Triagem", 200), ("antes", "Atividade antes", 105),
            ("depois", "Atividade depois", 110), ("tempo", "Candidato a tempo", 110),
            ("carencia", "Candidato a carência", 120),
        ]
        for key, label, width in headings:
            tree.heading(key, text=label)
            tree.column(key, width=width, minwidth=55, anchor="w")
        scroll = ttk.Scrollbar(frame, orient="vertical", command=tree.yview)
        tree.configure(yscrollcommand=scroll.set)
        tree.pack(side="left", fill="both", expand=True, padx=(8, 0), pady=8)
        scroll.pack(side="right", fill="y", padx=(0, 8), pady=8)
        details = {}
        for item in benefits:
            key = str(item.get("vinculo_id") or len(details) + 1)
            details[key] = item
            tree.insert(
                "", "end", iid=key,
                values=(
                    item.get("vinculo_id") or "—", item.get("especie") or "Não identificada",
                    item.get("data_inicio") or "—", item.get("data_fim") or "—",
                    item.get("status_triagem"), "Sim" if item.get("atividade_antes") else "Não",
                    "Sim" if item.get("atividade_depois") else "Não",
                    "Sim" if item.get("candidato_tempo_contribuicao") else "Não",
                    "Sim" if item.get("candidato_carencia_tema_1125") else "Não",
                ),
            )

        detail = tk.Text(window, height=5, wrap="word", font=("Segoe UI", 9), relief="solid", bd=1)
        detail.pack(fill="x", padx=18, pady=(0, 8))
        detail.insert("1.0", "Selecione um benefício para ler a ressalva da triagem.")
        detail.configure(state="disabled")

        def show_detail(_event=None) -> None:
            selection = tree.selection()
            if not selection:
                return
            item = details[selection[0]]
            body = (
                f"Espécie original: {item.get('especie_original') or 'não identificada'}\n"
                f"Situação: {item.get('situacao') or 'não informada'}\n"
                f"{item.get('observacao') or ''}\n"
                + (
                    "Vínculos facultativos concomitantes: "
                    + ", ".join(
                        f"ID {entry.get('vinculo_id')} ({formatar_data_br(entry.get('data_inicio'))} a {formatar_data_br(entry.get('data_fim'))})"
                        for entry in item.get("vinculos_facultativos_concomitantes", [])
                    )
                    + "\n"
                    if item.get("vinculos_facultativos_concomitantes")
                    else ""
                )
                + (
                    "Candidato à carência: exige conferência da data do requerimento e da documentação."
                    if item.get("carencia_requer_conferencia_data_requerimento")
                    else "Carência: não sugerida automaticamente por esta triagem."
                )
                + "\nNenhum dia ou mês foi incorporado automaticamente ao cálculo."
            )
            detail.configure(state="normal")
            detail.delete("1.0", "end")
            detail.insert("1.0", body)
            detail.configure(state="disabled")

        tree.bind("<<TreeviewSelect>>", show_detail)

        tk.Label(window, text="Outros períodos que exigem modalidade própria", bg=BG, fg=TEXT, font=("Segoe UI", 10, "bold")).pack(anchor="w", padx=18, pady=(2, 4))
        if periods:
            period_text = "\n".join(
                f"Vínculo {item.get('vinculo_id')}: {', '.join(item.get('classificacoes', []))} — "
                f"{formatar_data_br(item.get('data_inicio'), 'sem início')} a {formatar_data_br(item.get('data_fim'), 'em aberto')} "
                f"({item.get('status_revisao') or 'sem revisão'})."
                for item in periods
            )
        else:
            period_text = "Nenhum período especial/rural/magistério/PcD sinalizado nesta base."
        footer = tk.Text(window, height=5, wrap="word", font=("Segoe UI", 9), relief="solid", bd=1)
        footer.pack(fill="x", padx=18, pady=(0, 14))
        footer.insert("1.0", period_text)
        footer.configure(state="disabled")

    def _show_calculation_rule_detail(self, _event: Any = None) -> None:
        if not hasattr(self, "calc_tree") or not hasattr(self, "calc_detail"):
            return
        selection = self.calc_tree.selection()
        if not selection:
            return
        rule = self.calc_rule_objects.get(selection[0])
        if not rule:
            return
        lines = [rule.regra, "", f"Resultado preliminar: {'requisitos identificados' if rule.elegivel else 'requisitos não identificados na base revisada'}"]
        lines.append(f"Tempo contado: {rule.tempo_dias} dias")
        lines.append(f"Idade em anos completos: {rule.idade_anos}")
        lines.append(f"Pontuação estimada: {rule.pontos:.4f}")
        diagnostic = getattr(self, "calc_rule_diagnostics", {}).get(rule.regra, {})
        if diagnostic:
            requirements = diagnostic.get("requisitos", [])
            lines.extend([
                "",
                "DIAGNÓSTICO MATEMÁTICO DOS REQUISITOS",
                f"Status: {diagnostic.get('status', 'não avaliado')}",
                f"Requisitos atendidos: {len(requirements) - int(diagnostic.get('quantidade_pendencias', 0))} de {len(requirements)}",
            ])
            for requirement in requirements:
                state = requirement.get("status", "PENDENTE")
                marker = "OK" if state == "ATENDIDO" else (
                    "DADO AUSENTE" if state == "DADO_NAO_CONFIRMADO" else
                    "NÃO SE ENQUADRA" if state in {"NAO_SE_ENQUADRA", "NAO_ATENDIDO"} else "FALTA"
                )
                lines.append(f"[{marker}] {requirement.get('nome', requirement.get('codigo', 'Requisito'))}")
                lines.append("  " + str(requirement.get("descricao") or "Conferir requisito."))
            lines.append("A análise não acrescenta meses futuros nem presume novos recolhimentos.")
        calculation_result = getattr(self, "last_calculation_result", {}) or {}
        diagnostic_package = calculation_result.get("diagnostico_requisitos") or {}
        audit_key = (
            "auditoria_carencia_direito_adquirido"
            if rule.regra.startswith("Direito adquirido")
            else "auditoria_carencia"
        )
        carencia_audit = diagnostic_package.get(audit_key) or {}
        if carencia_audit:
            lines.extend([
                "",
                "TRILHA DOCUMENTAL DA CARÊNCIA",
                f"Data-limite: {carencia_audit.get('data_limite', '—')}",
                f"Competências contadas: {carencia_audit.get('quantidade_competencias_contadas', 0)}",
                f"Competências abaixo do salário mínimo: {carencia_audit.get('quantidade_competencias_abaixo_minimo', 0)}",
                f"Competências sem salário mínimo cadastrado: {carencia_audit.get('quantidade_competencias_sem_salario_minimo', 0)}",
                f"Competências concomitantes (contadas uma vez): {carencia_audit.get('quantidade_competencias_concomitantes', 0)}",
                str(carencia_audit.get("observacao") or ""),
            ])
            for label, key in (
                ("Contadas", "competencias_contadas"),
                ("Abaixo do mínimo", "competencias_abaixo_minimo"),
                ("Sem tabela de salário mínimo", "competencias_sem_salario_minimo"),
                ("Concomitantes", "competencias_concomitantes"),
            ):
                values = carencia_audit.get(key) or []
                if values:
                    lines.append(f"{label}: " + ", ".join(values[:24]))
                    if len(values) > 24:
                        lines.append(f"... mais {len(values) - 24} competências.")
        lines.append("RMI: não apresentada como definitiva nesta prévia.")
        calculation_result = getattr(self, "last_calculation_result", {}) or {}
        non_urban = calculation_result.get("periodos_nao_urbanos") or []
        if non_urban:
            lines.extend([
                "",
                "TRIAGEM DE MODALIDADES FORA DA PRÉVIA URBANA",
                "Os períodos abaixo não foram somados. A marcação no cadastro não comprova o enquadramento.",
            ])
            for period in non_urban[:8]:
                lines.append(
                    f"Vínculo #{period.get('vinculo_id', '—')} — {period.get('categoria') or 'categoria não informada'} "
                    f"({formatar_data_br(period.get('data_inicio'), 'início não informado')} a {formatar_data_br(period.get('data_fim'), 'em aberto')}): "
                    f"{period.get('status_triagem', 'pendente')}."
                )
                for triage in period.get("triagens_modalidade", []):
                    lines.append(f"  {triage.get('titulo')}: {triage.get('status')}")
                    for item in triage.get("dados_a_conferir", [])[:4]:
                        lines.append("    Conferir: " + str(item))
                    docs = triage.get("documentos_para_conferir", [])
                    if docs:
                        lines.append("    Documentos: " + "; ".join(str(doc) for doc in docs[:3]))
                    lines.append("    Fundamento: " + str(triage.get("fundamento_legal") or "—"))
            if len(non_urban) > 8:
                lines.append(f"... mais {len(non_urban) - 8} períodos na triagem.")
        trace_key = "memoria_media_80" if rule.regra.startswith("Direito adquirido") else "memoria_media_100"
        trace = calculation_result.get(trace_key) or {}
        divisor_info = calculation_result.get("divisor_minimo_108") or {}
        historico_60 = calculation_result.get("divisor_historico_60") or {}
        auditoria_60 = historico_60.get("auditoria_competencias") or {}
        if auditoria_60:
            lines.extend([
                "",
                "AUDITORIA DOCUMENTAL DAS COMPETÊNCIAS — DIVISOR HISTÓRICO",
                f"Status: {auditoria_60.get('status', 'não avaliado')}",
                f"Meses de julho/1994 até a DIB: {auditoria_60.get('meses_no_periodo_jul1994_ate_dib', '—')}",
                f"Competências com remuneração positiva revisada: {auditoria_60.get('competencias_com_remuneracao_revisada_positiva', 0)}",
                f"Registros com valor em centavos inválido: {auditoria_60.get('registros_valor_centavos_invalidos', 0)}",
                f"Competências com lançamento pendente: {auditoria_60.get('competencias_com_registro_pendente', 0)}",
                f"Competências sem confirmação: {auditoria_60.get('competencias_sem_confirmacao', 0)}",
                f"Percentual mínimo documentado: {auditoria_60.get('percentual_minimo_documentado', '—')}%",
                f"Competências concomitantes (contadas uma vez): {auditoria_60.get('competencias_concomitantes', 0)}",
                "Completude do período: não confirmada",
                str(auditoria_60.get("observacao") or ""),
            ])
            if auditoria_60.get("competencias_sem_confirmacao_lista"):
                lines.append(
                    "Competências sem confirmação: "
                    + ", ".join(auditoria_60["competencias_sem_confirmacao_lista"][:24])
                )
                if len(auditoria_60["competencias_sem_confirmacao_lista"]) > 24:
                    lines.append(
                        f"... mais {len(auditoria_60['competencias_sem_confirmacao_lista']) - 24} competências."
                    )
        lines.extend([
            "",
            "DIVISOR MÍNIMO DE 108 MESES",
            f"Status: {divisor_info.get('status', 'NÃO AVALIADO')}",
            f"Espécie: {divisor_info.get('tipo_beneficio', '—')}",
            f"Fato gerador: {formatar_data_br(divisor_info.get('data_fato_gerador'), 'não informado')}",
            f"Divisor mínimo: {divisor_info.get('divisor_minimo_meses') or 'não aplicável/não confirmado'}",
            str(divisor_info.get('observacao') or ""),
            f"Fundamento: {divisor_info.get('fundamento') or '—'}",
            "",
            "DIVISOR HISTÓRICO DE 60% — LEI 9.876/1999",
            f"Status: {historico_60.get('status', 'NÃO AVALIADO')}",
            f"DIB considerada: {formatar_data_br(historico_60.get('data_dib'), 'não informada')}",
            f"Período julho/1994 até DIB: {historico_60.get('periodo_decorrido_meses') or '—'} meses",
            f"60% teórico do período: {historico_60.get('piso_teorico_60_porcento_meses') or '—'} meses",
            f"Divisor final: {historico_60.get('divisor_final_meses') or 'não definido'}",
            str(historico_60.get('observacao') or ''),
            f"Fundamento: {historico_60.get('fundamento') or '—'}",
            "",
            f"MEMÓRIA DA MÉDIA — PERCENTIL {trace.get('percentil', '—')}%",
            f"Status da média: {trace.get('status', 'não disponível')}",
            f"Competências no PBC: {trace.get('quantidade_competencias', 0)}",
            f"Competências selecionadas: {trace.get('quantidade_selecionadas', 0)}",
            f"Divisor mínimo de meses: {trace.get('divisor_minimo_meses') or '—'}",
            f"Divisor utilizado na média: {trace.get('divisor_utilizado_meses') or '—'}",
            f"Média prévia: {money(trace.get('media_previa_centavos'))}",
        ])
        if trace.get("linhas"):
            lines.append("Competência | soma concomitante | teto do mês | fator MPS | salário corrigido")
            for item in trace["linhas"][:24]:
                factor = item.get("fator_correcao") or "ausente"
                corrected = money(item.get("salario_corrigido_centavos"))
                lines.append(
                    f"{item['competencia']} | {money(item.get('salarios_concomitantes_centavos'))} | "
                    f"{money(item.get('teto_historico_centavos'))} | {factor} | {corrected}"
                )
            if len(trace["linhas"]) > 24:
                lines.append(f"... mais {len(trace['linhas']) - 24} competências no histórico salvo.")
        if trace.get("pendencias"):
            lines.extend(["", "Pendências da média:"] + ["• " + item for item in trace["pendencias"][:12]])
            if len(trace["pendencias"]) > 12:
                lines.append(f"... mais {len(trace['pendencias']) - 12} pendências.")
        if rule.observacoes:
            lines.extend(["", "Observações da regra:"] + ["• " + item for item in rule.observacoes])
        self.calc_detail.configure(state="normal")
        self.calc_detail.delete("1.0", "end")
        self.calc_detail.insert("1.0", "\n".join(lines))
        self.calc_detail.configure(state="disabled")

    def verificar_atualizacoes(self) -> None:
        """Dispara uma verificação manual sem congelar a janela."""
        if self.update_button is None:
            return
        self._iniciar_verificacao_atualizacoes(automatica=False)

    def _verificar_atualizacoes_automaticamente(self) -> None:
        self._iniciar_verificacao_atualizacoes(automatica=True)

    def _iniciar_verificacao_atualizacoes(self, automatica: bool) -> None:
        if self.update_button is None or self._update_check_in_progress or self._update_download_in_progress:
            return
        self._update_check_in_progress = True
        self.update_button.configure(state="disabled", text="Verificando...")

        build_id = str(APP_BUILD_INFO.get("commit") or APP_BUILD_INFO.get("commit_short") or "")

        def worker() -> None:
            result = None
            error: Optional[Exception] = None
            try:
                result = verificar_atualizacao_remota(
                    current_build_id=build_id,
                    current_version=APP_VERSION,
                )
            except Exception as exc:
                error = exc
            try:
                self.root.after(
                    0,
                    lambda: self._concluir_verificacao_atualizacoes(result, error, automatica),
                )
            except tk.TclError:
                pass

        threading.Thread(target=worker, name="verificar-atualizacao", daemon=True).start()

    def _concluir_verificacao_atualizacoes(
        self,
        result: Any,
        error: Optional[Exception],
        automatica: bool,
    ) -> None:
        self._update_check_in_progress = False
        if self.update_button is not None:
            self.update_button.configure(state="normal", text="Verificar atualizações")
        if error:
            if not automatica:
                messagebox.showerror(
                    "Não foi possível verificar atualizações",
                    str(error),
                    parent=self.root,
                )
            return

        if not result or not result.update_available:
            if not automatica:
                messagebox.showinfo(
                    "Simulador atualizado",
                    f"Você já está usando a versão mais recente disponível ({APP_VERSION}).",
                    parent=self.root,
                )
            return

        release = result.release
        answer = messagebox.askyesno(
            "Atualização disponível",
            (
                f"Foi encontrada uma nova versão do Simulador.\n\n"
                f"Versão disponível: {release.version}\n"
                f"Publicada em: {release.published_at or 'data não informada'}\n\n"
                "Deseja baixar e instalar agora? O programa será fechado durante a instalação. "
                "O banco de clientes, os CNIS, documentos e backups locais ficam preservados."
            ),
            parent=self.root,
        )
        if answer:
            self._baixar_e_instalar_atualizacao(release)

    def _baixar_e_instalar_atualizacao(self, release: Any) -> None:
        if self.update_button is None or self._update_download_in_progress:
            return
        self._update_download_in_progress = True
        self.update_button.configure(state="disabled", text="Baixando atualização...")

        def worker() -> None:
            installer_path: Optional[Path] = None
            error: Optional[Exception] = None
            try:
                installer_path = baixar_instalador(release)
            except Exception as exc:
                error = exc
            try:
                self.root.after(
                    0,
                    lambda: self._concluir_download_atualizacao(installer_path, error),
                )
            except tk.TclError:
                pass

        threading.Thread(target=worker, name="baixar-atualizacao", daemon=True).start()

    def _concluir_download_atualizacao(
        self,
        installer_path: Optional[Path],
        error: Optional[Exception],
    ) -> None:
        self._update_download_in_progress = False
        if self.update_button is not None:
            self.update_button.configure(state="normal", text="Verificar atualizações")
        if error or not installer_path or not installer_path.is_file():
            messagebox.showerror(
                "Falha no download",
                str(error or "O instalador não foi encontrado após o download."),
                parent=self.root,
            )
            return

        try:
            # O Inno Setup fecha a aplicação, substitui apenas os arquivos do
            # programa e mantém o diretório local de banco e documentos.
            subprocess.Popen(
                [str(installer_path), "/CLOSEAPPLICATIONS"],
                cwd=str(installer_path.parent),
                shell=False,
            )
        except (OSError, subprocess.SubprocessError) as exc:
            messagebox.showerror(
                "Não foi possível iniciar a instalação",
                f"O instalador foi baixado e verificado, mas não abriu.\n\n{exc}\n\n"
                f"Arquivo: {installer_path}",
                parent=self.root,
            )
            return

        self.root.after(250, self._on_close)

    def _on_close(self) -> None:
        self.root.destroy()

    def run(self) -> None:
        self.root.mainloop()


def run_startup_self_test(database: Optional[Database] = None) -> dict[str, Any]:
    """Valida o banco, o esquema e a base jurídica em ambiente isolado.

    Este modo é usado pelo teste do executável empacotado. Não abre a interface,
    não cria clientes e não acessa documentos de usuários.
    """
    db = database or Database()
    db.initialize(seed=True)
    initialize_base_juridica(db)

    with db.connection() as conn:
        integrity_rows = [str(row[0]) for row in conn.execute("PRAGMA quick_check").fetchall()]
        foreign_key_violations = [
            {
                "tabela": str(row["table"]),
                "linha": int(row["rowid"]) if row["rowid"] is not None else None,
                "tabela_referenciada": str(row["parent"]),
            }
            for row in conn.execute("PRAGMA foreign_key_check").fetchall()
        ]
        tables = {
            str(row["name"])
            for row in conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table'"
            ).fetchall()
        }
        schema_row = conn.execute(
            "SELECT valor FROM app_meta WHERE chave='schema_version'"
        ).fetchone() if "app_meta" in tables else None
        schema_version = int(schema_row["valor"]) if schema_row else None
        required_tables = {
            "clientes",
            "vinculos",
            "remuneracoes",
            "estudos_calculo",
            "fontes_dados",
            "normas_previdenciarias",
            "regras_previdenciarias",
            "jurisprudencia_previdenciaria",
        }
        missing_tables = sorted(required_tables - tables)
        legal_counts = {}
        for table in (
            "fontes_dados",
            "normas_previdenciarias",
            "regras_previdenciarias",
            "jurisprudencia_previdenciaria",
        ):
            if table in tables:
                legal_counts[table] = int(
                    conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
                )

    integrity_ok = integrity_rows == ["ok"]
    legal_catalog_ok = (
        legal_counts.get("fontes_dados", 0) > 0
        and legal_counts.get("normas_previdenciarias", 0) > 0
        and legal_counts.get("regras_previdenciarias", 0) > 0
        and legal_counts.get("jurisprudencia_previdenciaria", 0) > 0
    )
    ok = (
        integrity_ok
        and not foreign_key_violations
        and schema_version == SCHEMA_VERSION
        and not missing_tables
        and legal_catalog_ok
    )
    return {
        "ok": ok,
        "schema_version": schema_version,
        "schema_version_esperado": SCHEMA_VERSION,
        "integridade_sqlite": integrity_rows,
        "violacoes_chaves_estrangeiras": foreign_key_violations,
        "tabelas_ausentes": missing_tables,
        "contagens_base_juridica": legal_counts,
    }


def main(argv: Optional[list[str]] = None) -> int:
    arguments = list(sys.argv[1:] if argv is None else argv)
    if arguments == ["--self-test"]:
        try:
            report = run_startup_self_test()
            if sys.stdout is not None:
                print(json.dumps(report, ensure_ascii=False, sort_keys=True))
            return 0 if report["ok"] else 2
        except Exception as exc:
            # Em builds --windowed stdout/stderr podem ser None.
            if sys.stderr is not None:
                print(f"Autoteste de inicialização falhou: {type(exc).__name__}", file=sys.stderr)
            return 1

    try:
        app = PrevidenciarioApp()
        app.run()
        return 0
    except Exception as exc:
        try:
            messagebox.showerror("Falha ao iniciar", f"O aplicativo não conseguiu iniciar.\n\n{type(exc).__name__}: {exc}")
        except Exception:
            if sys.stderr is not None:
                print(f"Falha ao iniciar: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
