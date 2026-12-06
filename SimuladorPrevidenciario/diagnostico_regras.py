"""Diagnóstico detalhado dos requisitos das regras urbanas gerais do RGPS.

Esta camada descreve diferenças entre requisitos legais e dados já revisados.
Não projeta salários, contribuições ou carência futura e não calcula RMI.
"""
from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal
from typing import Any, Optional

from motor_calculo import (
    Periodo,
    ResultadoRegra,
    Salario,
    Segurado,
    REFORMA,
    _add_calendar_months,
    _age_transition_art18,
    _d,
    avaliar_carencia_direito_adquirido,
    _points_requirement,
    _progressive_age,
    _years_days,
    carencia_meses,
    analisar_carencia_meses,
    analisar_tempo_contribuicao,
    dias_contribuicao,
    idade_decimal,
    idade_em,
)


def _auditar_carencia_documental(
    salarios: list[Salario],
    salario_minimo_por_competencia: dict[str, int],
    ate: str,
) -> dict[str, Any]:
    """Expõe as competências que compõem a contagem legal de carência.

    A auditoria usa o mesmo núcleo do motor para impedir divergência entre
    diagnóstico e elegibilidade. Mantém totais, concomitância e motivos de
    pendência por categoria, mínimo e confirmação de tempestividade.
    """
    limite_competencia = _d(ate).strftime("%Y-%m")
    totais: dict[str, int] = {}
    lancamentos_por_competencia: dict[str, int] = {}
    lancamentos_positivos = 0
    for salario in salarios:
        competencia = str(salario.competencia)
        valor = int(salario.valor_centavos)
        if (
            not salario.valido or salario.descartar
            or competencia > limite_competencia or valor <= 0
        ):
            continue
        totais[competencia] = totais.get(competencia, 0) + valor
        lancamentos_por_competencia[competencia] = lancamentos_por_competencia.get(competencia, 0) + 1
        lancamentos_positivos += 1

    apuracao = analisar_carencia_meses(
        salarios, salario_minimo_por_competencia, ate
    )
    contadas = list(apuracao["competencias_validas"])
    pendentes = list(apuracao["competencias_pendentes"])
    abaixo_minimo = sorted({
        item["competencia"]
        for item in pendentes
        if any(
            "abaixo do mínimo" in motivo or "abaixo do salário mínimo" in motivo
            for motivo in item["motivos"]
        )
    })
    sem_minimo = sorted({
        item["competencia"]
        for item in pendentes
        if any("salário mínimo oficial" in motivo for motivo in item["motivos"])
    })
    concomitantes = sorted(
        competencia for competencia, quantidade in lancamentos_por_competencia.items()
        if quantidade > 1
    )
    return {
        "status": "AUDITORIA_DOCUMENTAL_CONSERVADORA",
        "data_limite": _d(ate).isoformat(),
        "quantidade_lancamentos_positivos": lancamentos_positivos,
        "quantidade_competencias_com_remuneracao_positiva": len(totais),
        "quantidade_competencias_contadas": len(contadas),
        "quantidade_competencias_abaixo_minimo": len(abaixo_minimo),
        "quantidade_competencias_sem_salario_minimo": len(sem_minimo),
        "quantidade_competencias_pendentes_categoria": len(pendentes),
        "quantidade_competencias_concomitantes": len(concomitantes),
        "competencias_contadas": contadas,
        "competencias_abaixo_minimo": abaixo_minimo,
        "competencias_sem_salario_minimo": sem_minimo,
        "competencias_pendentes_categoria": pendentes,
        "competencias_concomitantes": concomitantes,
        "observacao": (
            "A lista usa a mesma apuração legal do motor. Empregado, doméstico "
            "e avulso com atividade iniciada antes de 14/11/2019 podem contar "
            "competências até 11/2019 mesmo abaixo do mínimo; CI/facultativo "
            "exigem mínimo e confirmação específica da tempestividade; desde "
            "12/2019 aplica-se o mínimo mensal. Categoria ausente, salário "
            "mínimo oficial ausente ou confirmação insuficiente mantêm a "
            "competência pendente; competências sem lançamento não são tratadas como ausência de contribuição. "
            "Lançamentos concomitantes formam uma só competência."
        ),
    }



