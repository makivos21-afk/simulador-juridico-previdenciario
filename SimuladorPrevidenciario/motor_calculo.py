"""Motor previdenciário RGPS — núcleo de regras e cálculos.

Versão 0.5.1. Datas em ISO (AAAA-MM-DD), valores monetários em centavos.
Este módulo é ferramenta de simulação: não substitui análise documental,
reconhecimento administrativo/judicial nem cálculo oficial do INSS.
"""
from __future__ import annotations
from dataclasses import dataclass, asdict
from datetime import date, timedelta
import calendar
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from typing import Any, Optional, Iterable
import json

VERSAO_MOTOR = "0.5.1"
DIAS_POR_ANO_RGPS = Decimal("365")
REFORMA = date(2019, 11, 13)
DATA_LIMITE_ART142 = date(1991, 7, 24)
TABELA_CARENCIA_ART142 = {
    1991: 60, 1992: 60, 1993: 66, 1994: 72, 1995: 78,
    1996: 90, 1997: 96, 1998: 102, 1999: 108, 2000: 114,
    2001: 120, 2002: 126, 2003: 132, 2004: 138, 2005: 144,
    2006: 150, 2007: 156, 2008: 162, 2009: 168, 2010: 174,
    2011: 180,
}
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
    # A categoria legal é mantida separada da categoria genérica do vínculo.
    # None preserva compatibilidade de chamadas antigas do motor; a integração
    # com o CNIS sempre fornece categoria explícita, inclusive NAO_IDENTIFICADA.
    tipo_filiado: Optional[str] = None
    inicio_vinculo: Optional[str] = None
    carencia_confirmada: bool = False

    def __post_init__(self) -> None:
        if isinstance(self.valor_centavos, bool) or self.valor_centavos is None:
            raise ValueError("Salário deve ser um inteiro não negativo em centavos.")
        try:
            parsed = Decimal(str(self.valor_centavos).strip())
        except (InvalidOperation, TypeError, ValueError) as exc:
            raise ValueError("Salário deve ser um inteiro não negativo em centavos.") from exc
        if (
            not parsed.is_finite()
            or parsed < 0
            or parsed != parsed.to_integral_value()
        ):
            raise ValueError("Salário deve ser um inteiro não negativo em centavos.")
        self.valor_centavos = int(parsed)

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

def identificar_sobreposicoes_especial_graus(
    periodos: Iterable[Periodo],
    ate: str,
) -> list[dict[str, Any]]:
    """Identifica trechos simultâneos de conversão confirmada com graus distintos."""
    limite = min(_d(ate), DATA_LIMITE_CONVERSAO_ESPECIAL)
    spans: list[tuple[date, date, int]] = []
    for periodo in periodos:
        if (
            not periodo.contar
            or periodo.categoria != "ESPECIAL"
            or not periodo.especial_conversao_confirmada
            or periodo.especial_grau not in {15, 20, 25}
        ):
            continue
        inicio = _d(periodo.inicio)
        fim = min(_d(periodo.fim) if periodo.fim else limite, limite)
        if inicio <= fim:
            spans.append((inicio, fim, int(periodo.especial_grau)))

    overlaps: set[tuple[str, str, int, int]] = set()
    for index, (inicio, fim, grau) in enumerate(spans):
        for outro_inicio, outro_fim, outro_grau in spans[index + 1:]:
            if grau == outro_grau:
                continue
            sobre_inicio = max(inicio, outro_inicio)
            sobre_fim = min(fim, outro_fim)
            if sobre_inicio <= sobre_fim:
                overlaps.add((
                    sobre_inicio.isoformat(),
                    sobre_fim.isoformat(),
                    min(grau, outro_grau),
                    max(grau, outro_grau),
                ))
    return [
        {
            "data_inicio": inicio,
            "data_fim": fim,
            "graus": [grau_a, grau_b],
            "motivo": "sobreposição de períodos especiais confirmados com graus diferentes",
        }
        for inicio, fim, grau_a, grau_b in sorted(overlaps)
    ]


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
    eventos: dict[date, list[tuple[Decimal, int, Optional[int]]]] = {}

    def adicionar_intervalo(
        inicio: date,
        fim: date,
        multiplicador: Decimal,
        grau_especial: Optional[int] = None,
    ) -> None:
        if inicio > fim:
            return
        fim_exclusivo = fim + timedelta(days=1)
        eventos.setdefault(inicio, []).append((multiplicador, 1, grau_especial))
        eventos.setdefault(fim_exclusivo, []).append((multiplicador, -1, grau_especial))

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
                adicionar_intervalo(
                    inicio, fim_convertivel, multiplicador,
                    grau_especial=int(periodo.especial_grau),
                )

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

    # A união nunca duplica dias. Graus especiais distintos concomitantes
    # não recebem multiplicador automático no trecho ambíguo.
    datas = sorted(eventos)
    ativos: dict[Decimal, int] = {}
    graus_ativos: dict[int, int] = {}
    total_dias = Decimal(0)
    for indice, data_atual in enumerate(datas):
        for multiplicador, delta, grau_especial in eventos[data_atual]:
            quantidade = ativos.get(multiplicador, 0) + delta
            if quantidade > 0:
                ativos[multiplicador] = quantidade
            else:
                ativos.pop(multiplicador, None)
            if grau_especial is not None:
                quantidade_grau = graus_ativos.get(grau_especial, 0) + delta
                if quantidade_grau > 0:
                    graus_ativos[grau_especial] = quantidade_grau
                else:
                    graus_ativos.pop(grau_especial, None)

        if indice + 1 >= len(datas):
            continue
        proxima_data = datas[indice + 1]
        if ativos and proxima_data > data_atual:
            dias_trecho = (proxima_data - data_atual).days
            graus_concomitantes = sum(
                1 for quantidade in graus_ativos.values() if quantidade > 0
            )
            multiplicador_trecho = Decimal("1") if graus_concomitantes > 1 else max(ativos)
            total_dias += Decimal(dias_trecho) * multiplicador_trecho

    return int(total_dias)

