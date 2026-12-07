"""Adaptação dos dados revisados do SQLite para o núcleo de regras.

Esta camada não converte registros pendentes em dados válidos. A seleção C/E
feita pelo usuário controla os vínculos; remunerações precisam estar marcadas
como REVISADO e não descartadas para entrar na prévia de carência.
"""
from __future__ import annotations

from datetime import date, timedelta
import json
import re
from decimal import Decimal, InvalidOperation
from typing import Any

from database import Database, PBC_DATAS_LEGAIS
from diagnostico_regras import diagnosticar_requisitos_regras
from aposentadoria_especial import PeriodoEspecial, analisar_aposentadoria_especial
from motor_calculo import (
    Periodo,
    Salario,
    Segurado,
    avaliar_regras,
    memoria_media_beneficio,
    avaliar_divisor_minimo_108,
    avaliar_divisor_historico_60,
    carencia_meses,
    analisar_carencia_meses,
    analisar_tempo_contribuicao,
    dias_contribuicao,
    fim_mes_anterior,
    idade_em,
    _years_days,
)

CATEGORIAS_URBANAS_GERAIS = {"COMUM", "RECOLHIMENTO"}
CATEGORIAS_TEMPO_CONTRIBUICAO = CATEGORIAS_URBANAS_GERAIS | {"ESPECIAL"}
CATEGORIAS_ESPECIAIS_NAO_CALCULADAS = {"RURAL", "BENEFICIO", "PCD", "MAGISTERIO"}

# A integração com o cadastro permanece deliberadamente sem emissão de RMI até
# homologação jurídica, matemática e documental por modalidade. O motor pode
# calcular cenários unitários em testes controlados, mas esses números não são
# valores liberados para o aplicativo ou para o histórico do cliente.
RMI_HOMOLOGADA = False



def _auditar_competencias_documentadas_divisor_60(
    remuneracoes: list[dict[str, Any]],
    vinculos: list[dict[str, Any]],
    data_dib: str,
    periodo_decorrido_meses: int,
) -> dict[str, Any]:
    """Conta lançamentos mensais revisados para conferência do divisor histórico.

    Não reconhece contribuições nem presume que meses sem lançamento sejam
    meses sem contribuição. É uma contagem documental parcial: só considera
    competências com remuneração positiva e revisão explícita, e mantém
    pendentes os registros sem salário ou vinculados a vínculos não revisados.
    """
    if periodo_decorrido_meses <= 0:
        raise ValueError("O período decorrido precisa ser positivo.")
    dib = date.fromisoformat(str(data_dib))
    competencia_inicial = "1994-07"
    competencia_final = dib.strftime("%Y-%m")

    estado_vinculos: dict[int, str] = {}
    for vinculo in vinculos:
        try:
            link_id = int(vinculo["id"])
        except (KeyError, TypeError, ValueError):
            continue
        if not vinculo.get("incluir_calculo"):
            estado_vinculos[link_id] = "EXCLUIDO"
            continue
        if str(vinculo.get("categoria") or "").upper() == "BENEFICIO":
            estado_vinculos[link_id] = "BENEFICIO"
            continue
        if vinculo.get("status_revisao") != "REVISADO":
            estado_vinculos[link_id] = "PENDENTE_VINCULO"
            continue
        try:
            inicio = date.fromisoformat(str(vinculo.get("data_inicio") or ""))
            fim = date.fromisoformat(str(vinculo.get("data_fim"))) if vinculo.get("data_fim") else None
            if fim and fim < inicio:
                raise ValueError("fim anterior ao início")
        except (TypeError, ValueError):
            estado_vinculos[link_id] = "PENDENTE_VINCULO"
            continue
        estado_vinculos[link_id] = "SELECIONADO"

    grupos: dict[str, dict[str, Any]] = {}
    registros_analisados = 0
    registros_fora_do_periodo = 0
    registros_invalidos = 0
    registros_valor_centavos_invalidos = 0
    registros_excluidos_por_vinculo = 0
    registros_sem_vinculo = 0

    for row in remuneracoes:
        competencia = str(row.get("competencia") or "")
        if not re.fullmatch(r"\d{4}-\d{2}", competencia):
            registros_invalidos += 1
            continue
        try:
            parsed_month = date.fromisoformat(competencia + "-01")
        except ValueError:
            registros_invalidos += 1
            continue
        if not (competencia_inicial <= competencia <= competencia_final):
            registros_fora_do_periodo += 1
            continue

        link_id = row.get("vinculo_id")
        estado_vinculo = "SEM_VINCULO"
        if link_id is not None:
            try:
                estado_vinculo = estado_vinculos.get(int(link_id), "VINCULO_NAO_LOCALIZADO")
            except (TypeError, ValueError):
                estado_vinculo = "VINCULO_NAO_LOCALIZADO"
        if estado_vinculo in {"EXCLUIDO", "BENEFICIO"}:
            registros_excluidos_por_vinculo += 1
            continue

        registros_analisados += 1
        grupo = grupos.setdefault(competencia, {
            "registros": 0,
            "confirmada": False,
            "pendente": False,
            "descartes_media": 0,
            "indicadores": 0,
            "sem_vinculo": False,
            "motivos": [],
        })
        grupo["registros"] += 1
        grupo["descartes_media"] += int(bool(row.get("descartar")))
        grupo["indicadores"] += int(bool(str(row.get("indicador_cnis") or "").strip()))
        grupo["sem_vinculo"] = grupo["sem_vinculo"] or estado_vinculo == "SEM_VINCULO"
        if estado_vinculo == "SEM_VINCULO":
            registros_sem_vinculo += 1

        raw_valor_centavos = row.get("valor_centavos")
        valor_centavos = _centavos_inteiros_nao_negativos(raw_valor_centavos)
        valor_centavos_invalido = (
            raw_valor_centavos is not None and valor_centavos is None
        )
        if valor_centavos_invalido:
            registros_valor_centavos_invalidos += 1
        salario_ausente = (
            bool(row.get("salario_contribuicao_ausente"))
            or valor_centavos is None
            or valor_centavos <= 0
        )
        registro_revisado = row.get("status_validacao") == "REVISADO"
        vinculo_revisado = estado_vinculo in {"SELECIONADO", "SEM_VINCULO"}

        if registro_revisado and not salario_ausente and vinculo_revisado:
            grupo["confirmada"] = True
        else:
            grupo["pendente"] = True
            motivos = []
            if not registro_revisado:
                motivos.append("lançamento ainda não revisado")
            if salario_ausente:
                motivos.append("salário de contribuição ausente ou sem valor positivo")
            if valor_centavos_invalido:
                motivos.append("valor de salário em centavos inválido")
            if estado_vinculo == "PENDENTE_VINCULO":
                motivos.append("vínculo pendente de revisão")
            elif estado_vinculo == "VINCULO_NAO_LOCALIZADO":
                motivos.append("vínculo associado não localizado")
            if motivos:
                grupo["motivos"].extend(motivos)

    competencias_confirmadas = sorted(
        competencia for competencia, grupo in grupos.items() if grupo["confirmada"]
    )
    competencias_com_pendencia = sorted(
        competencia for competencia, grupo in grupos.items() if grupo["pendente"]
    )
    competencias_sem_confirmacao = sorted(
        competencia for competencia, grupo in grupos.items()
        if grupo["pendente"] and not grupo["confirmada"]
    )
    concomitantes = [
        competencia for competencia, grupo in grupos.items() if grupo["registros"] > 1
    ]
    competencias_com_descarte = sorted(
        competencia for competencia, grupo in grupos.items() if grupo["descartes_media"]
    )
    competencias_com_indicador = sorted(
        competencia for competencia, grupo in grupos.items() if grupo["indicadores"]
    )
    percentual_documentado = (
        Decimal(len(competencias_confirmadas) * 100) / Decimal(periodo_decorrido_meses)
    ).quantize(Decimal("0.01"))

    return {
        "status": "AUDITORIA_DOCUMENTAL_PARCIAL",
        "periodo_completo_confirmado": False,
        "pode_definir_divisor_final": False,
        "meses_no_periodo_jul1994_ate_dib": int(periodo_decorrido_meses),
        "competencias_com_remuneracao_revisada_positiva": len(competencias_confirmadas),
        "competencias_com_registro_pendente": len(competencias_com_pendencia),
        "competencias_sem_confirmacao": len(competencias_sem_confirmacao),
        "percentual_minimo_documentado": str(percentual_documentado),
        "registros_analisados": registros_analisados,
        "competencias_concomitantes": len(concomitantes),
        "registros_concomitantes_excedentes": sum(
            max(0, grupos[competencia]["registros"] - 1) for competencia in concomitantes
        ),
        "competencias_com_descarte_na_media": competencias_com_descarte,
        "competencias_com_indicador_cnis": competencias_com_indicador,
        "competencias_confirmadas": competencias_confirmadas,
        "competencias_pendentes": competencias_com_pendencia,
        "competencias_sem_confirmacao_lista": competencias_sem_confirmacao,
        "registros_fora_do_periodo": registros_fora_do_periodo,
        "registros_invalidos": registros_invalidos,
        "registros_valor_centavos_invalidos": registros_valor_centavos_invalidos,
        "registros_excluidos_por_vinculo": registros_excluidos_por_vinculo,
        "registros_sem_vinculo_associado": registros_sem_vinculo,
        "faixa_60_a_80_porcento_identificada": False,
        "observacao": (
            "Esta é apenas a contagem de competências com remuneração positiva "
            "e revisão documental registrada no cadastro. Ela não comprova a "
            "integralidade do CNIS nem equivale ao total jurídico de contribuições. "
            "Competências sem lançamento não são consideradas ausência de contribuição. "
            "Remunerações concomitantes contam uma única competência; o descarte para "
            "a média não apaga o lançamento deste demonstrativo. A faixa de 60% a 80%, "
            "o limite de 100% do período contributivo e o divisor final dependem de "
            "reconciliação documental completa e revisão jurídica."
        ),
    }



def _parse_species(value: Any) -> str | None:
    match = re.match(r"\s*(\d{1,3})", str(value or ""))
    return match.group(1) if match else None


def _observation_payload(row: dict[str, Any]) -> dict[str, Any]:
    try:
        payload = json.loads(row.get("observacoes") or "{}")
        return payload if isinstance(payload, dict) else {}
    except (TypeError, json.JSONDecodeError):
        return {}


