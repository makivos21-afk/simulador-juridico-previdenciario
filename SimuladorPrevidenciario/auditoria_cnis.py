"""Auditoria local e rastreável de inconsistências do CNIS.

A auditoria organiza problemas técnicos e indicadores oficiais. Não corrige dados,
não decide validade jurídica de períodos e não substitui o procedimento de acerto
previsto na Lei 8.213/1991, art. 29-A.
"""
from __future__ import annotations

from collections import defaultdict
from datetime import date
from decimal import Decimal, InvalidOperation
import csv
import json
import re
from pathlib import Path
from typing import Any

from catalogo_indicadores_cnis import (
    extrair_codigo_e_subindicador,
    localizar_ocorrencia_prec_fbr,
    localizar_ocorrencias_codigo,
)

SOURCE_INDICATORS = ("https://portalin.inss.gov.br/assets/anexos/pt990/AnexoV.pdf",)

INDICADORES_CNIS: dict[str, dict[str, Any]] = {
    "IREM-INDPEND": {
        "classe": "PENDENCIA_OFICIAL", "severidade_padrao": "CONFERIR",
        "titulo": "Remuneração com indicador agregado de pendência",
        "explicacao": "Indicador sintético: não identifica sozinho qual é a irregularidade. Abra o detalhe da remuneração/competência e leia cada indicador específico antes de concluir se há necessidade de acerto.",
        "bloqueia_previa": False,
        "fundamento": "Portaria DIRBEN/INSS nº 990/2022, Anexo V (catálogo de indicadores CNIS).",
        "fonte_url": "https://portalin.inss.gov.br/assets/anexos/pt990/AnexoV.pdf",
    },
    "IREC-INDPEND": {
        "classe": "PENDENCIA_OFICIAL", "severidade_padrao": "CONFERIR",
        "titulo": "Contribuição com indicador agregado de pendência",
        "explicacao": "Indicador sintético da contribuição. Não revela, isoladamente, se o recolhimento é inválido ou se exige acerto. É necessário abrir a competência e identificar o indicador específico e seu motivo.",
        "bloqueia_previa": False,
        "fundamento": "Portaria DIRBEN/INSS nº 990/2022, Anexo V (catálogo de indicadores CNIS).",
        "fonte_url": "https://portalin.inss.gov.br/assets/anexos/pt990/AnexoV.pdf",
    },
    "PREM-IVIN": {
        "classe": "PENDENCIA_OFICIAL", "severidade_padrao": "PENDENCIA_OFICIAL",
        "titulo": "Remuneração anterior ao início do vínculo",
        "explicacao": "A competência está antes da admissão cadastrada. Conferir se a data inicial do vínculo está incorreta ou se a remuneração pertence a outro período; não deslocar automaticamente a data.",
        "bloqueia_previa": True,
        "fundamento": "Portaria DIRBEN/INSS nº 990/2022, Anexo V; Lei nº 8.213/1991, art. 29-A.",
        "fonte_url": "https://portalin.inss.gov.br/assets/anexos/pt990/AnexoV.pdf",
    },
    "PREM-OBITO": {
        "classe": "PENDENCIA_OFICIAL", "severidade_padrao": "PENDENCIA_OFICIAL",
        "titulo": "Remuneração posterior ao óbito",
        "explicacao": "O CNIS sinaliza remuneração posterior ao mês do óbito cadastrado. Confirmar a data do óbito e a competência no documento original.",
        "bloqueia_previa": True,
        "fundamento": "Portaria DIRBEN/INSS nº 990/2022, Anexo V.",
        "fonte_url": "https://portalin.inss.gov.br/assets/anexos/pt990/AnexoV.pdf",
    },
    "PEXT": {
        "classe": "PENDENCIA_OFICIAL", "severidade_padrao": "PENDENCIA_OFICIAL",
        "titulo": "Vínculo com informação extemporânea",
        "explicacao": "A informação foi inserida fora do prazo. A análise exige prova documental contemporânea e exame das regras de inclusão/retificação do CNIS; o indicador, sozinho, não apaga o vínculo.",
        "bloqueia_previa": True,
        "fundamento": "Lei nº 8.213/1991, art. 29-A; Decreto nº 3.048/1999, art. 19; Portaria DIRBEN/INSS nº 990/2022.",
        "fonte_url": "https://portalin.inss.gov.br/assets/anexos/pt990/AnexoV.pdf",
    },
    "PRPPS": {
        "classe": "PENDENCIA_OFICIAL", "severidade_padrao": "PENDENCIA_OFICIAL",
        "titulo": "Vínculo com informação de RPPS",
        "explicacao": "Pode haver trecho vinculado a regime próprio dentro do registro. Delimitar os períodos RGPS/RPPS e verificar eventual CTC antes de contar o mesmo tempo no RGPS.",
        "bloqueia_previa": True,
        "fundamento": "Portaria DIRBEN/INSS nº 990/2022, Anexo V; Decreto nº 3.048/1999, regras de contagem recíproca.",
        "fonte_url": "https://portalin.inss.gov.br/assets/anexos/pt990/AnexoV.pdf",
    },
    "PREC-MENOR-MIN": {
        "classe": "PENDENCIA_OFICIAL", "severidade_padrao": "PENDENCIA_OFICIAL",
        "titulo": "Recolhimento abaixo do valor mínimo",
        "explicacao": "O recolhimento está abaixo do mínimo aplicável. A consequência depende da categoria, da alíquota, da competência e da finalidade analisada. Sem ajuste válido, não utilizar automaticamente a competência para tempo, carência ou salário de contribuição.",
        "bloqueia_previa": True,
        "fundamento": "Decreto nº 3.048/1999, art. 214, § 3º; Portaria DIRBEN/INSS nº 990/2022, Anexo V; para competências pós-Reforma, verificar EC nº 103/2019, art. 29.",
        "fonte_url": "https://portalin.inss.gov.br/assets/anexos/pt990/AnexoV.pdf",
    },
    "PSC-MEN-SM-EC103": {
        "classe": "PENDENCIA_OFICIAL", "severidade_padrao": "PENDENCIA_OFICIAL",
        "titulo": "Competência abaixo do mínimo — EC 103/2019",
        "explicacao": "O somatório mensal está abaixo do mínimo e depende de análise de elegibilidade e ajuste. A EC 103/2019 prevê complementação, utilização de excedente ou agrupamento, observadas as regras e prazos aplicáveis. Não executar ajuste automaticamente.",
        "bloqueia_previa": True,
        "fundamento": "EC nº 103/2019, art. 29; Decreto nº 3.048/1999, art. 19-E; Portaria DIRBEN/INSS nº 990/2022, Anexo V.",
        "fonte_url": "https://portalin.inss.gov.br/assets/anexos/pt990/AnexoV.pdf",
    },
    "PREM-BLOQ-EC103": {
        "classe": "PENDENCIA_OFICIAL", "severidade_padrao": "PENDENCIA_OFICIAL",
        "titulo": "Remuneração bloqueada para ajustes da EC 103",
        "explicacao": "Este indicador representa bloqueio para operação de ajuste e não é sinônimo de competência abaixo do mínimo. Investigue o motivo específico do bloqueio (por exemplo, informação extemporânea, remuneração pendente ou plano simplificado concomitante).",
        "bloqueia_previa": True,
        "fundamento": "EC nº 103/2019, art. 29; Portaria DIRBEN/INSS nº 990/2022, Anexo V.",
        "fonte_url": "https://portalin.inss.gov.br/assets/anexos/pt990/AnexoV.pdf",
    },
    "PREC-FACULTCONC": {
        "classe": "PENDENCIA_OFICIAL", "severidade_padrao": "CONFERIR",
        "titulo": "Recolhimento facultativo concomitante com outra filiação",
        "explicacao": "O indicador aponta contribuição facultativa concomitante com outra filiação. Não invalida automaticamente a competência: o Anexo V informa que, se as filiações obrigatórias do RGPS estiverem corretas e confirmadas, a pendência pode não afetar o reconhecimento. Verifique vínculo obrigatório, datas de início/fim e código de pagamento; ausência de data de desligamento ou código incorreto pode alterar o resultado.",
        "bloqueia_previa": False,
        "fundamento": "Portaria DIRBEN/INSS nº 990/2022, Anexo V, atualização da regra de concomitância implantada em 10/09/2025.",
        "fonte_url": "https://portalin.inss.gov.br/assets/anexos/pt990/AnexoV.pdf",
    },
    "PREC-COD1821": {
        "classe": "PENDENCIA_OFICIAL", "severidade_padrao": "CONFERIR",
        "titulo": "Contribuição vinculada a mandato eletivo — código 1821",
        "explicacao": "O Anexo V separa situações de mandato eletivo que antes apareciam junto à pendência de facultativo concomitante, especialmente no intervalo de 02/1998 a 09/2004. Conferir a categoria, o período e eventual vínculo em RPPS; não transportar automaticamente a conclusão para outros intervalos.",
        "bloqueia_previa": False,
        "fundamento": "Portaria DIRBEN/INSS nº 990/2022, Anexo V, regra operacional atualizada em 10/09/2025.",
        "fonte_url": "https://portalin.inss.gov.br/assets/anexos/pt990/AnexoV.pdf",
    },
    "PREC-FBR": {
        "classe": "PENDENCIA_OFICIAL", "severidade_padrao": "PENDENCIA_OFICIAL",
        "titulo": "Facultativo de baixa renda — validação pendente",
        "explicacao": "Verificar inscrição e atualização do CadÚnico, composição familiar e renda exigida na competência, ausência de atividade remunerada e de filiação obrigatória concomitante. O motivo detalhado do indicador deve ser lido antes de orientar complementação.",
        "bloqueia_previa": True,
        "fundamento": "Lei nº 8.212/1991, art. 21, § 2º, II; Decreto nº 3.048/1999; Portaria DIRBEN/INSS nº 990/2022, Anexo V.",
        "fonte_url": "https://portalin.inss.gov.br/assets/anexos/pt990/AnexoV.pdf",
    },
    "PREC-FBR-ANT": {
        "classe": "PENDENCIA_OFICIAL", "severidade_padrao": "PENDENCIA_OFICIAL",
        "titulo": "Facultativo de baixa renda em competência anterior à criação da modalidade",
        "explicacao": "O indicador sinaliza recolhimento em período anterior à instituição legal da modalidade de facultativo de baixa renda. Examinar a possibilidade de enquadramento em outra categoria e eventual complementação, conforme a situação concreta.",
        "bloqueia_previa": True,
        "fundamento": "Lei nº 8.212/1991, art. 21; Portaria DIRBEN/INSS nº 990/2022, Anexo V.",
        "fonte_url": "https://portalin.inss.gov.br/assets/anexos/pt990/AnexoV.pdf",
    },
    "IREC-LC123": {
        "classe": "PENDENCIA_OFICIAL", "severidade_padrao": "CONFERIR",
        "titulo": "Contribuição pelo plano simplificado da LC 123/2006",
        "explicacao": "O código indica recolhimento em alíquota reduzida (11% ou 5%, conforme categoria e plano). A contribuição pode produzir efeitos distintos para carência, tempo de contribuição e CTC; para utilização nas hipóteses excluídas do plano simplificado, pode ser necessária complementação até 20%. Não excluir a competência sem examinar a finalidade e a categoria.",
        "bloqueia_previa": False,
        "fundamento": "Lei nº 8.212/1991, art. 21, §§ 2º e 3º; Portaria DIRBEN/INSS nº 990/2022, Anexo V.",
        "fonte_url": "https://portalin.inss.gov.br/assets/anexos/pt990/AnexoV.pdf",
    },
    "PREC-LC150-DOM": {
        "classe": "PENDENCIA_OFICIAL", "severidade_padrao": "PENDENCIA_OFICIAL",
        "titulo": "Contribuição de empregado doméstico por GPS após 09/2015",
        "explicacao": "Conferir a forma de recolhimento, a categoria e os registros do eSocial/DAE. Não tratar automaticamente a guia GPS como remuneração ou contribuição regular sem examinar a competência.",
        "bloqueia_previa": True,
        "fundamento": "LC nº 150/2015; Portaria DIRBEN/INSS nº 990/2022, Anexo V.",
        "fonte_url": "https://portalin.inss.gov.br/assets/anexos/pt990/AnexoV.pdf",
    },
    "PREM-EXT": {
        "classe": "PENDENCIA_OFICIAL", "severidade_padrao": "PENDENCIA_OFICIAL",
        "titulo": "Remuneração extemporânea de contribuinte individual prestador de serviço",
        "explicacao": "A remuneração lançada fora do prazo pode exigir acerto e prova da prestação de serviço/recolhimento, especialmente quando declarada pela empresa contratante. Conferir origem e documento, sem presumir que o valor foi pago.",
        "bloqueia_previa": True,
        "fundamento": "Lei nº 8.213/1991, art. 29-A; Decreto nº 3.048/1999, art. 19; Portaria DIRBEN/INSS nº 990/2022, Anexo V.",
        "fonte_url": "https://portalin.inss.gov.br/assets/anexos/pt990/AnexoV.pdf",
    },
    "IEAN": {
        "classe": "INFORMATIVO", "severidade_padrao": "INFORMATIVO",
        "titulo": "Exposição a agente nocivo informada pelo empregador",
        "explicacao": "É sinal de possível atividade especial, passível de comprovação pelo conjunto documental pertinente. Não converte tempo nem reconhece enquadramento automaticamente.",
        "bloqueia_previa": False,
        "fundamento": "Portaria DIRBEN/INSS nº 990/2022, Anexo V; Lei nº 8.213/1991, arts. 57 e 58.",
        "fonte_url": "https://portalin.inss.gov.br/assets/anexos/pt990/AnexoV.pdf",
    },
    "IREM-ACD": {
        "classe": "INFORMATIVO", "severidade_padrao": "INFORMATIVO",
        "titulo": "Parcela de remuneração decorrente de acordo, convenção ou dissídio",
        "explicacao": "Identifica parcela salarial de acordo coletivo. Deve ser considerada na competência correspondente e conferida quanto à origem, sem duplicar valores já lançados.",
        "bloqueia_previa": False,
        "fundamento": "Portaria DIRBEN/INSS nº 990/2022, Anexo V.",
        "fonte_url": "https://portalin.inss.gov.br/assets/anexos/pt990/AnexoV.pdf",
    },
}