def analisar_tempo_contribuicao(
    periodos: Iterable[Periodo],
    salarios: Iterable[Salario],
    salario_minimo_por_competencia: dict[str, int],
    ate: str,
    converter_especial: bool = False,
    sexo: str = "M",
) -> dict[str, Any]:
    """Apura o tempo RGPS sem presumir competências pós-EC103 abaixo do mínimo.

    Até 12/11/2019, mantém a contagem de data a data e as conversões
    expressamente confirmadas. A partir de 13/11/2019, inclusive a competência
    11/2019, conta cada competência uma única vez como 30 dias, desde que a
    soma dos salários de contribuição válidos alcance o mínimo mensal
    (IN PRES/INSS 128/2022, art. 206, §§ 1º e 2º, na redação vigente).
    Competências sem salário válido, com salário abaixo do mínimo ou sem piso
    oficial ficam pendentes e não aumentam o tempo confirmado. Complementação,
    agrupamento e utilização de excedente não são simulados automaticamente
    nesta etapa.
    """
    limite = _d(ate)
    sexo_limpo = str(sexo or "").upper()
    if sexo_limpo not in {"M", "F"}:
        raise ValueError("Sexo deve ser M ou F para apurar tempo de contribuição.")
    corte_pre_reforma = REFORMA - timedelta(days=1)
    competencia_limite = limite.strftime("%Y-%m")

    periodos = list(periodos)
    salarios = list(salarios)
    sobreposicoes_especial_graus_pendentes = (
        identificar_sobreposicoes_especial_graus(periodos, limite.isoformat())
        if converter_especial else []
    )

    # A parte anterior à Reforma continua sendo contada de data a data.
    dias_pre = 0
    if limite <= corte_pre_reforma:
        dias_pre = dias_contribuicao(
            periodos, limite.isoformat(), converter_especial, sexo_limpo
        )
    else:
        periodos_pre: list[Periodo] = []
        for periodo in periodos:
            if not periodo.contar:
                continue
            inicio = _d(periodo.inicio)
            if inicio > corte_pre_reforma:
                continue
            fim_original = _d(periodo.fim) if periodo.fim else corte_pre_reforma
            fim = min(fim_original, corte_pre_reforma)
            if fim < inicio:
                continue
            periodos_pre.append(Periodo(
                inicio.isoformat(),
                fim.isoformat(),
                periodo.categoria,
                periodo.especial_grau,
                periodo.contar,
                periodo.observacao,
                periodo.especial_conversao_confirmada,
            ))
        dias_pre = dias_contribuicao(
            periodos_pre,
            corte_pre_reforma.isoformat(),
            converter_especial,
            sexo_limpo,
        )

    # Pós-Reforma, uma competência vale 30 dias, mesmo em mês parcial,
    # desde que haja atividade abrangida e remuneração mensal igual ao mínimo.
    competencias_candidatas: set[str] = set()
    inicio_pos_reforma = REFORMA
    for periodo in periodos:
        if not periodo.contar:
            continue
        inicio_original = _d(periodo.inicio)
        fim_original = _d(periodo.fim) if periodo.fim else limite
        inicio = max(inicio_original, inicio_pos_reforma)
        fim = min(fim_original, limite)
        if inicio > fim:
            continue
        competencia_atual = date(inicio.year, inicio.month, 1)
        ultima_competencia = date(fim.year, fim.month, 1)
        while competencia_atual <= ultima_competencia:
            competencias_candidatas.add(competencia_atual.strftime("%Y-%m"))
            if competencia_atual.month == 12:
                competencia_atual = date(competencia_atual.year + 1, 1, 1)
            else:
                competencia_atual = date(
                    competencia_atual.year, competencia_atual.month + 1, 1
                )

    totais_por_competencia: dict[str, int] = {}
    categorias_nao_confirmadas: dict[str, set[str]] = {}
    categorias_temporais_validas = {
        "EMPREGADO",
        "EMPREGADO_DOMESTICO",
        "TRABALHADOR_AVULSO",
        "CONTRIBUINTE_INDIVIDUAL",
        "FACULTATIVO",
        "SEGURADO_ESPECIAL_FACULTATIVO",
    }
    for salario in salarios:
        competencia = str(salario.competencia or "")
        valor = int(salario.valor_centavos)
        if not (
            salario.valido
            and not salario.descartar
            and valor > 0
            and "2019-11" <= competencia <= competencia_limite
        ):
            continue

        categoria = _normalizar_categoria_carencia(salario.tipo_filiado)
        # Chamadas antigas do motor puro podem omitir tipo_filiado; esse modo
        # permanece compatível. Na integração do CNIS a categoria ausente é
        # explícita (NAO_IDENTIFICADA) e não pode comprovar tempo pós-Reforma.
        if salario.tipo_filiado is not None and categoria not in categorias_temporais_validas:
            categorias_nao_confirmadas.setdefault(competencia, set()).add(
                categoria or "NAO_IDENTIFICADA"
            )
            continue

        totais_por_competencia[competencia] = (
            totais_por_competencia.get(competencia, 0) + valor
        )

    competencias_validas: list[str] = []
    competencias_pendentes: list[dict[str, str]] = []
    for competencia in sorted(competencias_candidatas):
        total = totais_por_competencia.get(competencia, 0)
        minimo_bruto = salario_minimo_por_competencia.get(competencia)
        minimo = _positive_integer_value(minimo_bruto)
        categorias_pendentes_mes = sorted(categorias_nao_confirmadas.get(competencia, set()))
        if minimo is None:
            motivo = (
                "salário mínimo oficial da competência não cadastrado"
                if minimo_bruto is None
                else "salário mínimo oficial da competência inválido (não é inteiro positivo em centavos)"
            )
        elif total >= minimo:
            competencias_validas.append(competencia)
            continue
        elif categorias_pendentes_mes:
            motivo = (
                "há remuneração em categoria previdenciária não confirmada "
                f"({', '.join(categorias_pendentes_mes)}); revisar o vínculo antes de usar o valor no tempo"
            )
        elif total <= 0:
            motivo = "não há remuneração positiva revisada para a competência"
        else:
            motivo = (
                f"somatório salarial abaixo do mínimo ({total} < {minimo} centavos); "
                "analisar complementação, agrupamento ou utilização"
            )
        competencias_pendentes.append({
            "competencia": competencia,
            "motivo": motivo,
            "salarios_centavos": str(total),
            "minimo_centavos": str(minimo) if minimo is not None else "",
            "categorias_nao_confirmadas": categorias_pendentes_mes,
        })

    dias_pos = 30 * len(competencias_validas)
    return {
        "dias": dias_pre + dias_pos,
        "dias_pre_reforma": dias_pre,
        "dias_pos_reforma": dias_pos,
        "competencias_candidatas_pos_reforma": sorted(competencias_candidatas),
        "competencias_validas_pos_reforma": competencias_validas,
        "competencias_pendentes_pos_reforma": competencias_pendentes,
        "sobreposicoes_especial_graus_pendentes": sobreposicoes_especial_graus_pendentes,
        "tem_pendencias": bool(competencias_pendentes),
    }


