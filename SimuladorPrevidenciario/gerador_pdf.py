"""Geração de relatório PDF preliminar a partir da prévia revisada do cliente.

O relatório não emite parecer, não calcula RMI e não substitui conferência
jurídica/documental nem a decisão administrativa do INSS.
"""
from __future__ import annotations

from datetime import datetime
from pathlib import Path
from typing import Any
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER, TA_LEFT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import (
    SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle, PageBreak,
    KeepTogether, HRFlowable,
)

from database import Database
from auditoria_cnis import auditar_cnis_cliente
from integracao_calculos import PBC_MARCO_LABELS, analisar_cliente
from motor_calculo import _years_days

NAVY = colors.HexColor("#14233F")
BLUE = colors.HexColor("#2463A6")
PALE = colors.HexColor("#EEF3F9")
MUTED = colors.HexColor("#65748B")
BORDER = colors.HexColor("#DCE3EC")
GREEN_BG = colors.HexColor("#EAF7F0")
AMBER_BG = colors.HexColor("#FFF7E6")
RED_BG = colors.HexColor("#FCEEEE")


def _register_fonts() -> tuple[str, str]:
    candidates = [
        (Path("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"), Path("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf")),
        (Path("/usr/share/fonts/truetype/liberation2/LiberationSans-Regular.ttf"), Path("/usr/share/fonts/truetype/liberation2/LiberationSans-Bold.ttf")),
    ]
    for regular, bold in candidates:
        if regular.exists() and bold.exists():
            try:
                pdfmetrics.registerFont(TTFont("PrevSans", str(regular)))
                pdfmetrics.registerFont(TTFont("PrevSans-Bold", str(bold)))
                return "PrevSans", "PrevSans-Bold"
            except Exception:
                continue
    return "Helvetica", "Helvetica-Bold"


FONT, FONT_BOLD = _register_fonts()


def _fmt_date(value: str | None) -> str:
    if not value:
        return "Não informada"
    try:
        return datetime.strptime(value, "%Y-%m-%d").strftime("%d/%m/%Y")
    except (ValueError, TypeError):
        return str(value)


def _fmt_decimal(value: Any, digits: int = 2) -> str:
    if value is None:
        return "—"
    return f"{float(value):,.{digits}f}".replace(",", "X").replace(".", ",").replace("X", ".")


def _styles() -> dict[str, ParagraphStyle]:
    base = getSampleStyleSheet()
    return {
        "title": ParagraphStyle("PrevTitle", parent=base["Title"], fontName=FONT_BOLD, fontSize=20, leading=25, textColor=NAVY, alignment=TA_LEFT, spaceAfter=4),
        "subtitle": ParagraphStyle("PrevSubtitle", parent=base["Normal"], fontName=FONT, fontSize=9, leading=13, textColor=MUTED, spaceAfter=10),
        "section": ParagraphStyle("PrevSection", parent=base["Heading2"], fontName=FONT_BOLD, fontSize=12, leading=15, textColor=NAVY, spaceBefore=10, spaceAfter=6),
        "body": ParagraphStyle("PrevBody", parent=base["BodyText"], fontName=FONT, fontSize=8.5, leading=12, textColor=colors.HexColor("#27364B"), spaceAfter=4),
        "small": ParagraphStyle("PrevSmall", parent=base["BodyText"], fontName=FONT, fontSize=7.2, leading=9.5, textColor=MUTED, spaceAfter=3, wordWrap="CJK"),
        "table": ParagraphStyle("PrevTable", parent=base["BodyText"], fontName=FONT, fontSize=7.1, leading=9, textColor=colors.HexColor("#27364B")),
        "table_bold": ParagraphStyle("PrevTableBold", parent=base["BodyText"], fontName=FONT_BOLD, fontSize=7.1, leading=9, textColor=NAVY),
        "micro": ParagraphStyle("PrevMicro", parent=base["BodyText"], fontName=FONT, fontSize=5.8, leading=7.2, textColor=colors.HexColor("#27364B"), wordWrap="CJK"),
        "micro_bold": ParagraphStyle("PrevMicroBold", parent=base["BodyText"], fontName=FONT_BOLD, fontSize=5.8, leading=7.2, textColor=NAVY, wordWrap="CJK"),
        "white": ParagraphStyle("PrevWhite", parent=base["BodyText"], fontName=FONT_BOLD, fontSize=8, leading=10, textColor=colors.white),
        "callout": ParagraphStyle("PrevCallout", parent=base["BodyText"], fontName=FONT_BOLD, fontSize=8.4, leading=12, textColor=colors.HexColor("#7A5612")),
        "center": ParagraphStyle("PrevCenter", parent=base["BodyText"], fontName=FONT, fontSize=7.4, leading=9, alignment=TA_CENTER, textColor=MUTED),
    }


def _p(text: Any, style: ParagraphStyle) -> Paragraph:
    return Paragraph(str(text), style)


def _header_footer(canvas, doc) -> None:
    canvas.saveState()
    width, height = A4
    canvas.setFillColor(NAVY)
    canvas.rect(0, height - 7 * mm, width, 7 * mm, stroke=0, fill=1)
    canvas.setStrokeColor(BORDER)
    canvas.line(18 * mm, 15 * mm, width - 18 * mm, 15 * mm)
    canvas.setFont(FONT, 7)
    canvas.setFillColor(MUTED)
    canvas.drawString(18 * mm, 10 * mm, "SIMULADOR JURÍDICO PREVIDENCIÁRIO • RELATÓRIO PRELIMINAR")
    canvas.drawRightString(width - 18 * mm, 10 * mm, f"Página {doc.page}")
    canvas.restoreState()



def _fmt_money_cents(value: Any) -> str:
    if value is None:
        return "—"
    amount = int(value) / 100
    return "R$ " + f"{amount:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")


def _append_salary_memory(
    story: list[Any],
    title: str,
    memory: dict[str, Any] | None,
    styles: dict[str, ParagraphStyle],
) -> None:
    """Acrescenta ao PDF a trilha mensal da média, inclusive quando bloqueada."""
    memory = memory if isinstance(memory, dict) else {}
    status = str(memory.get("status") or "NÃO DISPONÍVEL")
    percentil = str(memory.get("percentil") or "—")
    count = int(memory.get("quantidade_competencias") or 0)
    selected = int(memory.get("quantidade_selecionadas") or 0)
    average = memory.get("media_previa_centavos")
    average_text = _fmt_money_cents(average) if average is not None else "não calculada"
    minimum_divisor = memory.get("divisor_minimo_meses")
    used_divisor = memory.get("divisor_utilizado_meses")

    story.append(_p(escape(title), styles["section"]))
    status_color = GREEN_BG if status == "CALCULAVEL_PARA_CONFERENCIA" else AMBER_BG
    summary = (
        f"<b>Status:</b> {escape(status)} &nbsp; "
        f"<b>Percentil:</b> {escape(percentil)}% &nbsp; "
        f"<b>Competências:</b> {count} &nbsp; "
        f"<b>Selecionadas:</b> {selected} &nbsp; "
        f"<b>Divisor mínimo:</b> {minimum_divisor if minimum_divisor is not None else '—'} &nbsp; "
        f"<b>Divisor usado:</b> {used_divisor if used_divisor is not None else '—'} &nbsp; "
        f"<b>Média matemática prévia:</b> {escape(average_text)}"
    )
    summary_table = Table(
        [[_p(summary, styles["body"])]],
        colWidths=[174 * mm],
        style=TableStyle([
            ("BACKGROUND", (0, 0), (-1, -1), status_color),
            ("BOX", (0, 0), (-1, -1), 0.6, BORDER),
            ("LEFTPADDING", (0, 0), (-1, -1), 7),
            ("RIGHTPADDING", (0, 0), (-1, -1), 7),
            ("TOPPADDING", (0, 0), (-1, -1), 5),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
        ]),
    )
    story.extend([summary_table, Spacer(1, 1.5 * mm)])

    rows = list(memory.get("linhas") or [])
    if rows:
        header = [
            "COMPETÊNCIA", "LANÇ.", "SOMA CONCOMITANTE", "MÍNIMO", "TETO HIST.",
            "FATOR MPS", "CORRIGIDO", "NA MÉDIA", "PENDÊNCIA",
        ]
        table_rows = [[_p(label, styles["micro_bold"]) for label in header]]
        for item in rows:
            issues = item.get("pendencias") or []
            included = item.get("incluida_na_media")
            included_label = (
                "SIM" if included is True
                else "NÃO" if included is False
                else "PENDENTE"
            )
            factor = item.get("fator_correcao")
            table_rows.append([
                _p(escape(str(item.get("competencia") or "—")), styles["micro"]),
                _p(str(item.get("quantidade_lancamentos") or 0), styles["micro"]),
                _p(_fmt_money_cents(item.get("salarios_concomitantes_centavos")), styles["micro"]),
                _p(_fmt_money_cents(item.get("salario_minimo_centavos")), styles["micro"]),
                _p(_fmt_money_cents(item.get("teto_historico_centavos")), styles["micro"]),
                _p(escape(str(factor)) if factor is not None else "ausente", styles["micro"]),
                _p(_fmt_money_cents(item.get("salario_corrigido_centavos")), styles["micro"]),
                _p(included_label, styles["micro"]),
                _p(escape(" ".join(str(x) for x in issues)) if issues else "—", styles["micro"]),
            ])
        detail_table = Table(
            table_rows,
            colWidths=[14 * mm, 9 * mm, 24 * mm, 20 * mm, 22 * mm, 20 * mm, 24 * mm, 14 * mm, 27 * mm],
            repeatRows=1,
            splitByRow=1,
        )
        detail_table.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (-1, 0), NAVY),
            ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
            ("BOX", (0, 0), (-1, -1), 0.5, BORDER),
            ("INNERGRID", (0, 0), (-1, -1), 0.25, BORDER),
            ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ("LEFTPADDING", (0, 0), (-1, -1), 3),
            ("RIGHTPADDING", (0, 0), (-1, -1), 3),
            ("TOPPADDING", (0, 0), (-1, -1), 3),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
            ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, PALE]),
        ]))
        story.extend([detail_table, Spacer(1, 1.5 * mm)])
    else:
        story.append(_p(
            "Nenhuma remuneração válida foi localizada para compor a memória deste recorte.",
            styles["small"],
        ))

    pending = list(memory.get("pendencias") or [])
    if pending:
        story.append(_p("Pendências que impedem a média:", styles["table_bold"]))
        for issue in pending[:30]:
            story.append(_p("• " + escape(str(issue)), styles["small"]))
        if len(pending) > 30:
            story.append(_p(f"Mais {len(pending) - 30} pendências registradas na memória.", styles["small"]))

    ignored = list(memory.get("ignoradas") or [])
    if ignored:
        story.append(_p(
            f"Registros fora do recorte/da seleção: {len(ignored)}. "
            "As competências e motivos permanecem registrados no histórico do planejamento.",
            styles["small"],
        ))
        for item in ignored[:20]:
            story.append(_p(
                f"• {escape(str(item.get('competencia') or '—'))}: "
                f"{escape(str(item.get('motivo') or 'motivo não informado'))}",
                styles["small"],
            ))
        if len(ignored) > 20:
            story.append(_p(f"Mais {len(ignored) - 20} registros ignorados não exibidos nesta página.", styles["small"]))

    if memory.get("observacao"):
        story.append(_p(escape(str(memory["observacao"])), styles["small"]))
    story.append(Spacer(1, 3 * mm))