INDICADOR_ALIASES = {
    # Variações de transcrição; os códigos oficiais permanecem os do Anexo V.
    "PREC-FACULT-CONC": "PREC-FACULTCONC",
    "PREC-FACULT-CONT": "PREC-FACULTCONC",
    "IREC-DEPEND": "IREC-INDPEND",
}


def interpretar_indicador_cnis(
    codigo: Any,
    competencia: str | None = None,
    categoria: str | None = None,
) -> dict[str, Any] | None:
    """Retorna interpretação técnica do indicador, considerando a competência quando possível.

    A interpretação não corrige o CNIS nem decide validade jurídica. Indicadores
    agregados são encaminhados para conferência, e regras temporais incompatíveis
    com a competência geram alerta em vez de aplicação retroativa.
    """
    raw_code = str(codigo or "").strip().upper()
    official_code, subindicator = extrair_codigo_e_subindicador(raw_code)
    official_code = INDICADOR_ALIASES.get(official_code, official_code)
    base = INDICADORES_CNIS.get(official_code)
    catalog_occurrences = localizar_ocorrencias_codigo(official_code)
    if base is None and len(catalog_occurrences) == 1:
        occurrence = catalog_occurrences[0]
        base = {
            "classe": occurrence["classe"],
            "severidade_padrao": occurrence["severidade_padrao"],
            "titulo": occurrence["titulo"],
            "explicacao": occurrence["esclarecimentos"],
            "bloqueia_previa": occurrence["bloqueia_previa"],
            "fundamento": (
                "Portaria DIRBEN/INSS nº 990/2022, Anexo V, "
                "alterado pela Portaria DIRBEN/INSS nº 1.316/2025."
            ),
            "fonte_url": occurrence["fonte_url"],
        }
    if base is None and not catalog_occurrences:
        return None
    result = dict(base or {
        "classe": "INDICADOR_CNIS_AMBIGUO",
        "severidade_padrao": "CONFERIR",
        "titulo": "Indicador CNIS com mais de uma ocorrência no Anexo V",
        "explicacao": (
            "Este código aparece em mais de um contexto no Anexo V. "
            "O simulador preservou as ocorrências, mas não escolheu uma descrição "
            "por aproximação. Confira o grupo, a descrição e os indicadores "
            "associados no extrato original."
        ),
        "bloqueia_previa": False,
        "fundamento": (
            "Portaria DIRBEN/INSS nº 990/2022, Anexo V, "
            "alterado pela Portaria DIRBEN/INSS nº 1.316/2025."
        ),
        "fonte_url": SOURCE_INDICATORS[0],
    })
    result["codigo_oficial"] = official_code
    result["severidade"] = result.get("severidade_padrao", result.get("classe", "CONFERIR"))

    if len(catalog_occurrences) == 1:
        occurrence = catalog_occurrences[0]
        result.update({
            "severidade": occurrence["severidade_padrao"],
            "titulo": occurrence["titulo"],
            "explicacao": occurrence["esclarecimentos"],
            "fonte_url": occurrence["fonte_url"],
            "ocorrencia_catalogo_id": occurrence["id"],
            "classe_anexo_v": occurrence["classe"],
            "grupo_anexo_v": occurrence["grupo"],
            "descricao_oficial_indicador": occurrence["descricao_oficial"],
            "pagina_anexo_v": occurrence["pagina_anexo_v"],
            "efeito_preliminar": occurrence["efeito_preliminar"],
            "data_versao_anexo": occurrence["data_versao_anexo"],
            "bloqueia_ajustes_ec103": bool(occurrence.get("bloqueia_ajustes_ec103", False)),
            "catalogo_contexto_ambiguo": False,
        })
        # O Anexo V separa alerta e acerto de pendência. A anotação da classe
        # nunca deve ser convertida em bloqueio apenas porque o registro tem sigla.
        result["bloqueia_previa"] = bool(occurrence["bloqueia_previa"])
    elif len(catalog_occurrences) > 1:
        result.update({
            "catalogo_contexto_ambiguo": True,
            "ocorrencias_catalogo": [
                {
                    "id": item["id"],
                    "classe": item["classe"],
                    "grupo": item["grupo"],
                    "descricao_oficial": item["descricao_oficial"],
                    "pagina_anexo_v": item["pagina_anexo_v"],
                    "efeito_preliminar": item["efeito_preliminar"],
                    "esclarecimentos": item["esclarecimentos"],
                }
                for item in catalog_occurrences
            ],
        })
        if not subindicator:
            result["severidade"] = "REVISAO_OBRIGATORIA"
            result["bloqueia_previa"] = True
            result["titulo"] = "Indicador com múltiplos contextos no Anexo V — revisão obrigatória"
            result["explicacao"] = (
                "O Anexo V apresenta mais de uma ocorrência vinculada a este código. "
                "Sem subindicador, classe ou contexto que permita distinguir a ocorrência, "
                "o simulador não seleciona uma delas nem presume seu efeito. A competência "
                "fica fora da prévia automática até que o advogado confira o extrato detalhado, "
                "identifique a ocorrência correta e registre a hipótese documentada."
            )

    # PREC-FBR é um código principal com motivos operacionais distintos.
    # A ocorrência específica complementa a interpretação geral sem alterar
    # a natureza de pendência nem liberar automaticamente a contribuição.
    if official_code == "PREC-FBR" and subindicator:
        occurrence = localizar_ocorrencia_prec_fbr(subindicator)
        result["subindicador_oficial"] = subindicator
        if occurrence:
            result.update({
                "severidade": occurrence["severidade_padrao"],
                "titulo": occurrence["titulo"],
                "explicacao": occurrence["esclarecimentos"],
                "ocorrencia_catalogo_id": occurrence["id"],
                "descricao_oficial_subindicador": occurrence["descricao_oficial"],
                "pagina_anexo_v": occurrence["pagina_anexo_v"],
                "versao_catalogo": occurrence["versao_normativa"],
                "data_versao_anexo": occurrence["data_versao_anexo"],
                "classe_anexo_v": occurrence["classe"],
                "grupo_anexo_v": occurrence["grupo"],
                "efeito_preliminar": occurrence["efeito_preliminar"],
                "bloqueia_previa": occurrence["bloqueia_previa"],
                "catalogo_contexto_ambiguo": False,
                "catalogo_ocorrencia_especifica": True,
                "subindicador_catalogado": True,
            })
        else:
            result.update({
                "severidade": "REVISAO_OBRIGATORIA",
                "bloqueia_previa": True,
                "titulo": "Subindicador PREC-FBR ainda não catalogado — revisão obrigatória",
                "explicacao": (
                    "O CNIS apresenta o subindicador " + subindicator + ", mas ele não "
                    "está reconhecido nesta versão do catálogo contextual. Não foi "
                    "atribuído a outro motivo por semelhança. Manter a competência "
                    "pendente de conferência e consultar a redação oficial do Anexo V "
                    "vigente na competência antes de qualquer ajuste."
                ),
                "catalogo_ocorrencia_especifica": False,
                "catalogo_contexto_ambiguo": False,
                "subindicador_catalogado": False,
            })
    normalized_competence = str(competencia or "").strip()
    category_text = str(categoria or "").strip().upper()

    # PREM-BLOQ-EC103 bloqueia a operação de ajuste entre competências, mas
    # não é sinônimo de salário abaixo do mínimo nem prova de invalidade do
    # pagamento para todos os fins. Preserve o bloqueio operacional separado.
    if official_code == "PREM-BLOQ-EC103":
        result["severidade"] = "CONFERIR"
        result["bloqueia_previa"] = False
        result["bloqueia_ajustes_ec103"] = True
        result["explicacao"] = (
            "O Anexo V indica bloqueio da remuneração/contribuição para operações de "
            "ajuste entre competências. Este marcador não é sinônimo de PSC-MEN-SM-EC103 "
            "e não prova, isoladamente, que a competência esteja abaixo do mínimo ou que "
            "a remuneração seja inválida para todos os fins. Identifique a pendência de "
            "origem antes de decidir sobre tempo, carência ou salário de contribuição."
        )

    if official_code == "PREC-MENOR-MIN":
        if normalized_competence and normalized_competence < "2019-11":
            result["vigencia_regra"] = "competência anterior a 11/2019"
            result["explicacao"] = (
                "Competência anterior a 11/2019: o Anexo V relaciona este indicador a recolhimentos "
                "inferiores ao mínimo, desde 07/1994, em categorias como contribuinte individual, "
                "facultativo e segurado especial, observando o marco de 09/2015 indicado no Anexo V. "
                "Para empregado doméstico, desde 10/2015 o CNIS utiliza remunerações do eSocial. "
                "Sem ajuste válido, o lançamento não deve ser "
                "utilizado automaticamente para tempo, carência ou salário de contribuição. "
                "Confira a categoria, alíquota, base de cálculo e prova do pagamento."
            )
        elif normalized_competence:
            result["vigencia_regra"] = "competência a partir de 11/2019 — conferir categoria"
            result["explicacao"] = (
                "Competência a partir de 11/2019: o Anexo V informa que, para contribuinte individual "
                "por conta própria e prestador de serviço, a pendência de mínimo passou a ser "
                "identificada pelo PSC-MEN-SM-EC103. Se PREC-MENOR-MIN ainda aparece, confira a "
                "categoria e o código do recolhimento; não reclassifique automaticamente nem aplique "
                "a regra de outra categoria."
            )
            if any(token in category_text for token in ("INDIVIDUAL", "AUTONOMO", "AUTÔNOMO", "CI")):
                result["explicacao"] += (
                    " A categoria cadastrada parece ser contribuinte individual; valide se o recolhimento "
                    "é por conta própria ou como prestador de serviço e se o marcador deveria ser PSC."
                )
        else:
            result["vigencia_regra"] = "desde 07/1994; mudança operacional para certas categorias em 11/2019"
    elif official_code == "PSC-MEN-SM-EC103":
        if normalized_competence and normalized_competence < "2019-11":
            result["severidade"] = "CONFERIR"
            result["bloqueia_previa"] = False
            result["vigencia_regra"] = "indicador vinculado à regra pós-EC 103/2019"
            result["explicacao"] = (
                "O PSC-MEN-SM-EC103 está associado ao ajuste introduzido pela EC 103/2019. "
                "Como a competência informada é anterior a 11/2019, confira se o código foi "
                "extraído corretamente ou se houve erro de associação; não aplique retroativamente "
                "o art. 29 da EC 103."
            )
        else:
            result["vigencia_regra"] = "a partir de 13/11/2019"
    elif official_code == "PREC-FACULTCONC":
        result["vigencia_regra"] = "regra operacional do Anexo V atualizada em 10/09/2025"
        if category_text and "FACULT" not in category_text:
            result["explicacao"] += (
                " A categoria informada não aparece como facultativa; confira se o indicador foi "
                "associado ao registro correto no CNIS."
            )
    elif official_code in {"IREC-INDPEND", "IREM-INDPEND"}:
        result["vigencia_regra"] = "indicador sintético; depende do detalhamento da competência"
    elif official_code == "PREC-COD1821":
        result["vigencia_regra"] = "situações específicas de mandato eletivo entre 02/1998 e 09/2004"
    elif official_code == "IREC-LC123":
        result["vigencia_regra"] = "conforme plano e alíquota recolhida em cada competência"

    return result