def _normalizar_categoria_carencia(value: Optional[str]) -> Optional[str]:
    raw = str(value or "").strip().upper()
    if not raw:
        return None
    aliases = {
        "DOMESTICO": "EMPREGADO_DOMESTICO",
        "EMPREGADO DOMESTICO": "EMPREGADO_DOMESTICO",
        "AVULSO": "TRABALHADOR_AVULSO",
        "EMPREGADO": "EMPREGADO",
        "TRABALHADOR AVULSO": "TRABALHADOR_AVULSO",
        "CONTRIBUINTE INDIVIDUAL": "CONTRIBUINTE_INDIVIDUAL",
        "CONTRIBUINTE_INDIVIDUAL_PRESTADOR_EMPRESA": "CONTRIBUINTE_INDIVIDUAL",
        "CONTRIBUINTE_INDIVIDUAL_PRESTADOR_COOPERATIVA": "CONTRIBUINTE_INDIVIDUAL",
        "MEI": "CONTRIBUINTE_INDIVIDUAL",
        "MICROEMPREENDEDOR INDIVIDUAL": "CONTRIBUINTE_INDIVIDUAL",
        "FACULTATIVO": "FACULTATIVO",
        "SEGURADO_ESPECIAL FACULTATIVO": "SEGURADO_ESPECIAL_FACULTATIVO",
    }
    return aliases.get(raw, raw.replace(" ", "_"))


def analisar_carencia_meses(
    salarios: Iterable[Salario],
    salario_minimo_por_competencia: dict[str, int],
    ate: str,
) -> dict[str, Any]:
    """Apura carência por competência sem confundir salário válido com carência válida.

    IN PRES/INSS 128/2022, art. 189, §§ 7º a 9º:
    - empregado, doméstico e avulso com atividade iniciada antes de 14/11/2019
      podem contar competências até 11/2019 mesmo abaixo do mínimo;
    - contribuinte individual, facultativo e segurado especial que recolhe
      facultativamente dependem do mínimo também antes da Reforma;
    - desde 14/11/2019, o mínimo mensal é exigido para todas as categorias.
    
    Para CI/facultativo, carencia_confirmada é uma validação profissional
    separada da revisão do valor, que pressupõe conferência do primeiro
    recolhimento tempestivo e da regularidade exigida pelo art. 27, II, da
    Lei 8.213/1991. Salários não elegíveis à carência continuam disponíveis
    para a média quando foram revisados.
    """
    limite = str(ate or "").strip()
    if len(limite) < 7:
        raise ValueError("Data limite de carência inválida.")
    limite_competencia = limite[:7]
    competencia_pre_reforma = "2019-11"
    inicio_reforma = date(2019, 11, 14)
    empregados = {"EMPREGADO", "EMPREGADO_DOMESTICO", "TRABALHADOR_AVULSO"}
    individuais = {"CONTRIBUINTE_INDIVIDUAL", "FACULTATIVO", "SEGURADO_ESPECIAL_FACULTATIVO"}
    totais_por_competencia: dict[str, int] = {}
    elegiveis_sem_minimo: set[str] = set()
    legado_pre_reforma: set[str] = set()
    pendencias: dict[str, set[str]] = {}

    def pendente(competencia: str, motivo: str) -> None:
        pendencias.setdefault(competencia, set()).add(motivo)

    for salario in salarios:
        competencia = str(salario.competencia or "")
        if (
            not salario.valido
            or salario.descartar
            or competencia > limite_competencia
            or int(salario.valor_centavos) <= 0
        ):
            continue
        categoria = _normalizar_categoria_carencia(salario.tipo_filiado)
        # Compatibilidade do motor puro: uma chamada antiga sem categoria
        # mantém a regra anterior. A integração do produto não usa esse caminho:
        # ela converte ausência de categoria em NAO_IDENTIFICADA e deixa pendente.
        if categoria is None:
            if competencia <= competencia_pre_reforma:
                # Compatibilidade para o motor puro e cenários antigos que não
                # recebem categoria. A integração do aplicativo nunca usa esse
                # caminho: registros reais sem categoria são NAO_IDENTIFICADA.
                legado_pre_reforma.add(competencia)
            else:
                totais_por_competencia[competencia] = (
                    totais_por_competencia.get(competencia, 0) + int(salario.valor_centavos)
                )
            continue

        if categoria in empregados:
            if competencia <= competencia_pre_reforma:
                try:
                    inicio = date.fromisoformat(str(salario.inicio_vinculo or ""))
                except (TypeError, ValueError):
                    pendente(competencia, "início do vínculo não identificado para aplicar a regra anterior à Reforma")
                    continue
                if competencia < inicio.strftime("%Y-%m"):
                    pendente(
                        competencia,
                        "competência anterior ao início do vínculo associado; exige associação/revisão",
                    )
                    continue
                if inicio < inicio_reforma:
                    # Exceção do art. 189, § 8º: atividade de empregado,
                    # doméstico ou avulso já iniciada antes da EC 103.
                    elegiveis_sem_minimo.add(competencia)
                    continue
            # Desde 14/11/2019, inclusive para empregados, domésticos e avulsos,
            # a competência segue a regra geral de salário mínimo mensal.
            totais_por_competencia[competencia] = (
                totais_por_competencia.get(competencia, 0) + int(salario.valor_centavos)
            )
            continue

        if categoria in individuais:
            if not salario.carencia_confirmada:
                pendente(
                    competencia,
                    "CI/facultativo sem confirmação específica do primeiro recolhimento tempestivo e da regularidade para carência",
                )
                continue
            totais_por_competencia[competencia] = (
                totais_por_competencia.get(competencia, 0) + int(salario.valor_centavos)
            )
            continue

        # Categoria não identificada ou modalidade não abrangida pelo motor urbano.
        pendente(
            competencia,
            f"categoria previdenciária não confirmada para carência ({categoria})",
        )

    meses_validos = set(elegiveis_sem_minimo) | set(legado_pre_reforma)
    for competencia, total_centavos in totais_por_competencia.items():
        minimo_bruto = salario_minimo_por_competencia.get(competencia)
        minimo = _positive_integer_value(minimo_bruto)
        if competencia > competencia_pre_reforma:
            if minimo is None or total_centavos < minimo:
                if minimo_bruto is None:
                    pendente(competencia, "salário mínimo oficial da competência não cadastrado")
                elif minimo is None:
                    pendente(
                        competencia,
                        "salário mínimo oficial da competência inválido (não é inteiro positivo em centavos)",
                    )
                else:
                    pendente(competencia, "somatório mensal abaixo do salário mínimo")
                continue
        elif competencia in elegiveis_sem_minimo or competencia in legado_pre_reforma:
            # O empregado com atividade anterior a 14/11/2019 conta até 11/2019,
            # ainda que o salário esteja abaixo do mínimo (§ 8º). O legado sem
            # categoria preserva a regra conservadora anterior do motor puro.
            continue
        else:
            # CI/facultativo exigem o mínimo mesmo nas competências antigas (§ 9º).
            if minimo is None or total_centavos < minimo:
                if minimo_bruto is None:
                    pendente(competencia, "salário mínimo oficial da competência não cadastrado")
                elif minimo is None:
                    pendente(
                        competencia,
                        "salário mínimo oficial da competência inválido (não é inteiro positivo em centavos)",
                    )
                else:
                    pendente(competencia, "contribuição de CI/facultativo abaixo do mínimo")
                continue
        meses_validos.add(competencia)

    return {
        "meses": len(meses_validos),
        "competencias_validas": sorted(meses_validos),
        "competencias_pendentes": [
            {"competencia": competencia, "motivos": sorted(motivos)}
            for competencia, motivos in sorted(pendencias.items())
            if competencia not in meses_validos
        ],
    }