def diagnosticar_requisitos_regras(
    segurado: Segurado,
    periodos: list[Periodo],
    salarios: list[Salario],
    data_referencia: str,
    salario_minimo_por_competencia: Optional[dict[str, int]],
    regra_anual: Optional[dict[str, Any]],
    resultados: list[ResultadoRegra],
    converter_especial: bool=False,
    carencia_tem_pendencias: bool=False,
    tempo_tem_pendencias_documentais: bool=False,
) -> dict[str, Any]:
    """Retorna apurado, exigido e faltante para cada regra urbana já avaliada."""
    referencia = _d(data_referencia)
    nascimento = _d(segurado.nascimento)
    sexo = str(segurado.sexo or "").upper()
    if sexo not in {"M", "F"}:
        raise ValueError("Sexo deve ser M ou F para diagnosticar as regras gerais.")

    minimos = salario_minimo_por_competencia or {}
    if not isinstance(carencia_tem_pendencias, bool):
        raise ValueError("O indicador de pendências de carência deve ser booleano.")
    if not isinstance(tempo_tem_pendencias_documentais, bool):
        raise ValueError("O indicador de pendências documentais de tempo deve ser booleano.")
    corte_reforma = min(referencia, REFORMA - timedelta(days=1))
    carencia_corte = (
        date(2019, 10, 31)
        if corte_reforma.year == 2019 and corte_reforma.month >= 11
        else corte_reforma
    )
    tempo_analysis = analisar_tempo_contribuicao(
        periodos, salarios, minimos, data_referencia,
        converter_especial=converter_especial, sexo=sexo,
    )
    tempo_dias = int(tempo_analysis["dias"])
    tempo_tem_pendencias = bool(
        tempo_analysis["tem_pendencias"] or tempo_tem_pendencias_documentais
    )
    tempo_anos = _years_days(tempo_dias)
    idade = idade_em(segurado.nascimento, data_referencia)
    idade_anos = idade_decimal(segurado.nascimento, data_referencia)
    pontos = idade_anos + tempo_anos

    anteriores = [
        Periodo(
            p.inicio,
            min(p.fim or corte_reforma.isoformat(), corte_reforma.isoformat()),
            p.categoria,
            p.especial_grau,
            p.contar,
            p.observacao,
            p.especial_conversao_confirmada,
        )
        for p in periodos
        if _d(p.inicio) <= corte_reforma
    ]
    tempo_pre_dias = dias_contribuicao(anteriores, corte_reforma.isoformat(), converter_especial, sexo)
    tempo_pre = _years_days(tempo_pre_dias)
    carencia = carencia_meses(salarios, minimos, data_referencia)
    carencia_pre = carencia_meses(salarios, minimos, carencia_corte.isoformat())
    auditoria_carencia = _auditar_carencia_documental(salarios, minimos, data_referencia)
    auditoria_carencia_pre = _auditar_carencia_documental(
        salarios, minimos, carencia_corte.isoformat()
    )
    if auditoria_carencia["quantidade_competencias_contadas"] != carencia:
        raise AssertionError("A auditoria documental divergiu da contagem de carência do motor.")
    if auditoria_carencia_pre["quantidade_competencias_contadas"] != carencia_pre:
        raise AssertionError("A auditoria pré-reforma divergiu da contagem de carência do motor.")

    primeira = _d(segurado.primeira_filiacao) if segurado.primeira_filiacao else None
    filiado_pre = bool(primeira and primeira <= corte_reforma)
    filiado_pos = bool(primeira and REFORMA <= primeira <= referencia)
    carencia_art142_tempo = avaliar_carencia_direito_adquirido(
        nascimento=segurado.nascimento,
        primeira_filiacao=segurado.primeira_filiacao,
        periodos=periodos,
        salarios=salarios,
        salario_minimo_por_competencia=minimos,
        data_corte=corte_reforma.isoformat(),
        tempo_minimo_anos=Decimal(30 if sexo == "F" else 35),
        converter_especial=converter_especial,
        sexo=sexo,
        carencia_tem_pendencias=carencia_tem_pendencias,
    )
    carencia_art142_idade = avaliar_carencia_direito_adquirido(
        nascimento=segurado.nascimento,
        primeira_filiacao=segurado.primeira_filiacao,
        periodos=periodos,
        salarios=salarios,
        salario_minimo_por_competencia=minimos,
        data_corte=corte_reforma.isoformat(),
        idade_minima_anos=Decimal(60 if sexo == "F" else 65),
        converter_especial=converter_especial,
        sexo=sexo,
        carencia_tem_pendencias=carencia_tem_pendencias,
    )

    tempo_minimo = Decimal(30 if sexo == "F" else 35)
    pontos_minimos = Decimal(
        str(regra_anual["pontos_minimos"])
        if regra_anual else _points_requirement(sexo, referencia.year)
    )
    idade_progressiva = Decimal(
        str(regra_anual["idade_progressiva"])
        if regra_anual else _progressive_age(sexo, referencia.year)
    )
    idade_art18 = _age_transition_art18(sexo, referencia.year)
    tempo_permanente = Decimal(15 if sexo == "F" else 20)
    faltante_na_reforma = max(Decimal(0), tempo_minimo - tempo_pre)

    def fmt(value: Decimal) -> str:
        return format(value.quantize(Decimal("0.0001")), "f")

    def requisito(codigo: str, nome: str, status: str, apurado: str,
                  exigido: str, faltante: Optional[str], descricao: str,
                  **extra: Any) -> dict[str, Any]:
        return {
            "codigo": codigo, "nome": nome, "status": status,
            "apurado": apurado, "exigido": exigido,
            "faltante": faltante, "descricao": descricao, **extra,
        }

    def tempo_req(
        nome: str,
        medido: Decimal,
        exigido: Decimal,
        pendente: bool = True,
    ) -> dict[str, Any]:
        falta = max(Decimal(0), exigido - medido)
        status = (
            "ATENDIDO" if falta == 0
            else "DADO_NAO_CONFIRMADO" if pendente and tempo_tem_pendencias
            else "PENDENTE"
        )
        descricao = (
            f"{nome}: apurado {fmt(medido)} anos equivalentes; exigido {fmt(exigido)} anos."
            + (f" Faltam {fmt(falta)} anos equivalentes." if falta else " Requisito atendido.")
        )
        if falta and pendente and tempo_tem_pendencias:
            descricao += (
                " Há competências pós-Reforma sem salário mínimo comprovado; a contagem atual "
                "é um limite inferior e não conclua pela negativa antes de revisar remunerações e ajustes."
            )
        return requisito(
            "TEMPO_CONTRIBUICAO", nome,
            status,
            f"{fmt(medido)} anos equivalentes", f"{fmt(exigido)} anos",
            f"{fmt(falta)} anos equivalentes" if falta else None,
            descricao,
            motivo_pendencia=(
                "revisão das competências salariais pós-Reforma"
                if falta and pendente and tempo_tem_pendencias else None
            ),
        )

    def carencia_req(
        medida: int,
        limite: Optional[str] = None,
        exigida: int = 180,
        pendente: bool = False,
        ano_implemento: Optional[int] = None,
        art142: bool = False,
    ) -> dict[str, Any]:
        falta = max(0, int(exigida) - int(medida))
        nome = (
            "Carência progressiva (art. 142)"
            if art142 else "Carência conservadora"
        ) + (f" até {limite}" if limite else "")
        status = (
            "DADO_NAO_CONFIRMADO" if pendente and falta > 0
            else "ATENDIDO" if falta == 0
            else "PENDENTE"
        )
        descricao = (
            f"{nome}: {int(medida)} de {int(exigida)} competências identificadas; "
            + (f"faltam {falta}." if falta else " requisito atendido.")
            + " A contagem usa lançamentos salariais revisados."
        )
        if ano_implemento is not None:
            descricao += f" Ano de implementação conjunta dos requisitos: {ano_implemento}."
        if pendente and falta > 0:
            descricao += " Há competências/salários pendentes; não conclua pela negativa até revisar o CNIS."
        return requisito(
            "CARENCIA", nome, status,
            f"{int(medida)} competências",
            f"{int(exigida)} competências",
            f"{falta} competências" if falta else None,
            descricao,
            motivo_pendencia=(
                "revisão de competências/salários pendentes"
                if pendente and falta > 0 else None
            ),
            carencia_minima=int(exigida),
            ano_requisitos_cumpridos=ano_implemento,
        )

    def idade_req(idade_minima: Decimal, marco: date, nome: str = "Idade mínima") -> dict[str, Any]:
        meses = idade_minima * Decimal(12)
        if meses != meses.to_integral_value():
            raise ValueError("A idade mínima precisa corresponder a meses inteiros.")
        data_alvo = _add_calendar_months(nascimento, int(meses))
        dias_faltantes = max(0, (data_alvo - marco).days)
        atingida = marco >= data_alvo
        return requisito(
            "IDADE_MINIMA", nome,
            "ATENDIDO" if atingida else "PENDENTE",
            f"{idade_em(segurado.nascimento, marco.isoformat())[0]} anos completos",
            f"{fmt(idade_minima)} anos",
            f"{dias_faltantes} dias até a idade mínima" if dias_faltantes else None,
            f"{nome}: exigidos {fmt(idade_minima)} anos. "
            + (
                f"A idade será completada em {data_alvo.strftime('%d/%m/%Y')} "
                f"({dias_faltantes} dias após o marco analisado)."
                if not atingida else
                f"Idade mínima alcançada em {data_alvo.strftime('%d/%m/%Y')}."
            ),
            data_alvo=data_alvo.isoformat(),
        )

    def filiacao_req(pre_reforma: bool) -> dict[str, Any]:
        if primeira is None:
            status = "DADO_NAO_CONFIRMADO"
            apurado = "não confirmada"
            faltante = "documento que confirme a primeira filiação"
            descricao = "Primeira filiação ao RGPS não está confirmada documentalmente."
        else:
            cumprida = filiado_pre if pre_reforma else filiado_pos
            status = "ATENDIDO" if cumprida else "NAO_ATENDIDO"
            apurado = primeira.isoformat()
            faltante = None if cumprida else "não se enquadra no marco temporal"
            descricao = (
                f"Primeira filiação em {primeira.strftime('%d/%m/%Y')}: "
                + (
                    "atende ao marco anterior a 13/11/2019."
                    if pre_reforma and cumprida else
                    "atende ao marco a partir de 13/11/2019."
                    if (not pre_reforma and cumprida) else
                    "não atende ao marco temporal desta regra."
                )
            )
        return requisito(
            "PRIMEIRA_FILIACAO", "Primeira filiação documental", status,
            apurado,
            "até 12/11/2019" if pre_reforma else "a partir de 13/11/2019",
            faltante, descricao,
        )

    def pontos_req(exigidos: Decimal) -> dict[str, Any]:
        falta = max(Decimal(0), exigidos - pontos)
        status = (
            "ATENDIDO" if falta == 0
            else "DADO_NAO_CONFIRMADO" if tempo_tem_pendencias
            else "PENDENTE"
        )
        descricao = (
            f"Pontuação apurada: {fmt(pontos)}; exigida: {fmt(exigidos)}."
            + (f" Faltam {fmt(falta)} pontos." if falta else " Requisito atendido.")
        )
        if falta and tempo_tem_pendencias:
            descricao += (
                " A pontuação usa o tempo confirmado; há competências pós-Reforma pendentes "
                "de validação do piso, portanto a conclusão não é definitiva."
            )
        return requisito(
            "PONTUACAO", "Pontuação (idade + tempo)",
            status,
            f"{fmt(pontos)} pontos", f"{fmt(exigidos)} pontos",
            f"{fmt(falta)} pontos" if falta else None,
            descricao,
            motivo_pendencia=(
                "revisão das competências salariais pós-Reforma"
                if falta and tempo_tem_pendencias else None
            ),
        )

    def montar(nome: str, requisitos: list[dict[str, Any]]) -> Optional[dict[str, Any]]:
        regra = next((item for item in resultados if item.regra == nome), None)
        if regra is None:
            return None
        pendentes = [item for item in requisitos if item["status"] != "ATENDIDO"]
        if regra.elegivel:
            status = "REQUISITOS_ATENDIDOS"
        elif any(item["status"] == "DADO_NAO_CONFIRMADO" for item in pendentes):
            status = "DADOS_INSUFICIENTES"
        elif any(item["status"] == "NAO_ATENDIDO" for item in pendentes):
            status = "NAO_SE_ENQUADRA"
        else:
            status = "REQUISITOS_PENDENTES"
        return {
            "regra": nome,
            "elegivel": bool(regra.elegivel),
            "data_implemento": regra.data_implemento,
            "status": status,
            "quantidade_requisitos": len(requisitos),
            "quantidade_pendencias": len(pendentes),
            "requisitos": requisitos,
            "pendencias": [item["descricao"] for item in pendentes],
        }

    afiliacao_pre = filiacao_req(True)
    diagnosticos = [
        montar("Direito adquirido — tempo de contribuição", [
            tempo_req(
                f"Tempo até {corte_reforma.strftime('%d/%m/%Y')}",
                tempo_pre, tempo_minimo, pendente=False,
            ),
            carencia_req(
                int(carencia_art142_tempo["carencia_meses"]),
                str(carencia_art142_tempo["data_referencia_carencia"]),
                exigida=int(carencia_art142_tempo["carencia_minima_meses"]),
                pendente=carencia_art142_tempo["elegivel"] is None,
                ano_implemento=carencia_art142_tempo["ano_requisitos_cumpridos"],
                art142=bool(carencia_art142_tempo["art142_aplicavel"]),
            ),
            afiliacao_pre,
        ]),
        montar("Direito adquirido — aposentadoria por idade", [
            idade_req(
                Decimal(60 if sexo == "F" else 65), corte_reforma,
                f"Idade em {corte_reforma.strftime('%d/%m/%Y')}",
            ),
            carencia_req(
                int(carencia_art142_idade["carencia_meses"]),
                str(carencia_art142_idade["data_referencia_carencia"]),
                exigida=int(carencia_art142_idade["carencia_minima_meses"]),
                pendente=carencia_art142_idade["elegivel"] is None,
                ano_implemento=carencia_art142_idade["ano_requisitos_cumpridos"],
                art142=bool(carencia_art142_idade["art142_aplicavel"]),
            ),
            afiliacao_pre,
        ]),
        montar(f"Transição — pontos ({referencia.year})", [
            tempo_req("Tempo total", tempo_anos, tempo_minimo),
            pontos_req(pontos_minimos),
            carencia_req(carencia, pendente=carencia_tem_pendencias),
            afiliacao_pre,
        ]),
        montar(f"Transição — idade mínima progressiva ({referencia.year})", [
            tempo_req("Tempo total", tempo_anos, tempo_minimo),
            idade_req(idade_progressiva, referencia),
            carencia_req(carencia, pendente=carencia_tem_pendencias),
            afiliacao_pre,
        ]),
    ]

    janela_pedagio50 = Decimal(0) < faltante_na_reforma < Decimal(2)
    regra_janela = requisito(
        "JANELA_PEDAGIO_50",
        "Enquadramento na janela de até 2 anos em 13/11/2019",
        "ATENDIDO" if janela_pedagio50 else "NAO_ATENDIDO",
        f"{fmt(faltante_na_reforma)} anos faltantes em 12/11/2019",
        "mais de 0 e menos de 2 anos faltantes",
        None if janela_pedagio50 else "condição temporal do art. 17",
        (
            f"Em 12/11/2019 faltavam {fmt(faltante_na_reforma)} anos. "
            "O art. 17 exige mais de 28 anos (mulher) ou 33 anos (homem) e menos "
            "do que o tempo mínimo da regra."
            if janela_pedagio50 else
            f"Em 12/11/2019 faltavam {fmt(faltante_na_reforma)} anos. "
            "A janela do pedágio de 50% exige que faltasse mais de 0 e menos de 2 anos."
        ),
    )
    diagnosticos = [item for item in diagnosticos if item is not None]
    diagnostics_more = [
        montar("Transição — pedágio de 50%", [
            regra_janela,
            tempo_req("Tempo com pedágio de 50%", tempo_anos,
                      tempo_minimo + faltante_na_reforma * Decimal("0.5")),
            carencia_req(carencia, pendente=carencia_tem_pendencias),
            afiliacao_pre,
        ]),
        montar("Transição — pedágio de 100%", [
            tempo_req("Tempo total com pedágio de 100%", tempo_anos,
                      tempo_minimo + faltante_na_reforma),
            idade_req(Decimal(57 if sexo == "F" else 60), referencia),
            carencia_req(carencia, pendente=carencia_tem_pendencias),
            afiliacao_pre,
        ]),
        montar(f"Transição — aposentadoria por idade (art. 18, {referencia.year})", [
            idade_req(idade_art18, referencia),
            tempo_req("Tempo de contribuição", tempo_anos, Decimal(15)),
            carencia_req(carencia, pendente=carencia_tem_pendencias),
            afiliacao_pre,
        ]),
        montar("Regra permanente — aposentadoria urbana por idade (art. 19)", [
            idade_req(Decimal(62 if sexo == "F" else 65), referencia),
            tempo_req("Tempo de contribuição", tempo_anos, Decimal(15 if sexo == "F" else 20)),
            carencia_req(carencia, pendente=carencia_tem_pendencias),
            filiacao_req(False),
        ]),
    ]
    diagnosticos.extend(item for item in diagnostics_more if item is not None)

    avisos_conversao_especial = []
    if tempo_analysis.get("sobreposicoes_especial_graus_pendentes"):
        avisos_conversao_especial.append(
            "Conversão especial pendente: trechos concomitantes com graus diferentes "
            "foram contados uma única vez sem multiplicador automático."
        )
    return {
        "data_referencia": referencia.isoformat(),
        "avisos": avisos_conversao_especial,
        "tempo_tem_pendencias_documentais": bool(tempo_tem_pendencias_documentais),
        "resumo": {
            "sobreposicoes_especial_graus_pendentes": tempo_analysis.get(
                "sobreposicoes_especial_graus_pendentes", []
            ),
            "tempo_dias": int(tempo_dias),
            "tempo_anos_equivalentes": fmt(tempo_anos),
            "data_corte_direito_adquirido": corte_reforma.isoformat(),
            "tempo_dias_ate_12_11_2019": int(tempo_pre_dias),
            "tempo_anos_ate_12_11_2019": fmt(tempo_pre),
            "tempo_dias_ate_corte_direito_adquirido": int(tempo_pre_dias),
            "tempo_anos_ate_corte_direito_adquirido": fmt(tempo_pre),
            "idade_anos_meses_dias": list(idade),
            "idade_decimal": fmt(idade_anos),
            "pontos_atual": fmt(pontos),
            "carencia_conservadora_meses": int(carencia),
            "carencia_conservadora_ate_10_2019": int(carencia_pre),
            "carencia_direito_adquirido_tempo": carencia_art142_tempo,
            "carencia_direito_adquirido_idade": carencia_art142_idade,
            "primeira_filiacao_confirmada": primeira.isoformat() if primeira else None,
        },
        "regras": diagnosticos,
        "auditoria_carencia": auditoria_carencia,
        "auditoria_carencia_direito_adquirido": auditoria_carencia_pre,
        "observacao": (
            "Diagnóstico calculado com os registros efetivamente considerados pela prévia, "
            "incluindo importações automáticas que passaram pelos bloqueios de segurança e dados revisados. "
            "Categorias e competências pendentes ficam identificadas como dados não confirmados. "
            "Não projeta contribuições futuras; data de idade mínima não é data de aposentadoria. "
            "A RMI continua sujeita à homologação independente."
        ),
    }