SEVERITY_ORDER = {
    "BLOQUEIA_PREVIA": 0,
    "PENDENCIA_OFICIAL": 1,
    "REVISAO_OBRIGATORIA": 2,
    "CONFERIR": 3,
    "INFORMATIVO": 4,
}
_INDICATOR_RE = re.compile(r"\b[A-Z][A-Z0-9]*(?:[-_][A-Z0-9]+)*\b")


def _payload(row: dict[str, Any]) -> dict[str, Any]:
    try:
        value = json.loads(row.get("observacoes") or "{}")
    except (TypeError, json.JSONDecodeError):
        return {}
    return value if isinstance(value, dict) else {}


def _tokens_from_indicator_text(value: Any) -> list[str]:
    text = str(value or "").upper()
    composite = re.compile(
        r"\bPREC\s*-\s*FBR\s*\(\s*(FBR\s*-\s*AUT\s*-\s*[A-Z0-9]+)\s*\)"
    )
    values: list[str] = []
    for match in composite.finditer(text):
        subindicator = re.sub(r"\s+", "", match.group(1))
        values.append(f"PREC-FBR ({subindicator})")
    text = composite.sub(" ", text)
    values.extend(_INDICATOR_RE.findall(text))
    return values

def _indicator_tokens(row: dict[str, Any]) -> list[str]:
    # O cenário hipotético pode substituir a lista efetiva de indicadores sem
    # apagar o payload original, que permanece como evidência documental.
    if "indicadores_cenario" in row:
        override = row.get("indicadores_cenario") or []
        if isinstance(override, str):
            return list(dict.fromkeys(_tokens_from_indicator_text(override)))
        if isinstance(override, list):
            values: list[str] = []
            for item in override:
                values.extend(_tokens_from_indicator_text(item))
            return list(dict.fromkeys(values))
        return []

    payload = _payload(row)
    values: list[str] = []
    raw = row.get("indicador_cnis")
    if raw:
        values.extend(_tokens_from_indicator_text(raw))
    payload_values = payload.get("indicadores") or []
    if isinstance(payload_values, str):
        values.extend(_tokens_from_indicator_text(payload_values))
    elif isinstance(payload_values, list):
        for item in payload_values:
            values.extend(_tokens_from_indicator_text(item))

    # Alguns extratos armazenam o código e o motivo em campos separados.
    # Quando ambos aparecem no mesmo registro, recompomos a ocorrência contextual.
    standalone_subindicators = [
        item for item in values if item.startswith("FBR-AUT-")
    ]
    if "PREC-FBR" in values and standalone_subindicators:
        values = [
            item for item in values
            if item != "PREC-FBR" and not item.startswith("FBR-AUT-")
        ]
        values.extend(f"PREC-FBR ({item})" for item in standalone_subindicators)
    return list(dict.fromkeys(values))

def _sequence_number(value: Any) -> int | None:
    """Converte sequência CNIS positiva sem aceitar valores ambíguos."""
    if value is None or str(value).strip() == "":
        return None
    try:
        parsed = int(str(value).strip())
    except (TypeError, ValueError):
        return None
    return parsed if parsed > 0 else None


def _competencia_mes_indice(value: Any) -> int | None:
    """Converte AAAA-MM em índice mensal, rejeitando competências inválidas."""
    raw = str(value or "").strip()
    if not re.fullmatch(r"\d{4}-(0[1-9]|1[0-2])", raw):
        return None
    try:
        parsed = date.fromisoformat(raw + "-01")
    except ValueError:
        return None
    return parsed.year * 12 + parsed.month - 1


def _indice_competencia_mes(value: int) -> str:
    year, month_zero_based = divmod(int(value), 12)
    return f"{year:04d}-{month_zero_based + 1:02d}"


def _centavos_inteiros_nao_negativos(value: Any) -> int | None:
    """Valida centavos monetários sem truncar frações nem aceitar bool/NaN."""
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


def _finding(
    code: str,
    severity: str,
    title: str,
    description: str,
    *,
    link_id: int | None = None,
    remuneration_id: int | None = None,
    sequence: int | None = None,
    competence: str | None = None,
    indicator: str | None = None,
    source: str = "auditoria_local",
) -> dict[str, Any]:
    return {
        "codigo": code,
        "severidade": severity,
        "titulo": title,
        "descricao": description,
        "vinculo_id": link_id,
        "remuneracao_id": remuneration_id,
        "sequencia_cnis": sequence,
        "competencia": competence,
        "indicador": indicator,
        "origem": source,
    }