def carencia_meses(
    salarios: Iterable[Salario],
    salario_minimo_por_competencia: dict[str, int],
    ate: str,
) -> int:
    """Retorna competências únicas legalmente qualificáveis para carência."""
    return int(analisar_carencia_meses(
        salarios, salario_minimo_por_competencia, ate
    )["meses"])


def somar_salarios_concomitantes(
    lancamentos: Iterable[tuple[str, int]],
    teto_por_competencia: Optional[dict[str, int]] = None,
) -> dict[str, int]:
    """Soma remunerações por competência e limita ao teto informado para o mês."""
    totais: dict[str, int] = {}
    for competencia, valor in lancamentos:
        valor_validado = _nonnegative_integer_value(valor)
        if valor_validado is None:
            raise ValueError(
                f"Remuneração da competência {competencia} deve ser um inteiro não negativo em centavos."
            )
        totais[competencia] = totais.get(competencia, 0) + valor_validado
    tetos = teto_por_competencia or {}
    resultado: dict[str, int] = {}
    for competencia, valor in totais.items():
        if competencia not in tetos:
            resultado[competencia] = valor
            continue
        teto = _positive_integer_value(tetos[competencia])
        if teto is None:
            raise ValueError(
                f"Teto RGPS da competência {competencia} deve ser um inteiro positivo em centavos."
            )
        resultado[competencia] = min(valor, teto)
    return resultado


def fim_mes_anterior(data_iso: str) -> str:
    """Último dia do mês anterior à data de referência."""
    data = _d(data_iso)
    return (data.replace(day=1) - timedelta(days=1)).isoformat()


def _positive_integer_value(value: Any) -> Optional[int]:
    """Converte um valor monetário positivo e inteiro; rejeita bool, frações e não finitos."""
    if value is None or isinstance(value, bool):
        return None
    try:
        parsed = Decimal(str(value).strip())
    except (InvalidOperation, TypeError, ValueError):
        return None
    if not parsed.is_finite() or parsed <= 0 or parsed != parsed.to_integral_value():
        return None
    return int(parsed)


def _nonnegative_integer_value(value: Any) -> Optional[int]:
    """Valida centavos inteiros não negativos sem truncar frações ou aceitar bool."""
    if value is None or isinstance(value, bool):
        return None
    try:
        parsed = Decimal(str(value).strip())
    except (InvalidOperation, TypeError, ValueError):
        return None
    if not parsed.is_finite() or parsed < 0 or parsed != parsed.to_integral_value():
        return None
    return int(parsed)