def gerar_relatorio_previdenciario(database: Database, client_id: int, destino: str | Path) -> Path:
    """Gera relatório PDF de triagem; não inclui RMI nesta versão."""
    result = analisar_cliente(database, client_id, modo_automatico=True)
    cnis_findings = auditar_cnis_cliente(database, client_id)
    client = result["cliente"]
    target = Path(destino).expanduser().resolve()
    target.parent.mkdir(parents=True, exist_ok=True)
    styles = _styles()

    with database.connection() as conn:
        links = [dict(r) for r in conn.execute(
            "SELECT categoria, empregador, data_inicio, data_fim, indicador_cnis, status_revisao, incluir_calculo, "
            "especie_beneficio, situacao_beneficio, especial_grau, rural, magisterio, pcd "
            "FROM vinculos WHERE cliente_id=? ORDER BY data_inicio, id", (client_id,)
        ).fetchall()]
        salary_stats = conn.execute(
            """SELECT COUNT(*) total,
                      SUM(CASE WHEN status_validacao='REVISADO' AND descartar=0 AND salario_contribuicao_ausente=0 AND valor_centavos>0 THEN 1 ELSE 0 END) revisadas,
                      SUM(CASE WHEN status_validacao<>'REVISADO' AND descartar=0 THEN 1 ELSE 0 END) pendentes,
                      SUM(CASE WHEN descartar=1 THEN 1 ELSE 0 END) descartadas
               FROM remuneracoes WHERE cliente_id=?""", (client_id,)
        ).fetchone()

        base_stats = {}
        for key, table in (
            ("INPC", "inpc_mensal"),
            ("salário mínimo", "salario_minimo"),
            ("teto RGPS", "teto_rgps"),
        ):
            row = conn.execute(
                f"SELECT COUNT(*) AS total, MIN(competencia) AS inicio, MAX(competencia) AS fim FROM {table}"
            ).fetchone()
            base_stats[key] = dict(row)
        factor_row = conn.execute(
            """SELECT COUNT(*) AS total, MIN(competencia) AS inicio, MAX(competencia) AS fim
               FROM fatores_correcao_salarios WHERE data_referencia=?""",
            (result.get("mes_referencia_fatores") or "",),
        ).fetchone()
        base_stats["fatores_mps"] = dict(factor_row)
        mortality_count = int(conn.execute(
            "SELECT COUNT(*) FROM tabua_mortalidade"
        ).fetchone()[0])

    special_documents = database.list_special_documents_for_client(client_id)

    age_y, age_m, age_d = result["idade"]
    first_affiliation = _fmt_date(result.get("primeira_filiacao"))
    first_confirmed = _fmt_date(result.get("primeira_filiacao_confirmada"))
    rule_year = result["data_referencia"][:4]
    transition = database.get_transition_rule(int(rule_year), client["sexo"])
    sex_label = {"M": "Masculino", "F": "Feminino"}.get(client.get("sexo"), "Não informado")

    doc = SimpleDocTemplate(
        str(target), pagesize=A4,
        rightMargin=18 * mm, leftMargin=18 * mm,
        topMargin=17 * mm, bottomMargin=22 * mm,
        title=f"Relatório preliminar - {client['nome']}",
        author="Simulador Jurídico Previdenciário",
        subject="Triagem previdenciária baseada nos registros revisados",
    )
    story: list[Any] = []

    story.extend([
        Spacer(1, 5 * mm),
        _p("Relatório preliminar de planejamento previdenciário", styles["title"]),
        _p("Triagem técnica do histórico contributivo e dos requisitos gerais do RGPS", styles["subtitle"]),
        HRFlowable(width="100%", thickness=1.2, color=BLUE, spaceAfter=8),
    ])

    generated = datetime.now().astimezone().strftime("%d/%m/%Y às %H:%M %Z")
    pbc_marco_label = PBC_MARCO_LABELS.get(result.get("pbc_marco", "DER"), "Marco não reconhecido")
    pbc_status = "CONFIRMADO" if result.get("pbc_marco_confirmado") else "PENDENTE — CONFIRMAR DATA/DOCUMENTO"
    details = [
        [_p("SEGURADO(A)", styles["table_bold"]), _p(escape(client["nome"]), styles["table"])],
        [_p("NASCIMENTO", styles["table_bold"]), _p(_fmt_date(client.get("data_nascimento")), styles["table"])],
        [_p("SEXO CADASTRADO", styles["table_bold"]), _p(sex_label, styles["table"])],
        [_p("DER CADASTRADA", styles["table_bold"]), _p(_fmt_date(client.get("der")), styles["table"])],
        [_p("DIB CADASTRADA", styles["table_bold"]), _p(_fmt_date(client.get("dib")), styles["table"])],
        [_p("MARCO LEGAL DO PBC", styles["table_bold"]), _p(escape(pbc_marco_label), styles["table"])],
        [_p("DATA DO MARCO PBC", styles["table_bold"]), _p(_fmt_date(result.get("pbc_data_evento")), styles["table"])],
        [_p("FIM DO PBC UTILIZADO", styles["table_bold"]), _p(_fmt_date(result.get("fim_pbc")), styles["table"])],
        [_p("STATUS DO MARCO PBC", styles["table_bold"]), _p(escape(pbc_status), styles["table"])],
        [_p("DATA DE REFERÊNCIA", styles["table_bold"]), _p(_fmt_date(result["data_referencia"]), styles["table"])],
        [_p("RELATÓRIO GERADO", styles["table_bold"]), _p(generated, styles["table"])],
    ]
    info_table = Table(details, colWidths=[42 * mm, 132 * mm])
    info_table.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (0, -1), PALE),
        ("BOX", (0, 0), (-1, -1), 0.6, BORDER),
        ("INNERGRID", (0, 0), (-1, -1), 0.35, BORDER),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("LEFTPADDING", (0, 0), (-1, -1), 8),
        ("RIGHTPADDING", (0, 0), (-1, -1), 8),
        ("TOPPADDING", (0, 0), (-1, -1), 5),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
    ]))
    story.extend([info_table, Spacer(1, 5 * mm)])

    story.append(_p("Indicadores apurados na base revisada", styles["section"]))
    metrics = [
        [_p("IDADE NA REFERÊNCIA", styles["table_bold"]), _p("TEMPO DE CONTRIBUIÇÃO", styles["table_bold"]), _p("CARÊNCIA", styles["table_bold"])],
        [_p(f"{age_y} anos, {age_m} meses e {age_d} dias", styles["table"]), _p(f"{_fmt_decimal(result['tempo_anos_decimal'])} anos ({result['tempo_dias']} dias)", styles["table"]), _p(f"{result['carencia_meses']} meses identificados", styles["table"])],
        [_p("VÍNCULOS C CONTADOS", styles["table_bold"]), _p("REMUNERAÇÕES REVISADAS", styles["table_bold"]), _p("RMI", styles["table_bold"])],
        [_p(str(result["vinculos_selecionados"]), styles["table"]), _p(str(result["remuneracoes_revisadas"]), styles["table"]), _p("Não calculada", styles["table_bold"])],
        [_p("TEMPO SEM CONVERSÃO ESPECIAL", styles["table_bold"]), _p("DIAS ACRESCIDOS PELA CONVERSÃO", styles["table_bold"]), _p("VÍNCULOS COM CONVERSÃO SELECIONADA", styles["table_bold"])],
        [
            _p(f"{int(result.get('tempo_dias_sem_conversao_especial') or result.get('tempo_dias') or 0)} dias", styles["table"]),
            _p(f"{int(result.get('dias_acrescidos_conversao_especial') or 0)} dias", styles["table"]),
            _p(str(int(result.get('vinculos_especiais_com_conversao_confirmada') or 0)), styles["table"]),
        ],
    ]
    metric_table = Table(metrics, colWidths=[58 * mm, 58 * mm, 58 * mm])
    metric_table.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), PALE),
        ("BACKGROUND", (0, 2), (-1, 2), PALE),
        ("BOX", (0, 0), (-1, -1), 0.6, BORDER),
        ("INNERGRID", (0, 0), (-1, -1), 0.35, BORDER),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("LEFTPADDING", (0, 0), (-1, -1), 7),
        ("RIGHTPADDING", (0, 0), (-1, -1), 7),
        ("TOPPADDING", (0, 0), (-1, -1), 7),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 7),
    ]))
    story.extend([metric_table, Spacer(1, 3 * mm)])
    story.append(_p(
        f"Primeira filiação extraída: <b>{first_affiliation}</b>. "
        f"Primeira filiação confirmada para uso na regra permanente: <b>{first_confirmed}</b>.",
        styles["body"],
    ))

    if transition:
        transition_text = (
            f"Para o ano de referência {rule_year}, a tabela anual cadastrada indica "
            f"<b>{escape(str(transition['pontos_minimos']))} pontos</b> e idade mínima progressiva de "
            f"<b>{escape(str(transition['idade_progressiva']))} anos</b> para o sexo cadastrado. "
            "Esses parâmetros são requisitos da regra correspondente e não significam, isoladamente, direito ao benefício."
        )
        story.append(_p(transition_text, styles["body"]))

    story.append(_p("Resultado por regra urbana geral", styles["section"]))
    rule_rows = [[
        _p("REGRA", styles["white"]), _p("TRIAGEM", styles["white"]),
        _p("TEMPO", styles["white"]), _p("IDADE", styles["white"]), _p("PONTOS", styles["white"]),
    ]]
    for rule in result["regras"]:
        status = "Requisitos identificados" if rule.elegivel else "Não identificados na base"
        rule_rows.append([
            _p(escape(rule.regra), styles["table"]),
            _p(status, styles["table"]),
            _p(f"{_fmt_decimal(_years_days(rule.tempo_dias))} a", styles["table"]),
            _p(f"{rule.idade_anos} a", styles["table"]),
            _p(_fmt_decimal(rule.pontos), styles["table"]),
        ])
    rule_table = Table(rule_rows, colWidths=[67 * mm, 43 * mm, 22 * mm, 18 * mm, 24 * mm], repeatRows=1)
    rule_table_style = [
        ("BACKGROUND", (0, 0), (-1, 0), NAVY),
        ("BOX", (0, 0), (-1, -1), 0.6, BORDER),
        ("INNERGRID", (0, 0), (-1, -1), 0.35, BORDER),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("LEFTPADDING", (0, 0), (-1, -1), 6),
        ("RIGHTPADDING", (0, 0), (-1, -1), 6),
        ("TOPPADDING", (0, 0), (-1, -1), 5),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
    ]
    for idx, rule in enumerate(result["regras"], start=1):
        rule_table_style.append(("BACKGROUND", (0, idx), (-1, idx), GREEN_BG if rule.elegivel else AMBER_BG))
    rule_table.setStyle(TableStyle(rule_table_style))
    story.extend([rule_table, Spacer(1, 2 * mm), _p("A coluna de triagem indica apenas o resultado do motor sobre os dados selecionados e revisados; não é reconhecimento administrativo do direito.", styles["small"])])

    # A aposentadoria especial é apurada em trilha separada: reconhecimento
    # expresso do advogado, tempo especial, carência e modalidade legal.
    special_retirement = result.get("aposentadoria_especial") or {}
    if special_retirement:
        special_time = special_retirement.get("tempo_especial") or {}
        story.append(_p("Aposentadoria especial — análise autônoma", styles["section"]))
        story.append(_p(
            "Somente períodos marcados expressamente como reconhecidos após revisão profissional "
            "entram no tempo especial. O cadastro de PPP/LTCAT ou a leitura automática não reconhecem, "
            "por si sós, a exposição. Esta análise não substitui a avaliação técnica e jurídica dos agentes, "
            "limites, metodologia, habitualidade/permanência e EPI/EPC.",
            styles["small"],
        ))
        special_rows = [[
            _p("HIPÓTESE", styles["white"]),
            _p("RESULTADO", styles["white"]),
            _p("OBSERVAÇÃO", styles["white"]),
        ]]
        for title, key in (
            ("Direito adquirido até 12/11/2019", "direito_adquirido"),
            ("Transição — art. 21 da EC 103/2019", "regra_transicao_art21"),
            ("Regra permanente — art. 19", "regra_permanente_art19"),
        ):
            item = special_retirement.get(key) or {}
            if item:
                observation = str(item.get("motivo") or "")
                if item.get("carencia_meses") is not None:
                    minimum = item.get("carencia_minima_meses")
                    if minimum is not None:
                        observation += (
                            f" Carência: {item.get('carencia_meses')}/{minimum} contribuições."
                        )
                    else:
                        observation += f" Carência informada: {item.get('carencia_meses')} contribuições."
                if item.get("ano_requisitos_cumpridos"):
                    observation += (
                        f" Ano de implementação dos requisitos: {item.get('ano_requisitos_cumpridos')}."
                    )
                special_rows.append([
                    _p(escape(title), styles["table"]),
                    _p(escape(str(item.get("status") or "PENDENTE")), styles["table"]),
                    _p(escape(observation), styles["table"]),
                ])
        grade_used = (
            special_time.get("grau_enquadramento")
            or special_time.get("grau_preponderante")
        )
        individual_options = special_time.get("opcoes_individuais") or []
        options_summary = "; ".join(
            f"grau {item.get('grau')}: {item.get('dias')} dias (mínimo {item.get('dias_minimos')})"
            for item in individual_options
        )
        special_time_summary = (
            f"Apuração do tempo: {special_time.get('status', 'PENDENTE')}. "
            f"Método: {special_time.get('metodo_apuracao') or 'não definido'}. "
            f"Dias especiais equivalentes: {special_time.get('dias_equivalentes') if special_time.get('dias_equivalentes') is not None else 'não apurados'}. "
            f"Grau aplicado: {grade_used or 'não definido'}. "
            f"Opções individuais: {options_summary or 'não definidas'}. "
            f"Dias aguardando revisão: {special_time.get('dias_pendentes_revisao', 0)}."
        )
        special_rows.append([
            _p("Tempo especial", styles["table"]),
            _p(escape(str(special_time.get("status") or "PENDENTE")), styles["table"]),
            _p(escape(special_time_summary), styles["table"]),
        ])
        special_table = Table(
            special_rows,
            colWidths=[42 * mm, 37 * mm, 95 * mm],
            repeatRows=1,
        )
        special_table.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (-1, 0), NAVY),
            ("BOX", (0, 0), (-1, -1), 0.6, BORDER),
            ("INNERGRID", (0, 0), (-1, -1), 0.35, BORDER),
            ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ("LEFTPADDING", (0, 0), (-1, -1), 5),
            ("RIGHTPADDING", (0, 0), (-1, -1), 5),
            ("TOPPADDING", (0, 0), (-1, -1), 5),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
        ]))
        story.extend([special_table, Spacer(1, 2 * mm)])
        adi_info = special_retirement.get("adi_6309") or {}
        if adi_info:
            story.append(_p(
                "ADI 6.309/STF: idade mínima do art. 19 afastada conforme julgamento informado; "
                "embargos de declaração permanecem sob monitoramento. A aplicação concreta deve ser "
                "revisada juridicamente. A RMI da aposentadoria especial não é calculada nem homologada.",
                styles["small"],
            ))
        else:
            story.append(_p(
                "RMI da aposentadoria especial não calculada nem homologada nesta versão.",
                styles["small"],
            ))

    story.append(_p("Benefícios por incapacidade — triagem de intercalamento", styles["section"]))
    benefit_rows = [[
        _p("VÍNCULO", styles["white"]), _p("ESPÉCIE", styles["white"]),
        _p("PERÍODO", styles["white"]), _p("TRIAGEM", styles["white"]),
        _p("TEMPO?", styles["white"]), _p("CARÊNCIA?", styles["white"]),
    ]]
    benefits_review = result.get("beneficios_incapacidade", [])
    for item in benefits_review:
        benefit_rows.append([
            _p(escape(str(item.get("vinculo_id") or "—")), styles["table"]),
            _p(escape(str(item.get("especie") or "Não identificada")), styles["table"]),
            _p(f"{_fmt_date(item.get('data_inicio'))} a {_fmt_date(item.get('data_fim'))}", styles["table"]),
            _p(escape(str(item.get("status_triagem") or "—")), styles["table"]),
            _p("Candidato" if item.get("candidato_tempo_contribuicao") else "Não", styles["table"]),
            _p("Candidato" if item.get("candidato_carencia_tema_1125") else "Não", styles["table"]),
        ])
    if not benefits_review:
        benefit_rows.append([_p("Nenhum benefício registrado", styles["table"]), "", "", "", "", ""])
    benefit_table = Table(
        benefit_rows, colWidths=[18 * mm, 18 * mm, 43 * mm, 46 * mm, 23 * mm, 26 * mm], repeatRows=1
    )
    benefit_table.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), NAVY),
        ("BOX", (0, 0), (-1, -1), 0.6, BORDER),
        ("INNERGRID", (0, 0), (-1, -1), 0.35, BORDER),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("LEFTPADDING", (0, 0), (-1, -1), 4),
        ("RIGHTPADDING", (0, 0), (-1, -1), 4),
        ("TOPPADDING", (0, 0), (-1, -1), 4),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
    ]))
    story.extend([
        benefit_table,
        Spacer(1, 2 * mm),
        _p(
            "A triagem apenas localiza possível atividade laborativa antes e depois do benefício. "
            "Não soma automaticamente tempo ou carência. Para carência, a referência vinculante do Tema 1.125 "
            "do STF exige auxílio-doença intercalado com atividade laborativa; recolhimento facultativo isolado "
            "não é tratado como atividade laboral por esta triagem.",
            styles["small"],
        ),
    ])

    # Triagem documental separada: estes períodos não são somados à regra urbana.
    non_urban_periods = result.get("periodos_nao_urbanos") or []
    story.append(_p("Triagem documental — modalidades fora da prévia urbana", styles["section"]))
    story.append(_p(
        "Os marcadores de atividade especial, rural, magistério ou PcD apenas organizam a conferência. "
        "Não comprovam enquadramento, não reconhecem tempo ou carência e não substituem laudos, "
        "documentos contemporâneos, avaliação legal ou análise profissional.",
        styles["body"],
    ))
    modality_rows = [[
        _p("VÍNCULO / PERÍODO", styles["white"]),
        _p("MODALIDADE / STATUS", styles["white"]),
        _p("PENDÊNCIAS E DOCUMENTOS", styles["white"]),
        _p("TEMPO", styles["white"]),
    ]]
    status_labels = {
        "EXCLUIDO_DA_SIMULACAO": "Excluído da simulação",
        "PENDENTE_REVISAO_DO_VINCULO": "Pendente de revisão do vínculo",
        "DATAS_INVALIDAS": "Corrigir datas do vínculo",
        "REVISAO_DOCUMENTAL_ESPECIFICA_NECESSARIA": "Revisão específica necessária",
        "CORRIGIR_DATAS_DO_VINCULO": "Corrigir datas do vínculo",
        "NAO_HOMOLOGADO_DOCUMENTACAO_NAO_ESTRUTURADA": "Documentação não homologada",
    }
    modality_count = 0
    for period in non_urban_periods:
        for triage in period.get("triagens_modalidade") or []:
            modality_count += 1
            start_label = _fmt_date(period.get("data_inicio"))
            end_label = _fmt_date(period.get("data_fim")) if period.get("data_fim") else "em aberto"
            link_label = (
                f"#{period.get('vinculo_id') or '—'}<br/>"
                f"{escape(start_label)} a {escape(end_label)}"
            )
            title = escape(str(triage.get("titulo") or triage.get("modalidade") or "Modalidade"))
            status = status_labels.get(
                str(triage.get("status") or ""),
                str(triage.get("status") or "Pendente"),
            )
            details = [f"Período cadastrado: {start_label} a {end_label}"]
            details.extend(
                "Conferir: " + str(item)
                for item in (triage.get("dados_a_conferir") or [])[:5]
            )
            details.extend(
                "Documento: " + str(item)
                for item in (triage.get("documentos_para_conferir") or [])[:4]
            )
            if triage.get("fundamento_legal"):
                details.append("Fundamento: " + str(triage["fundamento_legal"]))
            detail_cell = _p("<br/>".join(escape(item) for item in details), styles["small"])
            modality_rows.append([
                _p(link_label, styles["table"]),
                _p(title + "<br/><b>" + escape(status) + "</b>", styles["small"]),
                detail_cell,
                _p("Não reconhecido", styles["table_bold"]),
            ])
    if modality_count == 0:
        modality_rows.append([
            _p("Nenhum período sinalizado para triagem específica nesta análise.", styles["small"]),
            "",
            "",
            _p("—", styles["table"]),
        ])
    modality_table = Table(
        modality_rows,
        colWidths=[34 * mm, 44 * mm, 76 * mm, 20 * mm],
        repeatRows=1,
    )
    modality_table.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), NAVY),
        ("BOX", (0, 0), (-1, -1), 0.6, BORDER),
        ("INNERGRID", (0, 0), (-1, -1), 0.35, BORDER),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LEFTPADDING", (0, 0), (-1, -1), 5),
        ("RIGHTPADDING", (0, 0), (-1, -1), 5),
        ("TOPPADDING", (0, 0), (-1, -1), 5),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
    ]))
    story.extend([
        modality_table,
        Spacer(1, 2 * mm),
        _p(
            f"Modalidades sinalizadas: {modality_count}. Tempo reconhecido automaticamente nesta triagem: "
            "nenhum. Os períodos permanecem fora da prévia urbana até análise específica e validação documental.",
            styles["small"],
        ),
    ])

    # Registros técnicos vinculados: transcrição documental, nunca enquadramento automático.
    story.append(_p("Documentos técnicos registrados — atividade especial", styles["section"]))
    story.append(_p(
        "Os dados abaixo reproduzem informações cadastradas a partir dos documentos. "
        "Metadados conferidos significa somente conferência da transcrição dos campos; "
        "não comprova a exposição, a eficácia de EPI/EPC, o enquadramento ou o tempo especial. "
        "PGR/PPRA são documentos de apoio e não substituem automaticamente PPP/LTCAT.",
        styles["small"],
    ))
    if not special_documents:
        story.append(_p("Nenhum documento técnico cadastrado.", styles["small"]))
    for document in special_documents:
        document_title = (
            f"Vínculo #{document.get('link_id')} — "
            f"{escape(str(document.get('tipo_documento') or 'Documento'))}: "
            f"{escape(str(document.get('identificacao') or 'Sem identificação'))}"
        )
        story.append(_p("<b>" + document_title + "</b>", styles["small"]))
        period_start = _fmt_date(document.get("periodo_inicio"))
        period_end = _fmt_date(document.get("periodo_fim"))
        facts = [
            "Período analisado: " + escape(f"{period_start} a {period_end}"),
            "Agente informado: " + escape(str(document.get("agente_nocivo") or "Não informado")),
            "Critério de avaliação: " + escape(str(document.get("criterio_avaliacao") or "NAO_INFORMADO")),
            "Conferência documental: " + escape(str(document.get("status_conferencia") or "PENDENTE")),
        ]
        measurement = document.get("intensidade_concentracao")
        unit = document.get("unidade_medida")
        if measurement or unit:
            facts.append("Intensidade/concentração: " + " ".join(
                escape(str(value)) for value in (measurement, unit) if value
            ))
        for label, key in (
            ("Metodologia", "metodologia"),
            ("Habitualidade/permanência declarada", "exposicao_habitual_permanente"),
            ("EPI/EPC informado", "epi_epc_resumo"),
            ("Responsável técnico", "responsavel_tecnico"),
            ("Registro profissional", "registro_profissional"),
            ("Emissor", "emissor"),
        ):
            if document.get(key):
                facts.append(f"{label}: " + escape(str(document[key])))
        if document.get("data_emissao"):
            facts.append("Data de emissão: " + _fmt_date(document.get("data_emissao")))
        if document.get("observacoes"):
            facts.append("Observações: " + escape(str(document.get("observacoes"))))
        story.append(_p("<br/>".join(facts), styles["small"]))
        story.append(Spacer(1, 2 * mm))

    # Auditoria CNIS ligada à mesma base usada na prévia automática.
    story.append(_p("Auditoria automática do CNIS — inconsistências e indicadores", styles["section"]))
    story.append(_p(
        "Esta seção apresenta achados técnicos da leitura e do catálogo local de indicadores. "
        "Pendência oficial não é necessariamente erro; concomitância pode ser legítima. "
        "Nenhum dado foi corrigido, excluído ou complementado automaticamente. "
        "Achados não substituem confronto com o PDF original e documentos comprobatórios.",
        styles["small"],
    ))
    audit_rows = [[
        _p("GRAVIDADE", styles["white"]),
        _p("VÍNCULO / COMPETÊNCIA", styles["white"]),
        _p("CÓDIGO / INDICADOR", styles["white"]),
        _p("ACHADO E ORIENTAÇÃO", styles["white"]),
    ]]
    severity_labels = {
        "BLOQUEIA_PREVIA": "Bloqueia prévia",
        "PENDENCIA_OFICIAL": "Pendência oficial",
        "REVISAO_OBRIGATORIA": "Revisão obrigatória",
        "CONFERIR": "Conferir",
        "INFORMATIVO": "Informativo",
    }
    for finding in cnis_findings:
        severity = str(finding.get("severidade") or "CONFERIR")
        link_label = (
            f"Vínculo #{finding.get('vinculo_id') or '—'}<br/>"
            f"Seq. {finding.get('sequencia_cnis') or '—'}<br/>"
            f"{finding.get('competencia') or '—'}"
        )
        code_label = str(finding.get("codigo") or "—")
        if finding.get("indicador"):
            code_label += "<br/>Indicador: " + str(finding["indicador"])
        details = (
            str(finding.get("titulo") or finding.get("codigo") or "Achado")
            + "<br/>"
            + str(finding.get("descricao") or "Sem descrição adicional.")
        )
        audit_rows.append([
            _p(escape(severity_labels.get(severity, severity)), styles["small"]),
            _p(link_label, styles["small"]),
            _p(escape(code_label).replace("&lt;br/&gt;", "<br/>"), styles["small"]),
            _p(escape(details).replace("&lt;br/&gt;", "<br/>"), styles["small"]),
        ])
    if not cnis_findings:
        audit_rows.append([
            _p("Informativo", styles["small"]),
            _p("—", styles["small"]),
            _p("SEM_ACHADOS_CATALOGADOS", styles["small"]),
            _p(
                "Nenhuma ocorrência foi identificada pelas regras locais nesta análise. "
                "Isso não comprova que o CNIS esteja completo ou correto.",
                styles["small"],
            ),
        ])
    audit_table = Table(
        audit_rows,
        colWidths=[27 * mm, 28 * mm, 42 * mm, 75 * mm],
        repeatRows=1,
    )
    audit_table.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), NAVY),
        ("BOX", (0, 0), (-1, -1), 0.6, BORDER),
        ("INNERGRID", (0, 0), (-1, -1), 0.35, BORDER),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LEFTPADDING", (0, 0), (-1, -1), 4),
        ("RIGHTPADDING", (0, 0), (-1, -1), 4),
        ("TOPPADDING", (0, 0), (-1, -1), 4),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
    ]))
    story.extend([
        audit_table,
        Spacer(1, 2 * mm),
        _p(
            f"Total de achados catalogados nesta geração do relatório: {len(cnis_findings)}. "
            "O resultado é uma auditoria técnica preliminar, não uma certificação de inexistência de erros.",
            styles["small"],
        ),
    ])

    story.append(PageBreak())
    story.append(_p("Vínculos e registros considerados", styles["section"]))
    link_rows = [[_p("CATEGORIA", styles["white"]), _p("ESPÉCIE", styles["white"]), _p("EMPREGADOR / DESCRIÇÃO", styles["white"]), _p("INÍCIO", styles["white"]), _p("FIM", styles["white"]), _p("STATUS", styles["white"])]]
    selected_links = [link for link in links if link.get("incluir_calculo") and link.get("status_revisao") == "REVISADO"]
    if selected_links:
        for link in selected_links:
            link_rows.append([
                _p(escape(str(link.get("categoria") or "—")), styles["table"]),
                _p(escape(str(link.get("especie_beneficio") or "—")), styles["table"]),
                _p(escape(str(link.get("empregador") or "Não identificado")), styles["table"]),
                _p(_fmt_date(link.get("data_inicio")), styles["table"]),
                _p(_fmt_date(link.get("data_fim")), styles["table"]),
                _p(escape(str(link.get("status_revisao") or "—")), styles["table"]),
            ])
    else:
        link_rows.append([_p("Nenhum vínculo selecionado", styles["table"]), "", "", "", "", ""])
    link_table = Table(link_rows, colWidths=[22 * mm, 18 * mm, 62 * mm, 23 * mm, 23 * mm, 26 * mm], repeatRows=1)
    link_table.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), NAVY),
        ("BOX", (0, 0), (-1, -1), 0.6, BORDER),
        ("INNERGRID", (0, 0), (-1, -1), 0.35, BORDER),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("LEFTPADDING", (0, 0), (-1, -1), 5),
        ("RIGHTPADDING", (0, 0), (-1, -1), 5),
        ("TOPPADDING", (0, 0), (-1, -1), 4),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
    ]))
    story.extend([link_table, Spacer(1, 2 * mm)])
    story.append(_p(
        f"Vínculos marcados C, mas pendentes de revisão: {result.get('vinculos_pendentes', 0)}. "
        f"Remunerações no banco: {int(salary_stats['total'] or 0)}; revisadas e com salário identificado: "
        f"{int(salary_stats['revisadas'] or 0)}; pendentes de revisão: {int(salary_stats['pendentes'] or 0)}; "
        f"descartadas: {int(salary_stats['descartadas'] or 0)}.", styles["small"]
    ))

    story.append(PageBreak())
    story.append(_p("Memória de cálculo da média salarial por competência", styles["section"]))
    story.append(_p(
        "Demonstrativo de conferência: as remunerações concomitantes são agregadas por competência, "
        "comparadas ao teto histórico e atualizadas pelo fator MPS da referência. Competências sem dado "
        "oficial ou com pendência ficam identificadas; média prévia não equivale a RMI nem a cálculo homologado.",
        styles["body"],
    ))
    divisor_info = result.get("divisor_minimo_108") or {}
    divisor_status = str(divisor_info.get("status") or "NÃO AVALIADO")
    divisor_value = divisor_info.get("divisor_minimo_meses")
    divisor_description = (
        f"Divisor mínimo de 108 meses: {divisor_status}. "
        f"Tipo: {divisor_info.get('tipo_beneficio') or 'não informado'}. "
        f"Fato gerador: {_fmt_date(divisor_info.get('data_fato_gerador')) if divisor_info.get('data_fato_gerador') else 'não informado'}."
    )
    story.append(_p(escape(divisor_description), styles["body"]))
    if divisor_info.get("observacao"):
        story.append(_p(escape(str(divisor_info["observacao"])), styles["small"]))
    if divisor_info.get("fundamento"):
        story.append(_p(
            "Fundamento para conferência: " + escape(str(divisor_info["fundamento"])),
            styles["small"],
        ))
    historical_60 = result.get("divisor_historico_60") or {}
    historical_60_text = (
        "Divisor histórico de 60% — Lei 9.876/1999: "
        f"{historical_60.get('status') or 'NÃO AVALIADO'}. "
        f"DIB: {_fmt_date(historical_60.get('data_dib')) if historical_60.get('data_dib') else 'não informada'}. "
        f"Período julho/1994 até DIB: "
        f"{historical_60.get('periodo_decorrido_meses') or '—'} meses. "
        f"Piso teórico de 60%: "
        f"{historical_60.get('piso_teorico_60_porcento_meses') or '—'} meses."
    )
    story.append(_p(escape(historical_60_text), styles["body"]))
    historical_audit = historical_60.get("auditoria_competencias") or {}
    if historical_audit:
        audit_summary = (
            "Auditoria documental parcial de competências — "
            f"{historical_audit.get('competencias_com_remuneracao_revisada_positiva', 0)} "
            "competência(s) com remuneração positiva e revisão registrada; "
            f"{historical_audit.get('registros_valor_centavos_invalidos', 0)} "
            "registro(s) com valor em centavos inválido; "
            f"{historical_audit.get('competencias_com_registro_pendente', 0)} "
            "competência(s) com lançamentos pendentes; "
            f"{historical_audit.get('competencias_concomitantes', 0)} "
            "competência(s) concomitantes, contadas uma única vez; "
            f"percentual mínimo documentado: "
            f"{historical_audit.get('percentual_minimo_documentado', '—')}%. "
            "A completude do período não foi confirmada e o divisor final permanece indefinido."
        )
        story.append(_p(escape(audit_summary), styles["body"]))
        if historical_audit.get("observacao"):
            story.append(_p(escape(str(historical_audit["observacao"])), styles["small"]))
        if historical_audit.get("competencias_sem_confirmacao_lista"):
            pending_list = (
                "Competências sem confirmação documental: "
                + ", ".join(historical_audit["competencias_sem_confirmacao_lista"][:36])
            )
            story.append(_p(escape(pending_list), styles["small"]))
    if historical_60.get("observacao"):
        story.append(_p(escape(str(historical_60["observacao"])), styles["small"]))
    if historical_60.get("fundamento"):
        story.append(_p(
            "Fundamento para conferência: " + escape(str(historical_60["fundamento"])),
            styles["small"],
        ))
    _append_salary_memory(
        story,
        "Média do PBC — 100% das competências válidas",
        result.get("memoria_media_100"),
        styles,
    )
    _append_salary_memory(
        story,
        "Média histórica — seleção dos 80% maiores salários",
        result.get("memoria_media_80"),
        styles,
    )

    story.append(PageBreak())
    story.append(_p("Pendências, limitações e alertas", styles["section"]))
    warnings = list(result["avisos"])

    reference_month = result.get("mes_referencia_fatores") or "não identificada"
    factor_count = int(base_stats["fatores_mps"]["total"] or 0)
    missing_factors = len(result.get("fatores_correcao_ausentes") or [])
    if factor_count == 0:
        mps_status = (
            f"Não há fatores oficiais MPS importados para a referência {reference_month}. "
            "A importação da tabela correspondente à DIB é uma etapa necessária, mas não libera a RMI."
        )
    elif missing_factors:
        mps_status = (
            f"Há {factor_count} fator(es) oficiais MPS cadastrados para a referência {reference_month}, "
            f"mas {missing_factors} competência(s) do PBC continuam sem fator nesta prévia."
        )
    else:
        factor_start = _fmt_date(f"{base_stats['fatores_mps']['inicio']}-01") if base_stats["fatores_mps"]["inicio"] else "—"
        factor_end = _fmt_date(f"{base_stats['fatores_mps']['fim']}-01") if base_stats["fatores_mps"]["fim"] else "—"
        mps_status = (
            f"Há {factor_count} fator(es) oficiais MPS cadastrados para a referência {reference_month}, "
            f"entre {factor_start} e {factor_end}. A presença dos fatores não equivale à homologação do cálculo."
        )

    def _registered_range(info: dict[str, Any]) -> str:
        total = int(info.get("total") or 0)
        if not total:
            return "sem registros"
        return f"{total} registros, de {info.get('inicio') or '—'} a {info.get('fim') or '—'}"

    coverage = (
        "Faixas cadastradas nas bases locais (a quantidade e as datas inicial/final não certificam, "
        "isoladamente, a completude de cada série): "
        f"INPC: {_registered_range(base_stats['INPC'])}; "
        f"salário mínimo: {_registered_range(base_stats['salário mínimo'])}; "
        f"teto RGPS: {_registered_range(base_stats['teto RGPS'])}; "
        f"tábua de mortalidade: {mortality_count} registros; "
        f"fatores MPS na referência {reference_month}: {factor_count} registros."
    )
    warnings.extend([
        "A RMI não foi calculada neste relatório e permanece bloqueada nesta versão. Mesmo com fatores oficiais importados, "
        "o marco do PBC/DIB, coeficientes, ajustes posteriores a 2019 e fórmulas de cada regra precisam de homologação "
        "jurídica e matemática antes de exibir um valor.",
        mps_status,
        coverage,
        "O INPC é uma série estatística mensal e não substitui os fatores de atualização das contribuições publicados pelo MPS.",
        "As regras especiais, professor, atividade rural/híbrida, PcD, benefícios por incapacidade, complementações e agrupamentos exigem módulos próprios e não são resolvidos por esta prévia urbana geral.",
        "Vínculos e remunerações importados do CNIS devem ser comparados com documentos e corrigidos antes de qualquer conclusão.",
    ])
    for warning in warnings:
        story.append(_p("• " + escape(str(warning)), styles["body"]))

    story.append(_p("Fontes normativas e de referência registradas", styles["section"]))
    sources = []
    if transition:
        sources.extend([
            (transition.get("fonte_legal_titulo") or "Emenda Constitucional nº 103/2019", transition.get("fonte_legal_url") or ""),
            (transition.get("fonte_titulo") or "Cronograma oficial anual de regras de transição", transition.get("fonte_url") or ""),
        ])
    if not sources:
        sources.append(("Emenda Constitucional nº 103/2019 - Planalto", "https://www.planalto.gov.br/ccivil_03/constituicao/emendas/emc/emc103.htm"))
    for title, url in sources:
        safe_title = escape(str(title))
        safe_url = escape(str(url))
        suffix = f" - <link href='{safe_url}' color='#2463A6'>{safe_url}</link>" if url else ""
        story.append(_p("• " + safe_title + suffix, styles["small"]))

    story.extend([
        Spacer(1, 5 * mm),
        Table([[ _p(
            "IMPORTANTE: este documento é uma prévia de planejamento produzida por ferramenta de simulação. "
            "Não substitui análise jurídica individualizada, prova documental, atualização integral das bases, "
            "cálculo oficial ou decisão do INSS. Os dados do CNIS podem conter omissões, indicadores ou períodos "
            "a serem retificados.", styles["callout"]
        ) ]], colWidths=[174 * mm], style=TableStyle([
            ("BACKGROUND", (0, 0), (-1, -1), AMBER_BG),
            ("BOX", (0, 0), (-1, -1), 0.7, colors.HexColor("#F0D69B")),
            ("LEFTPADDING", (0, 0), (-1, -1), 10),
            ("RIGHTPADDING", (0, 0), (-1, -1), 10),
            ("TOPPADDING", (0, 0), (-1, -1), 9),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 9),
        ])),
    ])

    doc.build(story, onFirstPage=_header_footer, onLaterPages=_header_footer)
    return target