def auditar_registros_cnis(
    vinculos: list[dict[str, Any]],
    remuneracoes: list[dict[str, Any]],
    *,
    salario_minimo: dict[str, int] | None = None,
    teto_rgps: dict[str, int] | None = None,
    competencias_documentadas_por_vinculo: dict[int, set[str]] | None = None,
    competencias_com_salario_por_vinculo: dict[int, set[str]] | None = None,
) -> list[dict[str, Any]]:
    """Audita relações e remunerações sem modificar qualquer registro."""
    minimums = salario_minimo or {}
    ceilings = teto_rgps or {}
    findings: list[dict[str, Any]] = []
    links_by_sequence: dict[int, list[dict[str, Any]]] = defaultdict(list)
    links_by_id = {int(row["id"]): row for row in vinculos if row.get("id") is not None}
    competencias_por_vinculo: dict[int, set[str]] = defaultdict(set)
    competencias_com_salario_por_vinculo: dict[int, set[str]] = defaultdict(set)

    # O JSON bruto pode conter lançamentos que o importador não levou para a
    # tabela operacional. Eles contam como competência documentada, mas só
    # valores positivos de salário de contribuição servem como marcos da série.
    for raw_link_id, months in (competencias_documentadas_por_vinculo or {}).items():
        try:
            normalized_link_id = int(raw_link_id)
        except (TypeError, ValueError):
            continue
        if normalized_link_id not in links_by_id or not isinstance(months, (set, list, tuple)):
            continue
        for month in months:
            if _competencia_mes_indice(month) is not None:
                competencias_por_vinculo[normalized_link_id].add(str(month))

    for raw_link_id, months in (competencias_com_salario_por_vinculo or {}).items():
        try:
            normalized_link_id = int(raw_link_id)
        except (TypeError, ValueError):
            continue
        if normalized_link_id not in links_by_id or not isinstance(months, (set, list, tuple)):
            continue
        for month in months:
            if _competencia_mes_indice(month) is not None:
                competencias_com_salario_por_vinculo[normalized_link_id].add(str(month))

    for link in vinculos:
        link_id = int(link["id"]) if link.get("id") is not None else None
        sequence = link.get("sequencia_cnis")
        raw_start = str(link.get("data_inicio") or "").strip()
        raw_end = str(link.get("data_fim") or "").strip()
        try:
            start = date.fromisoformat(raw_start) if raw_start else None
        except (TypeError, ValueError):
            start = None
            findings.append(_finding(
                "DATA_VINCULO_INVALIDA", "REVISAO_OBRIGATORIA", "Data inicial do vínculo inválida",
                "A data inicial não está em formato ISO válido. O registro foi preservado e não deve ser corrigido por inferência.",
                link_id=link_id, sequence=sequence,
            ))
        try:
            end = date.fromisoformat(raw_end) if raw_end else None
        except (TypeError, ValueError):
            end = None
            findings.append(_finding(
                "DATA_FIM_VINCULO_INVALIDA", "BLOQUEIA_PREVIA", "Data final do vínculo inválida",
                "A data final informada não está em formato ISO válido. Não foi tratada como vínculo em aberto, pois isso poderia superestimar o tempo.",
                link_id=link_id, sequence=sequence,
            ))
        if start and end and end < start:
            findings.append(_finding(
                "PERIODO_VINCULO_INVERTIDO", "BLOQUEIA_PREVIA", "Período de vínculo invertido",
                "A data fim é anterior à data início. Conferir o CNIS/documento de origem; nenhuma data foi trocada automaticamente.",
                link_id=link_id, sequence=sequence,
            ))
        if start is None and not raw_start:
            findings.append(_finding(
                "VINCULO_SEM_DATA_INICIO", "BLOQUEIA_PREVIA", "Vínculo sem data inicial utilizável",
                "O registro não possui data inicial legível e não pode compor a contagem preliminar de tempo.",
                link_id=link_id, sequence=sequence,
            ))
        sequence_number = _sequence_number(sequence)
        if sequence is not None and sequence_number is None:
            findings.append(_finding(
                "SEQUENCIA_CNIS_INVALIDA", "BLOQUEIA_PREVIA", "Sequência CNIS inválida",
                "A sequência do vínculo não é um número inteiro positivo. Não é seguro associar remunerações usando este campo.",
                link_id=link_id,
            ))
        if sequence_number is not None:
            links_by_sequence[sequence_number].append(link)
        if str(link.get("confianca_extracao") or "").upper() == "BAIXA":
            findings.append(_finding(
                "VINCULO_BAIXA_CONFIANCA", "BLOQUEIA_PREVIA", "Vínculo com baixa confiança de extração",
                "A extração contém incerteza. Conferir a página e o texto original antes de utilizar datas ou categoria.",
                link_id=link_id, sequence=sequence,
            ))
        link_indicator_tokens = _indicator_tokens(link)
        link_has_specific_detail = any(
            (
                detail := interpretar_indicador_cnis(
                    item, categoria=link.get("categoria")
                )
            ) is not None
            and str(detail.get("codigo_oficial") or "").upper()
            not in {"IREM-INDPEND", "IREC-INDPEND"}
            for item in link_indicator_tokens
        )
        for indicator in link_indicator_tokens:
            metadata = interpretar_indicador_cnis(
                indicator, categoria=link.get("categoria")
            )
            if metadata:
                finding = _finding(
                    "INDICADOR_CNIS_" + metadata["codigo_oficial"].replace("-", "_"),
                    metadata["severidade"],
                    metadata["titulo"], metadata["explicacao"],
                    link_id=link_id, sequence=sequence, indicator=indicator,
                    source="Anexo V — Portaria DIRBEN/INSS 990/2022, alterado",
                )
                finding["fundamento"] = metadata.get("fundamento")
                finding["fonte_oficial"] = metadata.get("fonte_url")
                finding["vigencia_regra"] = metadata.get("vigencia_regra")
                finding["classe_anexo_v"] = metadata.get("classe_anexo_v")
                finding["grupo_anexo_v"] = metadata.get("grupo_anexo_v")
                finding["descricao_oficial_indicador"] = metadata.get("descricao_oficial_indicador")
                finding["pagina_anexo_v"] = metadata.get("pagina_anexo_v")
                finding["efeito_preliminar"] = metadata.get("efeito_preliminar")
                finding["bloqueia_previa"] = bool(metadata.get("bloqueia_previa", False))
                finding["bloqueia_ajustes_ec103"] = bool(metadata.get("bloqueia_ajustes_ec103", False))
                finding["indicador_agregador_com_detalhe"] = (
                    str(metadata.get("codigo_oficial") or "").upper()
                    in {"IREM-INDPEND", "IREC-INDPEND"}
                    and link_has_specific_detail
                )
                finding["catalogo_contexto_ambiguo"] = metadata.get("catalogo_contexto_ambiguo", False)
                possible_occurrences = metadata.get("ocorrencias_catalogo") or []
                finding["ocorrencias_catalogo_resumo"] = " | ".join(
                    (
                        f"{entry.get('classe')} / {entry.get('grupo')} / "
                        f"p. {entry.get('pagina_anexo_v')}: "
                        f"{entry.get('descricao_oficial')} — "
                        f"Efeito: {entry.get('efeito_preliminar')}"
                    )
                    for entry in possible_occurrences
                )
                findings.append(finding)
            else:
                finding = _finding(
                    "INDICADOR_CNIS_NAO_CATALOGADO", "CONFERIR",
                    "Indicador CNIS sem descrição catalogada nesta versão",
                    f"O código {indicator} foi preservado, mas ainda não tem descrição validada no catálogo local. Consulte a legenda do extrato e o Anexo V vigente.",
                    link_id=link_id, sequence=sequence, indicator=indicator,
                )
                finding["fundamento"] = "Anexo V da Portaria DIRBEN/INSS nº 990/2022."
                finding["fonte_oficial"] = SOURCE_INDICATORS[0]
                findings.append(finding)

    for sequence, records in links_by_sequence.items():
        if len(records) > 1:
            findings.append(_finding(
                "SEQUENCIA_CNIS_REPETIDA", "BLOQUEIA_PREVIA", "Sequência CNIS repetida",
                f"A sequência {sequence} aparece em {len(records)} vínculos. As remunerações dessa sequência não devem ser associadas automaticamente.",
                sequence=sequence,
            ))

    for index, first in enumerate(vinculos):
        if first.get("categoria") == "BENEFICIO":
            continue
        try:
            first_start = date.fromisoformat(str(first.get("data_inicio") or ""))
            first_end = date.fromisoformat(str(first.get("data_fim"))) if first.get("data_fim") else date.max
        except (TypeError, ValueError):
            continue
        for second in vinculos[index + 1:]:
            if second.get("categoria") == "BENEFICIO":
                continue
            try:
                second_start = date.fromisoformat(str(second.get("data_inicio") or ""))
                second_end = date.fromisoformat(str(second.get("data_fim"))) if second.get("data_fim") else date.max
            except (TypeError, ValueError):
                continue
            overlap_start = max(first_start, second_start)
            overlap_end = min(first_end, second_end)
            if overlap_start <= overlap_end and first.get("id") != second.get("id"):
                findings.append(_finding(
                    "VINCULOS_CONCOMITANTES", "INFORMATIVO", "Vínculos concomitantes",
                    f"Os vínculos #{first.get('id')} e #{second.get('id')} se sobrepõem de {overlap_start.isoformat()} a {overlap_end.isoformat()}. A concomitância pode ser legítima; conferir e evitar duplicidade de tempo.",
                    link_id=int(first["id"]) if first.get("id") is not None else None,
                    sequence=first.get("sequencia_cnis"),
                ))

    by_competence: dict[str, list[dict[str, Any]]] = defaultdict(list)
    by_link_competence: dict[tuple[str, str, str, str], list[dict[str, Any]]] = defaultdict(list)
    for salary_index, salary in enumerate(remuneracoes):
        salary_id = int(salary["id"]) if salary.get("id") is not None else None
        link_id = int(salary["vinculo_id"]) if salary.get("vinculo_id") is not None else None
        link = links_by_id.get(link_id) if link_id is not None else None
        raw_salary_sequence = salary.get("sequencia_cnis")
        if raw_salary_sequence is None:
            raw_salary_sequence = _payload(salary).get("sequencia_cnis")
        sequence = _sequence_number(raw_salary_sequence)
        if raw_salary_sequence is not None and sequence is None:
            findings.append(_finding(
                "SEQUENCIA_REMUNERACAO_INVALIDA", "BLOQUEIA_PREVIA",
                "Sequência inválida na remuneração",
                "A sequência da remuneração não é um número inteiro positivo. Não foi feita associação automática.",
                link_id=link_id, remuneration_id=salary_id,
                competence=str(salary.get("competencia") or "") or None,
            ))
        if sequence is None and link:
            sequence = _sequence_number(link.get("sequencia_cnis"))

        if link_id is None and raw_salary_sequence is None:
            findings.append(_finding(
                "REMUNERACAO_SEM_VINCULO_OU_SEQUENCIA",
                "BLOQUEIA_PREVIA",
                "Remuneração sem vínculo nem sequência CNIS",
                (
                    "A remuneração foi preservada, mas não informa identificador de vínculo "
                    "nem sequência CNIS. Não é seguro associá-la por proximidade de datas ou "
                    "valores; confira o extrato original e faça a associação manual."
                ),
                remuneration_id=salary_id,
                competence=str(salary.get("competencia") or "") or None,
            ))

        raw_payment_date = str(salary.get("data_pagamento") or "").strip()
        if raw_payment_date:
            valid_payment_date = bool(re.fullmatch(r"\d{4}-\d{2}-\d{2}", raw_payment_date))
            if valid_payment_date:
                try:
                    date.fromisoformat(raw_payment_date)
                except ValueError:
                    valid_payment_date = False
            if not valid_payment_date:
                findings.append(_finding(
                    "DATA_PAGAMENTO_INVALIDA",
                    "REVISAO_OBRIGATORIA",
                    "Data de pagamento inválida",
                    (
                        "A data de pagamento registrada não está em formato de data válido "
                        "(AAAA-MM-DD). O conteúdo original foi preservado; confira o documento "
                        "antes de corrigir."
                    ),
                    link_id=link_id,
                    remuneration_id=salary_id,
                    sequence=sequence,
                    competence=str(salary.get("competencia") or "") or None,
                ))

        if link_id is not None and link is None:
            findings.append(_finding(
                "REMUNERACAO_VINCULO_NAO_ENCONTRADO", "BLOQUEIA_PREVIA",
                "Remuneração aponta para vínculo inexistente",
                "O identificador do vínculo associado à remuneração não foi encontrado entre os vínculos deste cliente. O registro foi preservado e não será associado a outro vínculo por aproximação.",
                link_id=link_id, remuneration_id=salary_id,
                sequence=sequence,
                competence=str(salary.get("competencia") or "") or None,
            ))
        elif link is not None and raw_salary_sequence is not None:
            linked_sequence = _sequence_number(link.get("sequencia_cnis"))
            raw_sequence_number = _sequence_number(raw_salary_sequence)
            if linked_sequence is not None and raw_sequence_number is not None and linked_sequence != raw_sequence_number:
                findings.append(_finding(
                    "SEQUENCIA_REMUNERACAO_DIVERGENTE", "BLOQUEIA_PREVIA",
                    "Sequência da remuneração diverge do vínculo associado",
                    f"A remuneração informa a sequência {raw_sequence_number}, mas o vínculo associado informa {linked_sequence}. Conferir o extrato original antes de utilizar este salário.",
                    link_id=link_id, remuneration_id=salary_id,
                    sequence=raw_sequence_number,
                    competence=str(salary.get("competencia") or "") or None,
                ))
        elif link_id is None and sequence is not None and len(links_by_sequence.get(sequence, [])) > 1:
            findings.append(_finding(
                "SEQUENCIA_REMUNERACAO_ASSOCIACAO_AMBIGUA", "BLOQUEIA_PREVIA",
                "Remuneração com associação ambígua",
                "A remuneração informa uma sequência que aparece em mais de um vínculo. O sistema preservou a sequência, mas não escolheu qual vínculo corresponde à competência. Confira o extrato original e associe manualmente após a conferência.",
                remuneration_id=salary_id, sequence=sequence,
                competence=str(salary.get("competencia") or "") or None,
            ))
        elif link_id is None and raw_salary_sequence is not None and sequence is not None and sequence not in links_by_sequence:
            findings.append(_finding(
                "SEQUENCIA_REMUNERACAO_SEM_VINCULO", "CONFERIR",
                "Sequência da remuneração sem vínculo correspondente",
                "A remuneração informa uma sequência que não aparece nos vínculos importados. Pode haver trecho ausente no extrato ou registro de outra natureza; confira o PDF sem associar automaticamente.",
                remuneration_id=salary_id, sequence=sequence,
                competence=str(salary.get("competencia") or "") or None,
            ))
        competence = str(salary.get("competencia") or "")
        try:
            valid_competence = bool(re.fullmatch(r"\d{4}-(0[1-9]|1[0-2])", competence))
            if valid_competence:
                date.fromisoformat(competence + "-01")
        except ValueError:
            valid_competence = False
        if not valid_competence:
            findings.append(_finding(
                "COMPETENCIA_INVALIDA", "BLOQUEIA_PREVIA", "Competência inválida",
                "A competência não está no formato AAAA-MM ou não representa um mês válido.",
                link_id=link_id, remuneration_id=salary_id, sequence=sequence,
                competence=competence or None,
            ))
            continue

        raw_amount = salary.get("valor_centavos")
        if raw_amount is None and bool(salary.get("salario_contribuicao_ausente")):
            amount_cents = 0
        else:
            amount_cents = _centavos_inteiros_nao_negativos(raw_amount)
        if amount_cents is None:
            findings.append(_finding(
                "REMUNERACAO_VALOR_INVALIDO", "BLOQUEIA_PREVIA",
                "Valor de remuneração inválido",
                (
                    "O salário de contribuição está armazenado com valor não inteiro em centavos, "
                    "booleano, negativo ou não numérico. O registro foi preservado, mas bloqueado "
                    "para impedir truncamento e alteração silenciosa da média ou da carência. "
                    "Os demais indicadores do registro continuam sendo auditados."
                ),
                link_id=link_id, remuneration_id=salary_id, sequence=sequence,
                competence=competence,
            ))

        if link is not None and link_id is not None:
            linked_sequence = _sequence_number(link.get("sequencia_cnis"))
            sequence_matches = (
                raw_salary_sequence is None
                or (
                    _sequence_number(raw_salary_sequence) is not None
                    and _sequence_number(raw_salary_sequence) == linked_sequence
                )
            )
            # Uma competência com sequência divergente não pode preencher
            # lacuna nem servir de marco para aquele vínculo.
            if sequence_matches:
                competencias_por_vinculo[link_id].add(competence)
                if (
                    amount_cents is not None
                    and not bool(salary.get("salario_contribuicao_ausente"))
                    and amount_cents > 0
                ):
                    competencias_com_salario_por_vinculo[link_id].add(competence)

        payload = _payload(salary)
        if amount_cents is not None and (
            bool(salary.get("salario_contribuicao_ausente")) or amount_cents <= 0
        ):
            findings.append(_finding(
                "SALARIO_CONTRIBUICAO_AUSENTE", "BLOQUEIA_PREVIA", "Salário de contribuição ausente ou ilegível",
                "A competência foi preservada, mas não contém salário positivo legível. O valor da contribuição paga não foi reutilizado como salário.",
                link_id=link_id, remuneration_id=salary_id, sequence=sequence,
                competence=competence,
            ))
        if str(payload.get("confianca_extracao") or "").upper() == "BAIXA":
            findings.append(_finding(
                "REMUNERACAO_BAIXA_CONFIANCA", "BLOQUEIA_PREVIA", "Remuneração com baixa confiança de extração",
                "O valor ou a associação não foi reconhecido com segurança. Conferir a linha original no PDF.",
                link_id=link_id, remuneration_id=salary_id, sequence=sequence,
                competence=competence,
            ))
        codes = set(str(x) for x in payload.get("codigos_alerta_validacao", []) or [])
        if "SALARIOS_CONFLITANTES_NA_COMPETENCIA" in codes:
            findings.append(_finding(
                "SALARIOS_CONFLITANTES_NA_COMPETENCIA", "BLOQUEIA_PREVIA", "Salários conflitantes na mesma competência",
                "Foram preservadas alternativas diferentes. O sistema não escolheu um valor automaticamente.",
                link_id=link_id, remuneration_id=salary_id, sequence=sequence,
                competence=competence,
            ))
        if link:
            try:
                start_month = date.fromisoformat(str(link.get("data_inicio") or "")).strftime("%Y-%m")
            except (TypeError, ValueError):
                start_month = ""
            try:
                end_month = date.fromisoformat(str(link.get("data_fim"))).strftime("%Y-%m") if link.get("data_fim") else ""
            except (TypeError, ValueError):
                end_month = ""
            if (start_month and competence < start_month) or (end_month and competence > end_month):
                findings.append(_finding(
                    "COMPETENCIA_FORA_DO_PERIODO_DO_VINCULO", "BLOQUEIA_PREVIA",
                    "Remuneração fora do período do vínculo",
                    f"A competência {competence} está fora do período cadastrado do vínculo ({start_month or 'sem início'} a {end_month or 'em aberto'}). Conferir data de admissão/desligamento e vínculo de origem.",
                    link_id=link_id, remuneration_id=salary_id, sequence=sequence,
                    competence=competence,
                ))
        salary_indicator_tokens = _indicator_tokens(salary)
        salary_category = (link or {}).get("categoria") or salary.get("categoria")
        salary_has_specific_detail = any(
            (
                detail := interpretar_indicador_cnis(
                    item, competencia=competence, categoria=salary_category
                )
            ) is not None
            and str(detail.get("codigo_oficial") or "").upper()
            not in {"IREM-INDPEND", "IREC-INDPEND"}
            for item in salary_indicator_tokens
        )
        for indicator in salary_indicator_tokens:
            metadata = interpretar_indicador_cnis(
                indicator, competencia=competence,
                categoria=salary_category,
            )
            if metadata:
                finding = _finding(
                    "INDICADOR_CNIS_" + metadata["codigo_oficial"].replace("-", "_"),
                    metadata["severidade"],
                    metadata["titulo"], metadata["explicacao"],
                    link_id=link_id, remuneration_id=salary_id,
                    sequence=sequence, competence=competence,
                    indicator=indicator,
                    source="Anexo V — Portaria DIRBEN/INSS 990/2022, alterado",
                )
                finding["fundamento"] = metadata.get("fundamento")
                finding["fonte_oficial"] = metadata.get("fonte_url")
                finding["vigencia_regra"] = metadata.get("vigencia_regra")
                finding["classe_anexo_v"] = metadata.get("classe_anexo_v")
                finding["grupo_anexo_v"] = metadata.get("grupo_anexo_v")
                finding["descricao_oficial_indicador"] = metadata.get("descricao_oficial_indicador")
                finding["pagina_anexo_v"] = metadata.get("pagina_anexo_v")
                finding["efeito_preliminar"] = metadata.get("efeito_preliminar")
                finding["bloqueia_previa"] = bool(metadata.get("bloqueia_previa", False))
                finding["bloqueia_ajustes_ec103"] = bool(metadata.get("bloqueia_ajustes_ec103", False))
                finding["indicador_agregador_com_detalhe"] = (
                    str(metadata.get("codigo_oficial") or "").upper()
                    in {"IREM-INDPEND", "IREC-INDPEND"}
                    and salary_has_specific_detail
                )
                finding["catalogo_contexto_ambiguo"] = metadata.get("catalogo_contexto_ambiguo", False)
                possible_occurrences = metadata.get("ocorrencias_catalogo") or []
                finding["ocorrencias_catalogo_resumo"] = " | ".join(
                    (
                        f"{entry.get('classe')} / {entry.get('grupo')} / "
                        f"p. {entry.get('pagina_anexo_v')}: "
                        f"{entry.get('descricao_oficial')} — "
                        f"Efeito: {entry.get('efeito_preliminar')}"
                    )
                    for entry in possible_occurrences
                )
                findings.append(finding)
            else:
                finding = _finding(
                    "INDICADOR_CNIS_NAO_CATALOGADO", "CONFERIR",
                    "Indicador CNIS sem descrição catalogada nesta versão",
                    f"O código {indicator} foi preservado, mas ainda não tem descrição validada no catálogo local. Consulte a legenda do extrato e o Anexo V vigente.",
                    link_id=link_id, remuneration_id=salary_id,
                    sequence=sequence, competence=competence, indicator=indicator,
                )
                finding["fundamento"] = "Anexo V da Portaria DIRBEN/INSS nº 990/2022."
                finding["fonte_oficial"] = SOURCE_INDICATORS[0]
                findings.append(finding)
        # Registros já excluídos pelo revisor permanecem no histórico do
        # CNIS, mas não entram nos somatórios nem geram alerta de duplicidade
        # da seleção atualmente utilizada no cálculo.
        if not bool(salary.get("descartar")) and amount_cents is not None:
            by_competence[competence].append(salary)
            launch_type = str(salary.get("tipo_lancamento") or "REMUNERACAO")
            if link_id is not None:
                association_kind, association_value = "VINCULO", str(link_id)
            elif sequence is not None:
                association_kind, association_value = "SEQUENCIA", str(sequence)
            else:
                association_kind = "REGISTRO_SEM_ASSOCIACAO"
                association_value = str(salary_id if salary_id is not None else salary_index)
            by_link_competence[
                (association_kind, association_value, competence, launch_type)
            ].append(salary)

    for (association_kind, association_value, competence, launch_type), rows in by_link_competence.items():
        link_id = int(association_value) if association_kind == "VINCULO" else None
        values = {
            int(row["valor_centavos"])
            for row in rows
            if not row.get("salario_contribuicao_ausente") and int(row.get("valor_centavos") or 0) > 0
        }
        if len(values) > 1:
            findings.append(_finding(
                "SALARIOS_CONFLITANTES_NA_COMPETENCIA", "BLOQUEIA_PREVIA",
                "Valores diferentes no mesmo vínculo e competência",
                "Há valores distintos associados ao mesmo vínculo, competência e tipo de lançamento. Nenhum valor foi escolhido automaticamente.",
                link_id=link_id,
                sequence=(
                    int(association_value)
                    if association_kind == "SEQUENCIA"
                    else None
                ),
                competence=competence,
            ))
        signatures = {
            (
                int(row.get("valor_centavos") or 0),
                int(row.get("valor_contribuicao_centavos") or 0),
                str(row.get("data_pagamento") or ""),
                str(row.get("indicador_cnis") or ""),
            )
            for row in rows
        }
        if len(rows) > 1 and len(signatures) == 1:
            findings.append(_finding(
                "POSSIVEL_REMUNERACAO_DUPLICADA", "CONFERIR",
                "Possível registro duplicado",
                "Existem lançamentos idênticos para o mesmo vínculo, competência e tipo. Conferir o PDF original; o sistema não apagou nem somou registros por conta própria.",
                link_id=link_id,
                sequence=(
                    int(association_value)
                    if association_kind == "SEQUENCIA"
                    else None
                ),
                competence=competence,
            ))

    # Identifica lacunas apenas ENTRE competências observadas com salário
    # positivo no mesmo vínculo. A lacuna é uma conferência documental: não
    # prova ausência de trabalho ou contribuição e não bloqueia a prévia.
    duplicated_sequences = {
        sequence for sequence, records in links_by_sequence.items()
        if len(records) > 1
    }
    for link in vinculos:
        if str(link.get("categoria") or "").upper() == "BENEFICIO":
            continue
        if link.get("id") is None:
            continue
        link_id = int(link["id"])
        sequence = link.get("sequencia_cnis")
        normalized_sequence = _sequence_number(sequence)
        if normalized_sequence in duplicated_sequences:
            continue
        try:
            start_date = date.fromisoformat(str(link.get("data_inicio") or ""))
            end_date = date.fromisoformat(str(link.get("data_fim"))) if link.get("data_fim") else None
        except (TypeError, ValueError):
            continue
        start_index = start_date.year * 12 + start_date.month - 1
        end_index = end_date.year * 12 + end_date.month - 1 if end_date else None
        if end_index is not None and end_index < start_index:
            continue

        known_indices = {
            index
            for month in competencias_por_vinculo.get(link_id, set())
            if (index := _competencia_mes_indice(month)) is not None
        }
        anchor_indices = sorted({
            index
            for month in competencias_com_salario_por_vinculo.get(link_id, set())
            if (index := _competencia_mes_indice(month)) is not None
            and index >= start_index
            and (end_index is None or index <= end_index)
        })
        for previous_index, next_index in zip(anchor_indices, anchor_indices[1:]):
            missing_indices = [
                index for index in range(previous_index + 1, next_index)
                if index not in known_indices
            ]
            if not missing_indices:
                continue

            gap_start = gap_end = missing_indices[0]
            gap_ranges: list[tuple[int, int]] = []
            for month_index in missing_indices[1:]:
                if month_index == gap_end + 1:
                    gap_end = month_index
                else:
                    gap_ranges.append((gap_start, gap_end))
                    gap_start = gap_end = month_index
            gap_ranges.append((gap_start, gap_end))

            for first_missing, last_missing in gap_ranges:
                first_competence = _indice_competencia_mes(first_missing)
                last_competence = _indice_competencia_mes(last_missing)
                missing_count = last_missing - first_missing + 1
                range_label = (
                    first_competence
                    if first_competence == last_competence
                    else f"{first_competence} a {last_competence}"
                )
                findings.append(_finding(
                    "LACUNA_COMPETENCIAS_REMUNERACAO",
                    "CONFERIR",
                    "Lacuna de lançamentos entre competências do vínculo",
                    (
                        f"Há lançamentos com salário de contribuição positivo em "
                        f"{_indice_competencia_mes(previous_index)} e "
                        f"{_indice_competencia_mes(next_index)}, mas não foi encontrado "
                        f"lançamento importado nas competências {range_label} "
                        f"({missing_count} competência(s)). Isso não comprova ausência de "
                        "trabalho, remuneração ou contribuição: pode haver afastamento, "
                        "suspensão, trecho não apresentado no extrato ou falha de extração. "
                        "Confira o CNIS original e os documentos antes de concluir. "
                        "O sistema não criou competências nem alterou valores."
                    ),
                    link_id=link_id,
                    sequence=sequence,
                    competence=first_competence,
                ))

    for competence, rows in by_competence.items():
        values = [
            int(row.get("valor_centavos") or 0)
            for row in rows
            if not row.get("salario_contribuicao_ausente") and int(row.get("valor_centavos") or 0) > 0
        ]
        if not values:
            continue
        total = sum(values)
        minimum = minimums.get(competence)
        ceiling = ceilings.get(competence)
        if minimum and total < int(minimum) and competence >= "2019-11":
            findings.append(_finding(
                "COMPETENCIA_AGREGADA_ABAIXO_MINIMO", "CONFERIR",
                "Somatório mensal abaixo do salário mínimo",
                f"A soma preliminar dos salários legíveis é R$ {total / 100:.2f}, inferior ao mínimo oficial da competência. Conferir concomitância, categoria e ajustes do art. 29 da EC 103/2019.",
                competence=competence,
            ))
        if ceiling and total > int(ceiling):
            findings.append(_finding(
                "SOMA_CONCOMITANTE_SUPERA_TETO", "CONFERIR",
                "Soma de remunerações supera o teto mensal",
                f"A soma dos registros é R$ {total / 100:.2f}, acima do teto cadastrado. Em concomitância pode haver múltiplas fontes pagadoras; conferir consolidação e limite mensal, sem reduzir valores originais.",
                competence=competence,
            ))

    unique: dict[tuple[Any, ...], dict[str, Any]] = {}
    for item in findings:
        key = (
            item.get("codigo"), item.get("vinculo_id"), item.get("remuneracao_id"),
            item.get("sequencia_cnis"), item.get("competencia"), item.get("indicador"),
        )
        unique.setdefault(key, item)
    return sorted(
        unique.values(),
        key=lambda item: (
            SEVERITY_ORDER.get(str(item.get("severidade")), 9),
            str(item.get("competencia") or ""),
            int(item.get("vinculo_id") or 0),
            str(item.get("codigo") or ""),
        ),
    )