def triagem_beneficios_incapacidade(vinculos: list[dict[str, Any]], data_referencia: str) -> list[dict[str, Any]]:
    """Aponta hipóteses de intercalamento e concomitância sem reconhecer períodos.

    Vínculos facultativos são separados de atividade laborativa: a coincidência
    de recolhimento facultativo com o benefício é destacada para análise, mas
    não é transformada em atividade ou intercalamento automaticamente.
    """
    reference = date.fromisoformat(data_referencia)
    activities: list[tuple[date, date, dict[str, Any]]] = []
    facultative: list[tuple[date, date, dict[str, Any]]] = []
    benefits = [
        row for row in vinculos
        if (row.get("categoria") or "").upper() == "BENEFICIO"
    ]

    for row in vinculos:
        category = (row.get("categoria") or "").upper()
        if category == "BENEFICIO" or not row.get("incluir_calculo") or row.get("status_revisao") != "REVISADO":
            continue
        type_affiliate = str(row.get("tipo_filiado") or "").upper()
        is_facultative = "FACULTAT" in type_affiliate
        try:
            start = date.fromisoformat(str(row.get("data_inicio") or ""))
            end = date.fromisoformat(str(row.get("data_fim") or data_referencia))
            if end < start or start > reference:
                continue
            end = min(end, reference)
            if is_facultative:
                facultative.append((start, end, row))
            elif start <= reference:
                activities.append((start, end, row))
        except (TypeError, ValueError):
            continue

    findings: list[dict[str, Any]] = []
    for benefit in benefits:
        payload = _observation_payload(benefit)
        species_value = benefit.get("especie_beneficio") or payload.get("especie_beneficio")
        species = _parse_species(species_value)
        situation = benefit.get("situacao_beneficio") or payload.get("situacao_beneficio")

        start = end = None
        if benefit.get("status_revisao") == "REVISADO" and benefit.get("incluir_calculo"):
            try:
                start = date.fromisoformat(str(benefit.get("data_inicio") or ""))
                end = date.fromisoformat(str(benefit.get("data_fim") or data_referencia))
                if end < start or start > reference:
                    raise ValueError("período inválido")
                end = min(end, reference)
            except (TypeError, ValueError):
                start = end = None

        facultative_overlap: list[dict[str, Any]] = []
        if start is not None and end is not None:
            for fac_start, fac_end, fac_row in facultative:
                if fac_start <= end and fac_end >= start:
                    facultative_overlap.append({
                        "vinculo_id": fac_row.get("id"),
                        "data_inicio": fac_start.isoformat(),
                        "data_fim": fac_end.isoformat(),
                        "indicador_cnis": fac_row.get("indicador_cnis"),
                        "tipo_filiado": fac_row.get("tipo_filiado"),
                    })

        before = after = overlap = False
        if not benefit.get("incluir_calculo"):
            status = "EXCLUIDO_DA_SIMULACAO"
        elif benefit.get("status_revisao") != "REVISADO":
            status = "PENDENTE_REVISAO"
        elif start is None or end is None:
            status = "DADOS_INCOMPLETOS"
        else:
            before = any(activity_end < start for _, activity_end, _ in activities)
            after = any(activity_start > end for activity_start, _, _ in activities)
            overlap = any(
                activity_start <= end and activity_end >= start
                for activity_start, activity_end, _ in activities
            )
            if overlap:
                status = "CONCOMITANCIA_REQUER_ANALISE"
            elif before and after:
                status = "CANDIDATO_A_INTERCALAMENTO"
            elif before or after:
                status = "INTERCALAMENTO_NAO_DEMONSTRADO"
            elif facultative_overlap:
                status = "CONTRIBUICAO_FACULTATIVA_CONCOMITANTE_REQUER_ANALISE"
            else:
                status = "SEM_ATIVIDADE_LABORATIVA_IDENTIFICADA"

        eligible_species = species in {"31", "32", "91", "92"}
        candidate = status == "CANDIDATO_A_INTERCALAMENTO" and eligible_species
        # O Tema 1.125 trata especificamente de auxílio-doença; a carência
        # permanece como hipótese de triagem, com conferência da espécie,
        # intercalamento, data do requerimento e regras administrativas aplicáveis.
        carencia_candidate = candidate and species in {"31", "91"}
        status_visible = status in {
            "EXCLUIDO_DA_SIMULACAO",
            "PENDENTE_REVISAO",
            "DADOS_INCOMPLETOS",
            "CONCOMITANCIA_REQUER_ANALISE",
            "CONTRIBUICAO_FACULTATIVA_CONCOMITANTE_REQUER_ANALISE",
        }
        if status_visible:
            display_status = status
        elif eligible_species:
            display_status = status
        elif not species:
            display_status = "ESPECIE_NAO_IDENTIFICADA"
        else:
            display_status = "ESPECIE_FORA_DA_TRIAGEM"

        notes = []
        if candidate:
            notes.append(
                "Possível intercalamento com atividade laborativa antes e depois do benefício. "
                "O período não foi somado automaticamente."
            )
        else:
            notes.append(
                "Confira espécie, datas, retorno à atividade e documentos. "
                "Nenhum dia ou mês foi reconhecido automaticamente."
            )
        if facultative_overlap:
            notes.append(
                "Há recolhimento facultativo concomitante ao benefício. O registro foi destacado "
                "para análise individual e não foi tratado como atividade laborativa nem como "
                "intercalamento automático."
            )
        if carencia_candidate:
            notes.append(
                "Para carência, conferir a aplicação do Tema 1.125 do STF, a espécie de auxílio-doença, "
                "o intercalamento efetivo, a data do requerimento e eventual orientação administrativa "
                "ou decisão judicial aplicável ao caso."
            )
        notes.append(
            "Fundamentos para conferência: Lei 8.213/1991, art. 55, II; STF, Tema 1.125 "
            "(RE 1.298.832); STJ, AgInt no REsp 2.113.564/RS (28/08/2024) e REsp 2.189.707/RJ "
            "(28/10/2025). O precedente do STJ é persuasivo e depende da identidade fática."
        )

        findings.append({
            "vinculo_id": benefit.get("id"),
            "especie": species,
            "especie_original": species_value,
            "situacao": situation,
            "data_inicio": benefit.get("data_inicio"),
            "data_fim": benefit.get("data_fim"),
            "status_triagem": display_status,
            "atividade_antes": before,
            "atividade_depois": after,
            "periodo_concomitante": overlap,
            "facultativo_concomitante": bool(facultative_overlap),
            "vinculos_facultativos_concomitantes": facultative_overlap,
            "candidato_tempo_contribuicao": candidate,
            "candidato_carencia_tema_1125": carencia_candidate,
            "carencia_requer_conferencia_data_requerimento": carencia_candidate,
            "reconhecimento_automatico": False,
            "fundamentos": [
                "Lei 8.213/1991, art. 55, II",
                "STF, Tema 1.125 (RE 1.298.832)",
                "STJ, AgInt no REsp 2.113.564/RS (28/08/2024)",
                "STJ, REsp 2.189.707/RJ (28/10/2025)",
            ],
            "observacao": " ".join(notes),
        })
    return findings

def analisar_cobertura_documental_atividade_especial(
    vinculos: list[dict[str, Any]],
    documentos: list[dict[str, Any]],
    data_referencia: str,
) -> list[dict[str, Any]]:
    """Mede cobertura documental potencial sem reconhecer tempo especial.

    Só considera intervalos delimitados em documentos primários (PPP,
    formulário antigo ou laudo judicial), com metadados conferidos,
    agente informado e exposição habitual/permanente marcada como SIM.
    Mesmo assim, o resultado é exclusivamente uma trilha de conferência:
    não converte dias em tempo especial reconhecido nem em tempo comum.
    """
    reference = date.fromisoformat(data_referencia)
    reform_date = date(2019, 11, 13)
    primary_types = {"PPP", "FORMULARIO_ANTIGO", "LAUDO_JUDICIAL"}
    grouped: dict[int, list[dict[str, Any]]] = {}
    for document in documentos:
        raw_link_id = document.get("vinculo_id") or document.get("link_id")
        try:
            link_id = int(raw_link_id)
        except (TypeError, ValueError):
            continue
        grouped.setdefault(link_id, []).append(document)

    result: list[dict[str, Any]] = []
    for link in vinculos:
        category = str(link.get("categoria") or "").upper()
        if category != "ESPECIAL" and link.get("especial_grau") not in {15, 20, 25}:
            continue
        try:
            link_id = int(link.get("id"))
        except (TypeError, ValueError):
            continue

        try:
            link_start = date.fromisoformat(str(link.get("data_inicio") or ""))
        except ValueError:
            link_start = None
        try:
            link_end = date.fromisoformat(str(link.get("data_fim"))) if link.get("data_fim") else reference
        except ValueError:
            link_end = None

        doc_rows = grouped.get(link_id, [])
        candidates: list[tuple[date, date, int]] = []
        supporting_docs: list[int] = []
        pending_docs: list[int] = []
        divergent_docs: list[int] = []
        incomplete_docs: list[dict[str, Any]] = []
        excluded_nonprimary: list[int] = []

        for document in doc_rows:
            try:
                document_id = int(document.get("id"))
            except (TypeError, ValueError):
                document_id = 0
            document_type = str(document.get("tipo_documento") or "").upper()
            status = str(document.get("status_conferencia") or "PENDENTE").upper()

            if document_type not in primary_types:
                supporting_docs.append(document_id)
                excluded_nonprimary.append(document_id)
                continue
            if status == "DIVERGENCIA":
                divergent_docs.append(document_id)
                continue
            if status != "METADADOS_CONFERIDOS":
                pending_docs.append(document_id)
                continue

            missing_fields: list[str] = []
            if not document.get("periodo_inicio"):
                missing_fields.append("início do período")
            if not document.get("periodo_fim"):
                missing_fields.append("fim do período")
            if not str(document.get("agente_nocivo") or "").strip():
                missing_fields.append("agente nocivo")
            if str(document.get("criterio_avaliacao") or "NAO_INFORMADO").upper() == "NAO_INFORMADO":
                missing_fields.append("critério de avaliação")
            if str(document.get("exposicao_habitual_permanente") or "NAO_INFORMADO").upper() == "NAO_INFORMADO":
                missing_fields.append("habitualidade/permanência")
            if missing_fields:
                incomplete_docs.append({
                    "documento_id": document_id,
                    "campos_ausentes": missing_fields,
                })
                continue
            if str(document.get("exposicao_habitual_permanente")).upper() != "SIM":
                continue

            try:
                doc_start = date.fromisoformat(str(document.get("periodo_inicio")))
                doc_end = date.fromisoformat(str(document.get("periodo_fim")))
            except ValueError:
                incomplete_docs.append({
                    "documento_id": document_id,
                    "campos_ausentes": ["datas válidas do período"],
                })
                continue
            if doc_end < doc_start:
                incomplete_docs.append({
                    "documento_id": document_id,
                    "campos_ausentes": ["período invertido"],
                })
                continue
            if link_start is None or link_end is None:
                incomplete_docs.append({
                    "documento_id": document_id,
                    "campos_ausentes": ["datas válidas do vínculo para limitar a cobertura"],
                })
                continue

            covered_start = max(doc_start, link_start)
            covered_end = min(doc_end, link_end, reference)
            if covered_start <= covered_end:
                candidates.append((covered_start, covered_end, document_id))

        candidates.sort(key=lambda item: (item[0], item[1], item[2]))
        merged: list[list[date]] = []
        for start, end, _document_id in candidates:
            if not merged or start > merged[-1][1] + timedelta(days=1):
                merged.append([start, end])
            elif end > merged[-1][1]:
                merged[-1][1] = end

        def days_in_range(start_limit: date | None, end_limit: date | None) -> int:
            total = 0
            for start, end in merged:
                clipped_start = max(start, start_limit) if start_limit else start
                clipped_end = min(end, end_limit) if end_limit else end
                if clipped_start <= clipped_end:
                    total += (clipped_end - clipped_start).days + 1
            return total

        candidate_days = days_in_range(None, None)
        pre_reform_days = days_in_range(None, reform_date - timedelta(days=1))
        post_reform_days = days_in_range(reform_date, None)
        total_link_days = (
            max(0, (min(link_end, reference) - link_start).days + 1)
            if link_start and link_end and min(link_end, reference) >= link_start
            else 0
        )

        result.append({
            "vinculo_id": link_id,
            "categoria": category,
            "especial_grau": link.get("especial_grau"),
            "data_inicio_vinculo": link.get("data_inicio"),
            "data_fim_vinculo": link.get("data_fim"),
            "data_referencia": data_referencia,
            "quantidade_documentos": len(doc_rows),
            "documentos_primarios_com_cobertura": len(candidates),
            "documentos_de_apoio_nao_contabilizados": supporting_docs,
            "documentos_primarios_pendentes": pending_docs,
            "documentos_primarios_com_divergencia": divergent_docs,
            "documentos_primarios_incompletos": incomplete_docs,
            "documentos_primarios_fora_do_calculo_de_cobertura": excluded_nonprimary,
            "intervalos_candidatos": [
                {
                    "inicio": start.isoformat(),
                    "fim": end.isoformat(),
                    "documentos": sorted({
                        document_id
                        for candidate_start, candidate_end, document_id in candidates
                        if candidate_start <= end and candidate_end >= start
                    }),
                }
                for start, end in merged
            ],
            "dias_potencialmente_cobertos_por_documentos": candidate_days,
            "dias_potencialmente_cobertos_ate_12_11_2019": pre_reform_days,
            "dias_potencialmente_cobertos_a_partir_13_11_2019": post_reform_days,
            "dias_do_vinculo_no_horizonte": total_link_days,
            "dias_sem_cobertura_documental_candidata": max(0, total_link_days - candidate_days),
            "pode_somar_tempo_automaticamente": False,
            "pode_converter_para_comum_automaticamente": False,
            "status": (
                "CANDIDATOS_DOCUMENTAIS_PARA_REVISAO"
                if candidates else
                "DOCUMENTACAO_INSUFICIENTE_OU_SEM_COBERTURA"
            ),
            "aviso_juridico": (
                "Os intervalos medem apenas a cobertura potencial dos documentos transcritos. "
                "METADADOS_CONFERIDOS não equivale a reconhecimento do enquadramento especial. "
                "Agente nocivo, método, limites, responsável técnico, EPI/EPC, legislação da época "
                "e demais requisitos dependem de análise documental e jurídica. Não somar nem "
                "converter estes dias automaticamente."
            ),
        })
    return result


