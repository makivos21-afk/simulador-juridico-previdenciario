"""Motor previdenciário RGPS — núcleo de regras e cálculos.

Versão 0.4.0. Datas em ISO (AAAA-MM-DD), valores monetários em centavos.
Este módulo é ferramenta de simulação: não substitui análise documental,
reconhecimento administrativo/judicial nem cálculo oficial do INSS.
"""
from __future__ import annotations
from dataclasses import dataclass, asdict
from datetime import date, timedelta
import calendar
from decimal import Decimal, ROUND_HALF_UP
from typing import Any, Optional, Iterable
import json

VERSAO_MOTOR = "0.5.0"
REFORMA = date(2019, 11, 13)
DATA_LIMITE_CONVERSAO_ESPECIAL = date(2019, 11, 13)
FATORES_CONVERSAO_ESPECIAL = {
    # Art. 70, § 5º, do Decreto 3.048/1999: conversão para 30 anos (mulher)
    # e 35 anos (homem), conforme o tempo especial de referência.
    "M": {15: Decimal("2.33"), 20: Decimal("1.75"), 25: Decimal("1.40")},
    "F": {15: Decimal("2.00"), 20: Decimal("1.50"), 25: Decimal("1.20")},
}

@dataclass
class Periodo:
    inicio: str
    fim: Optional[str] = None
    categoria: str = "COMUM"  # COMUM, ESPECIAL, PROFESSOR, RURAL, PCD
    especial_grau: Optional[int] = None
    contar: bool = True
    observacao: str = ""
    especial_conversao_confirmada: bool = False

@dataclass
class Salario:
    competencia: str  # AAAA-MM
    valor_centavos: int
    indice_correcao: Optional[Decimal] = None  # fator acumulado até a DER
    descartar: bool = False
    valido: bool = True
    observacao: str = ""

@dataclass
class Segurado:
    nascimento: str
    sexo: str  # M/F
    primeira_filiacao: Optional[str] = None

@dataclass
class ResultadoRegra:
    regra: str
    elegivel: bool
    data_implemento: Optional[str]
    tempo_dias: int
    idade_anos: int
    pontos: Decimal
    media_centavos: Optional[int]
    coeficiente: Optional[Decimal]
    fator_previdenciario: Optional[Decimal]
    rmi_centavos: Optional[int]
    observacoes: list[str]


def _d(s: str) -> date:
    return date.fromisoformat(s)

def _add_calendar_months(origin: date, months: int) -> date:
    total = origin.year * 12 + (origin.month - 1) + months
    year, month_index = divmod(total, 12)
    month = month_index + 1
    day = min(origin.day, calendar.monthrange(year, month)[1])
    return date(year, month, day)


def idade_em(nascimento: str, na_data: str) -> tuple[int, int, int]:
    """Idade em anos, meses e dias completos, sem somar dias desde o último ano.

    O mês e o dia residuais são calculados a partir do último aniversário mensal,
    com ajuste para meses que não possuem o dia original (ex.: dia 31).
    """
    n, d = _d(nascimento), _d(na_data)
    if d < n:
        raise ValueError("A data de referência não pode ser anterior ao nascimento.")
    total_months = (d.year - n.year) * 12 + (d.month - n.month)
    anchor = _add_calendar_months(n, total_months)
    if anchor > d:
        total_months -= 1
        anchor = _add_calendar_months(n, total_months)
    years, months = divmod(total_months, 12)
    days = (d - anchor).days
    return years, months, days

def _leap(y: int) -> bool:
    return y % 4 == 0 and (y % 100 != 0 or y % 400 == 0)

def _union_days(periodos: Iterable[Periodo], ate: str, categoria: Optional[str]=None) -> list[tuple[date,date]]:
    limite = _d(ate)
    spans=[]
    for p in periodos:
        if not p.contar or (categoria and p.categoria != categoria): continue
        a=_d(p.inicio); b=min(_d(p.fim) if p.fim else limite, limite)
        if a <= b: spans.append((a,b))
    spans.sort()
    merged=[]
    for a,b in spans:
        if not merged or a > merged[-1][1] + timedelta(days=1): merged.append([a,b])
        elif b > merged[-1][1]: merged[-1][1]=b
    return [(a,b) for a,b in merged]

def dias_contribuicao(periodos: Iterable[Periodo], ate: str, converter_especial: bool=False, sexo: str="M") -> int:
    """Conta a união de períodos e aplica fatores especiais somente quando confirmados.

    A conversão especial em comum é limitada ao trabalho cumprido até
    13/11/2019, inclusive. Os fatores históricos do RGPS variam conforme o
    enquadramento de 15, 20 ou 25 anos e o sexo do segurado. A confirmação é
    uma escolha expressa do advogado para simulação; não equivale ao
    reconhecimento administrativo ou judicial da especialidade.

    Períodos concomitantes são contados uma vez, prevalecendo o maior fator
    explicitamente confirmado no trecho sobreposto. Após 13/11/2019, todos os
    períodos são contados sem multiplicador.
    """
    if not isinstance(converter_especial, bool):
        raise ValueError("A opção de conversão especial deve ser booleana.")
    sexo_limpo = str(sexo or "").upper()
    if converter_especial and sexo_limpo not in {"M", "F"}:
        raise ValueError("Sexo deve ser M ou F para converter atividade especial.")

    limite = _d(ate)
    eventos: dict[date, list[tuple[Decimal, int]]] = {}

    def adicionar_intervalo(inicio: date, fim: date, multiplicador: Decimal) -> None:
        if inicio > fim:
            return
        fim_exclusivo = fim + timedelta(days=1)
        eventos.setdefault(inicio, []).append((multiplicador, 1))
        eventos.setdefault(fim_exclusivo, []).append((multiplicador, -1))

    for periodo in periodos:
        if not periodo.contar:
            continue
        inicio = _d(periodo.inicio)
        fim = min(_d(periodo.fim) if periodo.fim else limite, limite)
        if inicio > fim:
            continue

        converter_periodo = (
            converter_especial
            and periodo.categoria == "ESPECIAL"
            and bool(periodo.especial_conversao_confirmada)
        )
        if converter_periodo:
            if periodo.especial_grau not in FATORES_CONVERSAO_ESPECIAL[sexo_limpo]:
                raise ValueError(
                    "Grau especial inválido para conversão. Informe 15, 20 ou 25 anos."
                )
            fim_convertivel = min(fim, DATA_LIMITE_CONVERSAO_ESPECIAL)
            if inicio <= fim_convertivel:
                multiplicador = FATORES_CONVERSAO_ESPECIAL[sexo_limpo][periodo.especial_grau]
                adicionar_intervalo(inicio, fim_convertivel, multiplicador)

            inicio_pos_reforma = max(
                inicio, DATA_LIMITE_CONVERSAO_ESPECIAL + timedelta(days=1)
            )
            if inicio_pos_reforma <= fim:
                adicionar_intervalo(inicio_pos_reforma, fim, Decimal("1"))
        else:
            # Especial sem confirmação expressa de conversão continua contando
            # de data a data, sem acréscimo presumido.
            adicionar_intervalo(inicio, fim, Decimal("1"))

    if not eventos:
        return 0

    # Varredura por eventos: para cada trecho, conta a união dos períodos
    # ativos usando o maior multiplicador confirmado, sem somar vínculos em dobro.
    datas = sorted(eventos)
    ativos: dict[Decimal, int] = {}
    total_dias = Decimal(0)
    for indice, data_atual in enumerate(datas):
        for multiplicador, delta in eventos[data_atual]:
            quantidade = ativos.get(multiplicador, 0) + delta
            if quantidade > 0:
                ativos[multiplicador] = quantidade
            else:
                ativos.pop(multiplicador, None)

        if indice + 1 >= len(datas):
            continue
        proxima_data = datas[indice + 1]
        if ativos and proxima_data > data_atual:
            dias_trecho = (proxima_data - data_atual).days
            total_dias += Decimal(dias_trecho) * max(ativos)

    return int(total_dias)