def gerar_relatorio_comparacao_cenarios(
    resultado: dict[str, Any],
    destino: str | Path,
    nome_cliente: str | None = None,
) -> Path:
    """Gera PDF comparativo a partir do resultado não persistente do comparador."""
    if not isinstance(resultado, dict) or resultado.get("dados_gravados") is not False:
        raise ValueError("O relatório exige um resultado de comparação não persistente.")
    cenarios = resultado.get("cenarios")
    if not isinstance(cenarios, list) or not 2 <= len(cenarios) <= 5:
        raise ValueError("A comparação em PDF exige de 2 a 5 cenários.")
    datas: list[str] = []
    for item in cenarios:
        if not isinstance(item, dict):
            raise ValueError("Há um cenário com estrutura inválida.")
        raw = str(item.get("data_referencia") or "")
        try:
            parsed = datetime.strptime(raw, "%Y-%m-%d").date()
        except ValueError as exc:
            raise ValueError(f"Data de cenário inválida no relatório: {raw!r}.") from exc
        if parsed.isoformat() != raw:
            raise ValueError(f"Data de cenário inválida no relatório: {raw!r}.")
        datas.append(raw)
        age = item.get("idade")
        if not isinstance(age, (list, tuple)) or len(age) != 3:
            raise ValueError("A idade de um cenário está incompleta.")
    if len(set(datas)) != len(datas):
        raise ValueError("As datas dos cenários devem ser diferentes.")

    target = Path(destino).expanduser().resolve()
    target.parent.mkdir(parents=True, exist_ok=True)
    styles = _styles()
    doc = SimpleDocTemplate(
        str(target), pagesize=A4,
        rightMargin=18 * mm, leftMargin=18 * mm,
        topMargin=17 * mm, bottomMargin=22 * mm,
        title="Relatório comparativo preliminar de cenários previdenciários",
        author="Simulador Jurídico Previdenciário",
        subject="Comparação não persistente de datas de referência",
    )
    story: list[Any] = [
        Spacer(1, 5 * mm),
        _p("Relatório comparativo de cenários previdenciários", styles["title"]),
        _p(
            "Comparação preliminar de datas com base nos dados registrados e nas premissas informadas",
            styles["subtitle"],
        ),
        HRFlowable(width="100%", thickness=1.2, color=BLUE, spaceAfter=8),
    ]
    generated = datetime.now().astimezone().strftime("%d/%m/%Y às %H:%M %Z")
    story.append(_p(f"Gerado em {escape(generated)}", styles["small"]))
    if nome_cliente:
        story.append(_p("Cliente: " + escape(str(nome_cliente)), styles["body"]))

    header = [
        _p("DATA", styles["white"]),
        _p("IDADE", styles["white"]),
        _p("TEMPO", styles["white"]),
        _p("CARÊNCIA", styles["white"]),
        _p("REGRAS COM REQUISITOS IDENTIFICADOS", styles["white"]),
    ]
    table_data: list[list[Any]] = [header]
    for item in sorted(cenarios, key=lambda row: row["data_referencia"]):
        age = item["idade"]
        age_text = f"{int(age[0])}a {int(age[1])}m {int(age[2])}d"
        eligible = item.get("regras_elegiveis_na_data") or []
        if eligible:
            rule_text = "<br/>".join(
                "• " + escape(str(rule.get("regra") or "Regra sem identificação"))
                for rule in eligible
            )
        else:
            rule_text = "Nenhuma regra geral teve todos os requisitos identificados"
        table_data.append([
            _p(escape(_fmt_date(item["data_referencia"])), styles["table"]),
            _p(escape(age_text), styles["table"]),
            _p(escape(_fmt_decimal(item.get("tempo_anos_decimal")) + " anos"), styles["table"]),
            _p(escape(f"{int(item.get('carencia_meses_registrados') or 0)} meses"), styles["table"]),
            _p(rule_text, styles["table"]),
        ])
    comparison_table = Table(
        table_data,
        colWidths=[25 * mm, 27 * mm, 29 * mm, 25 * mm, 68 * mm],
        repeatRows=1,
        hAlign="LEFT",
    )
    comparison_table.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), NAVY),
        ("GRID", (0, 0), (-1, -1), 0.35, BORDER),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, PALE]),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LEFTPADDING", (0, 0), (-1, -1), 5),
        ("RIGHTPADDING", (0, 0), (-1, -1), 5),
        ("TOPPADDING", (0, 0), (-1, -1), 5),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
    ]))
    story.extend([
        _p("Resumo dos cenários", styles["section"]),
        comparison_table,
        _p(
            "A coluna de regras indica apenas os requisitos identificados pelo motor nesta data. "
            "A ausência de uma regra nessa coluna não substitui a conferência das pendências.",
            styles["small"],
        ),
        PageBreak(),
    ])

    for index, item in enumerate(sorted(cenarios, key=lambda row: row["data_referencia"]), start=1):
        age = item["idade"]
        scenario_date = _fmt_date(item["data_referencia"])
        story.append(_p(f"Cenário {index} — {escape(scenario_date)}", styles["section"]))
        facts = [
            [_p("Idade", styles["table_bold"]), _p(f"{int(age[0])} anos, {int(age[1])} meses e {int(age[2])} dias", styles["table"])],
            [_p("Tempo contado", styles["table_bold"]), _p(f"{int(item.get('tempo_dias') or 0)} dias ({escape(_fmt_decimal(item.get('tempo_anos_decimal')))} anos)", styles["table"])],
            [_p("Carência registrada", styles["table_bold"]), _p(f"{int(item.get('carencia_meses_registrados') or 0)} meses", styles["table"])],
            [_p("RMI", styles["table_bold"]), _p("Não calculada / indisponível", styles["table"])],
        ]
        facts_table = Table(facts, colWidths=[42 * mm, 132 * mm], hAlign="LEFT")
        facts_table.setStyle(TableStyle([
            ("GRID", (0, 0), (-1, -1), 0.35, BORDER),
            ("BACKGROUND", (0, 0), (0, -1), PALE),
            ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ("LEFTPADDING", (0, 0), (-1, -1), 5),
            ("RIGHTPADDING", (0, 0), (-1, -1), 5),
            ("TOPPADDING", (0, 0), (-1, -1), 4),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
        ]))
        story.append(facts_table)

        story.append(_p("Regras com requisitos identificados", styles["section"]))
        eligible = item.get("regras_elegiveis_na_data") or []
        if eligible:
            for rule in eligible:
                rule_name = escape(str(rule.get("regra") or "Regra sem identificação"))
                detail = (
                    f"tempo: {int(rule.get('tempo_dias') or 0)} dias; "
                    f"idade informada pelo motor: {int(rule.get('idade_anos') or 0)} anos; "
                    f"pontos: {escape(str(rule.get('pontos') or '—'))}"
                )
                implement_date = rule.get("data_implemento")
                if implement_date:
                    detail += f"; data de implemento informada: {escape(_fmt_date(str(implement_date)))}"
                story.append(_p("• " + rule_name + " — " + detail, styles["body"]))
        else:
            story.append(_p("Nenhuma regra geral teve todos os requisitos identificados nesta data.", styles["body"]))

        ineligible = item.get("regras_nao_elegiveis_na_data") or []
        if ineligible:
            story.append(_p("Requisitos ainda não identificados", styles["section"]))
            for rule in ineligible:
                rule_name = escape(str(rule.get("regra") or "Regra sem identificação"))
                observations = rule.get("observacoes") or []
                story.append(_p("• " + rule_name, styles["body"]))
                for observation in observations[:6]:
                    story.append(_p("  — " + escape(str(observation)), styles["small"]))
                if len(observations) > 6:
                    story.append(_p(f"  — mais {len(observations) - 6} observações.", styles["small"]))

        warnings = item.get("avisos") or []
        story.append(_p("Pendências e alertas", styles["section"]))
        if warnings:
            for warning in warnings[:18]:
                story.append(_p("• " + escape(str(warning)), styles["small"]))
            if len(warnings) > 18:
                story.append(_p(f"... mais {len(warnings) - 18} alertas.", styles["small"]))
        else:
            story.append(_p("Nenhum alerta adicional foi retornado pelo motor.", styles["small"]))
        story.append(Spacer(1, 4 * mm))

    story.append(_p("Premissas da comparação", styles["section"]))
    for premise in resultado.get("premissas") or []:
        story.append(_p("• " + escape(str(premise)), styles["small"]))
    if resultado.get("observacao"):
        story.append(_p(escape(str(resultado["observacao"])), styles["body"]))

    story.append(Spacer(1, 5 * mm))
    story.append(Table(
        [[_p(
            "IMPORTANTE: este documento é uma comparação preliminar e não é parecer jurídico, "
            "cálculo oficial do INSS ou reconhecimento de direito. Nenhum salário, recolhimento "
            "ou competência futura foi criado. A carência considera apenas competências registradas "
            "e válidas; vínculos abertos podem ser considerados contínuos até cada data de cenário. "
            "A média e a RMI não são projetadas nem apresentadas como valor definitivo.",
            styles["callout"],
        )]],
        colWidths=[174 * mm],
        style=TableStyle([
            ("BACKGROUND", (0, 0), (-1, -1), AMBER_BG),
            ("BOX", (0, 0), (-1, -1), 0.7, colors.HexColor("#F0D69B")),
            ("LEFTPADDING", (0, 0), (-1, -1), 10),
            ("RIGHTPADDING", (0, 0), (-1, -1), 10),
            ("TOPPADDING", (0, 0), (-1, -1), 9),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 9),
        ]),
    ))
    doc.build(story, onFirstPage=_header_footer, onLaterPages=_header_footer)
    return target