def _source_excerpt(value: Any, limit: int = 360) -> str | None:
    """Reduz texto de origem sem fabricar conteúdo ou referência de página."""
    if value is None:
        return None
    compact = " ".join(str(value).split())
    if not compact:
        return None
    return compact if len(compact) <= limit else compact[:limit].rstrip() + "…"


def _positive_page(value: Any) -> int | None:
    try:
        page = int(value)
    except (TypeError, ValueError):
        return None
    return page if page > 0 else None


def auditar_cnis_cliente(database: Any, client_id: int) -> list[dict[str, Any]]:
    """Executa auditoria de relações, remunerações, indicadores e OCR do cliente."""
    with database.connection() as conn:
        links = [dict(row) for row in conn.execute(
            "SELECT * FROM vinculos WHERE cliente_id=? ORDER BY data_inicio, id",
            (int(client_id),),
        ).fetchall()]
        salaries = [dict(row) for row in conn.execute(
            "SELECT * FROM remuneracoes WHERE cliente_id=? ORDER BY competencia, id",
            (int(client_id),),
        ).fetchall()]
        minimums = {
            str(row["competencia"]): int(row["valor_centavos"])
            for row in conn.execute("SELECT competencia, valor_centavos FROM salario_minimo").fetchall()
        }
        ceilings = {
            str(row["competencia"]): int(row["valor_centavos"])
            for row in conn.execute("SELECT competencia, valor_centavos FROM teto_rgps").fetchall()
        }
        documents = [dict(row) for row in conn.execute(
            "SELECT id, nome_arquivo, dados_extraidos_json FROM documentos_cnis WHERE cliente_id=? ORDER BY id",
            (int(client_id),),
        ).fetchall()]

    links_by_sequence_for_raw: dict[int, list[dict[str, Any]]] = defaultdict(list)
    for link in links:
        sequence = _sequence_number(link.get("sequencia_cnis"))
        if sequence is not None and link.get("id") is not None:
            links_by_sequence_for_raw[sequence].append(link)

    raw_competences_by_link: dict[int, set[str]] = defaultdict(set)
    raw_positive_competences_by_link: dict[int, set[str]] = defaultdict(set)
    for document in documents:
        try:
            extracted_document = json.loads(document.get("dados_extraidos_json") or "{}")
        except (TypeError, json.JSONDecodeError):
            extracted_document = {}
        if not isinstance(extracted_document, dict):
            continue
        raw_salary_rows = extracted_document.get("remuneracoes", [])
        if not isinstance(raw_salary_rows, list):
            # A leitura principal registra a estrutura malformada como achado bloqueante.
            continue
        for raw_salary in raw_salary_rows:
            if not isinstance(raw_salary, dict):
                continue
            raw_sequence = _sequence_number(raw_salary.get("sequencia_vinculo"))
            matches = links_by_sequence_for_raw.get(raw_sequence, []) if raw_sequence is not None else []
            if len(matches) != 1:
                continue
            competence = str(raw_salary.get("competencia") or "")
            if _competencia_mes_indice(competence) is None:
                continue
            raw_link_id = int(matches[0]["id"])
            raw_competences_by_link[raw_link_id].add(competence)
            try:
                raw_amount = int(raw_salary.get("salario_contribuicao_centavos"))
            except (TypeError, ValueError, OverflowError):
                raw_amount = 0
            if raw_amount > 0:
                raw_positive_competences_by_link[raw_link_id].add(competence)

    findings = auditar_registros_cnis(
        links,
        salaries,
        salario_minimo=minimums,
        teto_rgps=ceilings,
        competencias_documentadas_por_vinculo=raw_competences_by_link,
        competencias_com_salario_por_vinculo=raw_positive_competences_by_link,
    )
    known = {
        (item.get("codigo"), item.get("sequencia_cnis"), item.get("competencia"))
        for item in findings
    }
    for document in documents:
        document_id = int(document["id"])
        file_name = document.get("nome_arquivo")
        raw_payload = document.get("dados_extraidos_json") or "{}"
        try:
            extracted = json.loads(raw_payload)
        except (TypeError, json.JSONDecodeError):
            finding = _finding(
                "DOCUMENTO_CNIS_JSON_INVALIDO",
                "BLOQUEIA_PREVIA",
                "Dados extraídos do documento CNIS estão ilegíveis",
                (
                    "O conteúdo estruturado salvo para este documento não pôde ser "
                    "interpretado como JSON. A auditoria não consegue conferir se houve "
                    "vínculos ou remunerações rejeitados na importação. Reimporte ou "
                    "confira o PDF original antes de utilizar a prévia."
                ),
                source=f"documento_cnis:{document_id}",
            )
            finding["documento_id"] = document_id
            finding["arquivo_origem"] = file_name
            findings.append(finding)
            continue

        if not isinstance(extracted, dict):
            finding = _finding(
                "DOCUMENTO_CNIS_ESTRUTURA_INVALIDA",
                "BLOQUEIA_PREVIA",
                "Estrutura dos dados extraídos do CNIS inválida",
                (
                    "O documento possui JSON válido, mas a raiz não é um objeto de "
                    "dados CNIS. A auditoria não consegue verificar registros que "
                    "possam ter sido ignorados na importação. Confira o documento "
                    "original e reimporte se necessário."
                ),
                source=f"documento_cnis:{document_id}",
            )
            finding["documento_id"] = document_id
            finding["arquivo_origem"] = file_name
            findings.append(finding)
            continue

        def valid_rows(section_name: str) -> list[dict[str, Any]]:
            section = extracted.get(section_name, [])
            if section is None:
                return []
            if not isinstance(section, list):
                finding = _finding(
                    "DOCUMENTO_CNIS_SECAO_INVALIDA",
                    "BLOQUEIA_PREVIA",
                    "Seção extraída do CNIS possui estrutura inválida",
                    (
                        f"A seção '{section_name}' não está armazenada como uma lista "
                        "de registros. A auditoria não consegue verificar os itens "
                        "dessa seção; confira o PDF original e reimporte se necessário."
                    ),
                    source=f"documento_cnis:{document_id}",
                )
                finding["documento_id"] = document_id
                finding["arquivo_origem"] = file_name
                finding["secao_origem"] = section_name
                findings.append(finding)
                return []

            valid: list[dict[str, Any]] = []
            for row_index, row in enumerate(section):
                if not isinstance(row, dict):
                    finding = _finding(
                        "DOCUMENTO_CNIS_REGISTRO_INVALIDO",
                        "BLOQUEIA_PREVIA",
                        "Registro extraído do CNIS possui estrutura inválida",
                        (
                            f"Um item da seção '{section_name}' não está no formato "
                            "de registro esperado. Confira o PDF original e reimporte "
                            "se necessário."
                        ),
                        source=f"documento_cnis:{document_id}",
                    )
                    finding["documento_id"] = document_id
                    finding["arquivo_origem"] = file_name
                    finding["secao_origem"] = section_name
                    finding["indice_registro"] = row_index
                    findings.append(finding)
                    continue
                valid.append(row)
            return valid

        extracted_inconsistencies = valid_rows("inconsistencias")
        extracted_links = valid_rows("vinculos")
        extracted_salaries = valid_rows("remuneracoes")

        for item in extracted_inconsistencies:
            key = (item.get("codigo"), item.get("sequencia_cnis"), item.get("competencia"))
            if key in known:
                continue
            findings.append({
                **item,
                "titulo": item.get("titulo") or item.get("codigo") or "Inconsistência de extração",
                "origem": "leitor_cnis",
                "documento_id": document_id,
                "arquivo_origem": file_name,
            })
            known.add(key)

        # O importador preserva o JSON bruto, mas não grava vínculos sem início
        # nem salários de contribuição negativos no banco operacional. A auditoria
        # deve expor esses descartes para que não desapareçam da revisão.
        for extracted_link in extracted_links:
            if not isinstance(extracted_link, dict) or extracted_link.get("data_inicio"):
                continue
            sequence = _sequence_number(extracted_link.get("sequencia"))
            nature = str(extracted_link.get("natureza_registro") or "VINCULO")
            finding = _finding(
                "VINCULO_IGNORADO_SEM_DATA_INICIO",
                "BLOQUEIA_PREVIA",
                "Vínculo extraído não foi importado por falta de data inicial",
                (
                    f"O leitor identificou um registro de natureza {nature}, mas não o "
                    "gravou como vínculo porque a data inicial não foi reconhecida. "
                    "Confira a linha no PDF original; nenhuma data foi presumida."
                ),
                sequence=sequence,
                source=f"documento_cnis:{int(document['id'])}",
            )
            finding["documento_id"] = int(document["id"])
            finding["arquivo_origem"] = document.get("nome_arquivo")
            excerpt = _source_excerpt(extracted_link.get("texto_original"))
            if excerpt:
                finding["trecho_origem"] = excerpt
            page = _positive_page(
                extracted_link.get("pagina_origem")
                or extracted_link.get("pagina_pdf")
                or extracted_link.get("pagina")
            )
            if page is not None:
                finding["paginas_origem"] = [page]
            findings.append(finding)

        for extracted_salary in extracted_salaries:
            if not isinstance(extracted_salary, dict):
                continue
            raw_salary = extracted_salary.get("salario_contribuicao_centavos")
            try:
                negative_salary = raw_salary is not None and int(raw_salary) < 0
            except (TypeError, ValueError, OverflowError):
                negative_salary = False
            if not negative_salary:
                continue
            sequence = _sequence_number(extracted_salary.get("sequencia_vinculo"))
            competence = str(extracted_salary.get("competencia") or "") or None
            finding = _finding(
                "REMUNERACAO_IGNORADA_VALOR_NEGATIVO",
                "BLOQUEIA_PREVIA",
                "Remuneração extraída não foi importada por valor negativo",
                (
                    f"O leitor preservou no documento um valor de salário de contribuição "
                    f"negativo ({raw_salary} centavos), mas não o gravou na tabela de "
                    "remunerações. Confira se a linha representa ajuste/estorno ou erro "
                    "de leitura. O sistema não converteu o valor em salário positivo."
                ),
                sequence=sequence,
                competence=competence,
                source=f"documento_cnis:{int(document['id'])}",
            )
            finding["documento_id"] = int(document["id"])
            finding["arquivo_origem"] = document.get("nome_arquivo")
            excerpt = _source_excerpt(extracted_salary.get("texto_original"))
            if excerpt:
                finding["trecho_origem"] = excerpt
            page = _positive_page(
                extracted_salary.get("pagina_origem")
                or extracted_salary.get("pagina_pdf")
                or extracted_salary.get("pagina")
            )
            if page is not None:
                finding["paginas_origem"] = [page]
            findings.append(finding)

        rejected = extracted.get("linhas_ocr_rejeitadas", []) or []
        requested = extracted.get("paginas_ocr_solicitadas", []) or []
        completed = extracted.get("paginas_ocr", []) or []
        document_id = int(document["id"])
        if rejected:
            rejected_pages = sorted({
                page for item in rejected
                if isinstance(item, dict)
                for page in [_positive_page(item.get("pagina") or item.get("pagina_pdf"))]
                if page is not None
            })
            rejected_texts = [
                _source_excerpt(item.get("texto") or item.get("texto_original"), 180)
                for item in rejected if isinstance(item, dict)
            ]
            finding = _finding(
                "OCR_LINHAS_REJEITADAS", "BLOQUEIA_PREVIA",
                "Linhas recusadas pelo OCR por baixa confiança",
                f"{len(rejected)} linha(s) foram preservadas na trilha de auditoria e não entraram na extração estruturada. Conferir essas páginas no PDF original.",
                source=f"documento_cnis:{document_id}",
            )
            finding["documento_id"] = document_id
            finding["arquivo_origem"] = document.get("nome_arquivo")
            if rejected_pages:
                finding["paginas_origem"] = rejected_pages
            snippets = [value for value in rejected_texts if value]
            if snippets:
                finding["trecho_origem"] = " | ".join(snippets[:3])
            findings.append(finding)
        missing_pages = sorted(set(int(x) for x in requested) - set(int(x) for x in completed))
        if missing_pages:
            finding = _finding(
                "OCR_PAGINAS_NAO_PROCESSADAS", "BLOQUEIA_PREVIA",
                "Páginas solicitadas ao OCR não foram processadas",
                "Páginas: " + ", ".join(str(x) for x in missing_pages) + ". A análise do CNIS está incompleta nessas páginas.",
                source=f"documento_cnis:{document_id}",
            )
            finding["documento_id"] = document_id
            finding["arquivo_origem"] = document.get("nome_arquivo")
            finding["paginas_origem"] = missing_pages
            findings.append(finding)

    documents_by_id = {
        int(document["id"]): document
        for document in documents
        if document.get("id") is not None
    }
    salaries_by_id = {
        int(row["id"]): row for row in salaries if row.get("id") is not None
    }
    links_by_id = {
        int(row["id"]): row for row in links if row.get("id") is not None
    }
    for finding in findings:
        source_row = None
        if finding.get("remuneracao_id") is not None:
            source_row = salaries_by_id.get(int(finding["remuneracao_id"]))
        if source_row is None and finding.get("vinculo_id") is not None:
            source_row = links_by_id.get(int(finding["vinculo_id"]))
        source_payload = _payload(source_row) if source_row else {}
        document_id = finding.get("documento_id") or source_payload.get("documento_cnis_id")
        if document_id is None:
            match = re.search(r"documento_cnis:(\d+)", str(finding.get("origem") or ""))
            if match:
                document_id = int(match.group(1))
        try:
            document_id = int(document_id) if document_id is not None else None
        except (TypeError, ValueError):
            document_id = None
        document = documents_by_id.get(document_id) if document_id is not None else None
        if document is not None:
            finding.setdefault("documento_id", document_id)
            finding.setdefault("arquivo_origem", document.get("nome_arquivo"))
        if source_row is not None:
            excerpt = _source_excerpt(
                source_payload.get("texto_original")
                or source_payload.get("linha_original")
                or source_payload.get("texto_origem")
            )
            if excerpt:
                finding.setdefault("trecho_origem", excerpt)
            page = _positive_page(
                source_payload.get("pagina_origem")
                or source_payload.get("pagina_pdf")
                or source_payload.get("pagina")
            )
            if page is not None:
                finding.setdefault("paginas_origem", [page])

    return sorted(
        findings,
        key=lambda item: (
            SEVERITY_ORDER.get(str(item.get("severidade")), 9),
            str(item.get("competencia") or ""),
            int(item.get("vinculo_id") or 0),
        ),
    )