def resumir_periodos_nao_urbanos(vinculos: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Cria triagem documental por modalidade sem reconhecer tempo ou direito.

    As flags do cadastro são apenas marcadores para revisão. Nenhuma delas
    comprova exposição nociva, segurado especial, efetivo magistério ou grau/
    duração de deficiência. Os períodos permanecem fora da prévia urbana.
    """
    orientacoes = {
        "ESPECIAL": {
            "titulo": "Atividade especial",
            "dados_a_conferir": [
                "agente nocivo e atividade efetivamente exercida em cada intervalo",
                "intensidade/concentração ou critério qualitativo aplicável e metodologia de avaliação",
                "habitualidade e permanência da exposição, sem presunção pela profissão ou pelo cargo",
                "EPC/EPI, responsável técnico e coerência entre PPP, LTCAT e registros do empregador",
                "tempo especial exigido (15, 20 ou 25 anos) e marco legal de cada período",
            ],
            "documentos_para_conferir": [
                "PPP de todo o período, com identificação do responsável e dos agentes",
                "LTCAT ou laudo técnico que dê suporte às informações ambientais",
                "CTPS, contrato, ficha de registro e alterações de função/setor",
                "laudos, programas ambientais e documentos complementares quando necessários",
            ],
            "fundamento_legal": "Lei 8.213/1991, arts. 57 e 58; EC 103/2019, arts. 21 e 25.",
            "fonte_oficial": "https://www.planalto.gov.br/ccivil_03/leis/l8213compilado.htm",
        },
        "RURAL": {
            "titulo": "Atividade rural",
            "dados_a_conferir": [
                "categoria previdenciária em cada período (empregado rural, contribuinte individual ou segurado especial)",
                "atividade rural efetivamente exercida e datas inicial/final, inclusive interrupções",
                "regime de exploração individual ou de economia familiar, quando pertinente",
                "composição do grupo familiar, imóvel/localidade e eventual outra fonte de renda",
                "regras de prova e carência próprias da modalidade e da data do requerimento",
            ],
            "documentos_para_conferir": [
                "CNIS e cadastro do segurado especial, quando aplicável",
                "autodeclaração rural e ratificação conforme o período e a regra administrativa",
                "documentos contemporâneos de atividade rural, imóvel, produção ou comercialização",
                "documentos do grupo familiar e certidões/registros públicos pertinentes",
            ],
            "fundamento_legal": "Lei 8.213/1991, arts. 11, VII, 38-A, 38-B, 48, § 2º, 55 e 106.",
            "fonte_oficial": "https://www.planalto.gov.br/ccivil_03/leis/l8213compilado.htm",
        },
        "MAGISTERIO": {
            "titulo": "Professor — efetivo exercício de magistério",
            "dados_a_conferir": [
                "funções efetivamente exercidas em cada intervalo, e não apenas o nome do cargo",
                "atuação na educação infantil, ensino fundamental ou ensino médio",
                "natureza da instituição e vínculo de trabalho em cada período",
                "exclusividade do tempo de magistério para a regra específica pretendida",
                "regra aplicável conforme filiação, sexo, DER e períodos anteriores/posteriores à EC 103",
            ],
            "documentos_para_conferir": [
                "CTPS, contratos, fichas funcionais e certidões de tempo",
                "declaração da instituição com nível de ensino, função e datas exatas",
                "histórico de lotação, atribuições e eventuais períodos administrativos",
                "documentos que permitam separar magistério de outras atividades",
            ],
            "fundamento_legal": "EC 103/2019, arts. 15, § 3º, 16, § 2º, 19, § 1º, II, e 20, § 1º.",
            "fonte_oficial": "https://www.planalto.gov.br/ccivil_03/constituicao/emendas/emc/emc103.htm",
        },
        "PCD": {
            "titulo": "Pessoa com deficiência — LC 142/2013",
            "dados_a_conferir": [
                "data provável de início da deficiência e existência de impedimento de longo prazo",
                "grau da deficiência em cada intervalo e eventuais mudanças de grau",
                "períodos de trabalho/contribuição com e sem deficiência, sem presumir continuidade",
                "avaliação médica e funcional e documentos clínicos/funcionais contemporâneos",
                "modalidade pretendida (tempo por grau ou idade) e tempo de deficiência exigido",
            ],
            "documentos_para_conferir": [
                "laudos, relatórios médicos, exames e prontuários com datas identificáveis",
                "documentos funcionais sobre barreiras e limitações no período",
                "avaliação biopsicossocial/médica e funcional do INSS, quando realizada",
                "histórico contributivo separado por períodos e graus documentados",
            ],
            "fundamento_legal": "LC 142/2013, arts. 2º a 7º.",
            "fonte_oficial": "https://www.planalto.gov.br/ccivil_03/leis/lcp/lcp142.htm",
        },
        "BENEFICIO": {
            "titulo": "Período de benefício",
            "dados_a_conferir": [
                "espécie, datas de início/fim e situação do benefício",
                "eventual intercalamento com atividade ou contribuições antes/depois",
                "efeito jurídico específico do período para tempo, carência ou salário",
            ],
            "documentos_para_conferir": [
                "carta de concessão, memória de cálculo e extrato do benefício",
                "processo administrativo e documentos que confirmem DIB/DCB",
                "CNIS e provas de retorno à atividade ou recolhimento, se existentes",
            ],
            "fundamento_legal": "Lei 8.213/1991 e normas específicas conforme a espécie e a finalidade do cômputo.",
            "fonte_oficial": "https://www.planalto.gov.br/ccivil_03/leis/l8213compilado.htm",
        },
    }

    summary: list[dict[str, Any]] = []
    for row in vinculos:
        category = str(row.get("categoria") or "").upper()
        flags = []
        if category == "ESPECIAL" or row.get("especial_grau"):
            flags.append("ESPECIAL")
        if category == "RURAL" or row.get("rural"):
            flags.append("RURAL")
        if category == "BENEFICIO":
            flags.append("BENEFICIO")
        if row.get("magisterio"):
            flags.append("MAGISTERIO")
        if row.get("pcd"):
            flags.append("PCD")
        if not flags:
            continue

        date_errors: list[str] = []
        try:
            start = date.fromisoformat(str(row.get("data_inicio") or ""))
        except ValueError:
            start = None
            date_errors.append("data inicial ausente ou inválida")
        end = None
        if row.get("data_fim"):
            try:
                end = date.fromisoformat(str(row.get("data_fim")))
            except ValueError:
                date_errors.append("data final inválida")
        if start and end and end < start:
            date_errors.append("data final anterior à inicial")

        if not row.get("incluir_calculo"):
            base_status = "EXCLUIDO_DA_SIMULACAO"
        elif row.get("status_revisao") != "REVISADO":
            base_status = "PENDENTE_REVISAO_DO_VINCULO"
        elif date_errors:
            base_status = "DATAS_INVALIDAS"
        else:
            base_status = "REVISAO_DOCUMENTAL_ESPECIFICA_NECESSARIA"

        triagens = []
        for flag in flags:
            guide = orientacoes[flag]
            pending = list(guide["dados_a_conferir"])
            if flag == "ESPECIAL" and row.get("especial_grau") not in {15, 20, 25}:
                pending.insert(0, "informar e documentar se o enquadramento pretendido é de 15, 20 ou 25 anos")
            if flag == "RURAL" and not row.get("tipo_filiado"):
                pending.insert(0, "identificar a categoria de filiação rural; a marcação RURAL não define segurado especial")
            if base_status == "EXCLUIDO_DA_SIMULACAO":
                modality_status = "EXCLUIDO_DA_SIMULACAO"
            elif base_status == "PENDENTE_REVISAO_DO_VINCULO":
                modality_status = "PENDENTE_REVISAO_DO_VINCULO"
            elif base_status == "DATAS_INVALIDAS":
                modality_status = "CORRIGIR_DATAS_DO_VINCULO"
            else:
                modality_status = "NAO_HOMOLOGADO_DOCUMENTACAO_NAO_ESTRUTURADA"
            triagens.append({
                "modalidade": flag,
                "titulo": guide["titulo"],
                "status": modality_status,
                "dados_a_conferir": pending,
                "documentos_para_conferir": list(guide["documentos_para_conferir"]),
                "fundamento_legal": guide["fundamento_legal"],
                "fonte_oficial": guide["fonte_oficial"],
                "pode_somar_tempo_automaticamente": False,
                "pode_concluir_direito": False,
            })

        summary.append({
            "vinculo_id": row.get("id"),
            "categoria": category,
            "classificacoes": flags,
            "data_inicio": row.get("data_inicio"),
            "data_fim": row.get("data_fim"),
            "status_revisao": row.get("status_revisao"),
            "incluir_calculo": bool(row.get("incluir_calculo")),
            "especial_grau": row.get("especial_grau"),
            "status_triagem": base_status,
            "erros_datas": date_errors,
            "triagens_modalidade": triagens,
            "tempo_reconhecido_dias": 0,
            "tempo_reconhecido_meses": 0,
            "observacao": (
                "Período mantido fora da prévia urbana geral. A triagem organiza "
                "documentos e dados a conferir; não reconhece tempo, não soma "
                "carência, não converte período nem conclui elegibilidade."
            ),
        })
    return summary


PBC_MARCO_LABELS = {
    "DER": "Data de entrada do requerimento",
    "DAT": "Data do afastamento do trabalho",
    "DII": "Data do início da incapacidade",
    "ACIDENTE": "Data do acidente",
    "DIREITO_ADQUIRIDO_EC20": "Direito adquirido — EC 20/1998",
    "DIREITO_ADQUIRIDO_LEI9876": "Direito adquirido — Lei 9.876/1999",
    "DIREITO_ADQUIRIDO_EC103": "Direito adquirido — EC 103/2019",
    "DIREITO_ADQUIRIDO_DICB": "Direito adquirido — data de implementação das condições (DICB)",
}


def _resolver_marco_pbc(
    client: dict[str, Any],
    referencia: str,
) -> tuple[str, str | None, str, bool, list[str]]:
    """Resolve o evento legal de corte do PBC, sem presumir datas ausentes."""
    marco = str(client.get("pbc_marco") or "DER").strip().upper()
    warnings: list[str] = []
    confirmed = True
    if marco not in PBC_MARCO_LABELS:
        return "DER", None, fim_mes_anterior(referencia), False, [
            f"Marco do PBC desconhecido ({marco}); a média corrigida foi bloqueada."
        ]

    if marco == "DER":
        event_date = client.get("der") or referencia
        if not client.get("der"):
            confirmed = False
            warnings.append(
                "DER não cadastrada: a data de referência foi usada apenas para a prévia, "
                "mesmo quando informada manualmente. Informe e confira a DER protocolada para fixar o PBC."
            )
    elif marco in PBC_DATAS_LEGAIS:
        event_date = PBC_DATAS_LEGAIS[marco]
    else:
        event_date = client.get("pbc_data")
        if not event_date:
            confirmed = False
            warnings.append(
                f"O marco {PBC_MARCO_LABELS[marco]} foi selecionado, mas sua data não foi informada. "
                "O cálculo da média corrigida ficará bloqueado até o preenchimento e a conferência documental."
            )

    if event_date:
        try:
            parsed_event = date.fromisoformat(str(event_date))
            parsed_reference = date.fromisoformat(referencia)
        except ValueError:
            parsed_event = None
            parsed_reference = date.fromisoformat(referencia)
            confirmed = False
            warnings.append("A data informada para o marco do PBC é inválida; a média corrigida foi bloqueada.")
        if parsed_event and parsed_event > parsed_reference:
            confirmed = False
            warnings.append(
                f"A data do marco do PBC ({event_date}) é posterior à data de referência ({referencia}); "
                "confirme os dados antes da análise."
            )
        if parsed_event and parsed_event <= parsed_reference:
            pbc_fim = fim_mes_anterior(parsed_event.isoformat())
        else:
            pbc_fim = fim_mes_anterior(referencia)
    else:
        pbc_fim = fim_mes_anterior(referencia)

    if marco.startswith("DIREITO_ADQUIRIDO_"):
        if client.get("der") and client.get("dib") and client["dib"] != client["der"]:
            confirmed = False
            warnings.append(
                "Direito adquirido: o art. 222, § 2º, da IN 128/2022 fixa a DIB na DER. "
                "A DIB cadastrada difere da DER; o PBC e a média corrigida ficam bloqueados "
                "até a conferência e correção do cadastro."
            )
        elif not client.get("der"):
            confirmed = False
            warnings.append(
                "Direito adquirido: a DER não está cadastrada. Como o art. 222, § 2º, mantém a DIB na DER, "
                "o PBC e a média corrigida ficam bloqueados até informar e conferir a DER."
            )

    return marco, str(event_date) if event_date else None, pbc_fim, confirmed, warnings



def _json_observation(row: dict[str, Any]) -> dict[str, Any]:
    try:
        value = json.loads(row.get("observacoes") or "{}")
    except (TypeError, json.JSONDecodeError):
        return {}
    return value if isinstance(value, dict) else {}


from auditoria_cnis import (
    INDICADORES_CNIS,
    _indicator_tokens,
    auditar_registros_cnis,
    interpretar_indicador_cnis,
)

AUTO_BLOCK_CODES = {
    "SALARIOS_CONFLITANTES_NA_COMPETENCIA",
    "COMPETENCIA_FORA_DO_PERIODO_DO_VINCULO",
    "SEQUENCIA_CNIS_REPETIDA",
    "DATA_VINCULO_INVALIDA",
    "DATA_FIM_VINCULO_INVALIDA",
    "SEQUENCIA_CNIS_INVALIDA",
    "SEQUENCIA_REMUNERACAO_INVALIDA",
    "SEQUENCIA_REMUNERACAO_DIVERGENTE",
    "REMUNERACAO_VINCULO_NAO_ENCONTRADO",
}
AUTO_INDICADORES_AGREGADOS_EXIGEM_DETALHE = {
    "IREM-INDPEND",
    "IREC-INDPEND",
}


def _auto_cnis_indicators_allow_preview(
    row: dict[str, Any],
    *,
    competence: str | None = None,
    category: str | None = None,
) -> bool:
    """Libera somente indicadores conhecidos que não bloqueiam a prévia.

    A severidade descreve a natureza do achado; o campo bloqueia_previa é
    quem decide a entrada na prévia. Indicadores agregadores sem o detalhe
    correspondente e códigos ainda não catalogados permanecem conservadores.
    """
    indicators = _indicator_tokens(row)
    interpreted = [
        (
            indicator,
            interpretar_indicador_cnis(
                indicator,
                competencia=competence,
                categoria=category,
            ),
        )
        for indicator in indicators
    ]
    has_specific_detail = any(
        metadata is not None
        and str(metadata.get("codigo_oficial") or "").upper()
        not in AUTO_INDICADORES_AGREGADOS_EXIGEM_DETALHE
        for _, metadata in interpreted
    )
    for _, metadata in interpreted:
        if metadata is None:
            return False
        official_code = str(metadata.get("codigo_oficial") or "").upper()
        if official_code in AUTO_INDICADORES_AGREGADOS_EXIGEM_DETALHE:
            if not has_specific_detail:
                return False
            continue
        if bool(metadata.get("bloqueia_previa", True)):
            return False
    return True


def _audit_finding_blocks_preview(finding: dict[str, Any]) -> bool:
    """Aplica o bloqueio por escopo; para indicadores, respeita o catálogo."""
    code = str(finding.get("codigo") or "").upper()
    if code == "POSSIVEL_REMUNERACAO_DUPLICADA":
        # Não some duas vezes um possível lançamento repetido na prévia.
        # O bloqueio é restrito à competência salarial, não ao vínculo.
        return True
    if code.startswith("INDICADOR_CNIS_"):
        indicator = str(finding.get("indicador") or "")
        metadata = interpretar_indicador_cnis(
            indicator,
            competencia=finding.get("competencia"),
        ) if indicator else None
        if metadata and str(metadata.get("codigo_oficial") or "").upper() in AUTO_INDICADORES_AGREGADOS_EXIGEM_DETALHE:
            return not bool(finding.get("indicador_agregador_com_detalhe", False))
        # Achado de indicador sem a flag explícita é tratado como bloqueante,
        # por segurança. Quando presente, a flag prevalece sobre a severidade.
        return bool(finding.get("bloqueia_previa", True))
    return str(finding.get("severidade") or "") in {
        "BLOQUEIA_PREVIA",
        "PENDENCIA_OFICIAL",
        "REVISAO_OBRIGATORIA",
    }


def _summarize_cnis_indicator_impact(
    findings: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """Expõe o efeito de cada indicador sem alargar o bloqueio ao CNIS inteiro."""
    result: list[dict[str, Any]] = []
    for finding in findings:
        if not str(finding.get("codigo") or "").upper().startswith("INDICADOR_CNIS_"):
            continue
        result.append({
            "indicador": finding.get("indicador"),
            "codigo": finding.get("codigo"),
            "titulo": finding.get("titulo"),
            "descricao": finding.get("descricao"),
            "classe_anexo_v": finding.get("classe_anexo_v"),
            "grupo_anexo_v": finding.get("grupo_anexo_v"),
            "pagina_anexo_v": finding.get("pagina_anexo_v"),
            "competencia": finding.get("competencia"),
            "vinculo_id": finding.get("vinculo_id"),
            "remuneracao_id": finding.get("remuneracao_id"),
            "bloqueia_previa": _audit_finding_blocks_preview(finding),
            "bloqueia_ajustes_ec103": bool(finding.get("bloqueia_ajustes_ec103", False)),
            "contexto_ambiguo": bool(finding.get("catalogo_contexto_ambiguo", False)),
            "ocorrencias_possiveis": finding.get("ocorrencias_catalogo_resumo") or "",
        })
    return result


def _centavos_inteiros_nao_negativos(value: Any) -> int | None:
    """Valida centavos sem truncar frações, booleanos ou valores não finitos."""
    if value is None or isinstance(value, bool):
        return None
    try:
        parsed = Decimal(str(value).strip())
    except (InvalidOperation, TypeError, ValueError):
        return None
    if (
        not parsed.is_finite()
        or parsed < 0
        or parsed != parsed.to_integral_value()
    ):
        return None
    return int(parsed)


def _centavos_inteiros_positivos(value: Any) -> int | None:
    """Valida base monetária oficial positiva em centavos sem truncamento."""
    parsed = _centavos_inteiros_nao_negativos(value)
    return parsed if parsed is not None and parsed > 0 else None


def _cnis_sequence(row: dict[str, Any]) -> int | None:
    """Obtém a sequência CNIS estruturada; usa o JSON histórico como fallback."""
    value = row.get("sequencia_cnis")
    if value is None:
        value = _json_observation(row).get("sequencia_cnis")
    if value is None or str(value).strip() == "":
        return None
    try:
        parsed = int(str(value).strip())
    except (TypeError, ValueError):
        return None
    return parsed if parsed > 0 else None


def _auto_cnis_record_allowed(
    row: dict[str, Any],
    *,
    link: bool = False,
    category: str | None = None,
) -> bool:
    """Verifica aptidão técnica para prévia automática, sem validar o direito."""
    payload = _json_observation(row)
    if not payload.get("documento_cnis_id"):
        return False
    confidence = str(
        row.get("confianca_extracao") or payload.get("confianca_extracao") or ""
    ).upper()
    if confidence not in {"ALTA", "MEDIA"}:
        return False

    if not _auto_cnis_indicators_allow_preview(
        row,
        competence=str(row.get("competencia") or "") or None,
        category=str(category or row.get("categoria") or "") or None,
    ):
        return False

    validation_codes = set(
        str(code) for code in payload.get("codigos_alerta_validacao", []) or []
    )
    if validation_codes & AUTO_BLOCK_CODES:
        return False

    if link:
        if str(row.get("categoria") or "COMUM").upper() not in CATEGORIAS_URBANAS_GERAIS:
            return False
        try:
            start = date.fromisoformat(str(row.get("data_inicio") or ""))
            end = date.fromisoformat(str(row["data_fim"])) if row.get("data_fim") else None
        except (TypeError, ValueError):
            return False
        if end and end < start:
            return False
    else:
        competence = str(row.get("competencia") or "")
        if not re.fullmatch(r"\d{4}-(0[1-9]|1[0-2])", competence):
            return False
        salary_cents = _centavos_inteiros_nao_negativos(row.get("valor_centavos"))
        if (
            bool(row.get("salario_contribuicao_ausente"))
            or salary_cents is None
            or salary_cents <= 0
        ):
            return False
    return True


def analisar_cliente(
    database: Database,
    client_id: int | None,
    data_referencia: str | None = None,
    *,
    modo_automatico: bool = False,
    incluir_base_projecao: bool = False,
    snapshot_cnis: dict[str, Any] | None = None,
    snapshot_segurado: dict[str, Any] | None = None,
) -> dict[str, Any]:
    # Estudos avulsos executam diretamente sobre a fotografia versionada.
    # Não é criado cliente temporário nem inserida identidade fictícia no banco.
    if client_id is None:
        if snapshot_cnis is None or snapshot_segurado is None:
            raise ValueError(
                "A execução sem cadastro exige fotografia explícita do segurado e do CNIS."
            )
        client: dict[str, Any] = {}
    else:
        client = database.get_client(int(client_id))
        if not client:
            raise LookupError("Cliente não encontrado.")
    if snapshot_segurado is not None:
        if not isinstance(snapshot_segurado, dict):
            raise TypeError("A fotografia do segurado deve ser um objeto.")
        allowed_profile_fields = {
            "data_nascimento", "sexo", "der", "dib", "pbc_marco", "pbc_data",
            "tipo_beneficio", "data_fato_gerador",
        }
        unknown_profile_fields = set(snapshot_segurado) - allowed_profile_fields
        if unknown_profile_fields:
            raise ValueError("A fotografia do segurado contém campos não permitidos.")
        frozen_profile = dict(client)
        for field in allowed_profile_fields:
            if field in snapshot_segurado:
                frozen_profile[field] = snapshot_segurado[field]
        if frozen_profile.get("data_nascimento"):
            date.fromisoformat(str(frozen_profile["data_nascimento"]))
        if frozen_profile.get("sexo") not in {"M", "F", "NAO_INFORMADO"}:
            raise ValueError("Sexo inválido na fotografia do segurado.")
        for field in ("der", "dib", "pbc_data", "data_fato_gerador"):
            if frozen_profile.get(field):
                date.fromisoformat(str(frozen_profile[field]))
        client = frozen_profile
    if not client.get("data_nascimento"):
        raise ValueError("Informe a data de nascimento na fotografia antes de executar a prévia.")
    if client["sexo"] not in {"M", "F"}:
        raise ValueError(
            "Informe o sexo como M ou F na fotografia antes de avaliar regras que dependem desse dado."
        )

    referencia = data_referencia or client.get("der") or date.today().isoformat()
    date.fromisoformat(referencia)
    warnings: list[str] = []
    if not client.get("der") and not data_referencia:
        warnings.append(
            f"DER não cadastrada. A prévia foi calculada até {referencia}, data atual do computador; isso não equivale a uma DER protocolada."
        )
    pbc_marco, pbc_data_evento, pbc_fim, pbc_marco_confirmado, pbc_warnings = (
        _resolver_marco_pbc(client, referencia)
    )
    warnings.extend(pbc_warnings)

    # Para direito adquirido em aposentadoria programável, o corte do PBC usa
    # a data de aquisição, mas a DIB permanece na DER (IN 128/2022, art. 222, § 2º).
    if pbc_marco.startswith("DIREITO_ADQUIRIDO_"):
        # O art. 222, § 2º, mantém a DIB na DER para aposentadorias programáveis
        # com direito adquirido, ainda que o corte do PBC seja anterior.
        data_inicio_beneficio = client.get("der") or referencia
    else:
        # A data de simulação é apenas o marco da prévia. Se a DER estiver
        # cadastrada e a DIB ainda não, usar a DER como referência provisória,
        # sem confundir a data de simulação com a data de início do benefício.
        data_inicio_beneficio = client.get("dib") or client.get("der") or referencia
    mes_referencia_fatores = date.fromisoformat(data_inicio_beneficio).strftime("%Y-%m")
    # Uma única média compartilhada não pode misturar marcos próprios de
    # aposentadorias programáveis e de benefícios por incapacidade/acidente.
    # Até haver cálculo separado por hipótese, só a prévia DER geral habilita a média.
    pbc_media_habilitada = pbc_marco_confirmado and pbc_marco == "DER"
    if (
        pbc_media_habilitada
        and client.get("der")
        and client.get("dib")
        and date.fromisoformat(client["der"]).strftime("%Y-%m")
        != date.fromisoformat(client["dib"]).strftime("%Y-%m")
    ):
        pbc_media_habilitada = False
        warnings.append(
            "A DER e a DIB estão em meses diferentes, mas o marco selecionado para o PBC é a DER. "
            "Como os fatores MPS são mensais, a média corrigida fica bloqueada até conferir as datas "
            "e confirmar se o benefício exige outro marco legal, como DII, DAT ou acidente."
        )
    if pbc_marco_confirmado and pbc_marco != "DER":
        warnings.append(
            "O marco alternativo do PBC foi registrado, mas a média corrigida fica bloqueada: "
            "esta versão ainda não calcula médias separadas para cada hipótese de direito adquirido, "
            "incapacidade ou acidente."
        )
    if not client.get("dib") and not pbc_marco.startswith("DIREITO_ADQUIRIDO_"):
        if client.get("der"):
            provisional_reference = "mês da DER cadastrada"
        else:
            provisional_reference = "mês da data de referência da prévia, sem DER cadastrada"
        warnings.append(
            f"DIB não cadastrada: foi usado provisoriamente o {provisional_reference} "
            "para localizar os fatores MPS. Confirme a DIB antes de interpretar a média corrigida."
        )
    elif client.get("dib") and date.fromisoformat(client["dib"]).strftime("%Y-%m") != mes_referencia_fatores:
        warnings.append(
            "A DIB cadastrada não coincide com o mês de referência legal usado para buscar os fatores. "
            "Confira a data do início do benefício e a hipótese de direito adquirido."
        )

    cenario_metadata = None
    if snapshot_cnis is not None:
        if not isinstance(snapshot_cnis, dict):
            raise TypeError("O snapshot hipotético do CNIS deve ser um dicionário.")
        expected_client_id = int(client_id) if client_id is not None else None
        snapshot_client_id = snapshot_cnis.get("cliente_id")
        if expected_client_id is None:
            if snapshot_client_id not in (None, ""):
                raise ValueError("O snapshot de estudo avulso não pode conter identificador de cliente.")
        elif int(snapshot_client_id or 0) != expected_client_id:
            raise ValueError("O snapshot hipotético pertence a outro cliente.")
        if not isinstance(snapshot_cnis.get("vinculos"), list) or not isinstance(snapshot_cnis.get("remuneracoes"), list):
            raise ValueError("O snapshot hipotético precisa conter listas de vínculos e remunerações.")
        all_links = [dict(item) for item in snapshot_cnis["vinculos"]]
        all_salaries = [dict(item) for item in snapshot_cnis["remuneracoes"]]
        for item in all_links + all_salaries:
            record_client_id = item.get("cliente_id")
            if expected_client_id is None:
                if record_client_id not in (None, ""):
                    raise ValueError("O snapshot avulso contém registro associado a um cliente.")
            elif int(record_client_id or 0) != expected_client_id:
                raise ValueError("O snapshot contém registro associado a outro cliente.")
        cenario_metadata = snapshot_cnis.get("cenario")
        if snapshot_cnis.get("origem_extracao") == "CNIS_PREVIA_SEM_CADASTRO":
            warnings.append(
                "PRÉVIA DO CNIS SEM CADASTRO: o cálculo usa exclusivamente os vínculos e "
                "as competências estruturadas a partir do PDF CNIS, mais os dados pessoais "
                "mínimos informados na tela. Nenhum cliente fictício foi criado no banco do escritório."
            )
        elif isinstance(cenario_metadata, dict) and cenario_metadata.get("origem") == "ESTUDO_INDEPENDENTE":
            warnings.append(
                "ESTUDO INDEPENDENTE: esta prévia utiliza a fotografia congelada de perfil, "
                "vínculos, remunerações e documentos. O cadastro, quando existente, e o CNIS "
                "original não foram alterados; nenhum cadastro fictício foi criado."
            )
            warnings.append(
                "BASES DE REFERÊNCIA: salário mínimo, teto RGPS, fatores MPS e regras locais "
                "são consultados na base do aplicativo no momento da execução. Esses conjuntos "
                "não fazem parte do hash da fotografia pessoal e devem ser identificados no "
                "relatório para reprodutibilidade integral."
            )
        elif isinstance(cenario_metadata, dict):
            warnings.append(
                "CENÁRIO HIPOTÉTICO DO ADVOGADO: esta prévia utiliza uma cópia independente "
                "com hipóteses registradas. O CNIS original e as tabelas de clientes não foram alterados."
            )
        else:
            warnings.append(
                "FOTOGRAFIA INDEPENDENTE: esta prévia usa dados congelados fora do cadastro de clientes."
            )

    with database.connection() as conn:
        if snapshot_cnis is None:
            all_links = [dict(r) for r in conn.execute(
                "SELECT * FROM vinculos WHERE cliente_id=? ORDER BY data_inicio, id", (client_id,)
            ).fetchall()]
            all_salaries = [dict(r) for r in conn.execute(
                "SELECT * FROM remuneracoes WHERE cliente_id=? ORDER BY competencia, id", (client_id,)
            ).fetchall()]
        if snapshot_cnis is not None and "documentos_atividade_especial" in snapshot_cnis:
            special_document_rows = [
                dict(item) for item in snapshot_cnis["documentos_atividade_especial"]
            ]
            allowed_link_ids = {int(item["id"]) for item in all_links if item.get("id") is not None}
            for document in special_document_rows:
                link_id = document.get("link_id") or document.get("vinculo_id")
                if link_id is None or int(link_id) not in allowed_link_ids:
                    raise ValueError(
                        "A fotografia contém documento técnico sem vínculo correspondente."
                    )
                document["link_id"] = int(link_id)
        elif client_id is not None:
            special_document_rows = [dict(r) for r in conn.execute(
                """SELECT d.*, v.id AS link_id
                   FROM documentos_atividade_especial d
                   JOIN vinculos v ON v.id=d.vinculo_id
                   WHERE v.cliente_id=?
                   ORDER BY v.data_inicio, v.id, d.periodo_inicio, d.id""",
                (int(client_id),),
            ).fetchall()]
        else:
            special_document_rows = []
        minimum_rows = conn.execute("SELECT competencia, valor_centavos FROM salario_minimo").fetchall()
        ceiling_rows = conn.execute("SELECT competencia, valor_centavos FROM teto_rgps").fetchall()
        correction_rows = conn.execute(
            "SELECT competencia, fator_correcao FROM fatores_correcao_salarios WHERE data_referencia=?",
            (mes_referencia_fatores,),
        ).fetchall()

    correction_factors = {
        r["competencia"]: Decimal(str(r["fator_correcao"])) for r in correction_rows
    }
    minimums_for_audit: dict[str, int] = {}
    invalid_minimum_competencies: list[str] = []
    for row in minimum_rows:
        competence = str(row["competencia"])
        amount = _centavos_inteiros_positivos(row["valor_centavos"])
        if amount is None:
            invalid_minimum_competencies.append(competence)
        else:
            minimums_for_audit[competence] = amount

    ceilings_for_audit: dict[str, int] = {}
    invalid_ceiling_competencies: list[str] = []
    for row in ceiling_rows:
        competence = str(row["competencia"])
        amount = _centavos_inteiros_positivos(row["valor_centavos"])
        if amount is None:
            invalid_ceiling_competencies.append(competence)
        else:
            ceilings_for_audit[competence] = amount

    if invalid_minimum_competencies:
        examples = ", ".join(sorted(invalid_minimum_competencies)[:8])
        warnings.append(
            f"A tabela local de salário mínimo contém {len(invalid_minimum_competencies)} "
            f"valor(es) inválido(s) em centavos; essas competências foram removidas da base utilizável. "
            f"Exemplos: {examples}."
        )
    if invalid_ceiling_competencies:
        examples = ", ".join(sorted(invalid_ceiling_competencies)[:8])
        warnings.append(
            f"A tabela local de teto RGPS contém {len(invalid_ceiling_competencies)} "
            f"valor(es) inválido(s) em centavos; essas competências foram removidas da base utilizável. "
            f"Exemplos: {examples}."
        )

    cnis_audit = auditar_registros_cnis(
        all_links, all_salaries,
        salario_minimo=minimums_for_audit,
        teto_rgps=ceilings_for_audit,
    )
    atividade_especial_documental = analisar_cobertura_documental_atividade_especial(
        all_links,
        special_document_rows,
        referencia,
    )
    if atividade_especial_documental:
        total_special_candidate_days = sum(
            int(item["dias_potencialmente_cobertos_por_documentos"])
            for item in atividade_especial_documental
        )
        warnings.append(
            "Atividade especial — cobertura documental preliminar: "
            f"{len(atividade_especial_documental)} vínculo(s) analisado(s), "
            f"{total_special_candidate_days} dia(s) potencialmente abrangido(s) por documentos com "
            "metadados conferidos. Nenhum desses dias foi somado ao tempo comum ou especial."
        )
    links_by_id_for_preview = {
        int(item["id"]): item
        for item in all_links
        if item.get("id") is not None
    }
    audit_blocked_link_ids: set[int] = set()
    audit_blocked_salary_ids: set[int] = set()
    invalid_salary_amount_ids: set[int] = set()
    audit_blocked_sequences: set[int] = set()
    audit_blocked_salary_competences: set[tuple[int, str]] = set()
    audit_blocked_salary_sequence_competences: set[tuple[int, str]] = set()
    for finding in cnis_audit:
        if (
            finding.get("codigo") == "REMUNERACAO_VALOR_INVALIDO"
            and finding.get("remuneracao_id") is not None
        ):
            invalid_salary_amount_ids.add(int(finding["remuneracao_id"]))
        if not _audit_finding_blocks_preview(finding):
            continue
        finding_code = str(finding.get("codigo") or "")
        if finding_code in {
            "POSSIVEL_REMUNERACAO_DUPLICADA",
            "SALARIOS_CONFLITANTES_NA_COMPETENCIA",
        }:
            competence = str(finding.get("competencia") or "")
            if competence and finding.get("vinculo_id") is not None:
                audit_blocked_salary_competences.add(
                    (int(finding["vinculo_id"]), competence)
                )
            elif competence and finding.get("sequencia_cnis") is not None:
                audit_blocked_salary_sequence_competences.add(
                    (int(finding["sequencia_cnis"]), competence)
                )
            continue
        if finding.get("remuneracao_id") is not None:
            audit_blocked_salary_ids.add(int(finding["remuneracao_id"]))
        elif finding.get("vinculo_id") is not None:
            audit_blocked_link_ids.add(int(finding["vinculo_id"]))
        if finding.get("codigo") == "SEQUENCIA_CNIS_REPETIDA" and finding.get("sequencia_cnis") is not None:
            try:
                audit_blocked_sequences.add(int(finding["sequencia_cnis"]))
            except (TypeError, ValueError):
                pass
    indicadores_cnis_impacto = _summarize_cnis_indicator_impact(cnis_audit)
    if indicadores_cnis_impacto:
        bloqueios_previa_indicadores = sum(
            1 for item in indicadores_cnis_impacto if item["bloqueia_previa"]
        )
        bloqueios_ajuste_ec103 = sum(
            1 for item in indicadores_cnis_impacto if item["bloqueia_ajustes_ec103"]
        )
        warnings.append(
            "Impacto dos indicadores CNIS nesta prévia: "
            f"{len(indicadores_cnis_impacto)} achado(s), "
            f"{bloqueios_previa_indicadores} bloqueio(s) aplicado(s) somente ao registro correspondente, "
            f"{len(indicadores_cnis_impacto) - bloqueios_previa_indicadores} achado(s) mantido(s) como conferência "
            f"e {bloqueios_ajuste_ec103} restrição(ões) a operações de ajuste EC 103."
        )

    first_dates: list[str] = []
    confirmed_first_dates: list[str] = []
    audit_blocked_first_dates: list[str] = []
    selected_link_ids: set[int] = set()
    periods: list[Periodo] = []
    excluded_links = 0
    pending_links = 0
    skipped_special = 0
    special_conversion_selected = 0
    special_conversion_unconfirmed = 0
    special_conversion_missing_grade = 0
    invalid_periods = 0
    automatic_link_ids: set[int] = set()
    automatic_links_blocked = 0
    for row in all_links:
        row_id = int(row.get("id") or 0)
        row_sequence = _cnis_sequence(row)
        audit_blocked = modo_automatico and (
            row_id in audit_blocked_link_ids
            or (row_sequence is not None and row_sequence in audit_blocked_sequences)
        )
        if audit_blocked:
            if _json_observation(row).get("documento_cnis_id"):
                automatic_links_blocked += 1
            # Um vínculo bloqueado por auditoria continua sendo uma pista de
            # histórico anterior. Não pode desaparecer e fazer um vínculo
            # posterior parecer a primeira filiação confirmada.
            blocked_start = row.get("data_inicio")
            if blocked_start and str(row.get("categoria") or "").upper() != "BENEFICIO":
                try:
                    normalized_blocked_start = date.fromisoformat(str(blocked_start)).isoformat()
                except (TypeError, ValueError):
                    pass
                else:
                    first_dates.append(normalized_blocked_start)
                    audit_blocked_first_dates.append(normalized_blocked_start)
            continue
        is_imported_pending = (
            modo_automatico
            and str(row.get("status_revisao") or "") != "REVISADO"
            and not bool(row.get("incluir_calculo"))
            and _auto_cnis_record_allowed(row, link=True)
        )
        if is_imported_pending:
            automatic_link_ids.add(int(row["id"]))
        elif (
            modo_automatico
            and str(row.get("status_revisao") or "") != "REVISADO"
            and not bool(row.get("incluir_calculo"))
            and _json_observation(row).get("documento_cnis_id")
        ):
            automatic_links_blocked += 1

        start = row.get("data_inicio")
        if start and row.get("categoria") != "BENEFICIO":
            try:
                date.fromisoformat(start)
                first_dates.append(start)
                if row.get("status_revisao") == "REVISADO":
                    confirmed_first_dates.append(start)
            except ValueError:
                pass
        is_auto_link = int(row.get("id") or 0) in automatic_link_ids
        if not row.get("incluir_calculo") and not is_auto_link:
            excluded_links += 1
            continue
        if row.get("status_revisao") != "REVISADO" and not is_auto_link:
            pending_links += 1
            continue
        category = (row.get("categoria") or "COMUM").upper()
        if category not in CATEGORIAS_TEMPO_CONTRIBUICAO:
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

        special_grade = row.get("especial_grau")
        try:
            special_grade = int(special_grade) if special_grade not in (None, "") else None
        except (TypeError, ValueError):
            special_grade = None
        conversion_confirmed = (
            category == "ESPECIAL"
            and bool(row.get("especial_conversao_confirmada"))
            and special_grade in {15, 20, 25}
        )
        if category == "ESPECIAL":
            if conversion_confirmed:
                special_conversion_selected += 1
            else:
                special_conversion_unconfirmed += 1
                if bool(row.get("especial_conversao_confirmada")) and special_grade not in {15, 20, 25}:
                    special_conversion_missing_grade += 1

        selected_link_ids.add(int(row["id"]))
        periods.append(Periodo(
            start,
            end,
            category,
            special_grade,
            True,
            row.get("observacoes") or "",
            conversion_confirmed,
        ))

    if invalid_periods:
        warnings.append(f"{invalid_periods} vínculo(s) selecionado(s) têm datas inválidas e foram ignorados nesta prévia.")
    if skipped_special:
        warnings.append(
            f"{skipped_special} vínculo(s) rurais, benefícios, PcD, magistério ou outras categorias sem módulo próprio não entraram na contagem urbana geral."
        )
    if special_conversion_selected:
        warnings.append(
            f"{special_conversion_selected} vínculo(s) especiais tiveram conversão selecionada manualmente na simulação. "
            "Foram aplicados os fatores de 15, 20 ou 25 anos, conforme sexo e grau informado, somente até 13/11/2019, inclusive. "
            "Isso não representa reconhecimento administrativo/judicial da especialidade e não acrescenta carência."
        )
    if special_conversion_unconfirmed:
        warnings.append(
            f"{special_conversion_unconfirmed} vínculo(s) especiais incluídos na contagem apenas de data a data, sem multiplicador, "
            "porque a conversão não foi confirmada expressamente na revisão."
        )
    if special_conversion_missing_grade:
        warnings.append(
            f"{special_conversion_missing_grade} vínculo(s) tinham a opção de conversão marcada, mas sem grau especial válido (15, 20 ou 25); "
            "foram mantidos somente na contagem simples. Informe o grau após conferir a documentação."
        )
    if excluded_links:
        warnings.append(f"{excluded_links} vínculo(s) marcados E ficaram fora da contagem de tempo desta prévia.")
    if pending_links:
        warnings.append(f"{pending_links} vínculo(s) marcados C, mas ainda pendentes de revisão documental, foram mantidos fora da contagem.")
    if modo_automatico:
        warnings.insert(0, (
            "PRÉVIA AUTOMÁTICA PRELIMINAR: dados CNIS importados com confiança ALTA/MÉDIA "
            "e sem bloqueios conhecidos foram usados em memória, sem alterar o status de revisão. "
            "O resultado não é definitivo e pode mudar após conferência."
        ))
        warnings.append(
            f"Vínculos CNIS usados automaticamente nesta prévia: {len(automatic_link_ids)}; "
            f"vínculos importados bloqueados por baixa confiança, indicador ou inconsistência: {automatic_links_blocked}."
        )

    first_affiliation = min(first_dates) if first_dates else None
    earliest_confirmed_link = (
        min(confirmed_first_dates) if confirmed_first_dates else None
    )
    salary_competencies_before_first_link = sorted({
        str(row["competencia"])
        for row in all_salaries
        if (
            first_affiliation
            and row.get("competencia")
            and not row.get("descartar")
            and str(row["competencia"]) < first_affiliation[:7]
        )
    })
    # Competência salarial, mesmo revisada, não comprova a data da primeira
    # filiação. Competências anteriores ao primeiro vínculo são indícios de
    # histórico anterior ainda não reconciliado e também bloqueiam a confirmação.
    blocked_earlier_first_affiliation = bool(
        earliest_confirmed_link
        and any(item < earliest_confirmed_link for item in audit_blocked_first_dates)
    )
    if (
        first_affiliation
        and earliest_confirmed_link
        and earliest_confirmed_link == first_affiliation
        and not salary_competencies_before_first_link
        and not blocked_earlier_first_affiliation
    ):
        confirmed_first_affiliation = earliest_confirmed_link
    else:
        confirmed_first_affiliation = None

    has_reviewed_salary_months = any(
        r.get("status_validacao") == "REVISADO"
        and not r.get("descartar")
        and not r.get("salario_contribuicao_ausente")
        and r.get("competencia")
        for r in all_salaries
    )
    if blocked_earlier_first_affiliation:
        blocked_examples = ", ".join(sorted(set(audit_blocked_first_dates))[:6])
        warnings.append(
            "Há vínculo CNIS mais antigo com data inicial "
            + blocked_examples
            + " bloqueado por baixa confiança, indicador ou inconsistência. "
            "Esse registro impede confirmar automaticamente a primeira filiação até revisão documental."
        )
    if first_affiliation:
        warnings.append(f"Primeira filiação extraída dos registros: {first_affiliation}. Confira se o CNIS/documentos anteriores estão completos.")
        if not confirmed_first_affiliation:
            warnings.append(
                "Primeira filiação não confirmada: há vínculo mais antigo não revisado, "
                "competência remuneratória/contributiva anterior ao primeiro vínculo ou "
                "não existe vínculo revisado que confirme a primeira data. Salários ou "
                "competências isoladas, mesmo revisados, não comprovam a primeira filiação. "
                "Para regras que dependem desse marco, o motor mantém a hipótese conservadora."
            )
        else:
            warnings.append(
                f"Primeira filiação confirmada por vínculo revisado: {confirmed_first_affiliation}. "
                "Confira se CNIS e documentos anteriores estão completos."
            )
        if salary_competencies_before_first_link:
            examples = ", ".join(salary_competencies_before_first_link[:6])
            suffix = "…" if len(salary_competencies_before_first_link) > 6 else "."
            warnings.append(
                f"{len(salary_competencies_before_first_link)} competência(s) remuneratória(s) "
                f"ou contributiva(s) antecedem o primeiro vínculo registrado ({examples}{suffix}) "
                "e precisam ser reconciliadas antes de confirmar a primeira filiação."
            )
    else:
        warnings.append(
            "Não foi possível identificar automaticamente a primeira filiação por vínculo. "
            "Revise os períodos do CNIS e documentos anteriores."
        )
        if has_reviewed_salary_months:
            warnings.append(
                "Há remunerações revisadas, mas uma competência salarial isolada não "
                "comprova a data da primeira filiação ao RGPS."
            )

    salaries: list[Salario] = []
    pending_salaries = 0
    excluded_salaries = 0
    missing_salary_values = 0
    invalid_salary_values = 0
    automatic_salaries_included = 0
    automatic_salaries_blocked = 0
    salaries_outside_link_period = 0
    for row in all_salaries:
        row_salary_id = int(row.get("id") or 0)
        salary_missing_flag = bool(row.get("salario_contribuicao_ausente"))
        raw_salary_amount = row.get("valor_centavos")
        if raw_salary_amount is None and salary_missing_flag:
            salary_amount_cents = 0
        else:
            salary_amount_cents = _centavos_inteiros_nao_negativos(raw_salary_amount)
        if row_salary_id in invalid_salary_amount_ids or salary_amount_cents is None:
            if row.get("descartar"):
                excluded_salaries += 1
                continue
            invalid_salary_values += 1
            if modo_automatico and _json_observation(row).get("documento_cnis_id"):
                automatic_salaries_blocked += 1
            continue

        salary_link_id = int(row["vinculo_id"]) if row.get("vinculo_id") is not None else None
        salary_sequence = _cnis_sequence(row)
        salary_competence = str(row.get("competencia") or "")
        audit_blocked = modo_automatico and (
            int(row.get("id") or 0) in audit_blocked_salary_ids
            or (salary_link_id is not None and salary_link_id in audit_blocked_link_ids)
            or (salary_sequence is not None and salary_sequence in audit_blocked_sequences)
            or (
                salary_link_id is not None
                and (salary_link_id, salary_competence) in audit_blocked_salary_competences
            )
            or (
                salary_sequence is not None
                and (salary_sequence, salary_competence)
                in audit_blocked_salary_sequence_competences
            )
        )
        if audit_blocked:
            if not row.get("descartar") and _json_observation(row).get("documento_cnis_id"):
                automatic_salaries_blocked += 1
            continue
        is_auto_salary = (
            modo_automatico
            and row.get("status_validacao") != "REVISADO"
            and not row.get("descartar")
            and row.get("vinculo_id") is not None
            and _auto_cnis_record_allowed(
                row,
                link=False,
                category=(
                    links_by_id_for_preview.get(int(row["vinculo_id"])) or {}
                ).get("categoria"),
            )
            and (
                int(row.get("vinculo_id")) in selected_link_ids
                or int(row.get("vinculo_id")) in automatic_link_ids
            )
        )
        if (
            modo_automatico
            and row.get("status_validacao") != "REVISADO"
            and not row.get("descartar")
            and _json_observation(row).get("documento_cnis_id")
            and not is_auto_salary
        ):
            automatic_salaries_blocked += 1
        if row.get("descartar"):
            excluded_salaries += 1
            continue
        link_id = row.get("vinculo_id")
        if link_id is not None and int(link_id) not in selected_link_ids and int(link_id) not in automatic_link_ids:
            continue
        if link_id is not None:
            linked_period = links_by_id_for_preview.get(int(link_id)) or {}
            try:
                salary_month_start = date.fromisoformat(salary_competence + "-01")
                next_month = (
                    date(salary_month_start.year + 1, 1, 1)
                    if salary_month_start.month == 12
                    else date(salary_month_start.year, salary_month_start.month + 1, 1)
                )
                salary_month_end = next_month - timedelta(days=1)
                link_start = date.fromisoformat(str(linked_period.get("data_inicio") or ""))
                link_end = (
                    date.fromisoformat(str(linked_period.get("data_fim")))
                    if linked_period.get("data_fim") else None
                )
            except (TypeError, ValueError):
                salary_month_start = None
                salary_month_end = None
                link_start = None
                link_end = None
            if (
                salary_month_start is None
                or link_start is None
                or salary_month_end < link_start
                or (link_end is not None and salary_month_start > link_end)
            ):
                salaries_outside_link_period += 1
                if (
                    modo_automatico
                    and _json_observation(row).get("documento_cnis_id")
                    and (is_auto_salary or row.get("status_validacao") == "REVISADO")
                ):
                    automatic_salaries_blocked += 1
                continue

        # Conta a ausência mesmo quando o registro ainda está pendente de revisão.
        # A marcação REVISADO, por si só, nunca transforma salário ausente em zero válido.
        salary_missing = salary_missing_flag or salary_amount_cents <= 0
        if salary_missing:
            missing_salary_values += 1
        if row.get("status_validacao") != "REVISADO" and not is_auto_salary:
            pending_salaries += 1
            continue
        if salary_missing:
            continue

        linked_salary = (
            links_by_id_for_preview.get(int(salary_link_id))
            if salary_link_id is not None else None
        ) or {}
        salary_category = (
            row.get("categoria_contribuicao")
            or linked_salary.get("tipo_filiado")
            or "NAO_IDENTIFICADA"
        )
        salaries.append(Salario(
            competencia=row["competencia"],
            valor_centavos=salary_amount_cents,
            indice_correcao=correction_factors.get(row["competencia"]),
            descartar=False,
            valido=True,
            observacao=row.get("observacoes") or "",
            tipo_filiado=str(salary_category),
            inicio_vinculo=linked_salary.get("data_inicio"),
            carencia_confirmada=bool(row.get("carencia_confirmada")),
        ))
        if is_auto_salary:
            automatic_salaries_included += 1

    if salaries_outside_link_period:
        warnings.append(
            f"{salaries_outside_link_period} remuneração(ões) têm competência fora do período do vínculo associado "
            "e foram bloqueadas até conferência/reassociação."
        )
    if pending_salaries:
        warnings.append(f"{pending_salaries} competência(s) não revisada(s) foram excluídas da prévia de carência e salário.")
    if excluded_salaries:
        warnings.append(f"{excluded_salaries} competência(s) marcadas E foram excluídas da prévia.")
    if missing_salary_values:
        warnings.append(f"{missing_salary_values} competência(s) sem salário de contribuição identificado não foram usadas na carência ou média.")
    if invalid_salary_values:
        warnings.append(
            f"{invalid_salary_values} remuneração(ões) com valor inválido em centavos foram preservadas, "
            "mas bloqueadas para impedir truncamento e alteração silenciosa do cálculo."
        )
    if not salaries:
        warnings.append("Nenhuma remuneração revisada e com salário de contribuição identificado está disponível para a prévia de carência.")
    if modo_automatico:
        warnings.append(
            f"Remunerações CNIS usadas automaticamente nesta prévia: {automatic_salaries_included}; "
            f"remunerações importadas bloqueadas ou sem salário legível: {automatic_salaries_blocked}."
        )

    pbc_competencies = sorted({
        item.competencia for item in salaries
        if "1994-07" <= item.competencia <= pbc_fim[:7]
    })
    missing_correction_factors = [
        comp for comp in pbc_competencies if comp not in correction_factors
    ]
    if missing_correction_factors:
        warnings.append(
            f"Faltam fatores oficiais de atualização para {len(missing_correction_factors)} competência(s) do PBC, "
            f"na tabela da DIB de referência {mes_referencia_fatores}. Exemplos: "
            + ", ".join(missing_correction_factors[:8])
            + ("…" if len(missing_correction_factors) > 8 else ".")
        )
    elif pbc_competencies:
        warnings.append(
            f"Há fatores de atualização cadastrados para todas as {len(pbc_competencies)} competências do PBC na referência da DIB {mes_referencia_fatores}; "
            "isso ainda não libera RMI, que depende de tetos, ajustes pós-2019 e homologação do cálculo."
        )

    minimums = dict(minimums_for_audit)
    ceilings = dict(ceilings_for_audit)
    piso_beneficio = minimums.get(mes_referencia_fatores)
    teto_beneficio = ceilings.get(mes_referencia_fatores)
    if piso_beneficio is None:
        warnings.append(
            f"Não há salário mínimo oficial cadastrado para o mês de referência da DIB {mes_referencia_fatores}; a RMI ficará bloqueada."
        )
    if teto_beneficio is None:
        warnings.append(
            f"Não há teto RGPS oficial cadastrado para o mês de referência da DIB {mes_referencia_fatores}; a RMI ficará bloqueada."
        )
    segurado = Segurado(client["data_nascimento"], client["sexo"], confirmed_first_affiliation)
    age = idade_em(client["data_nascimento"], referencia)
    tempo_comum = analisar_tempo_contribuicao(
        periods, salaries, minimums, referencia,
        converter_especial=False, sexo=client["sexo"],
    )
    tempo_com_conversao = analisar_tempo_contribuicao(
        periods, salaries, minimums, referencia,
        converter_especial=True, sexo=client["sexo"],
    )
    days_without_special_conversion = int(tempo_comum["dias"])
    days = int(tempo_com_conversao["dias"])
    days_added_by_special_conversion = days - days_without_special_conversion
    sobreposicoes_especial_graus_pendentes = list(
        tempo_com_conversao.get("sobreposicoes_especial_graus_pendentes") or []
    )
    if sobreposicoes_especial_graus_pendentes:
        warnings.append(
            f"{len(sobreposicoes_especial_graus_pendentes)} trecho(s) com graus especiais diferentes "
            "se sobrepõem. O(s) dia(s) concomitante(s) foi/foram contado(s) uma única vez, sem fator "
            "automático de conversão, até revisão profissional."
        )
    tempo_competencias_pendentes = list(
        tempo_com_conversao["competencias_pendentes_pos_reforma"]
    )
    tempo_has_pending = bool(tempo_competencias_pendentes)
    if tempo_has_pending:
        exemplos_tempo = ", ".join(
            item["competencia"] for item in tempo_competencias_pendentes[:8]
        )
        warnings.append(
            f"{len(tempo_competencias_pendentes)} competência(s) pós-EC103 não foram contadas como tempo "
            f"porque faltou comprovação de remuneração igual ao mínimo ({exemplos_tempo}). "
            "Analise complementação, agrupamento ou utilização de excedente; não há ajuste automático."
        )
    carencia_analysis = analisar_carencia_meses(salaries, minimums, referencia)
    months = int(carencia_analysis["meses"])
    carencia_category_pending = list(carencia_analysis["competencias_pendentes"])
    if carencia_category_pending:
        examples = ", ".join(
            str(item["competencia"]) for item in carencia_category_pending[:8]
        )
        warnings.append(
            f"{len(carencia_category_pending)} competência(s) não foram contadas na carência "
            f"por categoria, mínimo ou tempestividade ainda não confirmados ({examples}). "
            "A remuneração revisada permanece disponível para a média, sem ser presumida como carência."
        )
    included_link_ids_for_carency = selected_link_ids | automatic_link_ids
    carencia_gap_findings = [
        dict(finding)
        for finding in cnis_audit
        if finding.get("codigo") == "LACUNA_COMPETENCIAS_REMUNERACAO"
        and finding.get("vinculo_id") is not None
        and int(finding["vinculo_id"]) in included_link_ids_for_carency
    ]
    if carencia_gap_findings:
        warnings.append(
            f"{len(carencia_gap_findings)} lacuna(s) de remuneração foram identificadas "
            "entre competências com salário no(s) vínculo(s) incluído(s). "
            "As competências sem lançamento não foram contadas nem presumidas como ausência definitiva; "
            "confira CNIS, afastamentos e documentos."
        )
    salary_link_ids = {
        int(row["vinculo_id"])
        for row in all_salaries
        if row.get("vinculo_id") is not None
    }
    carencia_vinculos_sem_remuneracoes = []
    for link_id in sorted(included_link_ids_for_carency):
        if link_id in salary_link_ids:
            continue
        linked = links_by_id_for_preview.get(link_id) or {}
        try:
            link_start = date.fromisoformat(str(linked.get("data_inicio") or ""))
            link_end = (
                date.fromisoformat(str(linked.get("data_fim")))
                if linked.get("data_fim") else None
            )
        except (TypeError, ValueError):
            continue
        if link_start > date.fromisoformat(referencia):
            continue
        if link_end is not None and link_end < link_start:
            continue
        carencia_vinculos_sem_remuneracoes.append({
            "vinculo_id": link_id,
            "data_inicio": link_start.isoformat(),
            "data_fim": link_end.isoformat() if link_end else None,
            "tipo_filiado": linked.get("tipo_filiado"),
            "categoria": linked.get("categoria"),
        })
    if carencia_vinculos_sem_remuneracoes:
        warnings.append(
            f"{len(carencia_vinculos_sem_remuneracoes)} vínculo(s) selecionado(s) e revisado(s) "
            "não possuem lançamentos de remuneração associados. Nenhuma competência foi presumida; "
            "a carência permanece pendente de conferência do CNIS, CTPS, holerites ou outros documentos."
        )
    tempo_documentos_tem_pendencias = bool(
        pending_links or automatic_links_blocked or invalid_periods
        or pending_salaries or automatic_salaries_blocked
        or salaries_outside_link_period
    )
    if tempo_documentos_tem_pendencias:
        warnings.append(
            "Tempo de contribuição pendente de revisão: há vínculo(s) selecionado(s) "
            "ainda não revisados, bloqueados ou com datas inválidas. Não entraram no "
            "tempo confirmado; não conclua pela negativa até revisar esses períodos."
        )
    carencia_has_pending = bool(
        pending_links or invalid_periods or pending_salaries
        or automatic_salaries_blocked or automatic_links_blocked
        or missing_salary_values or invalid_salary_values or salaries_outside_link_period
        or carencia_category_pending or carencia_gap_findings
        or carencia_vinculos_sem_remuneracoes or tempo_has_pending
    )
    special_periods: list[PeriodoEspecial] = []
    invalid_special_periods = 0
    for special_row in all_links:
        if str(special_row.get("categoria") or "").strip().upper() != "ESPECIAL":
            continue
        try:
            special_start = date.fromisoformat(str(special_row.get("data_inicio") or ""))
            special_end = (
                date.fromisoformat(str(special_row.get("data_fim")))
                if special_row.get("data_fim") else None
            )
            special_grade = int(special_row.get("especial_grau") or 0)
            if special_grade not in {15, 20, 25} or (special_end and special_end < special_start):
                raise ValueError("Grau ou datas inválidos.")
        except (TypeError, ValueError):
            invalid_special_periods += 1
            continue
        special_id = int(special_row.get("id") or 0)
        special_sequence = _cnis_sequence(special_row)
        selected_for_special_review = (
            bool(special_row.get("incluir_calculo")) or special_id in automatic_link_ids
        )
        if not selected_for_special_review:
            continue
        recognition_confirmed = (
            bool(special_row.get("especial_reconhecimento_confirmado"))
            and str(special_row.get("status_revisao") or "") == "REVISADO"
            and bool(special_row.get("incluir_calculo"))
            and special_id not in audit_blocked_link_ids
            and special_id not in automatic_link_ids
            and not (
                special_sequence is not None
                and special_sequence in audit_blocked_sequences
            )
        )
        special_periods.append(PeriodoEspecial(
            special_start.isoformat(),
            special_end.isoformat() if special_end else None,
            special_grade,
            recognition_confirmed,
            str(special_row.get("empregador") or ""),
        ))
    if invalid_special_periods:
        warnings.append(
            f"{invalid_special_periods} vínculo(s) especiais têm grau ou datas inválidos e ficaram fora do motor autônomo de aposentadoria especial."
        )
    special_carency_cutoff = min(
        date.fromisoformat(referencia), date(2019, 11, 12)
    ).isoformat()
    special_carency_at_reform = carencia_meses(
        salaries, minimums, special_carency_cutoff
    )
    special_cutoff_date = date.fromisoformat(special_carency_cutoff)
    special_carency_by_year = {
        str(year): carencia_meses(
            salaries,
            minimums,
            min(date(year, 12, 31), special_cutoff_date).isoformat(),
        )
        for year in range(1991, special_cutoff_date.year + 1)
    }
    try:
        special_retirement = analisar_aposentadoria_especial(
            special_periods,
            nascimento=client["data_nascimento"],
            primeira_filiacao=confirmed_first_affiliation,
            data_base=referencia,
            # Art. 21: a pontuação considera todo o tempo comum e especial,
            # mas sem multiplicadores de conversão especial-em-comum.
            tempo_contribuicao_dias=days_without_special_conversion,
            carencia_meses=months,
            carencia_ate_reforma_meses=special_carency_at_reform,
            carencia_meses_por_ano=special_carency_by_year,
            # Não concluir ausência de carência enquanto houver salários/competências
            # pendentes, sem valor ou bloqueados que possam alterar a contagem.
            carencia_tem_pendencias=carencia_has_pending,
        )
    except (TypeError, ValueError) as exc:
        special_retirement = {
            "status": "DADOS_INCONSISTENTES",
            "rmi_homologada": False,
            "mensagem": f"Aposentadoria especial não avaliada por inconsistência: {exc}",
        }
        warnings.append(special_retirement["mensagem"])
    if special_retirement.get("tempo_especial", {}).get("dias_pendentes_revisao", 0):
        warnings.append(
            "Aposentadoria especial: há períodos sem confirmação profissional expressa. "
            "Eles aparecem como pendentes e não entram no tempo especial reconhecido."
        )
    if special_retirement.get("tempo_especial", {}).get("status") == "PENDENTE_SOBREPOSICAO_GRAUS_DIFERENTES":
        warnings.append(
            "Aposentadoria especial bloqueada por sobreposição de graus diferentes; revise o enquadramento antes de somar."
        )
    incapacity_review = triagem_beneficios_incapacidade(all_links, referencia)
    non_urban_review = resumir_periodos_nao_urbanos(all_links)
    benefit_candidates = [item for item in incapacity_review if item["candidato_tempo_contribuicao"]]
    if benefit_candidates:
        warnings.append(
            f"{len(benefit_candidates)} benefício(s) por incapacidade têm possível intercalamento antes e depois com atividade laborativa. "
            "Nenhum foi somado automaticamente; confira espécies, datas e documentos. Para carência, a triagem separa as espécies 31/91 sob o Tema 1.125 do STF."
        )
    if non_urban_review:
        special_reviews = [
            item for item in non_urban_review
            if "ESPECIAL" in (item.get("classificacoes") or [])
        ]
        other_reviews = [
            item for item in non_urban_review
            if "ESPECIAL" not in (item.get("classificacoes") or [])
        ]
        if special_reviews:
            warnings.append(
                f"{len(special_reviews)} vínculo(s) especiais continuam em triagem documental própria. "
                "A contagem de tempo comum usa apenas a simulação expressamente selecionada; não reconhece o direito à aposentadoria especial."
            )
        if other_reviews:
            warnings.append(
                f"{len(other_reviews)} vínculo(s)/período(s) exigem análise em módulo próprio (rural, benefício, magistério ou PcD); "
                "não foram incluídos na prévia urbana geral."
            )
    annual_rule = database.get_transition_rule(date.fromisoformat(referencia).year, client["sexo"])
    if annual_rule is None:
        warnings.append("Não há requisito anual cadastrado para o ano da data de referência; foi usada a progressão matemática parametrizada na versão atual.")
    rules = avaliar_regras(
        segurado,
        periods,
        salaries,
        referencia,
        minimums,
        regra_anual=annual_rule,
        teto_por_competencia=ceilings,
        fim_pbc=pbc_fim,
        pbc_media_habilitada=pbc_media_habilitada,
        piso_beneficio_centavos=piso_beneficio,
        teto_beneficio_centavos=teto_beneficio,
        converter_especial=True,
        carencia_tem_pendencias=carencia_has_pending,
        tempo_tem_pendencias_documentais=tempo_documentos_tem_pendencias,
    )
    diagnostico_requisitos = diagnosticar_requisitos_regras(
        segurado, periods, salaries, referencia, minimums, annual_rule, rules,
        converter_especial=True,
        carencia_tem_pendencias=carencia_has_pending,
        tempo_tem_pendencias_documentais=tempo_documentos_tem_pendencias,
    )
    # Não deixar um valor interno do motor escapar para a prévia/histórico.
    # Cada regra mantém seus requisitos, média técnica e observações, mas a RMI
    # só é serializada quando a camada de integração estiver formalmente homologada.
    rmi_disponivel = bool(RMI_HOMOLOGADA)
    if not rmi_disponivel:
        for rule in rules:
            if rule.rmi_centavos is not None:
                rule.rmi_centavos = None
                rule.observacoes.append(
                    "RMI numérica suprimida na integração: a emissão permanece bloqueada "
                    "até homologação jurídica, matemática e documental da modalidade e das bases."
                )
        warnings.append(
            "RMI não liberada na integração: resultados numéricos internos do motor são suprimidos "
            "até homologação jurídica, matemática e documental."
        )
    # A memória separa a média geral (100%) do cálculo histórico de direito
    # adquirido (80%), mantendo fatores e tetos ausentes como pendências.
    try:
        divisor_minimo_108 = avaliar_divisor_minimo_108(
            confirmed_first_affiliation,
            client.get("data_fato_gerador"),
            client.get("tipo_beneficio"),
        )
    except (TypeError, ValueError) as exc:
        divisor_minimo_108 = {
            "status": "DADOS_INCONSISTENTES",
            "aplicavel": False,
            "divisor_minimo_meses": None,
            "tipo_beneficio": client.get("tipo_beneficio") or "NAO_INFORMADO",
            "data_filiacao_considerada": confirmed_first_affiliation,
            "data_fato_gerador": client.get("data_fato_gerador"),
            "fundamento": "Lei 14.331/2022, art. 3º (art. 135-A da Lei 8.213/1991).",
            "observacao": f"Divisor 108 bloqueado por inconsistência de dados: {exc}",
        }
    try:
        divisor_historico_60 = avaliar_divisor_historico_60(
            confirmed_first_affiliation,
            client.get("data_fato_gerador"),
            client.get("tipo_beneficio"),
            client.get("dib"),
        )
    except (TypeError, ValueError) as exc:
        divisor_historico_60 = {
            "status": "DADOS_INCONSISTENTES",
            "aplicavel": False,
            "tipo_beneficio": client.get("tipo_beneficio") or "NAO_INFORMADO",
            "primeira_filiacao_confirmada": confirmed_first_affiliation,
            "data_fato_gerador": client.get("data_fato_gerador"),
            "data_dib": client.get("dib"),
            "periodo_decorrido_meses": None,
            "piso_teorico_60_porcento_meses": None,
            "divisor_final_meses": None,
            "fundamento": "Lei 9.876/1999, art. 3º, § 2º; IN PRES/INSS 128/2022, art. 230.",
            "observacao": f"Trilha histórica de 60% bloqueada por inconsistência: {exc}",
        }
    if divisor_historico_60["status"].startswith("PENDENTE_") or divisor_historico_60["status"] == "DADOS_INCONSISTENTES":
        warnings.append(
            "Divisor histórico de 60% não concluído: "
            + str(divisor_historico_60["observacao"])
        )
    if divisor_historico_60.get("periodo_decorrido_meses") is not None and divisor_historico_60.get("data_dib"):
        auditoria_competencias_60 = _auditar_competencias_documentadas_divisor_60(
            all_salaries,
            all_links,
            divisor_historico_60["data_dib"],
            int(divisor_historico_60["periodo_decorrido_meses"]),
        )
        divisor_historico_60["auditoria_competencias"] = auditoria_competencias_60
        warnings.append(
            "Auditoria documental parcial do divisor histórico de 60%: "
            f"{auditoria_competencias_60['competencias_com_remuneracao_revisada_positiva']} "
            "competência(s) com remuneração positiva e revisão registrada; "
            f"{auditoria_competencias_60['competencias_com_registro_pendente']} "
            "competência(s) têm lançamento pendente. Isso não comprova a completude do CNIS."
        )
        divisor_historico_60["observacao"] = (
            str(divisor_historico_60.get("observacao") or "")
            + " A auditoria documental parcial foi anexada; ela não define o divisor final."
        )

    if divisor_minimo_108["status"].startswith("PENDENTE_") or divisor_minimo_108["status"] == "DADOS_INCONSISTENTES":
        warnings.append(
            "Divisor mínimo de 108 meses não avaliado: "
            + str(divisor_minimo_108["observacao"])
        )
    elif divisor_minimo_108["aplicavel"]:
        warnings.append(
            "Divisor mínimo de 108 meses aplicável à média: "
            "o denominador da memória de 100% não será inferior a 108."
        )

    memoria_media_100 = memoria_media_beneficio(
        salaries,
        pbc_fim,
        "100",
        teto_por_competencia=ceilings,
        salario_minimo_por_competencia=minimums,
        pbc_habilitado=pbc_media_habilitada,
        divisor_minimo_meses=(
            divisor_minimo_108["divisor_minimo_meses"]
            if divisor_minimo_108["aplicavel"] else None
        ),
    )
    fim_pbc_80 = min(pbc_fim, "2019-10-31")
    memoria_media_80 = memoria_media_beneficio(
        salaries,
        fim_pbc_80,
        "80",
        teto_por_competencia=ceilings,
        salario_minimo_por_competencia=minimums,
        pbc_habilitado=pbc_media_habilitada,
    )

    resultado = {
        "cliente": client,
        "data_referencia": referencia,
        "primeira_filiacao": first_affiliation,
        "primeira_filiacao_confirmada": confirmed_first_affiliation,
        "idade": age,
        "tempo_dias": days,
        "tempo_dias_sem_conversao_especial": days_without_special_conversion,
        "tempo_dias_pre_reforma": tempo_com_conversao["dias_pre_reforma"],
        "tempo_dias_pos_reforma": tempo_com_conversao["dias_pos_reforma"],
        "tempo_competencias_pos_reforma_validas": tempo_com_conversao["competencias_validas_pos_reforma"],
        "tempo_competencias_pos_reforma_pendentes": tempo_competencias_pendentes,
        "dias_acrescidos_conversao_especial": days_added_by_special_conversion,
        "sobreposicoes_especial_graus_pendentes": sobreposicoes_especial_graus_pendentes,
        "vinculos_especiais_com_conversao_confirmada": special_conversion_selected,
        "vinculos_especiais_sem_conversao_confirmada": special_conversion_unconfirmed,
        "tempo_anos_decimal": _years_days(days),
        "carencia_meses": months,
        "vinculos_selecionados": len(periods),
        "vinculos_pendentes": pending_links,
        "remuneracoes_revisadas": len(salaries),
        "competencias_pendentes_revisao": pending_salaries,
        "competencias_sem_salario_identificado": missing_salary_values,
        "remuneracoes_fora_do_periodo_vinculo": salaries_outside_link_period,
        "competencias_excluidas": excluded_salaries,
        "fatores_correcao_disponiveis": len(correction_factors),
        "fatores_correcao_ausentes": missing_correction_factors,
        "mes_referencia_fatores": mes_referencia_fatores,
        "fim_pbc": pbc_fim,
        "pbc_marco": pbc_marco,
        "pbc_data_evento": pbc_data_evento,
        "pbc_marco_confirmado": pbc_marco_confirmado,
        "pbc_media_habilitada": pbc_media_habilitada,
        "piso_beneficio_centavos": piso_beneficio,
        "teto_beneficio_centavos": teto_beneficio,
        "regras": rules,
        "diagnostico_requisitos": diagnostico_requisitos,
        "memoria_media_100": memoria_media_100,
        "memoria_media_80": memoria_media_80,
        "divisor_minimo_108": divisor_minimo_108,
        "divisor_historico_60": divisor_historico_60,
        "beneficios_incapacidade": incapacity_review,
        "periodos_nao_urbanos": non_urban_review,
        "atividade_especial_documental": atividade_especial_documental,
        "aposentadoria_especial": special_retirement,
        "avisos": warnings,
        "indicadores_cnis_impacto": indicadores_cnis_impacto,
        "rmi_disponivel": rmi_disponivel,
        "auditoria_cnis": cnis_audit,
        "modo_analise": "AUTOMATICO_PRELIMINAR" if modo_automatico else "SOMENTE_REVISADOS",
        "vinculos_cnis_automaticos": len(automatic_link_ids),
        "vinculos_cnis_bloqueados": automatic_links_blocked,
        "remuneracoes_cnis_automaticas": automatic_salaries_included,
        "remuneracoes_cnis_bloqueadas": automatic_salaries_blocked,
        "remuneracoes_valor_invalido": invalid_salary_values,
        "salarios_minimos_oficiais_invalidos": len(invalid_minimum_competencies),
        "tetos_oficiais_invalidos": len(invalid_ceiling_competencies),
        "carencia_tem_pendencias": carencia_has_pending,
        "tempo_tem_pendencias_documentais": tempo_documentos_tem_pendencias,
        "carencia_competencias_pendentes_categoria": carencia_category_pending,
        "carencia_lacunas_cnis_pendentes": carencia_gap_findings,
        "carencia_vinculos_sem_remuneracoes": carencia_vinculos_sem_remuneracoes,
    }
    if cenario_metadata:
        resultado["cenario_acerto"] = {
            "id": cenario_metadata.get("id"),
            "nome": cenario_metadata.get("nome"),
            "responsavel": cenario_metadata.get("responsavel"),
            "hash_cenario": cenario_metadata.get("hash_cenario"),
            "hash_base": cenario_metadata.get("hash_base"),
            "quantidade_hipoteses": cenario_metadata.get("quantidade_hipoteses"),
            "dados_gravados": False,
            "cnis_original_alterado": False,
        }
    if incluir_base_projecao:
        # Esta base transitória contém somente os períodos e salários que a
        # própria integração já aceitou para a prévia. Não é salva no banco.
        resultado["base_projecao"] = {
            "nascimento": client["data_nascimento"],
            "sexo": client["sexo"],
            "carencia_tem_pendencias": carencia_has_pending,
            "tempo_tem_pendencias_documentais": tempo_documentos_tem_pendencias,
            "carencia_competencias_pendentes_categoria": carencia_category_pending,
        "carencia_lacunas_cnis_pendentes": carencia_gap_findings,
            "primeira_filiacao_confirmada": confirmed_first_affiliation,
            "periodos": [
                {
                    "inicio": item.inicio,
                    "fim": item.fim,
                    "categoria": item.categoria,
                    "especial_grau": item.especial_grau,
                    "especial_conversao_confirmada": item.especial_conversao_confirmada,
                    "contar": item.contar,
                    "observacao": item.observacao,
                }
                for item in periods
            ],
            "salarios": [
                {
                    "competencia": item.competencia,
                    "valor_centavos": int(item.valor_centavos),
                    "descartar": bool(item.descartar),
                    "valido": bool(item.valido),
                    "tipo_filiado": item.tipo_filiado,
                    "inicio_vinculo": item.inicio_vinculo,
                    "carencia_confirmada": bool(item.carencia_confirmada),
                }
                for item in salaries
            ],
        }
    return resultado