def gerar_relatorio_auditoria_cnis(
    findings: list[dict[str, Any]],
    destino: str | Path,
    *,
    nome_cliente: str | None = None,
) -> Path:
    """Gera relatório PDF rastreável dos achados da auditoria CNIS.

    O relatório documenta sinais técnicos e fontes preservadas. Não corrige
    registros, não reconhece períodos e não transforma automaticamente achados
    em conclusão sobre direito ao benefício.
    """
    if not isinstance(findings, list):
        raise TypeError("A lista de achados da auditoria é inválida.")
    if any(not isinstance(item, dict) for item in findings):
        raise TypeError("Cada achado da auditoria deve ser um objeto de dados.")

    target = Path(destino).expanduser()
    styles = _styles()

    def safe(value: Any, fallback: str = "—") -> str:
        if value is None or value == "":
            return fallback
        return escape(str(value)).replace("\n", "<br/>")

    generated = datetime.now().astimezone().strftime("%d/%m/%Y às %H:%M %Z")
    severity_labels = (
        ("BLOQUEIA_PREVIA", "Bloqueia prévia automática"),
        ("PENDENCIA_OFICIAL", "Pendência oficial"),
        ("REVISAO_OBRIGATORIA", "Revisão obrigatória"),
        ("CONFERIR", "Conferir"),
        ("INFORMATIVO", "Informativo"),
    )
    counts = {
        code: sum(
            1 for item in findings
            if str(item.get("severidade") or "CONFERIR") == code
        )
        for code, _label in severity_labels
    }
    known_total = sum(counts.values())
    other_count = max(0, len(findings) - known_total)

    doc = SimpleDocTemplate(
        str(target),
        pagesize=A4,
        rightMargin=18 * mm,
        leftMargin=18 * mm,
        topMargin=17 * mm,
        bottomMargin=22 * mm,
        title="Relatório de auditoria do CNIS",
        author="Simulador Jurídico Previdenciário",
        subject="Achados técnicos, indicadores e rastreabilidade documental do CNIS",
    )
    story: list[Any] = [
        Spacer(1, 5 * mm),
        _p("Relatório de auditoria do CNIS", styles["title"]),
        _p(
            "Vínculos, remunerações, competências, indicadores oficiais e "
            "rastreabilidade documental",
            styles["subtitle"],
        ),
        HRFlowable(width="100%", thickness=1.2, color=BLUE, spaceAfter=8),
    ]

    identification = [
        [_p("RELATÓRIO GERADO", styles["table_bold"]), _p(generated, styles["table"])],
        [_p("SEGURADO(A)", styles["table_bold"]), _p(safe(nome_cliente, "Não informado"), styles["table"])],
        [_p("TOTAL DE ACHADOS", styles["table_bold"]), _p(str(len(findings)), styles["table"])],
    ]
    identification_table = Table(identification, colWidths=[42 * mm, 132 * mm])
    identification_table.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (0, -1), PALE),
        ("BOX", (0, 0), (-1, -1), 0.6, BORDER),
        ("INNERGRID", (0, 0), (-1, -1), 0.35, BORDER),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("LEFTPADDING", (0, 0), (-1, -1), 8),
        ("RIGHTPADDING", (0, 0), (-1, -1), 8),
        ("TOPPADDING", (0, 0), (-1, -1), 5),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
    ]))
    story.extend([identification_table, Spacer(1, 4 * mm)])

    story.append(_p("Resumo por classificação", styles["section"]))
    summary_rows = [
        [_p("CLASSIFICAÇÃO", styles["table_bold"]), _p("QUANTIDADE", styles["table_bold"])],
    ]
    for code, label in severity_labels:
        summary_rows.append([
            _p(escape(label), styles["table"]),
            _p(str(counts[code]), styles["table"]),
        ])
    summary_rows.append([
        _p("Outras classificações", styles["table"]),
        _p(str(other_count), styles["table"]),
    ])
    summary_table = Table(summary_rows, colWidths=[132 * mm, 42 * mm], repeatRows=1)
    summary_table.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), PALE),
        ("BOX", (0, 0), (-1, -1), 0.6, BORDER),
        ("INNERGRID", (0, 0), (-1, -1), 0.35, BORDER),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("ALIGN", (1, 1), (1, -1), "CENTER"),
        ("LEFTPADDING", (0, 0), (-1, -1), 7),
        ("RIGHTPADDING", (0, 0), (-1, -1), 7),
        ("TOPPADDING", (0, 0), (-1, -1), 4),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
    ]))
    story.extend([summary_table, Spacer(1, 4 * mm)])
    story.append(_p(
        "<b>Limite da auditoria:</b> os achados são sinais técnicos para conferência. "
        "A auditoria não altera o CNIS, não confirma por si só a validade ou invalidade "
        "de vínculos e contribuições e não substitui a análise dos documentos originais, "
        "o procedimento de acerto nem a revisão profissional.",
        styles["callout"],
    ))
    story.append(Spacer(1, 3 * mm))

    if not findings:
        story.append(_p(
            "Nenhum achado foi catalogado pelas verificações implementadas nesta versão. "
            "Esse resultado não comprova que o CNIS esteja completo ou correto. Compare "
            "o extrato com CTPS, guias, recibos e demais documentos pertinentes.",
            styles["body"],
        ))
    else:
        story.append(_p("Detalhamento dos achados", styles["section"]))
        for index, item in enumerate(findings, start=1):
            severity = str(item.get("severidade") or "CONFERIR")
            title = safe(item.get("titulo") or item.get("descricao"), "Achado sem título")
            story.append(_p(f"{index}. {escape(severity)} — {title}", styles["section"]))

            pages = item.get("paginas_origem") or []
            if isinstance(pages, (list, tuple)):
                pages_text = ", ".join(str(page) for page in pages) if pages else "Não identificada(s)"
            else:
                pages_text = str(pages)
            metadata = [
                ("Código técnico", item.get("codigo")),
                ("Gravidade", severity),
                ("Vínculo / remuneração", f"{item.get('vinculo_id') or '—'} / {item.get('remuneracao_id') or '—'}"),
                ("Sequência CNIS", item.get("sequencia_cnis")),
                ("Competência", item.get("competencia")),
                ("Indicador", item.get("indicador")),
                ("Classe / grupo no Anexo V", " / ".join(
                    str(value) for value in (item.get("classe_anexo_v"), item.get("grupo_anexo_v")) if value
                )),
                ("Página do Anexo V", item.get("pagina_anexo_v")),
                ("Bloqueia prévia automática", "Sim" if item.get("bloqueia_previa") is True else "Não / não indicado"),
                ("Bloqueia ajustes EC 103", "Sim — operacional" if item.get("bloqueia_ajustes_ec103") is True else "Não / não indicado"),
                ("Documento de origem", item.get("arquivo_origem")),
                ("Página(s) do documento", pages_text),
            ]
            detail_rows = [
                [_p(escape(label), styles["table_bold"]), _p(safe(value), styles["table"])]
                for label, value in metadata
                if value is not None and value != ""
            ]
            if detail_rows:
                detail_table = Table(detail_rows, colWidths=[48 * mm, 126 * mm])
                detail_table.setStyle(TableStyle([
                    ("BACKGROUND", (0, 0), (0, -1), PALE),
                    ("BOX", (0, 0), (-1, -1), 0.5, BORDER),
                    ("INNERGRID", (0, 0), (-1, -1), 0.25, BORDER),
                    ("VALIGN", (0, 0), (-1, -1), "TOP"),
                    ("LEFTPADDING", (0, 0), (-1, -1), 6),
                    ("RIGHTPADDING", (0, 0), (-1, -1), 6),
                    ("TOPPADDING", (0, 0), (-1, -1), 3),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
                ]))
                story.append(detail_table)

            description = item.get("descricao")
            if description:
                story.append(Spacer(1, 2 * mm))
                story.append(_p(f"<b>Descrição técnica:</b> {safe(description)}", styles["body"]))
            occurrences = item.get("ocorrencias_catalogo_resumo")
            if occurrences:
                story.append(_p(f"<b>Contextos possíveis no catálogo:</b> {safe(occurrences)}", styles["body"]))
            effect = item.get("efeito_preliminar")
            if effect:
                story.append(_p(f"<b>Efeito preliminar no Anexo V:</b> {safe(effect)}", styles["body"]))
            foundation = item.get("fundamento")
            if foundation:
                story.append(_p(f"<b>Fundamento informado:</b> {safe(foundation)}", styles["small"]))
            source_url = item.get("fonte_oficial")
            if source_url:
                story.append(_p(f"<b>Fonte oficial cadastrada:</b> {safe(source_url)}", styles["small"]))
            excerpt = item.get("trecho_origem")
            if excerpt:
                story.append(_p(f"<b>Trecho preservado da origem:</b> {safe(excerpt)}", styles["small"]))

            story.append(_p(
                "<b>Próxima conferência:</b> comparar este achado com o PDF original, "
                "confirmar vínculo, competência e documento correspondente e registrar "
                "a conclusão profissional antes de alterar ou reutilizar o dado.",
                styles["small"],
            ))
            story.append(HRFlowable(width="100%", thickness=0.45, color=BORDER, spaceBefore=3, spaceAfter=5))

    story.append(Spacer(1, 3 * mm))
    story.append(_p(
        "Documento gerado localmente pelo Simulador Jurídico Previdenciário. "
        "Use-o como roteiro de conferência, e não como decisão administrativa ou parecer conclusivo.",
        styles["small"],
    ))
    doc.build(story, onFirstPage=_header_footer, onLaterPages=_header_footer)
    return target
