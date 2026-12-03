"""Catálogo contextual e versionado de ocorrências do Anexo V do CNIS.

Este primeiro conjunto cobre os subindicadores PREC-FBR transcritos do Anexo V
da Portaria DIRBEN/INSS 990/2022, na redação alterada pela Portaria 1.316/2025.
Não representa ainda a transcrição integral do Anexo V.
"""
from __future__ import annotations

import re
from typing import Any

FONTE_OFICIAL_ANEXO_V = "https://portalin.inss.gov.br/assets/anexos/pt990/AnexoV.pdf"
VERSAO_NORMATIVA = "Portaria DIRBEN/INSS 990/2022, Anexo V, alterado pela Portaria 1.316/2025"
CATALOGO_COMPLETO = False

# O identificador da ocorrência inclui classe, grupo, código principal,
# subindicador e versão. O código, sozinho, não é chave suficiente.
_OCORRENCIAS_PREC_FBR: tuple[dict[str, Any], ...] = (
    {
        "subindicador": "FBR-AUT-BAT",
        "titulo": "Atualização cadastral aguardando batimento automático",
        "descricao_oficial": "Recolhimento de segurado Facultativo de Baixa Renda com atualização cadastral/elos no CNIS aguardando batimentos",
        "esclarecimentos": (
            "Após atualização de dados da pessoa física, a contribuição pode permanecer "
            "pendente enquanto aguarda o batimento automático. O processamento noturno "
            "considera as informações de todos os NITs envolvidos. Não tratar a pendência "
            "como conclusão definitiva de invalidade sem conferir o resultado do batimento."
        ),
        "pagina_anexo_v": 5,
    },
    {
        "subindicador": "FBR-AUT-CONCBEN",
        "titulo": "Concomitância com benefício incompatível",
        "descricao_oficial": "Recolhimento de segurado Facultativo de Baixa Renda concomitante com benefício incompatível (previdenciário/BPC/PA)",
        "esclarecimentos": (
            "O Anexo V informa que o motivo é apresentado quando há contribuição FBR "
            "concomitante com benefício do RGPS, BPC-LOAS ou pensão alimentícia. O texto "
            "oficial considera os benefícios do RGPS/INSS. Conferir a espécie e o período "
            "do benefício antes de orientar restituição ou eventual migração de plano."
        ),
        "pagina_anexo_v": 5,
    },
    {
        "subindicador": "FBR-AUT-CONCQSA",
        "titulo": "Participação em quadro societário ou MEI",
        "descricao_oficial": "Recolhimento de segurado Facultativo de Baixa Renda participante de quadro societário (QSA) de empresa",
        "esclarecimentos": (
            "O motivo decorre de batimento com a base de pessoa jurídica para identificar "
            "participação em QSA ou condição de MEI. O Anexo V prevê análise da situação "
            "concreta; em determinadas hipóteses sem remuneração ou retribuição financeira, "
            "o aproveitamento pode depender de complementação para 11% ou 20%, conforme "
            "a categoria e os requisitos aplicáveis. Não converter automaticamente."
        ),
        "pagina_anexo_v": 6,
    },
    {
        "subindicador": "FBR-AUT-CONCSD",
        "titulo": "Concomitância com seguro-desemprego ou seguro-defeso",
        "descricao_oficial": "Recolhimento de segurado Facultativo de Baixa Renda concomitante com período de Seguro Desemprego (SD/SDPA)",
        "esclarecimentos": (
            "O Anexo V orienta verificar se a contribuição FBR coincide com período de "
            "seguro-desemprego ou seguro-defeso. Confirmada a concomitância, o texto prevê "
            "restituição ou migração para outro plano com complementação, quando cabível."
        ),
        "pagina_anexo_v": 7,
    },
    {
        "subindicador": "FBR-AUT-DUPGRUPFAM",
        "titulo": "Duplicidade de cadastro em grupo familiar",
        "descricao_oficial": "Recolhimento de segurado Facultativo de Baixa Renda com duplicidade de grupo familiar",
        "esclarecimentos": (
            "O motivo indica duplicidade do membro em mais de um grupo familiar no "
            "CadÚnico. O procedimento descrito no Anexo V é orientar a atualização do "
            "cadastro para regularização da família a que a pessoa pertence."
        ),
        "pagina_anexo_v": 7,
    },
    {
        "subindicador": "FBR-AUT-EXPCAD",
        "titulo": "CadÚnico sem atualização bienal",
        "descricao_oficial": "Recolhimento de segurado Facultativo de Baixa Renda sem atualização bienal no CadÚnico",
        "esclarecimentos": (
            "O segurado deve estar inscrito no CadÚnico e manter a situação atualizada "
            "no prazo de dois anos. O Anexo V informa que somente serão computados os "
            "recolhimentos posteriores à atualização válida; pode existir possibilidade "
            "de complementação para 11% ou 20%, observados os requisitos aplicáveis."
        ),
        "pagina_anexo_v": 8,
    },
    {
        "subindicador": "FBR-AUT-FACULTCONC",
        "titulo": "Concomitância com filiação obrigatória",
        "descricao_oficial": "Recolhimento de segurado Facultativo de Baixa Renda concomitante com filiação incompatível (segurado obrigatório)",
        "esclarecimentos": (
            "O motivo é apresentado quando a contribuição FBR coincide com vínculo no "
            "RGPS ou RPPS. Conferir vínculos, remunerações e outras contribuições de "
            "filiação obrigatória. O Anexo V também orienta verificar vínculos sem data "
            "fim no CNIS que já tenham terminado de fato antes dos recolhimentos; eventual "
            "retificação depende de prova e análise do caso."
        ),
        "pagina_anexo_v": 8,
    },
    {
        "subindicador": "FBR-AUT-OBITO",
        "titulo": "Óbito anterior à competência ou ao pagamento",
        "descricao_oficial": "Recolhimento de segurado Facultativo de Baixa Renda com óbito anterior à competência de referência ou à data do pagamento",
        "esclarecimentos": (
            "O motivo considera óbito anterior à competência de referência ou à data "
            "do pagamento. O Anexo V orienta confirmar se o óbito pertence ao segurado "
            "ou se há homônimo/informação indevida. Confirmado o óbito anterior ao "
            "pagamento, a contribuição não é validada, sem prejuízo de examinar a "
            "correção de eventual dado cadastral equivocado."
        ),
        "pagina_anexo_v": 9,
    },
    {
        "subindicador": "FBR-AUT-PENDCAD",
        "titulo": "Ausência de cadastro no CadÚnico",
        "descricao_oficial": "Recolhimento de segurado Facultativo de Baixa Renda sem cadastro no CadÚnico",
        "esclarecimentos": (
            "Na redação atual do Anexo V, o motivo é aplicado quando não existe cadastro "
            "no CadÚnico. O procedimento é orientar a inscrição; somente serão computados "
            "os recolhimentos efetuados após cadastro válido. O texto prevê análise de "
            "eventual complementação para 11% ou 20%, ou restituição, conforme o caso."
        ),
        "pagina_anexo_v": 10,
    },
    {
        "subindicador": "FBR-AUT-PENDPROCES",
        "titulo": "Consulta automática ao CadÚnico pendente de processamento",
        "descricao_oficial": "Recolhimento de segurado Facultativo de Baixa Renda pendente de processamento no CadÚnico",
        "esclarecimentos": (
            "O motivo é aplicado quando o serviço de consulta automática ao CadÚnico "
            "não consegue obter as informações necessárias para validar as contribuições "
            "FBR. É uma pendência de processamento/obtenção de dados e não deve ser "
            "confundida com confirmação de ausência de requisito."
        ),
        "pagina_anexo_v": 10,
    },
    {
        "subindicador": "FBR-AUT-RENPES",
        "titulo": "Renda pessoal informada no CadÚnico",
        "descricao_oficial": "Recolhimento de segurado Facultativo de Baixa Renda com renda pessoal informada no CadÚnico",
        "esclarecimentos": (
            "O Anexo V informa que o motivo aparece quando a pessoa declara renda própria "
            "no CadÚnico, situação que impede a validação como FBR. O texto orienta "
            "atualizar informações se incorretas, avaliar complementação para 11% ou 20%, "
            "ou restituição, conforme o caso."
        ),
        "pagina_anexo_v": 11,
    },
    {
        "subindicador": "FBR-AUT-RENSUP",
        "titulo": "Renda familiar superior a dois salários mínimos",
        "descricao_oficial": "Recolhimento de segurado Facultativo de Baixa Renda com renda familiar superior a 2 salários mínimos",
        "esclarecimentos": (
            "O motivo é apresentado quando os dados do CadÚnico indicam renda familiar "
            "superior a dois salários mínimos. O Anexo V orienta atualizar as informações "
            "se houver erro, avaliar complementação para 11% ou 20%, ou restituição."
        ),
        "pagina_anexo_v": 11,
    },
)