CSV_AUDIT_COLUMNS: tuple[tuple[str, str], ...] = (
    ("Gravidade", "severidade"),
    ("Código", "codigo"),
    ("Ocorrência", "titulo"),
    ("Descrição", "descricao"),
    ("ID do vínculo", "vinculo_id"),
    ("ID da remuneração", "remuneracao_id"),
    ("Sequência CNIS", "sequencia_cnis"),
    ("Competência", "competencia"),
    ("Indicador", "indicador"),
    ("Classe no Anexo V", "classe_anexo_v"),
    ("Grupo no Anexo V", "grupo_anexo_v"),
    ("Descrição oficial do indicador", "descricao_oficial_indicador"),
    ("Página do Anexo V", "pagina_anexo_v"),
    ("Efeito preliminar", "efeito_preliminar"),
    ("Bloqueia prévia automática", "bloqueia_previa"),
    ("Bloqueia ajustes EC 103", "bloqueia_ajustes_ec103"),
    ("Contexto ambíguo", "catalogo_contexto_ambiguo"),
    ("Ocorrências possíveis", "ocorrencias_catalogo_resumo"),
    ("Fundamento normativo", "fundamento"),
    ("Fonte oficial", "fonte_oficial"),
    ("Vigência/regra temporal", "vigencia_regra"),
    ("Origem", "origem"),
    ("ID do documento", "documento_id"),
    ("Arquivo de origem", "arquivo_origem"),
    ("Página(s) de origem", "paginas_origem"),
    ("Trecho de origem", "trecho_origem"),
)