def carencia_meses(
    salarios: Iterable[Salario],
    salario_minimo_por_competencia: dict[str, int],
    ate: str,
) -> int:
    """Conta competências únicas, somando antes os salários concomitantes do mês.

    Desde a competência 11/2019, a soma mensal precisa atingir o mínimo
    informado. A ausência do salário mínimo daquele mês mantém a competência
    fora da contagem conservadora.
    """
    totais: dict[str, int] = {}
    for salario in salarios:
        competencia = salario.competencia
        if (
            not salario.valido
            or salario.descartar
            or competencia > ate[:7]
            or int(salario.valor_centavos) <= 0
        ):
            continue
        totais[competencia] = totais.get(competencia, 0) + int(salario.valor_centavos)

    meses_validos: set[str] = set()
    for competencia, total_centavos in totais.items():
        if competencia >= "2019-11":
            minimo = salario_minimo_por_competencia.get(competencia)
            if minimo is None or total_centavos < int(minimo):
                continue
        meses_validos.add(competencia)
    return len(meses_validos)


def somar_salarios_concomitantes(
    lancamentos: Iterable[tuple[str, int]],
    teto_por_competencia: Optional[dict[str, int]] = None,
) -> dict[str, int]:
    """Soma remunerações por competência e limita ao teto informado para o mês."""
    totais: dict[str, int] = {}
    for competencia, valor in lancamentos:
        totais[competencia] = totais.get(competencia, 0) + max(0, int(valor))
    tetos = teto_por_competencia or {}
    return {
        competencia: min(valor, int(tetos[competencia])) if competencia in tetos else valor
        for competencia, valor in totais.items()
    }


def fim_mes_anterior(data_iso: str) -> str:
    """Último dia do mês anterior à data de referência."""
    data = _d(data_iso)
    return (data.replace(day=1) - timedelta(days=1)).isoformat()