def _positive_correction_factor(value: Any) -> Optional[Decimal]:
    """Normaliza fator monetário positivo e finito; nunca presume fator inválido."""
    if value is None or isinstance(value, bool):
        return None
    try:
        parsed = Decimal(str(value).strip())
    except (InvalidOperation, TypeError, ValueError):
        return None
    if not parsed.is_finite() or parsed <= 0 or parsed > Decimal("1000000000"):
        return None
    return parsed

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
    Em chamadas legadas sem fator, mantém o fator neutro 1; fator informado
    inválido ou teto informado inválido bloqueia a média.
    """
    if percentil not in {"80", "100"}:
        raise ValueError("Percentil deve ser '80' ou '100'.")

    valores: dict[str, int] = {}
    fatores_informados: dict[str, set[Decimal]] = {}
    fatores_ausentes: set[str] = set()
    for salario in salarios:
        competencia = str(salario.competencia or "")
        if (
            not salario.valido
            or (descartar_manual and salario.descartar)
            or competencia < "1994-07"
            or competencia > der[:7]
            or int(salario.valor_centavos) <= 0
        ):
            continue
        valores[competencia] = valores.get(competencia, 0) + int(salario.valor_centavos)
        if salario.indice_correcao is None:
            fatores_ausentes.add(competencia)
            continue
        fator = _positive_correction_factor(salario.indice_correcao)
        if fator is None:
            return None
        fatores_informados.setdefault(competencia, set()).add(fator)

    # Uma competência concomitante não pode misturar um lançamento sem fator
    # com outro corrigido. Também não se escolhe arbitrariamente entre fatores.
    for competencia, fatores_mes in fatores_informados.items():
        if competencia in fatores_ausentes:
            return None
        if len(fatores_mes) > 1:
            raise ValueError(
                f"Fatores de correção divergentes para a competência concomitante {competencia}."
            )

    if not valores:
        return None

    tetos = teto_por_competencia or {}
    vals: list[int] = []
    for competencia, total_centavos in valores.items():
        fator = next(iter(fatores_informados.get(competencia, {Decimal(1)})))
        if competencia in tetos:
            teto = _positive_integer_value(tetos[competencia])
            if teto is None:
                return None
            valor_limitado = min(total_centavos, teto)
        else:
            valor_limitado = total_centavos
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
                "Em 19/11/2026, o STF determinou a suspensão nacional dos processos que discutem "
                "a controvérsia (RE 1.624.991, Tema 1.499). A suspensão processual não equivale "
                "a julgamento do mérito nem define, por si só, o divisor aplicável no cálculo "
                "administrativo ou judicial do benefício. Até a fixação da tese, o sistema não "
                "conclui pela aplicação ou afastamento do divisor mínimo e mantém a RMI bloqueada."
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

    A memória agrega remunerações concomitantes, limita a soma ao teto do mês
    e aplica o fator MPS da referência. Fatores, tetos e mínimos inválidos
    bloqueiam a média e são apontados como pendências por competência.
    """
    if percentil not in {"80", "100"}:
        raise ValueError("Percentil deve ser '80' ou '100'.")
    if divisor_minimo_meses is not None:
        if (
            isinstance(divisor_minimo_meses, bool)
            or not isinstance(divisor_minimo_meses, int)
            or divisor_minimo_meses <= 0
        ):
            raise ValueError("Divisor mínimo deve ser um inteiro positivo.")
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
            "fator_invalido": False,
        })
        grupo["quantidade_lancamentos"] += 1
        grupo["salarios_concomitantes_centavos"] += valor
        if salario.indice_correcao is None:
            grupo["fator_ausente"] = True
            continue
        fator_efetivo = _positive_correction_factor(salario.indice_correcao)
        if fator_efetivo is None:
            grupo["fator_invalido"] = True
            continue
        if grupo["fatores_efetivos"] and grupo["fatores_efetivos"][0] != fator_efetivo:
            raise ValueError(
                f"Fatores de correção divergentes para a competência concomitante {competencia}."
            )
        grupo["fatores_efetivos"].append(fator_efetivo)

    linhas: list[dict[str, Any]] = []
    pendencias: list[str] = []
    for competencia in sorted(grupos):
        grupo = grupos[competencia]
        total = int(grupo["salarios_concomitantes_centavos"])
        motivos: list[str] = []

        teto = None
        if competencia not in tetos:
            motivos.append("Teto histórico do RGPS não cadastrado.")
        else:
            teto = _positive_integer_value(tetos[competencia])
            if teto is None:
                motivos.append("Teto histórico do RGPS inválido; valor não utilizado.")

        fator = grupo["fatores_efetivos"][0] if grupo["fatores_efetivos"] else None
        fator_ausente = bool(grupo["fator_ausente"])
        fator_invalido = bool(grupo["fator_invalido"])
        if fator_ausente:
            motivos.append("Fator oficial MPS ausente para a competência.")
        if fator_invalido:
            motivos.append("Fator oficial MPS inválido (deve ser positivo e finito); média bloqueada.")

        minimo = None
        if competencia >= "2019-11":
            if competencia not in minimos:
                motivos.append("Salário mínimo oficial da competência não cadastrado.")
            else:
                minimo = _positive_integer_value(minimos[competencia])
                if minimo is None:
                    motivos.append("Salário mínimo oficial da competência inválido; valor não utilizado.")
                elif total < minimo:
                    motivos.append("Soma das remunerações concomitantes abaixo do salário mínimo; exige análise de complementação/agrupamento.")

        limitado = min(total, teto) if teto is not None else None
        corrigido = None
        if (
            limitado is not None
            and fator is not None
            and not fator_ausente
            and not fator_invalido
        ):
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
            "fator_correcao": str(fator) if fator is not None and not fator_ausente and not fator_invalido else None,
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

    O tempo do RGPS é convertido em anos de 365 dias, conforme o art. 207,
    parágrafo único, da IN PRES/INSS 128/2022. O coeficiente não recebe teto
    interno de 100%; o valor final do benefício respeita o teto RGPS da DIB.
    Para mulheres filiadas ao RGPS, o § 5º aplica o excedente sobre 15 anos;
    para homens, o § 2º usa 20 anos.
    """
    if isinstance(tempo_dias, bool) or not isinstance(tempo_dias, int) or tempo_dias < 0:
        raise ValueError("Tempo de contribuição em dias deve ser um inteiro não negativo.")
    sexo_limpo = str(sexo or "").strip().upper()
    if sexo_limpo not in {"M", "F"}:
        raise ValueError("Sexo deve ser M ou F para calcular o coeficiente da EC 103/2019.")

    anos = Decimal(tempo_dias) / DIAS_POR_ANO_RGPS
    excedente = max(
        Decimal(0),
        anos - (Decimal(15) if sexo_limpo == "F" else Decimal(20)),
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

    tempo_anos = Decimal(tempo_dias) / DIAS_POR_ANO_RGPS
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


def _years_days(dias: int) -> Decimal:
    """Converte dias em anos de 365 dias, padrão de contagem do RGPS."""
    if isinstance(dias, bool) or not isinstance(dias, int) or dias < 0:
        raise ValueError("A quantidade de dias deve ser um inteiro não negativo.")
    return Decimal(dias) / DIAS_POR_ANO_RGPS


def idade_decimal(nascimento: str, na_data: str) -> Decimal:
    """Converte idade cronológica em dias para fração de anos de 365 dias.

    Na pontuação constitucional, idade e tempo são computados em dias. A
    idade completa em anos/meses/dias para exibição continua em `idade_em`.
    """
    dias = (_d(na_data) - _d(nascimento)).days
    if dias < 0:
        raise ValueError("A data de referência não pode ser anterior ao nascimento.")
    return Decimal(dias) / DIAS_POR_ANO_RGPS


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



def avaliar_carencia_direito_adquirido(
    *,
    nascimento: str,
    primeira_filiacao: str | None,
    periodos: list[Periodo],
    salarios: list[Salario],
    salario_minimo_por_competencia: dict[str, int] | None,
    data_corte: str = "2019-11-12",
    tempo_minimo_anos: Decimal | None = None,
    idade_minima_anos: Decimal | None = None,
    converter_especial: bool = False,
    sexo: str = "M",
    carencia_tem_pendencias: bool = False,
) -> dict[str, Any]:
    """Apura carência exigida no direito adquirido, inclusive a tabela do art. 142.

    A tabela progressiva é aplicada somente a quem tinha inscrição até
    24/07/1991. O ano considerado é aquele em que os demais requisitos da
    regra e a carência progressiva foram implementados conjuntamente.
    Para 2019, a contagem de carência permanece conservadora até 10/2019,
    separada do corte de tempo e idade em 12/11/2019.
    """
    if not isinstance(carencia_tem_pendencias, bool):
        raise ValueError("O indicador de pendências de carência deve ser booleano.")
    if not isinstance(converter_especial, bool):
        raise ValueError("A opção de conversão especial deve ser booleana.")
    sexo_limpo = str(sexo or "").upper()
    if sexo_limpo not in {"M", "F"}:
        raise ValueError("Sexo deve ser M ou F para avaliar direito adquirido.")
    if tempo_minimo_anos is None and idade_minima_anos is None:
        raise ValueError("Informe tempo mínimo ou idade mínima para avaliar a carência.")
    for label, value in (
        ("Tempo mínimo", tempo_minimo_anos),
        ("Idade mínima", idade_minima_anos),
    ):
        if value is not None and (not isinstance(value, Decimal) or not value.is_finite() or value < 0):
            raise ValueError(f"{label} inválido.")
    cutoff = _d(data_corte)
    first = _d(primeira_filiacao) if primeira_filiacao else None
    minimums = salario_minimo_por_competencia or {}

    def competence_cutoff(year_end: date) -> date:
        # O direito adquirido na Reforma é conferido até 12/11; a contagem
        # conservadora de carência para novembro/2019 encerra em outubro.
        if year_end.year == 2019 and year_end.month >= 11:
            return date(2019, 10, 31)
        return year_end

    final_carence_date = competence_cutoff(cutoff)
    final_available = carencia_meses(salarios, minimums, final_carence_date.isoformat())
    if first is None:
        return {
            "status": "PENDENTE_PRIMEIRA_FILIACAO",
            "elegivel": None,
            "art142_aplicavel": None,
            "carencia_meses": final_available,
            "carencia_minima_meses": 180,
            "ano_requisitos_cumpridos": None,
            "data_referencia_carencia": final_carence_date.isoformat(),
            "motivo": "A primeira filiação não foi confirmada; não é possível definir a regra de carência do direito adquirido.",
        }
    if first > cutoff:
        return {
            "status": "NAO_SE_APLICA_DIREITO_ADQUIRIDO",
            "elegivel": False,
            "art142_aplicavel": False,
            "carencia_meses": final_available,
            "carencia_minima_meses": 180,
            "ano_requisitos_cumpridos": None,
            "data_referencia_carencia": final_carence_date.isoformat(),
            "motivo": "A primeira filiação ocorreu após o corte do direito adquirido.",
        }

    use_art142 = first <= DATA_LIMITE_ART142
    if not use_art142:
        satisfied = final_available >= 180
        pending = not satisfied and carencia_tem_pendencias
        return {
            "status": (
                "DIREITO_ADQUIRIDO_CARENCIA_180" if satisfied
                else "PENDENTE_CARENCIA_COM_REGISTROS_NAO_REVISTOS" if pending
                else "CARENCIA_NAO_CUMPRIDA_ATE_REFORMA"
            ),
            "elegivel": True if satisfied else None if pending else False,
            "art142_aplicavel": False,
            "carencia_meses": final_available,
            "carencia_minima_meses": 180,
            "ano_requisitos_cumpridos": cutoff.year if satisfied else None,
            "data_referencia_carencia": final_carence_date.isoformat(),
            "motivo": (
                "Foram identificadas 180 competências de carência até o corte."
                if satisfied else
                "Há registros pendentes que podem alterar a carência; a conclusão permanece suspensa."
                if pending else
                "Para filiação posterior a 24/07/1991, não foi comprovada a carência de 180 competências até a Reforma."
            ),
        }

    last_candidate: dict[str, Any] | None = None
    for year in range(1991, cutoff.year + 1):
        year_end = min(date(year, 12, 31), cutoff)
        carence_end = competence_cutoff(year_end)
        days = dias_contribuicao(
            periodos, year_end.isoformat(),
            converter_especial=converter_especial, sexo=sexo_limpo,
        )
        time_ok = (
            tempo_minimo_anos is None
            or _years_days(days) >= tempo_minimo_anos
        )
        age_ok = (
            idade_minima_anos is None
            or _meets_minimum_age(nascimento, year_end.isoformat(), idade_minima_anos)
        )
        if not time_ok or not age_ok:
            continue
        required = TABELA_CARENCIA_ART142.get(year, 180)
        available = carencia_meses(salarios, minimums, carence_end.isoformat())
        last_candidate = {
            "year": year,
            "days": days,
            "available": available,
            "required": required,
            "carence_end": carence_end,
        }
        if available >= required:
            return {
                "status": "DIREITO_ADQUIRIDO_ART142",
                "elegivel": True,
                "art142_aplicavel": True,
                "carencia_meses": available,
                "carencia_minima_meses": required,
                "ano_requisitos_cumpridos": year,
                "data_referencia_carencia": carence_end.isoformat(),
                "tempo_dias_no_ano": days,
                "motivo": (
                    f"Tempo/idade e carência progressiva de {required} competências "
                    f"cumpridos em {year}, nos termos do art. 142 da Lei 8.213/1991."
                ),
            }

    if last_candidate is None:
        return {
            "status": "REQUISITOS_DE_TEMPO_OU_IDADE_NAO_CUMPRIDOS_ATE_REFORMA",
            "elegivel": False,
            "art142_aplicavel": True,
            "carencia_meses": final_available,
            "carencia_minima_meses": TABELA_CARENCIA_ART142.get(cutoff.year, 180),
            "ano_requisitos_cumpridos": None,
            "data_referencia_carencia": final_carence_date.isoformat(),
            "motivo": "Os requisitos de idade ou tempo da regra não foram implementados até o corte do direito adquirido.",
        }

    pending = carencia_tem_pendencias
    return {
        "status": "PENDENTE_CARENCIA_COM_REGISTROS_NAO_REVISTOS" if pending else "CARENCIA_NAO_CUMPRIDA_ATE_REFORMA",
        "elegivel": None if pending else False,
        "art142_aplicavel": True,
        "carencia_meses": int(last_candidate["available"]),
        "carencia_minima_meses": int(last_candidate["required"]),
        "ano_requisitos_cumpridos": int(last_candidate["year"]),
        "data_referencia_carencia": last_candidate["carence_end"].isoformat(),
        "motivo": (
            "Há competências ou salários pendentes que podem alterar a carência progressiva. "
            "Revise o CNIS antes de concluir que o requisito não foi cumprido."
            if pending else
            f"No ano de {last_candidate['year']} foram apuradas {last_candidate['available']} "
            f"competências; a tabela do art. 142 exigia {last_candidate['required']}."
        ),
    }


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
                   converter_especial: bool=False,
                   carencia_tem_pendencias: bool=False,
                   tempo_tem_pendencias_documentais: bool=False) -> list[ResultadoRegra]:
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
        _positive_integer_value(piso_beneficio_centavos)
        if piso_beneficio_centavos is not None else None
    )
    teto_beneficio = (
        _positive_integer_value(teto_beneficio_centavos)
        if teto_beneficio_centavos is not None else None
    )
    if piso_beneficio_centavos is not None and piso_beneficio is None:
        raise ValueError("O piso do benefício deve ser um inteiro positivo em centavos.")
    if teto_beneficio_centavos is not None and teto_beneficio is None:
        raise ValueError("O teto do benefício deve ser um inteiro positivo em centavos.")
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
    if not isinstance(carencia_tem_pendencias, bool):
        raise ValueError("O indicador de pendências de carência deve ser booleano.")
    if not isinstance(tempo_tem_pendencias_documentais, bool):
        raise ValueError("O indicador de pendências documentais de tempo deve ser booleano.")
    sexo = segurado.sexo.upper()
    if sexo not in {"M", "F"}:
        raise ValueError("Sexo deve ser M ou F para avaliar as regras gerais.")

    idade, _, _ = idade_em(segurado.nascimento, der)
    idade_exata = idade_decimal(segurado.nascimento, der)
    tempo_apurado = analisar_tempo_contribuicao(
        periodos, salarios, minimo, der,
        converter_especial=converter_especial, sexo=sexo,
    )
    dias = int(tempo_apurado["dias"])
    anos = _years_days(dias)
    points = idade_exata + anos

    corte_reforma = min(
        _d(der), REFORMA - timedelta(days=1)
    ).isoformat()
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

    # A data-base histórica nunca pode ser posterior à DER analisada.
    # Para DER a partir de novembro/2019, a carência pré-Reforma fica limitada
    # a outubro; para DER anterior, usa-se a própria data de referência.
    carencia_corte = (
        date(2019, 10, 31)
        if _d(corte_reforma).year == 2019 and _d(corte_reforma).month >= 11
        else _d(corte_reforma)
    )
    car_pre = carencia_meses(salarios, minimo, carencia_corte.isoformat())
    idade_reforma = idade_decimal(segurado.nascimento, corte_reforma)
    # As regras de transição e o direito adquirido pressupõem filiação ao RGPS
    # até 12/11/2019. Não presumir esse requisito quando a data é desconhecida.
    filiado_ate_reforma = bool(
        segurado.primeira_filiacao
        and _d(segurado.primeira_filiacao) <= _d(corte_reforma)
    )
    filiado_pos_reforma_confirmado = bool(
        segurado.primeira_filiacao
        and REFORMA <= _d(segurado.primeira_filiacao) <= _d(der)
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
    # A presença da competência no dicionário não comprova que o piso
    # histórico é válido. Não usar int() aqui: ele trunca frações e aceita
    # booleanos, podendo liberar média/RMI com base oficial inválida.
    minimums_validated = {
        competence: _positive_integer_value(value)
        for competence, value in minimo.items()
    }
    minimum_data_complete = all(
        competence < "2019-11"
        or minimums_validated.get(competence) is not None
        for competence in salary_totals_by_month
    )
    minimum_adjustments_pending = sorted(
        competence
        for competence, total in salary_totals_by_month.items()
        if competence >= "2019-11"
        and (
            minimums_validated.get(competence) is None
            or total < minimums_validated[competence]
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
        and minimums_validated.get(s.competencia) is None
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
                "Carência conservadora: tabela de salário mínimo ausente ou inválida para competências posteriores a 10/2019, "
                "incluindo " + ", ".join(missing_minimum[:6]) + ("…" if len(missing_minimum) > 6 else ".")
            )
        if minimum_adjustments_pending:
            observations.append(
                "Média/RMI bloqueadas: há competências posteriores a 10/2019 sem salário mínimo válido de referência "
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
    # Direito adquirido: a carência do art. 142 depende do ano em que
    # tempo/idade e carência foram implementados em conjunto para filiados
    # até 24/07/1991; para as demais filiações, exige-se 180 competências.
    carencia_direito_tempo = avaliar_carencia_direito_adquirido(
        nascimento=segurado.nascimento,
        primeira_filiacao=segurado.primeira_filiacao,
        periodos=periodos,
        salarios=salarios,
        salario_minimo_por_competencia=minimo,
        data_corte=corte_reforma,
        tempo_minimo_anos=tmin,
        converter_especial=converter_especial,
        sexo=sexo,
        carencia_tem_pendencias=carencia_tem_pendencias,
    )
    carencia_direito_idade = avaliar_carencia_direito_adquirido(
        nascimento=segurado.nascimento,
        primeira_filiacao=segurado.primeira_filiacao,
        periodos=periodos,
        salarios=salarios,
        salario_minimo_por_competencia=minimo,
        data_corte=corte_reforma,
        idade_minima_anos=Decimal(60 if sexo == "F" else 65),
        converter_especial=converter_especial,
        sexo=sexo,
        carencia_tem_pendencias=carencia_tem_pendencias,
    )
    tc_ok = (
        filiado_ate_reforma
        and tempo_pre >= tmin
        and carencia_direito_tempo["elegivel"] is True
    )
    carencia_tempo_obs = [
        "Carência — " + str(carencia_direito_tempo["motivo"])
        + f" Mínimo: {carencia_direito_tempo['carencia_minima_meses']} competências; "
        + f"ano de implementação: {carencia_direito_tempo['ano_requisitos_cumpridos'] or 'não comprovado'}."
    ]
    add(
        "Direito adquirido — tempo de contribuição",
        tc_ok,
        media80,
        None,
        None,
        [
            f"Tempo apurado até {_d(corte_reforma).strftime('%d/%m/%Y')}: {tempo_pre:.4f} anos; "
            f"carência até {carencia_corte.strftime('%m/%Y')}: {car_pre} meses.",
            "A aplicação do fator previdenciário e da regra de pontos 85/95 exige análise específica; RMI não liberada nesta versão.",
        ] + carencia_tempo_obs + filiacao_transitoria_obs,
        rmi_enabled=False,
    )

    idade_ant = Decimal(60 if sexo == "F" else 65)
    idade_adquirida_ok = (
        filiado_ate_reforma
        and _meets_minimum_age(segurado.nascimento, corte_reforma, idade_ant)
        and carencia_direito_idade["elegivel"] is True
    )
    carencia_idade_obs = [
        "Carência — " + str(carencia_direito_idade["motivo"])
        + f" Mínimo: {carencia_direito_idade['carencia_minima_meses']} competências; "
        + f"ano de implementação: {carencia_direito_idade['ano_requisitos_cumpridos'] or 'não comprovado'}."
    ]
    add(
        "Direito adquirido — aposentadoria por idade",
        idade_adquirida_ok,
        media80,
        None,
        None,
        [
            f"Idade em {_d(corte_reforma).strftime('%d/%m/%Y')}: {idade_reforma:.4f} anos; "
            f"carência até {carencia_corte.strftime('%m/%Y')}: {car_pre} meses.",
            "Coeficiente e cálculo histórico não são exibidos sem validação integral da média e do histórico contributivo.",
        ] + carencia_idade_obs + filiacao_transitoria_obs,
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
    if tempo_apurado["tem_pendencias"]:
        pending_months = [
            item["competencia"]
            for item in tempo_apurado["competencias_pendentes_pos_reforma"]
        ]
        note = (
            "TEMPO PÓS-EC103 PENDENTE — competências mensais sem salário mínimo "
            "comprovado não foram convertidas em 30 dias. Analise complementação, "
            "agrupamento, utilização de excedente e os registros do CNIS: "
            + ", ".join(pending_months[:8])
            + ("…" if len(pending_months) > 8 else "")
            + ". A contagem atual é um limite inferior e não constitui negativa definitiva."
        )
        for r in out:
            if not r.elegivel:
                r.observacoes.append(note)
    if tempo_tem_pendencias_documentais:
        document_note = (
            "TEMPO PENDENTE DE REVISÃO DOCUMENTAL — há vínculo(s) ou período(s) "
            "selecionado(s) ainda não revisados, bloqueados por inconsistência ou "
            "com datas inválidas. Esses períodos não foram somados; a conclusão de "
            "tempo insuficiente não é definitiva até concluir a revisão."
        )
        for r in out:
            if not r.elegivel:
                r.observacoes.append(document_note)
    if tempo_apurado.get("sobreposicoes_especial_graus_pendentes"):
        overlap_note = (
            "CONVERSÃO ESPECIAL PENDENTE — foram encontrados trechos concomitantes "
            "com graus especiais diferentes. Esses dias foram contados uma única vez "
            "sem multiplicador automático até revisão profissional do enquadramento."
        )
        for resultado in out:
            resultado.observacoes.append(overlap_note)
    if carencia_tem_pendencias and car < 180:
        note = (
            f"CARÊNCIA PENDENTE — a base revisada contém {car} competência(s) computável(is), "
            "mas há salários, vínculos, categorias ou lacunas do CNIS aguardando conferência. "
            "O resultado abaixo representa apenas os requisitos comprovados na base atual e "
            "não constitui negativa definitiva; a carência pode mudar após a análise dos documentos."
        )
        for r in out:
            if not r.elegivel:
                r.observacoes.append(note)
    return out

def otimizar_descarte(
    salarios: list[Salario],
    der: str,
    tempo_dias: int,
    tempo_minimo_dias: int,
    *,
    teto_por_competencia: Optional[dict[str, int]] = None,
    salario_minimo_por_competencia: Optional[dict[str, int]] = None,
) -> dict:
    """Propõe descarte por competência sem sobrescrever escolhas manuais.

    Exige fatores de correção e tetos históricos para cada competência usada.
    Competências posteriores a 10/2019 também exigem salário mínimo e soma
    compatível; pendências não são tratadas como salário válido. Cada mês é
    descartado em conjunto, inclusive lançamentos concomitantes. O resultado
    é apenas uma hipótese: carência, tempo e coeficiente devem ser revalidados.
    """
    data_der = _d(der)
    for label, value in (
        ("Tempo apurado", tempo_dias),
        ("Tempo mínimo", tempo_minimo_dias),
    ):
        if isinstance(value, bool) or not isinstance(value, int) or value < 0:
            raise ValueError(f"{label} deve ser um inteiro não negativo.")

    groups: dict[str, list[Salario]] = {}
    for salary in salarios:
        competence = str(salary.competencia)
        if (
            salary.valido
            and competence >= "1994-07"
            and competence <= data_der.strftime("%Y-%m")
            and int(salary.valor_centavos) > 0
        ):
            groups.setdefault(competence, []).append(salary)

    if not groups:
        return {
            "status": "BLOQUEADA",
            "media_original": None,
            "media_otimizada": None,
            "descartes": [],
            "observacao": "Não há competências válidas no PBC para otimizar.",
        }

    ceilings = teto_por_competencia or {}
    minimums = salario_minimo_por_competencia or {}
    missing_factors: list[str] = []
    missing_ceilings: list[str] = []
    missing_minimums: list[str] = []
    below_minimum: list[str] = []
    for competence, items in groups.items():
        selected_items = [item for item in items if not item.descartar]
        if selected_items:
            factors = [item.indice_correcao for item in selected_items]
            if any(value is None for value in factors):
                missing_factors.append(competence)
            elif any(not value.is_finite() or value <= 0 for value in factors):
                raise ValueError(f"Fator de correção inválido na competência {competence}.")
            elif len({value for value in factors}) > 1:
                raise ValueError(f"Fatores de correção divergentes na competência concomitante {competence}.")

            ceiling = _positive_integer_value(ceilings.get(competence))
            if ceiling is None:
                missing_ceilings.append(competence)

        if competence >= "2019-11":
            minimum = _positive_integer_value(minimums.get(competence))
            if minimum is None:
                missing_minimums.append(competence)
            elif sum(int(item.valor_centavos) for item in items) < minimum:
                below_minimum.append(competence)

    if missing_factors or missing_ceilings or missing_minimums or below_minimum:
        reasons = []
        if missing_factors:
            reasons.append("fator MPS ausente: " + ", ".join(sorted(missing_factors)[:8]))
        if missing_ceilings:
            reasons.append("teto histórico ausente ou inválido: " + ", ".join(sorted(missing_ceilings)[:8]))
        if missing_minimums:
            reasons.append("salário mínimo ausente ou inválido: " + ", ".join(sorted(missing_minimums)[:8]))
        if below_minimum:
            reasons.append("competências abaixo do mínimo: " + ", ".join(sorted(below_minimum)[:8]))
        return {
            "status": "BLOQUEADA",
            "media_original": None,
            "media_otimizada": None,
            "descartes": [],
            "pendencias": reasons,
            "observacao": (
                "O otimizador foi bloqueado porque não há dados oficiais completos "
                "para comparar salários corrigidos e limitados. Nenhuma escolha manual foi alterada."
            ),
        }

    base = media_beneficio(
        salarios, data_der.isoformat(), "100", True,
        teto_por_competencia=ceilings,
    )
    if base is None:
        return {
            "status": "BLOQUEADA",
            "media_original": None,
            "media_otimizada": None,
            "descartes": [],
            "observacao": "Não há salários selecionados e corrigíveis no PBC.",
        }

    margin_days = max(0, tempo_dias - tempo_minimo_dias)
    # Sem os períodos diários por competência, usar 30 dias pode liberar
    # o descarte de um mês que retire até 31 dias e viole o tempo mínimo.
    # O limite de 31 dias é conservador: nunca autoriza mais competências
    # do que a margem comprovada permite.
    max_competencies = margin_days // 31
    if max_competencies <= 0:
        return {
            "status": "SEM_MARGEM_DE_TEMPO",
            "media_original": base,
            "media_otimizada": base,
            "descartes": [],
            "observacao": (
                "Não há margem de pelo menos 30 dias para propor descarte. "
                "Nenhuma seleção existente foi alterada."
            ),
        }

    candidates: list[tuple[str, int, list[Salario]]] = []
    for competence, items in groups.items():
        # A escolha manual de descarte de qualquer parcela do mês impede que
        # o otimizador altere aquela competência.
        if any(item.descartar for item in items):
            continue
        total = sum(int(item.valor_centavos) for item in items)
        candidates.append((competence, total, items))
    candidates.sort(key=lambda item: (item[1], item[0]))

    best = base
    selected: list[str] = []
    for competence, _, items in candidates:
        if len(selected) >= max_competencies:
            break
        for item in items:
            item.descartar = True
        new_average = media_beneficio(
            salarios, data_der.isoformat(), "100", True,
            teto_por_competencia=ceilings,
        )
        if new_average is not None and new_average > best:
            best = new_average
            selected.append(competence)
        else:
            for item in items:
                item.descartar = False

    return {
        "status": "SUGESTAO_PRELIMINAR",
        "media_original": base,
        "media_otimizada": best,
        "descartes": selected,
        "quantidade_competencias_descartadas": len(selected),
        "margem_tempo_dias": margin_days,
        "limite_conservador_competencias": max_competencies,
        "observacao": (
            "Otimização preliminar por competência com fatores e tetos informados. "
            "Preserva descartes manuais e agrupa concomitantes. Exige revalidação "
            "de carência, tempo mínimo, coeficiente e demais efeitos legais antes de aplicar."
        ),
    }

def resultado_json(resultados: list[ResultadoRegra]) -> str:
    return json.dumps([asdict(r) for r in resultados],ensure_ascii=False,default=str,indent=2)