def _csv_audit_cell(value: Any) -> str:
    """Converte valores para texto e neutraliza fórmulas ao abrir o CSV no Excel."""
    if value is None:
        return ""
    if isinstance(value, (list, tuple, set)):
        text = ", ".join(str(item) for item in value if item is not None)
    elif isinstance(value, dict):
        text = json.dumps(value, ensure_ascii=False, sort_keys=True)
    else:
        text = str(value)
    if text.lstrip().startswith(("=", "+", "-", "@")):
        return "'" + text
    return text


def exportar_auditoria_cnis_csv(
    findings: list[dict[str, Any]],
    destino: str | Path,
) -> Path:
    """Exporta os achados da auditoria para CSV local, compatível com Excel.

    O arquivo usa UTF-8 com BOM e ponto e vírgula como separador, comuns em
    instalações regionais do Excel em português. Nenhum registro é alterado.
    """
    if not isinstance(findings, list):
        raise TypeError("A lista de achados da auditoria é inválida.")
    if any(not isinstance(item, dict) for item in findings):
        raise TypeError("Cada achado da auditoria deve ser um objeto de dados.")

    path = Path(destino).expanduser()
    fieldnames = [label for label, _key in CSV_AUDIT_COLUMNS]
    with path.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(
            handle,
            fieldnames=fieldnames,
            delimiter=";",
            quoting=csv.QUOTE_MINIMAL,
            extrasaction="ignore",
        )
        writer.writeheader()
        for finding in findings:
            row: dict[str, str] = {}
            for label, key in CSV_AUDIT_COLUMNS:
                row[label] = _csv_audit_cell(finding.get(key))
            writer.writerow(row)
    return path