CATALOGO_INDICADORES_CNIS: tuple[dict[str, Any], ...] = tuple(
    {
        "id": f"CsPendencia|CONTRIBUICOES|PREC-FBR|{item['subindicador']}|2025-11-26",
        "classe": "CsPendencia",
        "grupo": "CONTRIBUIÇÕES",
        "codigo": "PREC-FBR",
        "subindicador": item["subindicador"],
        "descricao_principal": "Recolhimento de segurado Facultativo de Baixa Renda não validado",
        "titulo": item["titulo"],
        "descricao_oficial": item["descricao_oficial"],
        "esclarecimentos": item["esclarecimentos"],
        "pagina_anexo_v": item["pagina_anexo_v"],
        "versao_normativa": VERSAO_NORMATIVA,
        "vigente_desde": "2025-11-26",
        "fonte_url": FONTE_OFICIAL_ANEXO_V,
    }
    for item in _OCORRENCIAS_PREC_FBR
)

_OCORRENCIAS_POR_SUBINDICADOR = {
    item["subindicador"]: item for item in CATALOGO_INDICADORES_CNIS
}


def extrair_codigo_e_subindicador(valor: Any) -> tuple[str, str | None]:
    """Reconhece o código principal e o subindicador sem descartar o contexto."""
    raw = str(valor or "").strip().upper()
    compact = re.sub(r"\s+", "", raw)
    match = re.search(r"FBR-AUT-[A-Z0-9]+", compact)
    subindicador = match.group(0) if match else None
    if subindicador and ("PREC-FBR" in compact or compact.startswith("FBR-AUT-")):
        return "PREC-FBR", subindicador
    return compact, None


def localizar_ocorrencia_prec_fbr(subindicador: str | None) -> dict[str, Any] | None:
    """Retorna a ocorrência oficial específica; nunca escolhe motivo por aproximação."""
    if not subindicador:
        return None
    item = _OCORRENCIAS_POR_SUBINDICADOR.get(str(subindicador).strip().upper())
    return dict(item) if item else None


def listar_ocorrencias_prec_fbr() -> list[dict[str, Any]]:
    return [dict(item) for item in CATALOGO_INDICADORES_CNIS]