def media_beneficio(
    salarios: Iterable[Salario],
    der: str,
    percentil: str = "100",
    descartar_manual: bool = True,
    teto_por_competencia: Optional[dict[str, int]] = None,
) -> Optional[int]:
    """Calcula média mensal após agregar vínculos concomitantes e aplicar teto.

    Considera o PBC a partir de 07/1994. Cada competência forma apenas uma
    observação, independentemente do número de vínculos/remunerações.
    """
    if percentil not in {"80", "100"}:
        raise ValueError("Percentil deve ser '80' ou '100'.")

    valores: dict[str, int] = {}
    fatores: dict[str, Decimal] = {}
    for salario in salarios:
        competencia = salario.competencia
        if (
            not salario.valido
            or (descartar_manual and salario.descartar)
            or competencia < "1994-07"
            or competencia > der[:7]
            or int(salario.valor_centavos) <= 0
        ):
            continue
        valores[competencia] = valores.get(competencia, 0) + int(salario.valor_centavos)
        fator = salario.indice_correcao if salario.indice_correcao is not None else Decimal(1)
        fator_anterior = fatores.get(competencia)
        if fator_anterior is not None and fator_anterior != fator:
            raise ValueError(
                f"Fatores de correção divergentes para a competência concomitante {competencia}."
            )
        fatores[competencia] = fator

    if not valores:
        return None

    tetos = teto_por_competencia or {}
    vals: list[int] = []
    for competencia, total_centavos in valores.items():
        valor_limitado = min(total_centavos, int(tetos[competencia])) if competencia in tetos else total_centavos
        fator = fatores[competencia]
        corrigido = (Decimal(valor_limitado) * fator).quantize(
            Decimal("1"), rounding=ROUND_HALF_UP
        )
        vals.append(int(corrigido))

    vals.sort(reverse=True)
    if percentil == "80":
        vals = vals[:max(1, (len(vals) * 80) // 100)]
    return int(
        (Decimal(sum(vals)) / Decimal(len(vals))).quantize(
            Decimal("1"), rounding=ROUND_HALF_UP
        )
    )


DIVISOR_108_DATA_INICIO = date(2022, 5, 5)
DIVISOR_108_DATA_REFORMA = date(2019, 11, 13)
DIVISOR_108_ULTIMA_FILIACAO = date(1994, 7, 31)
TIPOS_APOSENTADORIA_DIVISOR_108 = {
    "APOSENTADORIA_PROGRAMADA",
    "APOSENTADORIA_POR_IDADE",
    "APOSENTADORIA_POR_TEMPO_CONTRIBUICAO",
    "APOSENTADORIA_ESPECIAL",
    "APOSENTADORIA_RURAL",
    "OUTRA_APOSENTADORIA",
}
TIPO_APOSENTADORIA_INCAPACIDADE_PERMANENTE = "APOSENTADORIA_INCAPACIDADE_PERMANENTE"


def avaliar_divisor_minimo_108(
    primeira_filiacao_confirmada: Optional[str],
    data_fato_gerador: Optional[str],
    tipo_beneficio: Optional[str],
) -> dict[str, Any]:
    """Avalia a incidência do divisor mínimo de 108 meses (Lei 14.331/2022).

    A aplicação exige três dados expressos: primeira filiação confirmada,
    data documental do fato gerador e espécie/tipo do benefício. Não deduz
    fato gerador da DER/DIB, nem transforma ausência de informação em regra
    aplicável. O divisor histórico de 60% do art. 3º, § 2º, da Lei 9.876/1999
    fica deliberadamente fora deste controle.
    """
    kind = str(tipo_beneficio or "NAO_INFORMADO").strip().upper()
    if kind == TIPO_APOSENTADORIA_INCAPACIDADE_PERMANENTE:
        return {
            "status": "EXCECAO_INCAPACIDADE_PERMANENTE",
            "aplicavel": False,
            "divisor_minimo_meses": None,
            "tipo_beneficio": kind,
            "data_filiacao_considerada": primeira_filiacao_confirmada,
            "data_fato_gerador": data_fato_gerador,
            "fundamento": "Lei 14.331/2022, art. 3º, que acrescentou o art. 135-A à Lei 8.213/1991.",
            "observacao": "A aposentadoria por incapacidade permanente está expressamente excluída do divisor mínimo de 108 meses.",
        }

    if kind not in TIPOS_APOSENTADORIA_DIVISOR_108:
        return {
            "status": "PENDENTE_TIPO_BENEFICIO",
            "aplicavel": False,
            "divisor_minimo_meses": None,
            "tipo_beneficio": kind,
            "data_filiacao_considerada": primeira_filiacao_confirmada,
            "data_fato_gerador": data_fato_gerador,
            "fundamento": "Lei 14.331/2022, art. 3º (art. 135-A da Lei 8.213/1991).",
            "observacao": "Informe e confira a espécie de aposentadoria. O sistema não presume que se trata de aposentadoria programada.",
        }

    if not primeira_filiacao_confirmada:
        return {
            "status": "PENDENTE_PRIMEIRA_FILIACAO",
            "aplicavel": False,
            "divisor_minimo_meses": None,
            "tipo_beneficio": kind,
            "data_filiacao_considerada": None,
            "data_fato_gerador": data_fato_gerador,
            "fundamento": "Lei 14.331/2022, art. 3º (art. 135-A da Lei 8.213/1991).",
            "observacao": "A primeira filiação não está documentalmente confirmada; o divisor de 108 meses não foi presumido.",
        }
    if not data_fato_gerador:
        return {
            "status": "PENDENTE_FATO_GERADOR",
            "aplicavel": False,
            "divisor_minimo_meses": None,
            "tipo_beneficio": kind,
            "data_filiacao_considerada": primeira_filiacao_confirmada,
            "data_fato_gerador": None,
            "fundamento": "IN PRES/INSS 128/2022, art. 228, § 4º; Lei 14.331/2022.",
            "observacao": "Informe a data do fato gerador, confirmada documentalmente. DER e DIB não são copiadas automaticamente para esse campo.",
        }

    try:
        filiation = date.fromisoformat(primeira_filiacao_confirmada)
        event = date.fromisoformat(data_fato_gerador)
    except (TypeError, ValueError) as exc:
        raise ValueError("Primeira filiação e fato gerador devem estar no formato AAAA-MM-DD.") from exc
    if event < filiation:
        raise ValueError("O fato gerador não pode ser anterior à primeira filiação confirmada.")

    base = {
        "tipo_beneficio": kind,
        "data_filiacao_considerada": filiation.isoformat(),
        "data_fato_gerador": event.isoformat(),
        "divisor_minimo_meses": None,
    }
    if event < DIVISOR_108_DATA_REFORMA:
        if filiation > date(1999, 11, 28):
            return {
                **base,
                "status": "NAO_APLICAVEL_DIVISOR_HISTORICO_60_FILIAÇÃO_POSTERIOR_LEI9876",
                "aplicavel": False,
                "fundamento": "Lei 9.876/1999, art. 3º, caput e § 2º; IN PRES/INSS 128/2022, art. 230.",
                "observacao": "A primeira filiação ocorreu após 28/11/1999. A regra transitória do art. 3º da Lei 9.876/1999, inclusive seu divisor de 60%, não incide por esse critério temporal.",
            }
        if kind == "OUTRA_APOSENTADORIA":
            return {
                **base,
                "status": "PENDENTE_TIPO_BENEFICIO_DIVISOR_HISTORICO_60",
                "aplicavel": False,
                "fundamento": "Lei 9.876/1999, art. 3º, § 2º; IN PRES/INSS 128/2022, art. 230.",
                "observacao": "O divisor histórico de 60% exige confirmar se o benefício é aposentadoria por idade, por tempo de contribuição ou especial. A espécie genérica não é suficiente.",
            }
        return {
            **base,
            "status": "PENDENTE_ANALISE_DIVISOR_HISTORICO_60",
            "aplicavel": False,
            "fundamento": "Lei 9.876/1999, art. 3º, § 2º; IN PRES/INSS 128/2022, art. 230.",
            "observacao": "Fato gerador anterior à EC 103/2019. A primeira filiação foi confirmada até 28/11/1999; verifique a espécie e o direito adquirido até 12/11/2019. O divisor histórico de 60% ainda não é calculado automaticamente.",
        }
    if event < DIVISOR_108_DATA_INICIO:
        return {
            **base,
            "status": "PENDENTE_TEMA_1499_STF",
            "aplicavel": False,
            "fundamento": (
                "EC 103/2019, art. 26, § 6º; TNU, Tema 353; STJ, REsp 2.193.427/RS; "
                "STF, Tema 1.499, RE 1.624.991."
            ),
            "observacao": (
                "Para fatos geradores de 13/11/2019 a 04/05/2022, a TNU (Tema 353) e "
                "a Segunda Turma do STJ (REsp 2.193.427/RS) afastaram o divisor mínimo. "
                "Contudo, o STF reconheceu repercussão geral no Tema 1.499 (RE 1.624.991). "
                "O andamento público consultado em 02/12/2026 registra o reconhecimento em "
                "14/11/2026 e um pedido de suspensão nacional, mas a última movimentação "
                "listada é de 27/11/2026 e não apresenta decisão expressa de deferimento "
                "da suspensão nem julgamento de mérito. O pedido não é tratado como decisão. "
                "O sistema não fixa divisor de 60% ou 108 meses "
                "como conclusão definitiva; exige revisão jurídica do caso e mantém a RMI bloqueada."
            ),
        }
    if filiation > DIVISOR_108_ULTIMA_FILIACAO:
        return {
            **base,
            "status": "NAO_APLICAVEL_FILIAÇÃO_POST_JULHO_1994",
            "aplicavel": False,
            "fundamento": "Lei 14.331/2022, art. 3º (art. 135-A da Lei 8.213/1991).",
            "observacao": "A primeira filiação confirmada é posterior a julho de 1994; a condição temporal para o divisor mínimo de 108 meses não foi preenchida.",
        }

    return {
        **base,
        "status": "APLICAVEL",
        "aplicavel": True,
        "divisor_minimo_meses": 108,
        "fundamento": "Lei 14.331/2022, art. 3º (art. 135-A da Lei 8.213/1991); IN PRES/INSS 128/2022, art. 228, § 4º.",
        "observacao": "Fato gerador a partir de 05/05/2022, aposentadoria não excluída e filiação confirmada até 31/07/1994: o divisor da média não pode ser inferior a 108 meses.",
    }


DIVISOR_HISTORICO_60_DATA_LIMITE = date(2019, 11, 12)
TIPOS_DIVISOR_HISTORICO_60 = {
    "APOSENTADORIA_POR_IDADE",
    "APOSENTADORIA_POR_TEMPO_CONTRIBUICAO",
    "APOSENTADORIA_ESPECIAL",
}


def avaliar_divisor_historico_60(
    primeira_filiacao_confirmada: Optional[str],
    data_fato_gerador: Optional[str],
    tipo_beneficio: Optional[str],
    data_dib: Optional[str],
) -> dict[str, Any]:
    """Gera trilha de auditoria do divisor histórico de 60%, sem aplicá-lo.

    A lei vincula o piso a 60% do período de julho/1994 até a DIB, com limite
    de 100% de todo o período contributivo. A IN 128/2022 também disciplina
    a hipótese em que há entre 60% e 80% de competências contributivas.
    Como a série contributiva completa e sua classificação ainda exigem
    conferência documental, esta função apresenta apenas o piso teórico e
    nunca o envia à média nem à emissão de RMI.
    """
    kind = str(tipo_beneficio or "NAO_INFORMADO").strip().upper()
    base: dict[str, Any] = {
        "status": "PENDENTE",
        "aplicavel": False,
        "tipo_beneficio": kind,
        "primeira_filiacao_confirmada": primeira_filiacao_confirmada,
        "data_fato_gerador": data_fato_gerador,
        "data_dib": data_dib,
        "periodo_decorrido_meses": None,
        "piso_teorico_60_porcento_meses": None,
        "divisor_final_meses": None,
        "fundamento": (
            "Lei 9.876/1999, art. 3º, caput e § 2º; "
            "IN PRES/INSS 128/2022, art. 230, §§ 1º e 2º."
        ),
    }
    if not primeira_filiacao_confirmada:
        return {
            **base,
            "status": "PENDENTE_PRIMEIRA_FILIACAO",
            "observacao": "A primeira filiação não foi documentalmente confirmada; o divisor histórico de 60% não foi presumido.",
        }
    if not data_fato_gerador:
        return {
            **base,
            "status": "PENDENTE_FATO_GERADOR",
            "observacao": "Informe a data documental do fato gerador. DER e DIB não substituem esse dado.",
        }

    try:
        filiation = date.fromisoformat(str(primeira_filiacao_confirmada))
        event = date.fromisoformat(str(data_fato_gerador))
    except (TypeError, ValueError) as exc:
        raise ValueError(
            "Primeira filiação e fato gerador devem estar no formato AAAA-MM-DD."
        ) from exc
    if event < filiation:
        raise ValueError("O fato gerador não pode ser anterior à primeira filiação confirmada.")

    if event > DIVISOR_HISTORICO_60_DATA_LIMITE:
        if event == date(2019, 11, 13):
            return {
                **base,
                "status": "PENDENTE_LIMITE_EC103",
                "observacao": (
                    "O fato gerador coincide com 13/11/2019, data da Reforma. "
                    "A incidência do regime anterior ou posterior exige conferência "
                    "documental específica; nenhum divisor histórico foi aplicado."
                ),
            }
        return {
            **base,
            "status": "NAO_APLICAVEL_REGRA_HISTORICA_60",
            "observacao": (
                "O fato gerador é posterior ao marco anterior à EC 103/2019. "
                "Esta trilha não aplica o divisor histórico do art. 3º, § 2º, "
                "da Lei 9.876/1999; confira separadamente as regras posteriores."
            ),
        }

    if filiation > date(1999, 11, 28):
        return {
            **base,
            "status": "NAO_APLICAVEL_FILIAÇÃO_POSTERIOR_LEI9876",
            "observacao": (
                "A primeira filiação ocorreu após 28/11/1999; o regime transitório "
                "do art. 3º da Lei 9.876/1999 não incide por esse critério temporal."
            ),
        }

    if kind not in TIPOS_DIVISOR_HISTORICO_60:
        return {
            **base,
            "status": "PENDENTE_TIPO_BENEFICIO",
            "observacao": (
                "O divisor histórico do art. 3º, § 2º, refere-se a aposentadoria "
                "por idade, por tempo de contribuição ou especial. A espécie "
                "cadastrada não permite identificar uma dessas hipóteses."
            ),
        }

    if not data_dib:
        return {
            **base,
            "status": "PENDENTE_DIB",
            "observacao": (
                "A regra utiliza o período decorrido de julho de 1994 até a DIB, "
                "não a DER nem a data do fato gerador. Informe a DIB documentalmente."
            ),
        }

    try:
        dib = date.fromisoformat(str(data_dib))
    except (TypeError, ValueError) as exc:
        raise ValueError("DIB deve estar no formato AAAA-MM-DD.") from exc
    if dib < date(1994, 7, 1):
        raise ValueError("A DIB não pode anteceder julho de 1994 nesta trilha histórica.")
    if dib < event:
        return {
            **base,
            "status": "DADOS_INCONSISTENTES",
            "observacao": "A DIB informada é anterior ao fato gerador cadastrado; confira os documentos.",
        }

    elapsed_months = (dib.year - 1994) * 12 + dib.month - 7 + 1
    theoretical_floor = (Decimal(elapsed_months) * Decimal("0.60")).quantize(
        Decimal("0.01")
    )
    return {
        **base,
        "status": "PENDENTE_VALIDAR_PERIODO_CONTRIBUTIVO",
        "aplicavel": False,
        "data_dib": dib.isoformat(),
        "periodo_decorrido_meses": elapsed_months,
        "piso_teorico_60_porcento_meses": str(theoretical_floor),
        "observacao": (
            f"Com a DIB em {dib.isoformat()}, o período de julho/1994 até a DIB "
            f"corresponde a {elapsed_months} meses; 60% equivale teoricamente a "
            f"{theoretical_floor} meses. O divisor final não foi definido: a lei "
            "limita o piso a 100% de todo o período contributivo e a IN 128/2022, "
            "art. 230, § 1º, prevê média aritmética simples quando há entre 60% e "
            "80% de contribuições no período. A quantidade de competências "
            "contributivas ainda precisa ser validada por documentos; este valor "
            "não é aplicado à memória salarial nem libera RMI."
        ),
    }


def memoria_media_beneficio(
    salarios: Iterable[Salario],
    der: str,
    percentil: str = "100",
    descartar_manual: bool = True,
    teto_por_competencia: Optional[dict[str, int]] = None,
    salario_minimo_por_competencia: Optional[dict[str, int]] = None,
    pbc_habilitado: bool = True,
    divisor_minimo_meses: Optional[int] = None,
) -> dict[str, Any]:
    """Expõe a memória da média por competência, sem preencher bases ausentes.

    A memória é uma trilha de conferência: agrega remunerações concomitantes,
    limita a soma ao teto do respectivo mês e aplica o fator MPS da referência.
    Quando faltam fator, teto ou validação de salário mínimo pós-10/2019, a
    média fica bloqueada e a pendência é indicada na competência correspondente.
    """
    if percentil not in {"80", "100"}:
        raise ValueError("Percentil deve ser '80' ou '100'.")
    if divisor_minimo_meses is not None:
        if isinstance(divisor_minimo_meses, bool) or int(divisor_minimo_meses) <= 0:
            raise ValueError("Divisor mínimo deve ser um inteiro positivo.")
        divisor_minimo_meses = int(divisor_minimo_meses)
        if percentil != "100":
            raise ValueError("O divisor mínimo legal de 108 meses não se aplica à memória histórica de 80%.")
    limite_pbc = _d(der)
    tetos = teto_por_competencia or {}
    minimos = salario_minimo_por_competencia or {}

    grupos: dict[str, dict[str, Any]] = {}
    ignoradas: list[dict[str, Any]] = []
    for salario in salarios:
        competencia = str(salario.competencia)
        valor = int(salario.valor_centavos)
        motivo = None
        if not salario.valido:
            motivo = "REGISTRO_INVALIDO"
        elif descartar_manual and salario.descartar:
            motivo = "DESCARTADO_MANUALMENTE"
        elif competencia < "1994-07":
            motivo = "ANTERIOR_A_JULHO_DE_1994"
        elif competencia > limite_pbc.strftime("%Y-%m"):
            motivo = "POSTERIOR_AO_FIM_DO_PBC"
        elif valor <= 0:
            motivo = "VALOR_NAO_POSITIVO"

        if motivo:
            ignoradas.append({
                "competencia": competencia,
                "valor_centavos": valor,
                "motivo": motivo,
            })
            continue

        grupo = grupos.setdefault(competencia, {
            "quantidade_lancamentos": 0,
            "salarios_concomitantes_centavos": 0,
            "fatores_efetivos": [],
            "fator_ausente": False,
        })
        grupo["quantidade_lancamentos"] += 1
        grupo["salarios_concomitantes_centavos"] += valor
        fator_efetivo = (
            salario.indice_correcao
            if salario.indice_correcao is not None
            else Decimal(1)
        )
        if grupo["fatores_efetivos"] and grupo["fatores_efetivos"][0] != fator_efetivo:
            raise ValueError(
                f"Fatores de correção divergentes para a competência concomitante {competencia}."
            )
        grupo["fatores_efetivos"].append(fator_efetivo)
        if salario.indice_correcao is None:
            grupo["fator_ausente"] = True

    linhas: list[dict[str, Any]] = []
    pendencias: list[str] = []
    for competencia in sorted(grupos):
        grupo = grupos[competencia]
        total = int(grupo["salarios_concomitantes_centavos"])
        teto = int(tetos[competencia]) if competencia in tetos else None
        fator = grupo["fatores_efetivos"][0] if grupo["fatores_efetivos"] else None
        fator_ausente = bool(grupo["fator_ausente"])
        motivos: list[str] = []

        if teto is None:
            motivos.append("Teto histórico do RGPS não cadastrado.")
        if fator_ausente:
            motivos.append("Fator oficial MPS ausente para a competência.")
        minimo = None
        if competencia >= "2019-11":
            minimo = int(minimos[competencia]) if competencia in minimos else None
            if minimo is None:
                motivos.append("Salário mínimo oficial da competência não cadastrado.")
            elif total < minimo:
                motivos.append("Soma das remunerações concomitantes abaixo do salário mínimo; exige análise de complementação/agrupamento.")

        limitado = min(total, teto) if teto is not None else None
        corrigido = None
        if limitado is not None and fator is not None and not fator_ausente:
            corrigido = int(
                (Decimal(limitado) * fator).quantize(
                    Decimal("1"), rounding=ROUND_HALF_UP
                )
            )

        linhas.append({
            "competencia": competencia,
            "quantidade_lancamentos": int(grupo["quantidade_lancamentos"]),
            "salarios_concomitantes_centavos": total,
            "salario_minimo_centavos": minimo,
            "teto_historico_centavos": teto,
            "salario_limitado_centavos": limitado,
            "fator_correcao": str(fator) if fator is not None and not fator_ausente else None,
            "salario_corrigido_centavos": corrigido,
            "incluida_na_media": None,
            "pendencias": motivos,
        })
        for motivo in motivos:
            pendencias.append(f"{competencia}: {motivo}")

    if not pbc_habilitado:
        pendencias.append(
            "Marco do PBC não habilitado para a média nesta hipótese; confirme a DER/DIB e o documento do evento legal."
        )
    if not linhas:
        pendencias.append("Nenhuma remuneração válida foi encontrada no período básico de cálculo.")

    calculavel = not pendencias and all(
        linha["salario_corrigido_centavos"] is not None for linha in linhas
    )
    media_centavos = None
    divisor_utilizado_meses: Optional[int] = None
    selecionadas: set[str] = set()
    if calculavel:
        ordenadas = sorted(
            linhas,
            key=lambda linha: int(linha["salario_corrigido_centavos"]),
            reverse=True,
        )
        quantidade = len(ordenadas)
        quantidade_usada = (
            max(1, (quantidade * 80) // 100)
            if percentil == "80"
            else quantidade
        )
        selecionadas = {
            str(linha["competencia"])
            for linha in ordenadas[:quantidade_usada]
        }
        for linha in linhas:
            linha["incluida_na_media"] = linha["competencia"] in selecionadas
        valores = [
            int(linha["salario_corrigido_centavos"])
            for linha in ordenadas[:quantidade_usada]
        ]
        divisor_base = len(valores)
        divisor_utilizado_meses = max(
            divisor_base,
            divisor_minimo_meses or 0,
        )
        media_centavos = int(
            (Decimal(sum(valores)) / Decimal(divisor_utilizado_meses)).quantize(
                Decimal("1"), rounding=ROUND_HALF_UP
            )
        )

    return {
        "percentil": percentil,
        "status": "CALCULAVEL_PARA_CONFERENCIA" if calculavel else "BLOQUEADA",
        "pbc_habilitado": bool(pbc_habilitado),
        "quantidade_competencias": len(linhas),
        "quantidade_selecionadas": len(selecionadas),
        "divisor_minimo_meses": divisor_minimo_meses,
        "divisor_base_meses": len(selecionadas) if calculavel else None,
        "divisor_utilizado_meses": divisor_utilizado_meses,
        "media_previa_centavos": media_centavos,
        "linhas": linhas,
        "ignoradas": ignoradas,
        "pendencias": list(dict.fromkeys(pendencias)),
        "observacao": (
            "Memória técnica para conferência. Não representa homologação jurídica, matemática ou concessão oficial."
        ),
    }


def coeficiente_ec103(tempo_dias: int, sexo: str) -> Decimal:
    """Coeficiente do art. 26, § 2º, da EC 103/2019.

    O texto constitucional não estabelece teto de 100% para o coeficiente
    dos casos ali enumerados (incluídas as regras dos arts. 15, 16, 18 e 19).
    O resultado final do benefício continua limitado ao teto do RGPS na DIB.
    Para mulheres filiadas ao RGPS, o § 5º aplica o excedente sobre 15 anos;
    para homens, o § 2º usa 20 anos.
    """
    anos = Decimal(tempo_dias) / Decimal("365.2425")
    excedente = max(
        Decimal(0),
        anos - (Decimal(15) if sexo == "F" else Decimal(20)),
    )
    return Decimal("0.60") + excedente * Decimal("0.02")

def fator_previdenciario(tempo_anos: Decimal, idade_anos: Decimal, expectativa_sobrevida: Decimal, aliquota: Decimal=Decimal("0.31")) -> Decimal:
    if expectativa_sobrevida <= 0: raise ValueError("Expectativa de sobrevida deve ser positiva")
    return (tempo_anos*aliquota/expectativa_sobrevida)*(1+(idade_anos+tempo_anos*aliquota)/100)

def tempo_para_fator_previdenciario(
    tempo_dias: int,
    sexo: str,
    professor_exclusivo: bool = False,
) -> Decimal:
    """Aplica os acréscimos de tempo do art. 29, § 9º, da Lei 8.213/1991.

    A regra acrescenta cinco anos para mulheres; para magistério exercido
    exclusivamente nas funções legalmente descritas, acrescenta cinco anos
    para professor e dez anos para professora. O acréscimo do professor é
    alternativo ao acréscimo geral da mulher, não cumulativo.
    """
    if isinstance(tempo_dias, bool) or not isinstance(tempo_dias, int) or tempo_dias < 0:
        raise ValueError("Tempo de contribuição em dias deve ser um inteiro não negativo.")
    sexo_limpo = str(sexo or "").upper()
    if sexo_limpo not in {"M", "F"}:
        raise ValueError("Sexo deve ser M ou F para aplicar o art. 29, § 9º.")
    if not isinstance(professor_exclusivo, bool):
        raise ValueError("A confirmação de magistério exclusivo deve ser booleana.")

    tempo_anos = Decimal(tempo_dias) / Decimal("365.2425")
    if professor_exclusivo:
        acrescimo = Decimal("10") if sexo_limpo == "F" else Decimal("5")
    else:
        acrescimo = Decimal("5") if sexo_limpo == "F" else Decimal("0")
    return tempo_anos + acrescimo


def fator_previdenciario_rgps(
    tempo_dias: int,
    idade_anos: Decimal,
    expectativa_sobrevida: Decimal,
    sexo: str,
    professor_exclusivo: bool = False,
) -> Decimal:
    """Calcula o fator com os acréscimos de tempo do art. 29, § 9º.

    A alíquota legal do Anexo da Lei 8.213/1991 é fixa em 0,31. A expectativa
    de sobrevida deve vir da tábua completa do IBGE aplicável ao fato gerador
    e à idade exata conforme a metodologia oficial. Esta função não busca nem
    interpola a tábua e não libera RMI por si só.
    """
    try:
        idade = Decimal(str(idade_anos))
        expectativa = Decimal(str(expectativa_sobrevida))
    except Exception as exc:
        raise ValueError("Idade e expectativa de sobrevida devem ser numéricas.") from exc
    if not idade.is_finite() or idade < 0:
        raise ValueError("Idade deve ser um número finito não negativo.")
    if not expectativa.is_finite() or expectativa <= 0:
        raise ValueError("Expectativa de sobrevida deve ser positiva e finita.")

    tempo_ajustado = tempo_para_fator_previdenciario(
        tempo_dias, sexo, professor_exclusivo
    )
    return fator_previdenciario(
        tempo_ajustado,
        idade,
        expectativa,
        Decimal("0.31"),
    )


def _years_days(dias:int)->Decimal: return Decimal(dias)/Decimal("365.2425")
def idade_decimal(nascimento: str, na_data: str) -> Decimal:
    """Idade cronológica em fração de anos, sem truncar anos completos."""
    dias = (_d(na_data) - _d(nascimento)).days
    if dias < 0:
        raise ValueError("A data de referência não pode ser anterior ao nascimento.")
    return Decimal(dias) / Decimal("365.2425")


def _meets_minimum_age(nascimento: str, na_data: str, idade_minima: Decimal) -> bool:
    """Compara idade mínima legal usando aniversário e meses de calendário.

    Isso evita que a conversão aproximada de dias/365,2425 atrase ou antecipe
    a aquisição de idades de 6 em 6 meses.
    """
    birth = _d(nascimento)
    reference = _d(na_data)
    months_decimal = idade_minima * Decimal(12)
    if months_decimal != months_decimal.to_integral_value():
        raise ValueError("A idade mínima legal deve ser expressa em meses inteiros.")
    months = int(months_decimal)
    year = birth.year + (birth.month - 1 + months) // 12
    month = (birth.month - 1 + months) % 12 + 1
    day = min(birth.day, calendar.monthrange(year, month)[1])
    return reference >= date(year, month, day)


def _points_requirement(sexo: str, ano: int) -> Decimal:
    """Pontuação anual da transição do art. 15 da EC 103/2019 (RGPS)."""
    if sexo == "F":
        return Decimal(min(100, 86 + max(0, ano - 2019)))
    return Decimal(min(105, 96 + max(0, ano - 2019)))


def _progressive_age(sexo: str, ano: int) -> Decimal:
    """Idade mínima anual da transição do art. 16 da EC 103/2019 (RGPS)."""
    base = Decimal(62 if sexo == "F" else 65)
    inicio = Decimal(56 if sexo == "F" else 61)  # marco inicial de 2019
    return min(base, inicio + Decimal("0.5") * Decimal(max(0, ano - 2019)))


def _age_transition_art18(sexo: str, ano: int) -> Decimal:
    """Idade mínima da transição etária do art. 18 da EC 103/2019 (RGPS)."""
    if sexo == "F":
        return min(
            Decimal("62"),
            Decimal("60") + Decimal("0.5") * Decimal(max(0, ano - 2019)),
        )
    return Decimal("65")


def avaliar_regras(segurado: Segurado, periodos: list[Periodo], salarios: list[Salario], der: str,
                   salario_minimo_por_competencia: Optional[dict[str,int]]=None,
                   expectativa_sobrevida: Optional[Decimal]=None,
                   regra_anual: Optional[dict]=None,
                   teto_por_competencia: Optional[dict[str,int]]=None,
                   fim_pbc: Optional[str]=None,
                   pbc_media_habilitada: bool=True,
                   piso_beneficio_centavos: Optional[int]=None,
                   teto_beneficio_centavos: Optional[int]=None,
                   converter_especial: bool=False) -> list[ResultadoRegra]:
    """Avalia regras urbanas gerais na DER informada, sem presumir contribuição futura.

    A elegibilidade é uma triagem baseada nos dados fornecidos. A RMI permanece
    bloqueada sem fatores oficiais completos, tetos históricos e piso/teto do
    benefício na competência da DIB.
    """
    _d(der)  # valida a data
    pbc_end = _d(fim_pbc).isoformat() if fim_pbc else fim_mes_anterior(der)
    max_pbc_end = fim_mes_anterior(der)
    if _d(pbc_end) > _d(max_pbc_end):
        raise ValueError("O término do PBC não pode ultrapassar o mês anterior à data-base informada.")
    minimo = salario_minimo_por_competencia or {}
    piso_beneficio = (
        int(piso_beneficio_centavos)
        if piso_beneficio_centavos is not None else None
    )
    teto_beneficio = (
        int(teto_beneficio_centavos)
        if teto_beneficio_centavos is not None else None
    )
    if piso_beneficio is not None and piso_beneficio <= 0:
        raise ValueError("O piso do benefício deve ser positivo.")
    if teto_beneficio is not None and teto_beneficio <= 0:
        raise ValueError("O teto do benefício deve ser positivo.")
    if (
        piso_beneficio is not None
        and teto_beneficio is not None
        and teto_beneficio < piso_beneficio
    ):
        raise ValueError("O teto do benefício não pode ser inferior ao piso.")
    limites_beneficio_completos = (
        piso_beneficio is not None
        and teto_beneficio is not None
    )
    sexo = segurado.sexo.upper()
    if sexo not in {"M", "F"}:
        raise ValueError("Sexo deve ser M ou F para avaliar as regras gerais.")

    idade, _, _ = idade_em(segurado.nascimento, der)
    idade_exata = idade_decimal(segurado.nascimento, der)
    dias = dias_contribuicao(periodos, der, converter_especial, sexo)
    anos = _years_days(dias)
    points = idade_exata + anos

    corte_reforma = (REFORMA - timedelta(days=1)).isoformat()
    periodos_ate_reforma = [
        Periodo(
            p.inicio,
            min(p.fim or corte_reforma, corte_reforma),
            p.categoria,
            p.especial_grau,
            p.contar,
            p.observacao,
            p.especial_conversao_confirmada,
        )
        for p in periodos
        if _d(p.inicio) <= _d(corte_reforma)
    ]
    dias_pre = dias_contribuicao(periodos_ate_reforma, corte_reforma, converter_especial, sexo)
    tempo_pre = _years_days(dias_pre)
    car = carencia_meses(salarios, minimo, der)

    # Para verificar direito adquirido, a carência deve estar implementada até
    # o último dia anterior à EC 103. Novembro/2019 fica fora desta contagem
    # conservadora, pois a reforma entrou em vigor em 13/11/2019.
    car_pre = carencia_meses(salarios, minimo, "2019-10-31")
    idade_reforma = idade_decimal(segurado.nascimento, corte_reforma)
    # As regras de transição e o direito adquirido pressupõem filiação ao RGPS
    # até 12/11/2019. Não presumir esse requisito quando a data é desconhecida.
    filiado_ate_reforma = bool(
        segurado.primeira_filiacao
        and _d(segurado.primeira_filiacao) < REFORMA
    )
    filiado_pos_reforma_confirmado = bool(
        segurado.primeira_filiacao
        and _d(segurado.primeira_filiacao) >= REFORMA
    )
    filiacao_transitoria_obs = [] if filiado_ate_reforma else [
        "Não foi confirmada filiação ao RGPS até 12/11/2019. As regras de transição e o direito adquirido não podem ser marcados como preenchidos sem essa comprovação."
    ]

    tetos = teto_por_competencia or {}
    valid_salaries = [
        s for s in salarios
        if s.valido and not s.descartar and "1994-07" <= s.competencia <= pbc_end[:7]
        and int(s.valor_centavos) > 0
    ]
    salary_totals_by_month: dict[str, int] = {}
    for salary in valid_salaries:
        salary_totals_by_month[salary.competencia] = (
            salary_totals_by_month.get(salary.competencia, 0)
            + int(salary.valor_centavos)
        )
    minimum_data_complete = all(
        competence < "2019-11" or competence in minimo
        for competence in salary_totals_by_month
    )
    minimum_adjustments_pending = sorted(
        competence
        for competence, total in salary_totals_by_month.items()
        if competence >= "2019-11"
        and (
            competence not in minimo
            or total < int(minimo[competence])
        )
    )
    correction_complete = (
        pbc_media_habilitada
        and bool(valid_salaries)
        and all(s.indice_correcao is not None for s in valid_salaries)
        and all(s.competencia in tetos for s in valid_salaries)
        and minimum_data_complete
        and not minimum_adjustments_pending
    )
    if correction_complete:
        media100 = media_beneficio(
            salarios, pbc_end, "100", teto_por_competencia=tetos
        )
        # Direito adquirido anterior à EC 103: PBC encerrado no mês anterior
        # à reforma, sem incluir remunerações posteriores na média histórica.
        media80 = media_beneficio(
            salarios, min(pbc_end, "2019-10-31"), "80", teto_por_competencia=tetos
        )
    else:
        media100 = None
        media80 = None

    missing_minimum = sorted({
        s.competencia for s in salarios
        if s.valido and not s.descartar and "2019-11" <= s.competencia <= pbc_end[:7]
        and s.competencia not in minimo
    })
    out: list[ResultadoRegra] = []

    def add(nome, ok, media, coef=None, fator=None, obs=None, rmi_enabled=True):
        rmi = None
        if (
            rmi_enabled
            and bool(ok)
            and media is not None
            and limites_beneficio_completos
        ):
            valor = Decimal(media)
            if coef is not None:
                valor *= coef
            if fator is not None:
                valor *= fator
            valor_centavos = int(
                valor.quantize(Decimal("1"), rounding=ROUND_HALF_UP)
            )
            # Piso e teto se referem ao mês da DIB, não aos salários de cada
            # competência do PBC (estes já foram limitados separadamente).
            rmi = max(
                piso_beneficio,
                min(teto_beneficio, valor_centavos),
            )
        observations = list(obs or [])
        if (
            rmi_enabled
            and bool(ok)
            and media is not None
            and not limites_beneficio_completos
        ):
            faltantes = []
            if piso_beneficio is None:
                faltantes.append("piso previdenciário")
            if teto_beneficio is None:
                faltantes.append("teto RGPS")
            observations.append(
                "RMI não calculada: falta(m) " + " e ".join(faltantes)
                + " oficial(is) na competência da DIB/referência. A média permanece "
                "apenas como prévia e não representa valor definitivo."
            )
        if not pbc_media_habilitada:
            observations.append(
                "Média corrigida e RMI bloqueadas: o marco selecionado não possui cálculo de média "
                "segregado para esta hipótese, ou a data do evento está ausente/incompatível. "
                "Apenas a prévia de tempo e carência permanece disponível."
            )
        if not correction_complete:
            observations.append(
                "Média corrigida e RMI não calculadas: faltam fatores oficiais MPS por referência da DIB, "
                "tetos RGPS e/ou validações das competências para todo o período básico de cálculo."
            )
        if missing_minimum:
            observations.append(
                "Carência conservadora: falta tabela de salário mínimo para competências posteriores a 10/2019, "
                "incluindo " + ", ".join(missing_minimum[:6]) + ("…" if len(missing_minimum) > 6 else ".")
            )
        if minimum_adjustments_pending:
            observations.append(
                "Média/RMI bloqueadas: há competências posteriores a 10/2019 sem salário mínimo de referência "
                "ou com soma de salários concomitantes abaixo do mínimo. Analise complementação, agrupamento "
                "ou utilização, sem presumir ajuste automático: "
                + ", ".join(minimum_adjustments_pending[:8])
                + ("…" if len(minimum_adjustments_pending) > 8 else ".")
            )
        out.append(ResultadoRegra(
            nome, bool(ok), der if ok else None, dias, idade, points,
            media, coef, fator, rmi, observations,
        ))

    tmin = Decimal(30 if sexo == "F" else 35)
    # Direito adquirido: condições e filiação comprovadas até 12/11/2019.
    tc_ok = filiado_ate_reforma and tempo_pre >= tmin and car_pre >= 180
    add(
        "Direito adquirido — tempo de contribuição",
        tc_ok,
        media80,
        None,
        None,
        [
            f"Tempo apurado até 12/11/2019: {tempo_pre:.4f} anos; carência conservadora até 10/2019: {car_pre} meses.",
            "A aplicação do fator previdenciário e da regra de pontos 85/95 exige análise específica; RMI não liberada nesta versão.",
        ] + filiacao_transitoria_obs,
        rmi_enabled=False,
    )

    idade_ant = Decimal(60 if sexo == "F" else 65)
    idade_adquirida_ok = (
        filiado_ate_reforma
        and _meets_minimum_age(segurado.nascimento, corte_reforma, idade_ant)
        and car_pre >= 180
    )
    add(
        "Direito adquirido — aposentadoria por idade",
        idade_adquirida_ok,
        media80,
        None,
        None,
        [
            f"Idade em 12/11/2019: {idade_reforma:.4f} anos; carência conservadora até 10/2019: {car_pre} meses.",
            "Coeficiente e cálculo histórico não são exibidos sem validação integral da média e do histórico contributivo.",
        ] + filiacao_transitoria_obs,
        rmi_enabled=False,
    )

    ano_der = _d(der).year
    pontos_req = Decimal(str(regra_anual["pontos_minimos"])) if regra_anual else _points_requirement(sexo, ano_der)
    fonte_regra = []
    if regra_anual:
        fonte_regra.append(
            f"Fundamento legal: {regra_anual.get('fundamento_legal', 'EC 103/2019')}; "
            f"fonte normativa: {regra_anual.get('fonte_legal_titulo', 'EC 103/2019')} "
            f"({regra_anual.get('fonte_legal_url', '')}); cronograma oficial: "
            f"{regra_anual.get('fonte_titulo', 'fonte oficial cadastrada')} "
            f"({regra_anual.get('fonte_url', '')})."
        )
    add(
        f"Transição — pontos ({ano_der})",
        filiado_ate_reforma and anos >= tmin and points >= pontos_req and car >= 180,
        media100,
        coeficiente_ec103(dias, sexo),
        None,
        [f"Exigência em {ano_der}: {pontos_req} pontos e {int(tmin)} anos de contribuição. Pontuação usa idade e tempo em frações de dias."] + fonte_regra + filiacao_transitoria_obs,
    )

    idade_req = Decimal(str(regra_anual["idade_progressiva"])) if regra_anual else _progressive_age(sexo, ano_der)
    add(
        f"Transição — idade mínima progressiva ({ano_der})",
        filiado_ate_reforma and anos >= tmin and _meets_minimum_age(segurado.nascimento, der, idade_req) and car >= 180,
        media100,
        coeficiente_ec103(dias, sexo),
        None,
        [f"Idade mínima em {ano_der}: {idade_req} anos; tempo mínimo: {int(tmin)} anos."] + fonte_regra + filiacao_transitoria_obs,
    )

    # Pedágio de 50%: reservado a quem estava a menos de dois anos do tempo
    # mínimo na data de entrada em vigor da EC 103/2019.
    faltava = max(Decimal(0), tmin - tempo_pre)
    ped50_ok = (
        filiado_ate_reforma
        and Decimal(0) < faltava < Decimal(2)
        and anos >= tmin + faltava * Decimal("0.5")
        and car >= 180
    )
    add(
        "Transição — pedágio de 50%",
        ped50_ok,
        media100,
        None,
        None,
        [f"Tempo faltante em 12/11/2019: {faltava:.4f} anos; adicional de 50% do período faltante.", "Fator previdenciário não é calculado nesta versão."] + filiacao_transitoria_obs,
        rmi_enabled=False,
    )

    idade_ped100 = Decimal(57 if sexo == "F" else 60)
    ped100_ok = filiado_ate_reforma and anos >= tmin + faltava and _meets_minimum_age(segurado.nascimento, der, idade_ped100) and car >= 180
    add(
        "Transição — pedágio de 100%",
        ped100_ok,
        media100,
        None,
        None,
        [f"Tempo faltante em 12/11/2019: {faltava:.4f} anos; adicional de 100% do período faltante.", f"Idade mínima: {idade_ped100} anos; coeficiente de 100% da média corrigida."] + filiacao_transitoria_obs,
    )

    idade_art18 = _age_transition_art18(sexo, ano_der)
    add(
        f"Transição — aposentadoria por idade (art. 18, {ano_der})",
        filiado_ate_reforma
        and _meets_minimum_age(segurado.nascimento, der, idade_art18)
        and anos >= Decimal("15")
        and car >= 180,
        media100,
        coeficiente_ec103(dias, sexo),
        None,
        [
            f"Idade mínima no ano de {ano_der}: {idade_art18} anos; tempo mínimo: 15 anos; carência: 180 meses.",
            "Exige filiação ao RGPS até 12/11/2019 confirmada por vínculo revisado. A idade feminina aumenta 6 meses por ano desde 2020 até 62 anos.",
        ] + filiacao_transitoria_obs,
    )

    idade_perm = Decimal(62 if sexo == "F" else 65)
    tempo_perm = Decimal(15 if sexo == "F" else 20)
    permanente_obs = [] if filiado_pos_reforma_confirmado else [
        "A regra permanente do art. 19 exige primeira filiação ao RGPS após 12/11/2019 documentalmente confirmada; sem essa prova, a regra não é marcada como preenchida."
    ]
    add(
        "Regra permanente — aposentadoria urbana por idade (art. 19)",
        filiado_pos_reforma_confirmado
        and _meets_minimum_age(segurado.nascimento, der, idade_perm)
        and anos >= tempo_perm
        and car >= 180,
        media100,
        coeficiente_ec103(dias, sexo),
        None,
        [
            f"Idade mínima: {idade_perm} anos; tempo mínimo: {tempo_perm} anos; carência: 180 meses.",
            "Coeficiente do art. 26, §§ 2º e 5º, sem limitador artificial de 100%; a renda mensal final respeita o teto RGPS da DIB.",
        ] + permanente_obs,
    )

    if expectativa_sobrevida is None:
        for r in out:
            if "fator previdenciário" in " ".join(r.observacoes).lower():
                r.observacoes.append("Fator não calculado: falta tábua IBGE integral para a idade exata e a data de referência.")
    return out

def otimizar_descarte(salarios: list[Salario], der: str, tempo_dias: int, tempo_minimo_dias: int) -> dict:
    """Testa descarte crescente de menores salários; respeita margem temporal informada.

    O chamador deve fornecer tempo_dias e tempo_minimo_dias já apurados segundo a regra.
    Não descarta meses necessários à carência: essa validação adicional cabe ao chamador.
    """
    base=media_beneficio(salarios,der,"100",False)
    if base is None: return {"media_original":None,"media_otimizada":None,"descartes":[],"observacao":"Sem salários válidos."}
    margem=max(0,tempo_dias-tempo_minimo_dias)
    candidatos=sorted([s for s in salarios if s.valido and not s.descartar and s.competencia<=der[:7]],key=lambda x:x.valor_centavos)
    melhor=base; escolhidos=[]
    # Uma competência descartada pode retirar no máximo um mês de tempo; limite conservador.
    for s in candidatos[:margem//30]:
        s.descartar=True
        nova=media_beneficio(salarios,der,"100",True)
        if nova is not None and nova>melhor: melhor=nova; escolhidos.append(s.competencia)
        else: s.descartar=False
    for s in salarios:
        if s.competencia not in escolhidos: s.descartar=False
    return {"media_original":base,"media_otimizada":melhor,"descartes":escolhidos,"observacao":"Otimização preliminar. Exige revalidação de carência, tempo mínimo e coeficiente na regra concreta."}

def resultado_json(resultados: list[ResultadoRegra]) -> str:
    return json.dumps([asdict(r) for r in resultados],ensure_ascii=False,default=str,indent=2)