def exportar_auditoria_cnis_xlsx(
    findings: list[dict[str, Any]],
    destino: str | Path,
) -> Path:
    """Gera relatório Excel local com resumo, filtros e rastreabilidade."""
    if not isinstance(findings, list):
        raise TypeError("A lista de achados da auditoria é inválida.")
    if any(not isinstance(item, dict) for item in findings):
        raise TypeError("Cada achado da auditoria deve ser um objeto de dados.")

    try:
        from openpyxl import Workbook
        from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
        from openpyxl.worksheet.table import Table, TableStyleInfo
        from openpyxl.utils import get_column_letter
    except ImportError as exc:  # pragma: no cover
        raise RuntimeError("A biblioteca openpyxl é necessária para exportar o Excel.") from exc

    path = Path(destino).expanduser()
    workbook = Workbook()
    summary = workbook.active
    summary.title = "Resumo"
    sheet = workbook.create_sheet("Auditoria CNIS")

    navy = "1F4E78"
    header_fill = PatternFill("solid", fgColor=navy)
    header_font = Font(name="Calibri", size=11, bold=True, color="FFFFFF")
    thin_grey = Side(style="thin", color="D9E2F3")
    severity_fills = {
        "BLOQUEIA_PREVIA": PatternFill("solid", fgColor="FCE4D6"),
        "PENDENCIA_OFICIAL": PatternFill("solid", fgColor="FFF2CC"),
        "REVISAO_OBRIGATORIA": PatternFill("solid", fgColor="FFF2CC"),
        "CONFERIR": PatternFill("solid", fgColor="DDEBF7"),
        "INFORMATIVO": PatternFill("solid", fgColor="E2F0D9"),
    }
    headers = [label for label, _key in CSV_AUDIT_COLUMNS]
    sheet.append(headers)
    sheet.sheet_view.showGridLines = False
    sheet.freeze_panes = "A2"
    sheet.sheet_properties.tabColor = "4472C4"
    widths = [21, 34, 42, 62, 16, 19, 17, 16, 20, 20, 30, 52, 14, 38, 18, 18, 18, 52, 38, 44, 29, 25, 18, 34, 19, 62]
    if len(widths) != len(headers):
        raise RuntimeError("A configuração de larguras do relatório não corresponde às colunas.")
    for index, width in enumerate(widths, start=1):
        sheet.column_dimensions[get_column_letter(index)].width = width
    for cell in sheet[1]:
        cell.fill = header_fill
        cell.font = header_font
        cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        cell.border = Border(bottom=Side(style="medium", color="17365D"))
    sheet.row_dimensions[1].height = 32

    severity_counts: dict[str, int] = {
        "BLOQUEIA_PREVIA": 0,
        "PENDENCIA_OFICIAL": 0,
        "REVISAO_OBRIGATORIA": 0,
        "CONFERIR": 0,
        "INFORMATIVO": 0,
    }
    for finding in findings:
        severity = str(finding.get("severidade") or "CONFERIR")
        severity_counts[severity] = severity_counts.get(severity, 0) + 1
        # Todas as células são texto, nunca fórmulas vindas do CNIS.
        numeric_keys = {"vinculo_id", "remuneracao_id", "sequencia_cnis", "pagina_anexo_v", "documento_id"}
        row_keys = [key for _label, key in CSV_AUDIT_COLUMNS]
        row_values = []
        for key in row_keys:
            value = finding.get(key)
            if key in numeric_keys and isinstance(value, int) and not isinstance(value, bool):
                row_values.append(value)
            else:
                row_values.append(_csv_audit_cell(value))
        sheet.append(row_values)
        row_number = sheet.max_row
        row_fill = severity_fills.get(severity)
        max_lines = 1
        for cell, key in zip(sheet[row_number], row_keys):
            cell.number_format = "0" if key in numeric_keys and isinstance(cell.value, int) else "@"
            cell.alignment = Alignment(vertical="top", wrap_text=True)
            cell.border = Border(bottom=thin_grey)
            if row_fill:
                cell.fill = row_fill
            max_lines = max(max_lines, str(cell.value or "").count("\n") + 1)
        sheet.row_dimensions[row_number].height = min(max(30, max_lines * 18), 120)

    if findings:
        table = Table(
            displayName="TabelaAuditoriaCNIS",
            ref=f"A1:{get_column_letter(len(headers))}{sheet.max_row}",
        )
        table.tableStyleInfo = TableStyleInfo(
            name="TableStyleMedium2",
            showFirstColumn=False,
            showLastColumn=False,
            showRowStripes=True,
            showColumnStripes=False,
        )
        sheet.add_table(table)
        sheet.auto_filter.ref = table.ref
    else:
        sheet.auto_filter.ref = f"A1:{get_column_letter(len(headers))}1"
        sheet.merge_cells(start_row=2, start_column=1, end_row=2, end_column=len(headers))
        empty = sheet.cell(2, 1, "Nenhum achado foi registrado nesta execução da auditoria.")
        empty.font = Font(italic=True, color="666666")
        empty.alignment = Alignment(wrap_text=True, vertical="center")
        sheet.row_dimensions[2].height = 30

    sheet.sheet_properties.pageSetUpPr.fitToPage = True
    sheet.page_setup.orientation = "landscape"
    sheet.page_setup.fitToWidth = 1
    sheet.page_setup.fitToHeight = 0
    sheet.print_title_rows = "1:1"

    summary.sheet_view.showGridLines = False
    summary.sheet_properties.tabColor = "70AD47"
    summary.merge_cells("A1:B1")
    summary["A1"] = "Resumo da auditoria automática do CNIS"
    summary["A1"].font = Font(size=16, bold=True, color=navy)
    summary["A1"].alignment = Alignment(vertical="center")
    summary.row_dimensions[1].height = 30
    summary.merge_cells("A2:B2")
    summary["A2"] = (
        "Relatório de conferência. Os achados não corrigem dados nem constituem "
        "reconhecimento definitivo de períodos ou direitos."
    )
    summary["A2"].font = Font(italic=True, color="595959")
    summary["A2"].alignment = Alignment(wrap_text=True, vertical="top")
    summary.row_dimensions[2].height = 34
    summary["A4"] = "Total de achados"
    summary["B4"] = len(findings)
    summary["A4"].font = Font(bold=True)
    summary["B4"].font = Font(bold=True, size=12, color=navy)
    summary["A6"] = "Gravidade"
    summary["B6"] = "Quantidade"
    for cell in summary[6]:
        cell.fill = header_fill
        cell.font = header_font
        cell.alignment = Alignment(horizontal="center")
    severity_labels = (
        ("BLOQUEIA_PREVIA", "Bloqueia prévia"),
        ("PENDENCIA_OFICIAL", "Pendência oficial"),
        ("REVISAO_OBRIGATORIA", "Revisão obrigatória"),
        ("CONFERIR", "Conferir"),
        ("INFORMATIVO", "Informativo"),
    )
    for row, (code, label) in enumerate(severity_labels, start=7):
        summary.cell(row, 1, label)
        summary.cell(row, 2, severity_counts.get(code, 0))
        summary.cell(row, 1).fill = severity_fills[code]
        summary.cell(row, 2).fill = severity_fills[code]
    summary.column_dimensions["A"].width = 34
    summary.column_dimensions["B"].width = 18
    summary.freeze_panes = "A6"
    workbook.properties.title = "Auditoria automática do CNIS"
    workbook.properties.subject = "Relatório local de inconsistências e rastreabilidade"
    workbook.properties.creator = "Simulador Jurídico Previdenciário"
    workbook.save(path)
    return path
