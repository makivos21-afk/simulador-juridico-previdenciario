"""Catálogo contextual e versionado de ocorrências selecionadas do Anexo V do CNIS.

Inclui os subindicadores PREC-FBR e ocorrências selecionadas das três classes
(CsPendencia, CsIndicador e CsAcerto), com contexto, página impressa, efeito
preliminar e fonte normativa. O catálogo permanece parcial e não representa
a transcrição integral do Anexo V da Portaria DIRBEN/INSS 990/2022, na redação
alterada pela Portaria DIRBEN/INSS 1.316/2025.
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

_CATALOGO_FBR: tuple[dict[str, Any], ...] = tuple(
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
        "severidade_padrao": "PENDENCIA_OFICIAL",
        "bloqueia_previa": True,
        "efeito_preliminar": "PENDENCIA A CONFERIR",
        "versao_normativa": VERSAO_NORMATIVA,
        "data_versao_anexo": "2025-11-26",
        "fonte_url": FONTE_OFICIAL_ANEXO_V,
    }
    for item in _OCORRENCIAS_PREC_FBR
)

# Ocorrências selecionadas das três classes do Anexo V. O catálogo permanece
# declaradamente parcial: uma sigla pode ter múltiplas ocorrências e o mesmo
# código não é tratado como prova de deferimento ou indeferimento integral.
_OCORRENCIAS_GERAIS: tuple[dict[str, Any], ...] = (
    # I - Pendências: vínculos, remunerações e contribuições.
    {
        "classe": "CsPendencia", "grupo": "AJUSTES EC103 - OUTROS INDICADORES", "codigo": "PDESFAZ-AJ-EC103",
        "titulo": "Desfazimento de agrupamento ou utilização",
        "descricao_oficial": "Pendência por desfazimento de agrupamento ou utilização",
        "esclarecimentos": (
            "Indica que o cenário original de ajuste foi alterado e que uma operação de "
            "agrupamento ou utilização foi desfeita. O Anexo V informa que esse indicador "
            "impede novas operações de utilização de excedente, agrupamento e complementação "
            "no ano civil afetado. Não significa, por si só, que todas as contribuições do ano "
            "sejam inválidas para os demais fins."
        ),
        "pagina_anexo_v": 1, "severidade_padrao": "CONFERIR",
        "bloqueia_previa": False, "bloqueia_ajustes_ec103": True,
        "efeito_preliminar": "BLOQUEIA NOVOS AJUSTES EC103 NO ANO CIVIL",
    },
    {
        "classe": "CsPendencia", "grupo": "AJUSTES EC103 - OUTROS INDICADORES", "codigo": "PMOV-INCONSIST",
        "titulo": "Movimentação inconsistente entre competências",
        "descricao_oficial": "Pendência de registro inconsistente de movimentação entre competências",
        "esclarecimentos": (
            "Aponta inconsistência nos créditos e débitos movimentados entre competências "
            "durante agrupamento, utilização ou complementação dentro do mesmo ano civil. "
            "O Anexo V informa que é aplicado quando a inconsistência é detectada. Conferir "
            "o histórico das movimentações antes de realizar novo ajuste."
        ),
        "pagina_anexo_v": 1, "severidade_padrao": "CONFERIR",
        "bloqueia_previa": False, "bloqueia_ajustes_ec103": True,
        "efeito_preliminar": "BLOQUEIA AJUSTE ATÉ REGULARIZAR MOVIMENTAÇÕES",
    },
    {
        "classe": "CsPendencia", "grupo": "AJUSTES EC103 - OUTROS INDICADORES", "codigo": "PREM-BLOQ-EC103",
        "titulo": "Remuneração bloqueada para ajustes da EC 103",
        "descricao_oficial": "Pendência de bloqueio de remuneração/contribuição para ajuste entre competências",
        "esclarecimentos": (
            "A remuneração ou contribuição está bloqueada para operações de ajuste entre "
            "competências. O Anexo V distingue este marcador do PSC-MEN-SM-EC103: o bloqueio "
            "não prova, por si só, que o salário de contribuição esteja abaixo do mínimo ou "
            "que a remuneração seja inválida para todos os fins. Identificar a pendência "
            "específica que gerou o bloqueio."
        ),
        "pagina_anexo_v": 2, "severidade_padrao": "CONFERIR",
        "bloqueia_previa": False, "bloqueia_ajustes_ec103": True,
        "efeito_preliminar": "BLOQUEIA AJUSTE EC103 - NÃO EQUIVALE A SALÁRIO ABAIXO DO MÍNIMO",
    },
    {
        "classe": "CsPendencia", "grupo": "AJUSTES EC103 - OUTROS INDICADORES", "codigo": "PSC-MEN-SM-EC103",
        "titulo": "Competência abaixo do mínimo para ajuste EC 103",
        "descricao_oficial": "Pendência que sinaliza que a competência possui salário de contribuição menor do que o mínimo",
        "esclarecimentos": (
            "A competência está abaixo do salário mínimo e pode exigir complementação, "
            "utilização de excedente ou agrupamento, conforme a EC 103/2019. É distinta do "
            "PREM-BLOQ-EC103, que sinaliza bloqueio da operação de ajuste. Não realizar "
            "complementação, utilização ou agrupamento automaticamente."
        ),
        "pagina_anexo_v": 2, "severidade_padrao": "PENDENCIA_OFICIAL",
        "bloqueia_previa": True, "bloqueia_ajustes_ec103": True,
        "efeito_preliminar": "COMPETÊNCIA ABAIXO DO MÍNIMO - AJUSTE NECESSÁRIO",
    },
    {
        "classe": "CsPendencia", "grupo": "CONTRIBUIÇÕES", "codigo": "PREC-FBR-ANT",
        "titulo": "Facultativo de baixa renda anterior a setembro de 2011",
        "descricao_oficial": "Recolhimento de segurado Facultativo de Baixa Renda anterior a 09/2011 (inválido)",
        "esclarecimentos": (
            "O Anexo V identifica como inválido o recolhimento de facultativo de baixa renda "
            "anterior à competência 09/2011. Conferir a competência e eventual enquadramento "
            "em outra categoria; não computar como recolhimento FBR válido."
        ),
        "pagina_anexo_v": 11, "severidade_padrao": "PENDENCIA_OFICIAL",
        "bloqueia_previa": True, "efeito_preliminar": "RECOLHIMENTO FBR ANTERIOR À VIGÊNCIA - NÃO VALIDAR COMO FBR",
    },
    {
        "classe": "CsPendencia", "grupo": "VÍNCULOS E REMUNERAÇÕES", "codigo": "PEXT",
        "titulo": "Vínculo com informação extemporânea",
        "descricao_oficial": "Vínculo com informação extemporânea, passível de comprovação",
        "esclarecimentos": (
            "O vínculo, ou parte dele, foi inserido fora do prazo legal. O Anexo V exige "
            "documentos que comprovem a regularidade e a análise do requerimento de vínculo "
            "extemporâneo. Se a regularidade não for comprovada, o período extemporâneo não "
            "será considerado para tempo de contribuição e cálculo da renda."
        ),
        "pagina_anexo_v": 27, "severidade_padrao": "PENDENCIA_OFICIAL",
        "bloqueia_previa": True, "efeito_preliminar": "VÍNCULO EXTEMPORÂNEO - EXIGE PROVA",
    },
    {
        "classe": "CsPendencia", "grupo": "CONTRIBUIÇÕES", "codigo": "PREC-CDCONC",
        "titulo": "Contribuinte em dobro concomitante com outro tipo de filiado",
        "descricao_oficial": "Recolhimento ou período atividade de contribuinte em dobro concomitante com outro TFV (Tipo de Filiado no Vínculo)",
        "esclarecimentos": (
            "Aponta guias ou períodos de atividade de contribuinte em dobro concomitantes "
            "com outro tipo de filiação no vínculo. O Anexo V orienta analisar os vínculos "
            "e recolhimentos do caso para identificar se há tratamento dispensável ou "
            "situação passível de restituição; não somar automaticamente atividades "
            "concomitantes nem presumir validade da guia."
        ),
        "pagina_anexo_v": 3, "severidade_padrao": "CONFERIR",
        "bloqueia_previa": False, "efeito_preliminar": "CONCOMITÂNCIA - CONFERIR CATEGORIA E TRATAMENTO",
    },
    {
        "classe": "CsPendencia", "grupo": "CONTRIBUIÇÕES", "codigo": "PREC-COD1821",
        "titulo": "Recolhimento com código 1821 — mandato eletivo (contribuição)",
        "descricao_oficial": "Recolhimento com código de pagamento 1821 - Mandato Eletivo",
        "esclarecimentos": (
            "No grupo de contribuições, o código 1821 sinaliza pendência na complementação "
            "dos valores devidos à alíquota de 20% no interstício de 01/02/1998 a 18/09/2004, "
            "quando o exercente de mandato eletivo optou pela filiação como segurado "
            "facultativo. Conferir o período e os valores complementares antes de computar."
        ),
        "pagina_anexo_v": 3, "severidade_padrao": "CONFERIR",
        "bloqueia_previa": False, "efeito_preliminar": "MANDATO ELETIVO - CONFERIR COMPLEMENTAÇÃO DE 20%",
    },
    {
        "classe": "CsPendencia", "grupo": "CONTRIBUIÇÕES", "codigo": "PREC-CSE",
        "titulo": "Recolhimento de segurado especial pendente de comprovação",
        "descricao_oficial": "Recolhimento de segurado especial pendente de comprovação da atividade",
        "esclarecimentos": (
            "Indica recolhimento de segurado especial sem ratificação da atividade. O Anexo V "
            "orienta conferir se existe registro de segurado especial no CNIS e a natureza "
            "da guia (por exemplo, código 1503); a atividade precisa ser ratificada por "
            "requerimento no Portal CNIS. Se a pessoa não for segurada especial, avaliar "
            "eventual enquadramento em outra categoria, observados os requisitos legais."
        ),
        "pagina_anexo_v": 3, "severidade_padrao": "PENDENCIA_OFICIAL",
        "bloqueia_previa": True, "efeito_preliminar": "ATIVIDADE RURAL PENDENTE DE RATIFICAÇÃO",
    },
    {
        "classe": "CsPendencia", "grupo": "VÍNCULOS E REMUNERAÇÕES", "codigo": "PREC-COD1821",
        "titulo": "Recolhimento com código 1821 — mandato eletivo (vínculo/remuneração)",
        "descricao_oficial": "Recolhimento com código de pagamento 1821 - mandato eletivo",
        "esclarecimentos": (
            "No grupo de vínculos e remunerações, o indicador é aplicado a GPS código 1821 "
            "em competência dentro do período de mandato eletivo de fevereiro de 1998 a "
            "setembro de 2004 quando não consta o valor da contribuição previsto no art. "
            "138, § 2º, II, da IN 128/2022. O Anexo V orienta solicitar a inclusão dos valores "
            "pelo serviço de atualização de vínculos, remunerações e código de pagamento."
        ),
        "pagina_anexo_v": 28, "severidade_padrao": "PENDENCIA_OFICIAL",
        "bloqueia_previa": True, "efeito_preliminar": "MANDATO ELETIVO - VALOR DA CONTRIBUIÇÃO AUSENTE",
    },
    {
        "classe": "CsPendencia", "grupo": "VÍNCULOS E REMUNERAÇÕES", "codigo": "PREC-COD1821_FORA_VIG",
        "titulo": "Código 1821 fora do período de vigência do mandato eletivo",
        "descricao_oficial": "Recolhimento com código de pagamento 1821 - mandato eletivo, fora da vigência",
        "esclarecimentos": (
            "Indica recolhimento com GPS código 1821 em competência fora do período de "
            "mandato eletivo de fevereiro de 1998 a setembro de 2004. Conferir a competência "
            "informada na guia; havendo erro, o Anexo V orienta solicitar sua correção."
        ),
        "pagina_anexo_v": 28, "severidade_padrao": "PENDENCIA_OFICIAL",
        "bloqueia_previa": True, "efeito_preliminar": "CÓDIGO 1821 FORA DA VIGÊNCIA",
    },
    {
        "classe": "CsPendencia", "grupo": "VÍNCULOS E REMUNERAÇÕES", "codigo": "PREM-EMPR",
        "titulo": "Remuneração após o encerramento da atividade do empregador",
        "descricao_oficial": "Remunerações após a data de encerramento da atividade do empregador",
        "esclarecimentos": (
            "A competência da remuneração é posterior à data de encerramento da empresa "
            "registrada na base de Pessoas Jurídicas da RFB. O Anexo V considera a data "
            "mais recente de encerramento entre os vínculos agrupados, informa impacto no "
            "reconhecimento de direitos e orienta retificação da data na RFB, se necessária."
        ),
        "pagina_anexo_v": 29, "severidade_padrao": "PENDENCIA_OFICIAL",
        "bloqueia_previa": True, "efeito_preliminar": "REMUNERAÇÃO POSTERIOR AO ENCERRAMENTO DA EMPRESA",
    },
    {
        "classe": "CsPendencia", "grupo": "VÍNCULOS E REMUNERAÇÕES", "codigo": "PREM-EMPR",
        "titulo": "Remuneração anterior ao início da atividade do empregador",
        "descricao_oficial": "Remunerações antes da data de início de atividade do empregador",
        "esclarecimentos": (
            "A competência da remuneração antecede a data de início da empresa registrada "
            "na base de Pessoas Jurídicas da RFB. O Anexo V considera a data mais antiga "
            "de início entre os vínculos agrupados, informa impacto no reconhecimento de "
            "direitos e orienta retificação da data na RFB, se necessária."
        ),
        "pagina_anexo_v": 29, "severidade_padrao": "PENDENCIA_OFICIAL",
        "bloqueia_previa": True, "efeito_preliminar": "REMUNERAÇÃO ANTERIOR AO INÍCIO DA EMPRESA",
    },
    {
        "classe": "CsPendencia", "grupo": "VÍNCULOS E REMUNERAÇÕES", "codigo": "PEMP-CAD",
        "titulo": "Dados cadastrais do empregador incompletos",
        "descricao_oficial": "Faltam dados cadastrais do empregador (CNPJ ou CEI)",
        "esclarecimentos": (
            "O identificador do empregador é válido, mas faltam dados cadastrais na base "
            "CNIS-PJ. A relação de trabalho exige comprovação documental e atualização "
            "cadastral; não presumir que o vínculo seja inexistente."
        ),
        "pagina_anexo_v": 26, "severidade_padrao": "PENDENCIA_OFICIAL",
        "bloqueia_previa": True, "efeito_preliminar": "VÍNCULO PENDENTE DE PROVA",
    },
    {
        "classe": "CsPendencia", "grupo": "VÍNCULOS E REMUNERAÇÕES", "codigo": "PEMP-IDINV",
        "titulo": "Identificador do empregador inválido",
        "descricao_oficial": "Empregador com identificador inválido",
        "esclarecimentos": (
            "O vínculo contém identificador de empregador que não pode ser classificado "
            "com segurança como CGC/CNPJ/CEI. O Anexo V relata ocorrência sobretudo em "
            "vínculos antigos. Conferir a CTPS e documentos da época, sem excluir o vínculo "
            "automaticamente."
        ),
        "pagina_anexo_v": 26, "severidade_padrao": "PENDENCIA_OFICIAL",
        "bloqueia_previa": True, "efeito_preliminar": "VÍNCULO PENDENTE DE IDENTIFICAÇÃO",
    },
    {
        "classe": "CsPendencia", "grupo": "VÍNCULOS E REMUNERAÇÕES", "codigo": "PREM-FVIN",
        "titulo": "Remuneração posterior ao fim do vínculo",
        "descricao_oficial": "Remuneração após o fim do vínculo",
        "esclarecimentos": (
            "A competência da remuneração está depois da data final cadastrada no vínculo "
            "e não deve ser aproveitada automaticamente fora desse intervalo. Compare "
            "rescisão, CTPS, eSocial e comprovantes para verificar se a data final foi "
            "informada incorretamente."
        ),
        "pagina_anexo_v": 33, "severidade_padrao": "PENDENCIA_OFICIAL",
        "bloqueia_previa": True, "efeito_preliminar": "REMUNERAÇÃO FORA DO VÍNCULO",
    },
    {
        "classe": "CsPendencia", "grupo": "VÍNCULOS E REMUNERAÇÕES", "codigo": "PREM-IVIN",
        "titulo": "Remuneração anterior ao início do vínculo",
        "descricao_oficial": "Remuneração antes do início do vínculo",
        "esclarecimentos": (
            "A competência da remuneração antecede a admissão informada no vínculo. "
            "Não usar essa parcela automaticamente; conferir a data de admissão, "
            "retificação pelo empregador e documentos contemporâneos."
        ),
        "pagina_anexo_v": 33, "severidade_padrao": "PENDENCIA_OFICIAL",
        "bloqueia_previa": True, "efeito_preliminar": "REMUNERAÇÃO FORA DO VÍNCULO",
    },
    {
        "classe": "CsPendencia", "grupo": "VÍNCULOS E REMUNERAÇÕES", "codigo": "PREM-OBITO",
        "titulo": "Remuneração posterior ao óbito",
        "descricao_oficial": "Remuneração após óbito",
        "esclarecimentos": (
            "A competência aparece depois da data de óbito associada ao segurado. "
            "Conferir possível homônimo ou erro cadastral e confrontar a data do óbito "
            "com a origem da remuneração; não validar nem descartar sem essa análise."
        ),
        "pagina_anexo_v": 33, "severidade_padrao": "PENDENCIA_OFICIAL",
        "bloqueia_previa": True, "efeito_preliminar": "DIVERGÊNCIA DE DATA / ÓBITO",
    },
    {
        "classe": "CsPendencia", "grupo": "CONTRIBUIÇÕES", "codigo": "PREM-EXT",
        "titulo": "Remuneração informada fora do prazo",
        "descricao_oficial": "Remuneração informada fora do prazo, passível de comprovação",
        "esclarecimentos": (
            "A remuneração de contribuinte individual prestador de serviços foi informada "
            "extemporaneamente pela empresa contratante. O Anexo V prevê tratamento com "
            "documentação comprobatória; não incluir a competência na prévia automática "
            "antes da validação."
        ),
        "pagina_anexo_v": 15, "severidade_padrao": "PENDENCIA_OFICIAL",
        "bloqueia_previa": True, "efeito_preliminar": "REMUNERAÇÃO EXTEMPORÂNEA",
    },
    {
        "classe": "CsPendencia", "grupo": "CONTRIBUIÇÕES", "codigo": "PREC-LC150-DOM",
        "titulo": "Pagamento de doméstica em GPS em período de remuneração de fonte INSS/eSocial",
        "descricao_oficial": "Pagamento de doméstica em GPS em período de remuneração de fonte INSS/eSocial",
        "esclarecimentos": (
            "Toda contribuição de empregado doméstico efetuada em GPS para competência "
            "10/2015 em diante é indevida e recebe este indicador para não ser utilizada "
            "pelos sistemas de benefícios. O Anexo V informa que, após 09/2015, as "
            "remunerações válidas devem vir do vínculo e do eSocial; valores GPS indevidos "
            "podem ser objeto de restituição à RFB, observada a prescrição."
        ),
        "pagina_anexo_v": 11, "severidade_padrao": "PENDENCIA_OFICIAL",
        "bloqueia_previa": True, "efeito_preliminar": "VÍNCULO DOMÉSTICO PENDENTE",
    },
    {
        "classe": "CsPendencia", "grupo": "VÍNCULOS E REMUNERAÇÕES", "codigo": "PRPPS",
        "titulo": "Vínculo de empregado com informações de Regime Próprio (Servidor Público)",
        "descricao_oficial": "Vínculo de empregado com informações de Regime Próprio (Servidor Público)",
        "esclarecimentos": (
            "O indicador sinaliza período de RPPS em parte ou na totalidade do vínculo "
            "empregatício. Um vínculo de agente público pode conter períodos intercalados "
            "de RGPS e RPPS após mudanças de regime; delimitar cada intervalo com base "
            "na documentação comprobatória. O Anexo V também descreve situações de "
            "trabalhador não vinculado ao RGPS, mas com direito ao FGTS, informado na "
            "categoria 03 da GFIP. Não somar automaticamente todo o vínculo como RGPS "
            "nem presumir que todo o período seja RPPS sem segmentar e conferir."
        ),
        "pagina_anexo_v": 41, "severidade_padrao": "PENDENCIA_OFICIAL",
        "bloqueia_previa": True, "efeito_preliminar": "SEGMENTAR E CONFERIR OS PERÍODOS RGPS/RPPS",
    },

    # II - Alertas: informam a situação do dado, mas não são pendência por si sós.
    {
        "classe": "CsIndicador", "grupo": "AJUSTES EC103 - AGRUPAMENTO", "codigo": "IAGRUP-MN-SM-EC103",
        "titulo": "Competência agrupada que permaneceu abaixo do mínimo",
        "descricao_oficial": "Competência objeto de agrupamento que recebeu valor e permaneceu abaixo do mínimo (favorecida)",
        "esclarecimentos": (
            "A competência recebeu valores de outra competência após agrupamento, mas "
            "continuou abaixo do salário mínimo. É um alerta sobre o resultado do ajuste; "
            "reconferir a memória de créditos e débitos do ano civil e não presumir que a "
            "competência atingiu o mínimo."
        ),
        "pagina_anexo_v": 57, "severidade_padrao": "CONFERIR",
        "bloqueia_previa": False, "efeito_preliminar": "ALERTA DE AJUSTE - ABAIXO DO MÍNIMO",
    },
    {
        "classe": "CsIndicador", "grupo": "AJUSTES EC103 - AGRUPAMENTO", "codigo": "IAGRUP-SM-EC103",
        "titulo": "Agrupamento que atingiu o salário mínimo",
        "descricao_oficial": "Competência objeto de agrupamento que resultou em salário de contribuição igual ao mínimo",
        "esclarecimentos": (
            "A competência recebeu valores por agrupamento e chegou ao mínimo. Conferir "
            "o extrato de ano civil e os registros que formaram o agrupamento; o alerta "
            "não substitui a validação da competência e dos requisitos legais."
        ),
        "pagina_anexo_v": 57, "severidade_padrao": "INFORMATIVO",
        "bloqueia_previa": False, "efeito_preliminar": "ALERTA DE AGRUPAMENTO CONCLUÍDO",
    },
    {
        "classe": "CsIndicador", "grupo": "AJUSTES EC103 - AGRUPAMENTO", "codigo": "IAGRUP-VR-EC103",
        "titulo": "Agrupamento com valor residual",
        "descricao_oficial": "Competência objeto de agrupamento que cedeu valor e permaneceu com resíduo (desfavorecida)",
        "esclarecimentos": (
            "A competência cedeu parte do valor para outra competência e ficou com saldo "
            "residual. Conferir o extrato de ano civil e o registro de transferência; não "
            "tratar o resíduo como salário mínimo integral."
        ),
        "pagina_anexo_v": 57, "severidade_padrao": "CONFERIR",
        "bloqueia_previa": False, "efeito_preliminar": "ALERTA DE VALOR RESIDUAL",
    },
    {
        "classe": "CsIndicador", "grupo": "AJUSTES EC103 - AGRUPAMENTO", "codigo": "IAGRUP-ZER-EC103",
        "titulo": "Agrupamento que zerou a competência cedente",
        "descricao_oficial": "Competência objeto de agrupamento que cedeu valor e restou zerada (desfavorecida)",
        "esclarecimentos": (
            "A competência cedeu todo o valor a outra competência e restou zerada. "
            "Conferir o registro de agrupamento e a competência favorecida antes de "
            "contar tempo ou carência."
        ),
        "pagina_anexo_v": 58, "severidade_padrao": "CONFERIR",
        "bloqueia_previa": False, "efeito_preliminar": "ALERTA DE COMPETÊNCIA ZERADA",
    },
    {
        "classe": "CsIndicador", "grupo": "AJUSTES EC103 - COMPLEMENTAÇÃO", "codigo": "ICOMPL-VR-SM-EC103",
        "titulo": "Competência com complementação para o mínimo",
        "descricao_oficial": "Competência que possui recolhimento de complementação para o valor mínimo",
        "esclarecimentos": (
            "O indicador sinaliza complementação para atingir o mínimo. Conferir a "
            "competência, o valor efetivamente liquidado e o processamento do ajuste; "
            "não criar pagamento presumido a partir do código."
        ),
        "pagina_anexo_v": 58, "severidade_padrao": "INFORMATIVO",
        "bloqueia_previa": False, "efeito_preliminar": "ALERTA DE COMPLEMENTAÇÃO",
    },
    {
        "classe": "CsIndicador", "grupo": "CONTRIBUIÇÕES", "codigo": "IREC-LC123",
        "titulo": "Recolhimento no Plano Simplificado da LC 123/2006",
        "descricao_oficial": "Recolhimento no Plano Simplificado de Previdência Social (LC 123/2006)",
        "esclarecimentos": (
            "Identifica recolhimento com alíquota reduzida de 11% ou 5%. Para aposentadoria "
            "por tempo de contribuição e CTC, o Anexo V informa que é necessária "
            "complementação para 20%, conforme o benefício e os requisitos aplicáveis. "
            "Não presumir que a complementação ocorreu."
        ),
        "pagina_anexo_v": 62, "severidade_padrao": "CONFERIR",
        "bloqueia_previa": False, "efeito_preliminar": "PLANO SIMPLIFICADO - COMPLEMENTAÇÃO DEPENDE DO BENEFÍCIO",
    },
    {
        "classe": "CsIndicador", "grupo": "CONTRIBUIÇÕES", "codigo": "IREC-LC123-SUP",
        "titulo": "Plano simplificado acima do salário mínimo",
        "descricao_oficial": "Recolhimento no Plano Simplificado da LC 123/2006 superior ao salário mínimo",
        "esclarecimentos": (
            "O valor recolhido sob plano simplificado excedeu o limite mínimo e o salário "
            "de contribuição é limitado ao mínimo. O excedente pode ser objeto de pedido "
            "de restituição, observado o prazo aplicável."
        ),
        "pagina_anexo_v": 62, "severidade_padrao": "INFORMATIVO",
        "bloqueia_previa": False, "efeito_preliminar": "SALÁRIO LIMITADO AO MÍNIMO",
    },
    {
        "classe": "CsIndicador", "grupo": "CONTRIBUIÇÕES", "codigo": "IREC-LIM-SM",
        "titulo": "Contribuição limitada ao salário mínimo",
        "descricao_oficial": "Indica que a contribuição da competência foi limitada ao salário mínimo",
        "esclarecimentos": (
            "O indicador informa que o salário de contribuição da competência foi limitado "
            "ao mínimo. Conferir a guia, a base e a regra da categoria; não elevar o salário "
            "de contribuição acima do limite informado."
        ),
        "pagina_anexo_v": 62, "severidade_padrao": "INFORMATIVO",
        "bloqueia_previa": False, "efeito_preliminar": "SALÁRIO LIMITADO AO MÍNIMO",
    },
    {
        "classe": "CsIndicador", "grupo": "CONTRIBUIÇÕES", "codigo": "IREC-MEI",
        "titulo": "Contribuição recolhida com código MEI",
        "descricao_oficial": "Indica que a contribuição da competência foi recolhida com código MEI",
        "esclarecimentos": (
            "O código identifica contribuição como microempreendedor individual. Para "
            "aposentadoria por tempo de contribuição e CTC, o Anexo V informa necessidade "
            "de complementação para 20%, conforme os requisitos aplicáveis. Não presumir "
            "complementação já paga."
        ),
        "pagina_anexo_v": 62, "severidade_padrao": "CONFERIR",
        "bloqueia_previa": False, "efeito_preliminar": "PLANO MEI - COMPLEMENTAÇÃO DEPENDE DO BENEFÍCIO",
    },
    {
        "classe": "CsIndicador", "grupo": "CONTRIBUIÇÕES", "codigo": "IRECOL",
        "titulo": "Contribuição apropriada por documento de arrecadação",
        "descricao_oficial": "Indica que a contribuição da competência é recolhimento",
        "esclarecimentos": (
            "É um marcador de origem da contribuição por documento de arrecadação, como "
            "GPS. É informativo e não comprova, isoladamente, que o pagamento foi validado "
            "ou que todos os requisitos da categoria foram atendidos."
        ),
        "pagina_anexo_v": 62, "severidade_padrao": "INFORMATIVO",
        "bloqueia_previa": False, "efeito_preliminar": "ORIGEM DO RECOLHIMENTO",
    },
    {
        "classe": "CsIndicador", "grupo": "VÍNCULOS E REMUNERAÇÕES", "codigo": "IEAN",
        "titulo": "Exposição a agente nocivo informada pelo empregador",
        "descricao_oficial": "Exposição a agente nocivo informada pelo empregador, passível de comprovação",
        "esclarecimentos": (
            "Indica possível enquadramento para atividade especial porque o empregador "
            "informou contribuição relacionada à exposição. O indicador não reconhece "
            "automaticamente a atividade especial nem dispensa a análise administrativa "
            "e técnica da prova, como PPP e documentos ambientais. Não converte tempo "
            "automaticamente nem reconhece especialidade sem análise da prova."
        ),
        "pagina_anexo_v": 109, "severidade_padrao": "INFORMATIVO",
        "bloqueia_previa": False, "efeito_preliminar": "POSSÍVEL ATIVIDADE ESPECIAL - EXIGE PROVA",
    },
    {
        "classe": "CsIndicador", "grupo": "VÍNCULOS E REMUNERAÇÕES", "codigo": "IREM-ACD",
        "titulo": "Remuneração com parcela de acordo, convenção ou dissídio coletivo",
        "descricao_oficial": "Remuneração possui parcela de Acordo, Convenção ou Dissídio Coletivo",
        "esclarecimentos": (
            "Identifica parcela de remuneração proveniente de acordo, convenção ou dissídio "
            "coletivo, informada por GFIP ou eSocial. O Anexo V informa que a parcela já "
            "fica somada à remuneração normal e não depende de comprovação para "
            "disponibilização ao sistema de benefícios. Conferir a origem para evitar "
            "duplicidade na composição do salário."
        ),
        "pagina_anexo_v": 109, "severidade_padrao": "INFORMATIVO",
        "bloqueia_previa": False, "efeito_preliminar": "PARCELA COLETIVA SOMADA À REMUNERAÇÃO",
    },
    {
        "classe": "CsIndicador", "grupo": "GERAIS DO NIT OU DE DADOS CADASTRAIS", "codigo": "PCTC-NTR",
        "titulo": "CTC pendente de análise do INSS",
        "descricao_oficial": "Certidão de Tempo de Contribuição pendente de análise do INSS",
        "esclarecimentos": (
            "O indicador aponta CTC cadastrada aguardando análise. O Anexo V o classifica "
            "como informativo para os sistemas de benefícios e informa que não exige "
            "tratamento no Portal CNIS por si só."
        ),
        "pagina_anexo_v": 70, "severidade_padrao": "INFORMATIVO",
        "bloqueia_previa": False, "efeito_preliminar": "INFORMATIVO - CTC PENDENTE",
    },
    {
        "classe": "CsIndicador", "grupo": "SEGURADO ESPECIAL", "codigo": "ISE-CVU",
        "titulo": "Período de segurado especial concomitante com período urbano",
        "descricao_oficial": "Período de segurado especial concomitante com outro período urbano",
        "esclarecimentos": (
            "O indicador aponta concomitância do período de segurado especial com vínculo "
            "ou contribuição de outra categoria, ou filiação a RPPS. O Anexo V orienta que "
            "o período rural não seja computado automaticamente pelo sistema de benefícios; "
            "a análise deve considerar os períodos concomitantes e a categoria correta."
        ),
        "pagina_anexo_v": 70, "severidade_padrao": "CONFERIR",
        "bloqueia_previa": False, "efeito_preliminar": "CONCOMITÂNCIA - NÃO SOMAR AUTOMATICAMENTE COMO SEGURADO ESPECIAL",
    },
    {
        "classe": "CsIndicador", "grupo": "VÍNCULOS E REMUNERAÇÕES", "codigo": "IDT",
        "titulo": "Indicador de demanda de natureza trabalhista",
        "descricao_oficial": "Indicador de Demanda de Natureza Trabalhista",
        "esclarecimentos": (
            "O indicador está relacionado a informações provenientes de GFIP 650 e "
            "reclamatória trabalhista. A interpretação depende da característica da GFIP, "
            "do vínculo e dos indicadores que acompanham a remuneração; não presumir que "
            "o vínculo ou toda a remuneração foi reconhecida."
        ),
        "pagina_anexo_v": 70, "severidade_padrao": "CONFERIR",
        "bloqueia_previa": False, "efeito_preliminar": "ALERTA DE ORIGEM TRABALHISTA",
    },
    {
        "classe": "CsIndicador", "grupo": "VÍNCULOS E REMUNERAÇÕES", "codigo": "IVIN-TRAB-INTERM",
        "titulo": "Vínculo com trabalho intermitente",
        "descricao_oficial": "Indicador de Vínculo que possui informações de trabalho intermitente",
        "esclarecimentos": (
            "O indicador demonstra que o vínculo contém informação de contrato de trabalho "
            "intermitente. As competências, remunerações e eventuais complementações devem "
            "ser conferidas por mês; não contar automaticamente meses sem remuneração válida."
        ),
        "pagina_anexo_v": 84, "severidade_padrao": "INFORMATIVO",
        "bloqueia_previa": False, "efeito_preliminar": "INFORMATIVO - CONTRATO INTERMITENTE",
    },
    {
        "classe": "CsIndicador", "grupo": "VÍNCULOS E REMUNERAÇÕES", "codigo": "IVIN-TRAB-VERDE-AMARELO",
        "titulo": "Vínculo com período de contrato Verde e Amarelo",
        "descricao_oficial": "Indicador de Vínculo que possui algum período de categoria relacionada à carteira verde e amarela",
        "esclarecimentos": (
            "O indicador identifica período relacionado ao contrato Verde e Amarelo. "
            "Conferir as datas e o enquadramento normativo da época; a sigla não substitui "
            "a validação do vínculo nem das remunerações."
        ),
        "pagina_anexo_v": 84, "severidade_padrao": "INFORMATIVO",
        "bloqueia_previa": False, "efeito_preliminar": "INFORMATIVO - CONTRATO VERDE E AMARELO",
    },
    {
        "classe": "CsIndicador", "grupo": "VÍNCULOS E REMUNERAÇÕES", "codigo": "IVIN-REINTEG-TOT-PROC-TRAB",
        "titulo": "Reintegração total oriunda de processo trabalhista",
        "descricao_oficial": "Vínculo possui reintegração total oriunda de Processo Trabalhista",
        "esclarecimentos": (
            "O indicador identifica reintegração total reconhecida em processo trabalhista. "
            "O Anexo V informa que deve ser lido em conjunto com os marcadores correlatos de "
            "reintegração e de remuneração, respeitando as datas do efeito da reintegração e "
            "do retorno efetivo ao trabalho."
        ),
        "pagina_anexo_v": 84, "severidade_padrao": "INFORMATIVO",
        "bloqueia_previa": False, "efeito_preliminar": "INFORMATIVO - REINTEGRAÇÃO",
    },
    {
        "classe": "CsIndicador", "grupo": "VÍNCULOS E REMUNERAÇÕES", "codigo": "IVIN-UNIC-CONTR-PROC-TRAB",
        "titulo": "Unicidade contratual reconhecida em processo trabalhista",
        "descricao_oficial": "Vínculo possui Unicidade Contratual oriunda de Processo Trabalhista",
        "esclarecimentos": (
            "O indicador demonstra unificação contratual por processo trabalhista. Conferir "
            "os vínculos unificados e as datas consolidadas para evitar duplicidade de período."
        ),
        "pagina_anexo_v": 84, "severidade_padrao": "INFORMATIVO",
        "bloqueia_previa": False, "efeito_preliminar": "INFORMATIVO - UNICIDADE CONTRATUAL",
    },
    {
        "classe": "CsIndicador", "grupo": "VÍNCULOS E REMUNERAÇÕES", "codigo": "IVIN-UNIC-CONTR-TSVE-PROC-TRAB",
        "titulo": "Unicidade contratual de TSVE reconhecida em processo trabalhista",
        "descricao_oficial": "Vínculo possui Unicidade Contratual do período de TSVE oriunda de Processo Trabalhista",
        "esclarecimentos": (
            "O indicador se aplica a vínculo resultante da unificação envolvendo TSVE e "
            "reconhecimento de vínculo de empregado. Conferir as competências inicial e "
            "final de remuneração e as datas de admissão/desligamento."
        ),
        "pagina_anexo_v": 84, "severidade_padrao": "INFORMATIVO",
        "bloqueia_previa": False, "efeito_preliminar": "INFORMATIVO - UNICIDADE TSVE",
    },

    # III - Acertos: histórico de tratamento anterior, não atestado universal do período.
    {
        "classe": "CsAcerto", "grupo": "SEGURADO ESPECIAL", "codigo": "ASE-DEF",
        "titulo": "Acerto de período de segurado especial deferido",
        "descricao_oficial": "Acerto Período Segurado Especial Deferido",
        "esclarecimentos": (
            "Indica que período autodeclarado de segurado especial foi ratificado e incluído "
            "no CNIS. O próprio Anexo V ressalva que o intervalo incluído pode ser menor que "
            "o período integral declarado; conferir as datas efetivamente reconhecidas."
        ),
        "pagina_anexo_v": 85, "severidade_padrao": "INFORMATIVO",
        "bloqueia_previa": False, "efeito_preliminar": "ACERTO POSITIVO - CONFERIR INTERVALO",
    },
    {
        "classe": "CsAcerto", "grupo": "SEGURADO ESPECIAL", "codigo": "ASE-DEFJ",
        "titulo": "Período de segurado especial deferido judicialmente",
        "descricao_oficial": "Acerto Período Segurado Especial Deferido Judicial",
        "esclarecimentos": (
            "Indica inclusão de período de segurado especial em cumprimento de determinação "
            "judicial. Conferir o intervalo e o alcance do comando judicial."
        ),
        "pagina_anexo_v": 85, "severidade_padrao": "INFORMATIVO",
        "bloqueia_previa": False, "efeito_preliminar": "ACERTO JUDICIAL - CONFERIR INTERVALO",
    },
    {
        "classe": "CsAcerto", "grupo": "SEGURADO ESPECIAL", "codigo": "ASE-DEFR",
        "titulo": "Período de segurado especial deferido em recurso",
        "descricao_oficial": "Acerto Período Segurado Especial Deferido Recursal",
        "esclarecimentos": (
            "Indica inclusão de período por decisão do CRPS. O intervalo efetivamente "
            "cadastrado pode ser diferente do pedido recursal se o reconhecimento foi parcial."
        ),
        "pagina_anexo_v": 85, "severidade_padrao": "INFORMATIVO",
        "bloqueia_previa": False, "efeito_preliminar": "ACERTO RECURSAL - CONFERIR INTERVALO",
    },
    {
        "classe": "CsAcerto", "grupo": "SEGURADO ESPECIAL", "codigo": "ASEF-DEF",
        "titulo": "Período de segurado especial indígena deferido pela FUNAI",
        "descricao_oficial": "Acerto Período Segurado Especial FUNAI Deferido",
        "esclarecimentos": (
            "Indica período de atividade de segurado especial indígena certificado pela "
            "FUNAI e incluído no CNIS. Conferir o intervalo e a documentação ratificadora."
        ),
        "pagina_anexo_v": 85, "severidade_padrao": "INFORMATIVO",
        "bloqueia_previa": False, "efeito_preliminar": "ACERTO POSITIVO - CONFERIR INTERVALO",
    },
    {
        "classe": "CsAcerto", "grupo": "SEGURADO ESPECIAL", "codigo": "ASEF-DEFJ",
        "titulo": "Período indígena de segurado especial deferido judicialmente",
        "descricao_oficial": "Acerto Período Segurado Especial FUNAI Deferido Judicial",
        "esclarecimentos": (
            "Indica inclusão de período de atividade de segurado especial indígena pela "
            "FUNAI em cumprimento de decisão judicial. Conferir as datas reconhecidas."
        ),
        "pagina_anexo_v": 85, "severidade_padrao": "INFORMATIVO",
        "bloqueia_previa": False, "efeito_preliminar": "ACERTO JUDICIAL - CONFERIR INTERVALO",
    },
    {
        "classe": "CsAcerto", "grupo": "SEGURADO ESPECIAL", "codigo": "ASE-IND",
        "titulo": "Período de segurado especial não ratificado",
        "descricao_oficial": "Acerto Período Segurado Especial Indeferido",
        "esclarecimentos": (
            "Indica período autodeclarado não ratificado e também pode aparecer em período "
            "migrado de CAFIR/RGP excluído após análise. Não tratar como período rural "
            "reconhecido; conferir decisão e prova disponível."
        ),
        "pagina_anexo_v": 85, "severidade_padrao": "REVISAO_OBRIGATORIA",
        "bloqueia_previa": False, "efeito_preliminar": "ACERTO NEGATIVO - NÃO RECONHECER COMO RURAL",
    },
    {
        "classe": "CsAcerto", "grupo": "SEGURADO ESPECIAL", "codigo": "ASE-INDR",
        "titulo": "Período de segurado especial incluído em decisão recursal",
        "descricao_oficial": "Acerto Período Segurado Especial Indeferido Recursal",
        "esclarecimentos": (
            "Indica período autodeclarado anteriormente não ratificado, mas incluído no "
            "CNIS em cumprimento de decisão recursal do CRPS. O intervalo cadastrado pode "
            "ser diferente do período pedido no recurso porque o reconhecimento pode ser "
            "parcial. Conferir o acórdão e as datas efetivamente incluídas."
        ),
        "pagina_anexo_v": 85, "severidade_padrao": "CONFERIR",
        "bloqueia_previa": False, "efeito_preliminar": "INCLUSÃO RECURSAL PARCIAL - CONFERIR INTERVALO",
    },
    {
        "classe": "CsAcerto", "grupo": "SEGURADO ESPECIAL", "codigo": "ASE-RNEG",
        "titulo": "Período migrado negativo de segurado especial ratificado",
        "descricao_oficial": "Acerto Período Segurado Especial Negativo Ratificado",
        "esclarecimentos": (
            "Indica período migrado de CAFIR/RGP classificado como negativo (não "
            "caracterizado como segurado especial), cuja condição foi confirmada pelo "
            "segurado e registrada pelo servidor do INSS. Não contar esse intervalo como "
            "atividade de segurado especial sem decisão posterior que altere o acerto."
        ),
        "pagina_anexo_v": 86, "severidade_padrao": "REVISAO_OBRIGATORIA",
        "bloqueia_previa": False, "efeito_preliminar": "RURAL NEGATIVO RATIFICADO - NÃO CONTAR COMO SEGURADO ESPECIAL",
    },
    {
        "classe": "CsAcerto", "grupo": "SEGURADO ESPECIAL", "codigo": "ASE-RPOS",
        "titulo": "Período migrado positivo de segurado especial ratificado",
        "descricao_oficial": "Acerto Período Segurado Especial Positivo Ratificado",
        "esclarecimentos": (
            "Indica período migrado de CAFIR/RGP classificado como positivo (caracterizado "
            "como segurado especial), cuja condição foi confirmada pelo segurado e "
            "registrada pelo servidor do INSS. Conferir as datas e o intervalo efetivamente "
            "cadastrado; o marcador não substitui a conferência da prova e da concomitância."
        ),
        "pagina_anexo_v": 86, "severidade_padrao": "INFORMATIVO",
        "bloqueia_previa": False, "efeito_preliminar": "RURAL POSITIVO RATIFICADO - CONFERIR INTERVALO",
    },
    {
        "classe": "CsAcerto", "grupo": "SEGURADO ESPECIAL", "codigo": "ASE-NSE",
        "titulo": "Período não caracterizado como segurado especial",
        "descricao_oficial": "Acerto Período Não Segurado Especial",
        "esclarecimentos": (
            "Indica período migrado de CAFIR/RGP excluído após análise que descaracterizou "
            "a condição de segurado especial. Não contar o intervalo automaticamente como "
            "atividade rural."
        ),
        "pagina_anexo_v": 86, "severidade_padrao": "REVISAO_OBRIGATORIA",
        "bloqueia_previa": False, "efeito_preliminar": "NÃO RECONHECIDO COMO SEGURADO ESPECIAL",
    },
    {
        "classe": "CsAcerto", "grupo": "VÍNCULOS E REMUNERAÇÕES", "codigo": "ACNISVR",
        "titulo": "Acerto realizado no sistema CNISVR",
        "descricao_oficial": "Acerto realizado pelo INSS",
        "esclarecimentos": (
            "Indica que houve acerto de vínculo pelo INSS no sistema CNISVR, posteriormente "
            "descontinuado. É histórico do tratamento; conferir os dados atuais e não "
            "assumir que todos os períodos/remunerações do vínculo foram validados."
        ),
        "pagina_anexo_v": 86, "severidade_padrao": "INFORMATIVO",
        "bloqueia_previa": False, "efeito_preliminar": "HISTÓRICO DE ACERTO",
    },
    {
        "classe": "CsAcerto", "grupo": "VÍNCULOS E REMUNERAÇÕES", "codigo": "ADIV-DADOS-GFIP",
        "titulo": "Validação de divergência cadastral em GFIP",
        "descricao_oficial": "Validação de vínculo ou remuneração com divergência de dado cadastral do trabalhador em GFIP",
        "esclarecimentos": (
            "Indica validação da titularidade de vínculo/remuneração anteriormente marcada "
            "por divergência cadastral em GFIP. Conferir se o marcador pertence ao mesmo NIT, "
            "vínculo e competência analisados."
        ),
        "pagina_anexo_v": 86, "severidade_padrao": "INFORMATIVO",
        "bloqueia_previa": False, "efeito_preliminar": "ACERTO DE TITULARIDADE",
    },
    {
        "classe": "CsAcerto", "grupo": "VÍNCULOS E REMUNERAÇÕES", "codigo": "AEXT-IND",
        "titulo": "Vínculo extemporâneo não confirmado pelo INSS",
        "descricao_oficial": "Vínculo extemporâneo não confirmado pelo INSS",
        "esclarecimentos": (
            "Registra indeferimento de requerimento de acerto de vínculo extemporâneo pelo "
            "INSS. Não utilizar o vínculo como confirmado apenas por estar no CNIS; verificar "
            "se há decisão judicial ou recursal posterior."
        ),
        "pagina_anexo_v": 86, "severidade_padrao": "REVISAO_OBRIGATORIA",
        "bloqueia_previa": True, "efeito_preliminar": "VÍNCULO EXTEMPORÂNEO NÃO CONFIRMADO",
    },
    {
        "classe": "CsAcerto", "grupo": "VÍNCULOS E REMUNERAÇÕES", "codigo": "AEXT-INDJ",
        "titulo": "Vínculo extemporâneo não confirmado judicialmente",
        "descricao_oficial": "Vínculo extemporâneo não confirmado por decisão judicial",
        "esclarecimentos": (
            "Registra indeferimento judicial do requerimento de acerto de vínculo extemporâneo. "
            "Conferir o teor da decisão e eventual recurso posterior antes de considerar o período."
        ),
        "pagina_anexo_v": 86, "severidade_padrao": "REVISAO_OBRIGATORIA",
        "bloqueia_previa": True, "efeito_preliminar": "VÍNCULO EXTEMPORÂNEO NÃO CONFIRMADO",
    },
    {
        "classe": "CsAcerto", "grupo": "VÍNCULOS E REMUNERAÇÕES", "codigo": "AEXT-INDR",
        "titulo": "Vínculo extemporâneo não confirmado em recurso",
        "descricao_oficial": "Vínculo extemporâneo não confirmado por decisão recursal",
        "esclarecimentos": (
            "Registra indeferimento recursal do requerimento de vínculo extemporâneo. "
            "Conferir o acórdão e eventual decisão posterior; não presumir reconhecimento."
        ),
        "pagina_anexo_v": 86, "severidade_padrao": "REVISAO_OBRIGATORIA",
        "bloqueia_previa": True, "efeito_preliminar": "VÍNCULO EXTEMPORÂNEO NÃO CONFIRMADO",
    },
    {
        "classe": "CsAcerto", "grupo": "VÍNCULOS E REMUNERAÇÕES", "codigo": "AEXT-VP",
        "titulo": "Vínculo extemporâneo confirmado parcialmente pelo INSS",
        "descricao_oficial": "Vínculo extemporâneo confirmado parcialmente pelo INSS",
        "esclarecimentos": (
            "O requerimento foi parcialmente deferido pelo INSS. O período efetivamente "
            "reconhecido pode ser menor que o intervalo pedido; conferir as datas "
            "cadastradas e a decisão."
        ),
        "pagina_anexo_v": 86, "severidade_padrao": "CONFERIR",
        "bloqueia_previa": False, "efeito_preliminar": "RECONHECIMENTO PARCIAL - CONFERIR DATAS",
    },
    {
        "classe": "CsAcerto", "grupo": "VÍNCULOS E REMUNERAÇÕES", "codigo": "AEXT-VPR",
        "titulo": "Vínculo extemporâneo confirmado parcialmente em recurso",
        "descricao_oficial": "Vínculo extemporâneo confirmado parcialmente por decisão recursal",
        "esclarecimentos": (
            "O reconhecimento recursal pode ser parcial. Conferir as datas efetivamente "
            "incluídas no CNIS e o alcance do acórdão."
        ),
        "pagina_anexo_v": 86, "severidade_padrao": "CONFERIR",
        "bloqueia_previa": False, "efeito_preliminar": "RECONHECIMENTO PARCIAL - CONFERIR DATAS",
    },
    {
        "classe": "CsAcerto", "grupo": "VÍNCULOS E REMUNERAÇÕES", "codigo": "AEXT-VPT",
        "titulo": "Vínculo extemporâneo confirmado parcialmente por decisão judicial",
        "descricao_oficial": "Vínculo extemporâneo confirmado parcialmente por decisão judicial",
        "esclarecimentos": (
            "O reconhecimento judicial foi parcial. Conferir o intervalo que foi incluído "
            "no CNIS e o limite objetivo da decisão."
        ),
        "pagina_anexo_v": 86, "severidade_padrao": "CONFERIR",
        "bloqueia_previa": False, "efeito_preliminar": "RECONHECIMENTO PARCIAL - CONFERIR DATAS",
    },
    {
        "classe": "CsAcerto", "grupo": "VÍNCULOS E REMUNERAÇÕES", "codigo": "AEXT-VT",
        "titulo": "Vínculo extemporâneo confirmado pelo INSS",
        "descricao_oficial": "Vínculo extemporâneo confirmado pelo INSS",
        "esclarecimentos": (
            "Registra deferimento integral pelo INSS do requerimento de vínculo extemporâneo. "
            "Conferir o período que consta atualmente no cadastro e os salários associados."
        ),
        "pagina_anexo_v": 87, "severidade_padrao": "INFORMATIVO",
        "bloqueia_previa": False, "efeito_preliminar": "RECONHECIMENTO INTEGRAL - CONFERIR CADASTRO",
    },
    {
        "classe": "CsAcerto", "grupo": "VÍNCULOS E REMUNERAÇÕES", "codigo": "AEXT-VTJ",
        "titulo": "Vínculo extemporâneo confirmado judicialmente",
        "descricao_oficial": "Vínculo extemporâneo confirmado por decisão judicial",
        "esclarecimentos": (
            "Registra deferimento integral por decisão judicial. Conferir o intervalo "
            "cadastrado e o alcance exato da decisão."
        ),
        "pagina_anexo_v": 87, "severidade_padrao": "INFORMATIVO",
        "bloqueia_previa": False, "efeito_preliminar": "RECONHECIMENTO JUDICIAL - CONFERIR CADASTRO",
    },
    {
        "classe": "CsAcerto", "grupo": "VÍNCULOS E REMUNERAÇÕES", "codigo": "AEXT-VTR",
        "titulo": "Vínculo extemporâneo confirmado em recurso",
        "descricao_oficial": "Vínculo extemporâneo confirmado por decisão recursal",
        "esclarecimentos": (
            "Registra deferimento integral em decisão recursal. Conferir o intervalo "
            "cadastrado e a decisão do CRPS."
        ),
        "pagina_anexo_v": 87, "severidade_padrao": "INFORMATIVO",
        "bloqueia_previa": False, "efeito_preliminar": "RECONHECIMENTO RECURSAL - CONFERIR CADASTRO",
    },
    {
        "classe": "CsAcerto", "grupo": "VÍNCULOS E REMUNERAÇÕES", "codigo": "AVRC-AGPVINC",
        "titulo": "Agrupamento de vínculos executado",
        "descricao_oficial": "Acerto de Agrupamento de Vínculos",
        "esclarecimentos": (
            "Indica que vínculos foram agrupados no CNIS Serviços/GET. Conferir a relação "
            "dos vínculos unificados para evitar dupla contagem de períodos."
        ),
        "pagina_anexo_v": 87, "severidade_padrao": "INFORMATIVO",
        "bloqueia_previa": False, "efeito_preliminar": "INFORMATIVO - AGRUPAMENTO",
    },
    {
        "classe": "CsAcerto", "grupo": "VÍNCULOS E REMUNERAÇÕES", "codigo": "AVRC-DEF",
        "titulo": "Acerto de vínculo confirmado pelo INSS",
        "descricao_oficial": "Acerto confirmado pelo INSS",
        "esclarecimentos": (
            "Indica deferimento de requerimento de acerto de vínculos pelo INSS. Conferir "
            "quais campos e quais períodos foram efetivamente atualizados."
        ),
        "pagina_anexo_v": 87, "severidade_padrao": "INFORMATIVO",
        "bloqueia_previa": False, "efeito_preliminar": "ACERTO CONFIRMADO - CONFERIR ALTERAÇÕES",
    },
    {
        "classe": "CsAcerto", "grupo": "VÍNCULOS E REMUNERAÇÕES", "codigo": "AVRC-DEFJ",
        "titulo": "Acerto de vínculo confirmado judicialmente",
        "descricao_oficial": "Acerto confirmado por decisão judicial",
        "esclarecimentos": (
            "Indica deferimento judicial de requerimento de acerto de vínculos. Conferir "
            "o teor da decisão e as alterações efetivamente realizadas no CNIS."
        ),
        "pagina_anexo_v": 87, "severidade_padrao": "INFORMATIVO",
        "bloqueia_previa": False, "efeito_preliminar": "ACERTO JUDICIAL - CONFERIR ALTERAÇÕES",
    },
    {
        "classe": "CsAcerto", "grupo": "VÍNCULOS E REMUNERAÇÕES", "codigo": "AVRC-DEFR",
        "titulo": "Acerto de vínculo confirmado em recurso",
        "descricao_oficial": "Acerto confirmado por decisão recursal",
        "esclarecimentos": (
            "Indica deferimento recursal de requerimento de acerto de vínculos. Conferir "
            "o acórdão e as alterações efetivamente registradas."
        ),
        "pagina_anexo_v": 87, "severidade_padrao": "INFORMATIVO",
        "bloqueia_previa": False, "efeito_preliminar": "ACERTO RECURSAL - CONFERIR ALTERAÇÕES",
    },
    {
        "classe": "CsAcerto", "grupo": "VÍNCULOS E REMUNERAÇÕES", "codigo": "AVRC-DGPVINC",
        "titulo": "Desagrupamento de vínculos executado",
        "descricao_oficial": "Acerto de Desagrupamento de Vínculos",
        "esclarecimentos": (
            "Indica que agrupamento anteriormente realizado foi desfeito. Conferir os "
            "vínculos resultantes e impedir duplicidade de tempo."
        ),
        "pagina_anexo_v": 87, "severidade_padrao": "INFORMATIVO",
        "bloqueia_previa": False, "efeito_preliminar": "INFORMATIVO - DESAGRUPAMENTO",
    },
    {
        "classe": "CsAcerto", "grupo": "VÍNCULOS E REMUNERAÇÕES", "codigo": "AVRC-IND",
        "titulo": "Acerto de vínculo negado pelo INSS",
        "descricao_oficial": "Acerto negado pelo INSS",
        "esclarecimentos": (
            "Indica indeferimento de requerimento de acerto pelo INSS. Conferir a decisão "
            "e não presumir que a correção pretendida foi feita."
        ),
        "pagina_anexo_v": 87, "severidade_padrao": "REVISAO_OBRIGATORIA",
        "bloqueia_previa": False, "efeito_preliminar": "ACERTO NEGADO - CONFERIR DADOS ORIGINAIS",
    },
    {
        "classe": "CsAcerto", "grupo": "VÍNCULOS E REMUNERAÇÕES", "codigo": "AVRC-INDJ",
        "titulo": "Acerto de vínculo negado judicialmente",
        "descricao_oficial": "Acerto negado por decisão judicial",
        "esclarecimentos": (
            "Indica indeferimento judicial do requerimento de acerto. Conferir o teor da "
            "decisão e não tratar como corrigida a informação questionada."
        ),
        "pagina_anexo_v": 87, "severidade_padrao": "REVISAO_OBRIGATORIA",
        "bloqueia_previa": False, "efeito_preliminar": "ACERTO JUDICIAL NEGADO",
    },
    {
        "classe": "CsAcerto", "grupo": "VÍNCULOS E REMUNERAÇÕES", "codigo": "AVRC-INDR",
        "titulo": "Acerto de vínculo negado em recurso",
        "descricao_oficial": "Acerto negado por decisão recursal",
        "esclarecimentos": (
            "Indica indeferimento recursal do requerimento de acerto. Conferir o acórdão "
            "e não presumir validação dos dados questionados."
        ),
        "pagina_anexo_v": 87, "severidade_padrao": "REVISAO_OBRIGATORIA",
        "bloqueia_previa": False, "efeito_preliminar": "ACERTO RECURSAL NEGADO",
    },
    {
        "classe": "CsPendencia",
        "grupo": "CONTRIBUIÇÕES",
        "codigo": "PREC-FACULTCONC",
        "titulo": "Contribuição facultativa concomitante com outros vínculos",
        "descricao_oficial": "Recolhimento ou período de contribuinte facultativo concomitante com outros vínculos",
        "esclarecimentos": "Indica recolhimento facultativo concomitante com outra filiação. O Anexo V esclarece que não há impacto quando os vínculos obrigatórios estão corretos e a concomitância está confirmada. Não invalida automaticamente a competência. Revisar vínculos sem data de rescisão ou códigos de pagamento equivocados; não presumir invalidade sem conferir datas e categoria.",
        "pagina_anexo_v": 4,
        "severidade_padrao": "CONFERIR",
        "bloqueia_previa": False,
        "efeito_preliminar": "CONFERIR CONCOMITÂNCIA E DATAS DE FIM",
    },
    {
        "classe": "CsPendencia",
        "grupo": "CONTRIBUIÇÕES",
        "codigo": "PREC-MENOR-MIN",
        "titulo": "Recolhimento abaixo do valor mínimo",
        "descricao_oficial": "Recolhimento abaixo do valor mínimo",
        "esclarecimentos": "O Anexo V trata de contribuições abaixo do mínimo até 09/2015 e ressalva a proporcionalidade da remuneração ao tempo efetivamente trabalhado no mês em hipóteses previstas no RPS. Para empregado doméstico, desde 10/2015 o CNIS utiliza remunerações do evento S-1200, e não o valor do DAE. Para contribuinte individual por conta própria com alíquota de 20% e prestador de serviço, desde 11/2019 o marcador aplicável passou a ser PSC-MEN-SM-EC103. Não aplicar uma regra única a todas as categorias e períodos.",
        "pagina_anexo_v": 12,
        "severidade_padrao": "CONFERIR",
        "bloqueia_previa": False,
        "efeito_preliminar": "REVISAR CATEGORIA, COMPETÊNCIA E REGRA TEMPORAL",
    },
    {
        "classe": "CsPendencia",
        "grupo": "CONTRIBUIÇÕES",
        "codigo": "PREC-OBITO",
        "titulo": "Competência de recolhimento posterior ao mês do óbito",
        "descricao_oficial": "Competência do recolhimento posterior ao mês do óbito",
        "esclarecimentos": "Aplica-se a contribuições recolhidas individualmente por pessoa física em competências posteriores ao mês do óbito ou cujo pagamento tenha sido autenticado depois do falecimento. O Anexo V disponibiliza para reconhecimento de direitos apenas salários de contribuição até o mês do óbito e recolhidos antes do falecimento. Confirmar data do óbito e data efetiva de pagamento.",
        "pagina_anexo_v": 14,
        "severidade_padrao": "PENDENCIA_OFICIAL",
        "bloqueia_previa": True,
        "efeito_preliminar": "NÃO UTILIZAR AUTOMATICAMENTE RECOLHIMENTO POSTERIOR AO ÓBITO",
    },
    {
        "classe": "CsPendencia",
        "grupo": "VÍNCULOS E REMUNERAÇÕES",
        "codigo": "PDIV-DADOS-GFIP",
        "titulo": "Divergência cadastral do trabalhador em GFIP",
        "descricao_oficial": "Vínculo ou remuneração pendente por divergência de dado cadastral do trabalhador em GFIP",
        "esclarecimentos": "Indica divergência cadastral entre dados do trabalhador declarados em GFIP e os dados do CNIS. O Anexo V esclarece que a identificação dessa divergência depende da GFIP WEB e que sua ausência não prova regularidade. Se o vínculo ou remuneração pertencerem ao titular, comprovar a titularidade e validar o registro antes de liberar o uso automático.",
        "pagina_anexo_v": 25,
        "severidade_padrao": "REVISAO_OBRIGATORIA",
        "bloqueia_previa": True,
        "efeito_preliminar": "TITULARIDADE PENDENTE DE VALIDAÇÃO",
    },
    {
        "classe": "CsPendencia",
        "grupo": "VÍNCULOS E REMUNERAÇÕES",
        "codigo": "PRES-EMPR",
        "titulo": "Data de rescisão anterior à data de início da atividade do empregador",
        "descricao_oficial": "Data de rescisão anterior à data de início da Atividade do Empregador",
        "esclarecimentos": "A data de rescisão do vínculo é anterior à data de início da atividade do empregador registrada na RFB. O Anexo V esclarece que o indicador não impede o cômputo do vínculo para todos os fins quando houver comprovação e validação conforme a norma vigente. Conferir a data real de início da empresa e a prova do vínculo; não descartar o período apenas pela sigla.",
        "pagina_anexo_v": 40,
        "severidade_padrao": "CONFERIR",
        "bloqueia_previa": False,
        "efeito_preliminar": "VALIDAÇÃO DOCUMENTAL DO VÍNCULO",
    },
    {
        "classe": "CsPendencia",
        "grupo": "VÍNCULOS E REMUNERAÇÕES",
        "codigo": "PRPSE",
        "titulo": "Vínculo de empregado do regime previdenciário no exterior",
        "descricao_oficial": "Vínculo de empregado do Regime de Previdência no Exterior",
        "esclarecimentos": "Identifica vínculo cujo regime previdenciário informado é o do exterior. O Anexo V informa que esse vínculo não é disponibilizado aos sistemas de benefícios e não produz utilização no RGPS. Em caso de informação errada, a correção deve ser feita pelo empregador no eSocial, no campo tpRegPrev; não somar esse período como tempo do RGPS.",
        "pagina_anexo_v": 42,
        "severidade_padrao": "PENDENCIA_OFICIAL",
        "bloqueia_previa": True,
        "efeito_preliminar": "NÃO COMPUTAR COMO VÍNCULO DO RGPS",
    },
    {
        "classe": "CsPendencia",
        "grupo": "VÍNCULOS E REMUNERAÇÕES",
        "codigo": "PVIN-ADMISSAO-DESLIG-PROC-TRAB",
        "titulo": "Admissão e desligamento alterados por processo trabalhista",
        "descricao_oficial": "Pendência por Alteração da Data de Admissão e Inclusão ou Alteração da Data de Desligamento, oriundas de Processo Trabalhista",
        "esclarecimentos": "Relaciona-se ao evento S-2500 com TpContr 4, quando há alteração da data de admissão e inclusão ou alteração da data de desligamento. Conferir a decisão trabalhista, a filiação e os intervalos afetados antes de assumir automaticamente todas as datas do vínculo.",
        "pagina_anexo_v": 43,
        "severidade_padrao": "REVISAO_OBRIGATORIA",
        "bloqueia_previa": True,
        "efeito_preliminar": "DATAS DO VÍNCULO SOB REVISÃO TRABALHISTA",
    },
    {
        "classe": "CsPendencia",
        "grupo": "VÍNCULOS E REMUNERAÇÕES",
        "codigo": "PVIN-ADMISSAO-PROC-TRAB",
        "titulo": "Data de admissão alterada por processo trabalhista",
        "descricao_oficial": "Pendência por Alteração da Data de Admissão oriunda de Processo Trabalhista",
        "esclarecimentos": "Relaciona-se ao evento S-2500 com TpContr 2, quando há alteração da data de admissão de vínculo formalizado. Conferir a decisão e a prova de filiação no período afetado antes da utilização automática.",
        "pagina_anexo_v": 44,
        "severidade_padrao": "REVISAO_OBRIGATORIA",
        "bloqueia_previa": True,
        "efeito_preliminar": "DATA DE ADMISSÃO SOB REVISÃO TRABALHISTA",
    },
    {
        "classe": "CsPendencia",
        "grupo": "VÍNCULOS E REMUNERAÇÕES",
        "codigo": "PVIN-ADM-OBITO",
        "titulo": "Data de admissão posterior ao óbito",
        "descricao_oficial": "Data de admissão posterior ao óbito",
        "esclarecimentos": "Aplica-se a vínculo de empregado ou doméstico cuja admissão seja posterior ao óbito. O Anexo V substituiu o antigo PVIN-OBITO por este código em 01/10/2024 e só disponibiliza para reconhecimento vínculos, remunerações e desligamento anteriores ao óbito. Confirmar data do óbito e admissão.",
        "pagina_anexo_v": 45,
        "severidade_padrao": "PENDENCIA_OFICIAL",
        "bloqueia_previa": True,
        "efeito_preliminar": "VÍNCULO POSTERIOR AO ÓBITO - REVISAR",
    },
    {
        "classe": "CsPendencia",
        "grupo": "VÍNCULOS E REMUNERAÇÕES",
        "codigo": "PVIN-AGRUP-INC",
        "titulo": "Agrupamento de vínculos incompleto",
        "descricao_oficial": "Pendência que sinaliza inconsistência em Vínculo agrupador quando não foi possível encontrar todos os seus vínculos agrupados relacionados",
        "esclarecimentos": "Indica agrupamento incompleto, por exemplo quando um vínculo participante foi excluído pelo empregador ou houve desfazimento automático de elos. O Anexo V informa que o vínculo pode deixar de ser disponibilizado aos sistemas de benefícios para evitar uso de informação excluída ou desmembrada. Conferir todos os vínculos relacionados e o histórico de agrupamento.",
        "pagina_anexo_v": 45,
        "severidade_padrao": "REVISAO_OBRIGATORIA",
        "bloqueia_previa": True,
        "efeito_preliminar": "AGRUPAMENTO INCOMPLETO - RECONCILIAR ANTES DO CÁLCULO",
    },
    {
        "classe": "CsPendencia",
        "grupo": "VÍNCULOS E REMUNERAÇÕES",
        "codigo": "PVIN-CAGED",
        "titulo": "Vínculo oriundo da fonte CAGED",
        "descricao_oficial": "Vínculo Oriundo da fonte CAGED",
        "esclarecimentos": "O CAGED não é fonte prevalente para fins previdenciários e o vínculo originado exclusivamente dessa fonte não é disponibilizado no extrato para os sistemas de benefícios. Quando há outras fontes, como RAIS, FGTS/GRE ou GFIP, o vínculo é consolidado e o CAGED aparece como fonte relacionada. Verificar a origem antes de contar o período.",
        "pagina_anexo_v": 46,
        "severidade_padrao": "REVISAO_OBRIGATORIA",
        "bloqueia_previa": True,
        "efeito_preliminar": "FONTE CAGED - CONFIRMAR OUTRA FONTE PREVIDENCIÁRIA",
    },
    {
        "classe": "CsPendencia",
        "grupo": "VÍNCULOS E REMUNERAÇÕES",
        "codigo": "PVIN-DESLIG-JUSTICA-TRAB",
        "titulo": "Desligamento informado pela Justiça do Trabalho",
        "descricao_oficial": "Pendência por Inclusão da Data de Desligamento feita pela Justiça do Trabalho por meio do Evento S-8299 - Baixa Judicial do Vínculo do eSocial",
        "esclarecimentos": "A pendência é aplicada quando a competência da data de desligamento judicial é posterior à última remuneração normal disponível no CNIS. O Anexo V exige comprovação da filiação no intervalo entre a última remuneração e o desligamento. Se o desligamento for anterior ou igual à última remuneração, há apenas o indicador IVIN-DESLIG-JUSTICA-TRAB, sem essa pendência.",
        "pagina_anexo_v": 47,
        "severidade_padrao": "REVISAO_OBRIGATORIA",
        "bloqueia_previa": True,
        "efeito_preliminar": "INTERVALO ENTRE ÚLTIMA REMUNERAÇÃO E DESLIGAMENTO EXIGE PROVA",
    },
    {
        "classe": "CsPendencia",
        "grupo": "VÍNCULOS E REMUNERAÇÕES",
        "codigo": "PVIN-DESLIG-OBITO",
        "titulo": "Data de desligamento posterior ao óbito",
        "descricao_oficial": "Data do desligamento posterior à data do óbito",
        "esclarecimentos": "Aplica-se a vínculo de empregado ou doméstico com desligamento posterior ao óbito. O Anexo V só disponibiliza para reconhecimento os vínculos com desligamento anterior ao óbito; confirmar se a data de óbito ou de desligamento foi informada incorretamente antes de excluir ou corrigir.",
        "pagina_anexo_v": 48,
        "severidade_padrao": "PENDENCIA_OFICIAL",
        "bloqueia_previa": True,
        "efeito_preliminar": "DESLIGAMENTO POSTERIOR AO ÓBITO - REVISAR",
    },
    {
        "classe": "CsPendencia",
        "grupo": "VÍNCULOS E REMUNERAÇÕES",
        "codigo": "PVIN-DESLIG-PROC-TRAB",
        "titulo": "Desligamento alterado por processo trabalhista",
        "descricao_oficial": "Pendência por Inclusão ou Alteração da Data de Desligamento oriunda de Processo Trabalhista",
        "esclarecimentos": "Aplica-se a vínculos com informação de desligamento por processo trabalhista no evento S-2500 ou no evento S-2299 por decisão judicial. O Anexo V exige comprovação da filiação entre a última remuneração e a data do desligamento; não presumir esse intervalo apenas pela data informada no CNIS.",
        "pagina_anexo_v": 49,
        "severidade_padrao": "REVISAO_OBRIGATORIA",
        "bloqueia_previa": True,
        "efeito_preliminar": "INTERVALO ATÉ O DESLIGAMENTO EXIGE PROVA",
    },
    {
        "classe": "CsPendencia",
        "grupo": "VÍNCULOS E REMUNERAÇÕES",
        "codigo": "PVIN-IRREG",
        "titulo": "Vínculo em situação de irregularidade",
        "descricao_oficial": "Vínculo em situação de irregularidade",
        "esclarecimentos": "Marcador de irregularidade decorrente de indício de fraude apurado pelas áreas competentes, aplicado a vínculo de empregado ou remuneração de trabalhador avulso/contribuinte individual prestador a empresa. A retirada do marcador não apaga o histórico das ações de marcação e desmarcação; exigir consulta à documentação e ao histórico antes de liberar o registro.",
        "pagina_anexo_v": 50,
        "severidade_padrao": "REVISAO_OBRIGATORIA",
        "bloqueia_previa": True,
        "efeito_preliminar": "IRREGULARIDADE SOB APURAÇÃO - BLOQUEAR USO AUTOMÁTICO",
    },
    {
        "classe": "CsPendencia",
        "grupo": "VÍNCULOS E REMUNERAÇÕES",
        "codigo": "PVIN-MAND-ELETIVO-TOTAL",
        "titulo": "Vínculo totalmente caracterizado como mandato eletivo",
        "descricao_oficial": "Vínculo totalmente caracterizado como mandato eletivo",
        "esclarecimentos": "Aplica-se a vínculos totalmente caracterizados como mandato eletivo até 18/09/2004, para os quais a qualidade de segurado empregado não pode ser utilizada em razão da declaração de inconstitucionalidade da alínea h do inciso I do art. 12 da Lei 8.212/1991. O Anexo V indica verificar a viabilidade de opção pela filiação facultativa no período de 01/02/1998 a 18/09/2004, observados os requisitos e procedimentos aplicáveis.",
        "pagina_anexo_v": 50,
        "severidade_padrao": "REVISAO_OBRIGATORIA",
        "bloqueia_previa": True,
        "efeito_preliminar": "NÃO CONTAR COMO EMPREGADO SEM REVISAR A FILIAÇÃO",
    },
    {
        "classe": "CsPendencia",
        "grupo": "VÍNCULOS E REMUNERAÇÕES",
        "codigo": "PVIN-RE",
        "titulo": "Causa de rescisão estimada pela fonte",
        "descricao_oficial": "Causa de rescisão estimada por não ter sido informada pela fonte (RAIS/FGTS/GRE)",
        "esclarecimentos": "Marcador histórico aplicado quando a causa de rescisão não havia sido informada por RAIS ou FGTS/GRE durante migração de base. O próprio Anexo V informa que, se necessário, a causa pode ser ajustada no módulo VRE com base na prova apresentada. A pendência não equivale automaticamente à ausência de vínculo ou ao indeferimento de tempo.",
        "pagina_anexo_v": 52,
        "severidade_padrao": "CONFERIR",
        "bloqueia_previa": False,
        "efeito_preliminar": "CONFERIR CAUSA DE RESCISÃO",
    },
    {
        "classe": "CsPendencia",
        "grupo": "VÍNCULOS E REMUNERAÇÕES",
        "codigo": "PREM-FORA-ATIV-INTERM",
        "titulo": "Remuneração intermitente fora do período de atividade",
        "descricao_oficial": "Remuneração de trabalho intermitente fora do período de atividade de intermitente",
        "esclarecimentos": "Indica competência remuneratória de trabalho intermitente não coberta pelo período de convocatória, quantidade de dias ou informação de atividade nos eventos do eSocial, ou pelo período correspondente na GFIP. A competência exige revisão da convocação e dos dias efetivamente trabalhados; não contar automaticamente remuneração sem suporte no período de atividade.",
        "pagina_anexo_v": 30,
        "severidade_padrao": "REVISAO_OBRIGATORIA",
        "bloqueia_previa": True,
        "efeito_preliminar": "REMUNERAÇÃO INTERMITENTE SEM PERÍODO DE ATIVIDADE CONFIRMADO",
    },
    {
        "classe": "CsPendencia",
        "grupo": "VÍNCULOS E REMUNERAÇÕES",
        "codigo": "PREM-FORA-REINTEG-ANISTIA",
        "titulo": "Remuneração fora do período de reintegração por anistia legal",
        "descricao_oficial": "Pendência de Remuneração fora do período da Reintegração por Anistia Legal",
        "esclarecimentos": "Aplica-se a remunerações entre o desligamento anulado e a data do efeito da reintegração por anistia legal (tpReint 2). Conferir a data do efeito da reintegração e eventual erro do declarante no evento S-2298; a remuneração fora do intervalo deve permanecer sob revisão até retificação ou comprovação.",
        "pagina_anexo_v": 31,
        "severidade_padrao": "REVISAO_OBRIGATORIA",
        "bloqueia_previa": True,
        "efeito_preliminar": "REMUNERAÇÃO FORA DO PERÍODO DE REINTEGRAÇÃO",
    },
    {
        "classe": "CsPendencia",
        "grupo": "VÍNCULOS E REMUNERAÇÕES",
        "codigo": "PREM-FORA-REINTEG-OUTROSTIPOS",
        "titulo": "Remuneração fora do período de reintegração por outros motivos",
        "descricao_oficial": "Pendência de Remuneração fora do período da Reintegração por iniciativa do empregador ou por outros motivos",
        "esclarecimentos": "Aplica-se a remunerações entre o desligamento anulado e a data do efeito da reintegração por outros motivos (tpReint 9). Conferir a data fixada no evento S-2298 e solicitar análise ou retificação do empregador quando houver erro; não utilizar automaticamente remunerações fora do período efetivo.",
        "pagina_anexo_v": 31,
        "severidade_padrao": "REVISAO_OBRIGATORIA",
        "bloqueia_previa": True,
        "efeito_preliminar": "REMUNERAÇÃO FORA DO PERÍODO DE REINTEGRAÇÃO",
    },
    {
        "classe": "CsPendencia",
        "grupo": "VÍNCULOS E REMUNERAÇÕES",
        "codigo": "PREM-FORA-REINTEG-PROC-TRAB",
        "titulo": "Remuneração fora do período de reintegração por processo trabalhista",
        "descricao_oficial": "Pendência de Remuneração fora do período da Reintegração oriunda de Processo Trabalhista",
        "esclarecimentos": "Aplica-se a remunerações entre o desligamento anulado e a data do efeito da reintegração por decisão trabalhista (tpReint 1). O Anexo V orienta avaliar possível erro na data do efeito da reintegração e solicitar análise ou retificação do evento S-2298 quando necessário.",
        "pagina_anexo_v": 32,
        "severidade_padrao": "REVISAO_OBRIGATORIA",
        "bloqueia_previa": True,
        "efeito_preliminar": "REMUNERAÇÃO FORA DO PERÍODO DE REINTEGRAÇÃO",
    },
    {
        "classe": "CsPendencia",
        "grupo": "VÍNCULOS E REMUNERAÇÕES",
        "codigo": "PVIN-REC-PROC-TRAB",
        "titulo": "Reconhecimento de vínculo oriundo de processo trabalhista",
        "descricao_oficial": "Pendência de Reconhecimento de Vínculo oriundo de Processo Trabalhista",
        "esclarecimentos": "O indicador é aplicado a vínculos originados, entre outras hipóteses, de GFIP 650 com características de reclamatória trabalhista ou do evento S-2500 com TpContr 5. O vínculo e as remunerações dependem do reconhecimento da filiação conforme o procedimento aplicável; não transformar o apontamento em tempo confirmado sem a decisão e a efetiva confirmação cadastral.",
        "pagina_anexo_v": 53,
        "severidade_padrao": "REVISAO_OBRIGATORIA",
        "bloqueia_previa": True,
        "efeito_preliminar": "FILIAÇÃO DEPENDENTE DE RECONHECIMENTO TRABALHISTA",
    },
    {
        "classe": "CsPendencia",
        "grupo": "VÍNCULOS E REMUNERAÇÕES",
        "codigo": "PVIN-RESP-INDIRETO-PROC-TRAB",
        "titulo": "Reconhecimento de vínculo informado por responsável indireto",
        "descricao_oficial": "Pendência de Reconhecimento de Vínculo informado por Responsável Indireto em Processo Trabalhista",
        "esclarecimentos": "Aplica-se a vínculo com evento S-2500 e TpContr 8, quando decisão trabalhista determina pagamento pelo responsável indireto, subsidiário ou solidário. Conferir o teor da decisão, o vínculo do responsável e a efetiva comprovação da filiação antes de liberar o período.",
        "pagina_anexo_v": 54,
        "severidade_padrao": "REVISAO_OBRIGATORIA",
        "bloqueia_previa": True,
        "efeito_preliminar": "RESPONSABILIDADE INDIRETA - FILIAÇÃO SOB REVISÃO",
    },
    {
        "classe": "CsPendencia",
        "grupo": "VÍNCULOS E REMUNERAÇÕES",
        "codigo": "PVIN-SUBSTIT-INC",
        "titulo": "Inconsistência no vínculo substituto",
        "descricao_oficial": "Pendência que sinaliza inconsistência em Vínculo prevalente quando não foi possível encontrar todos os seus vínculos relacionados",
        "esclarecimentos": "É apresentado no vínculo substituto quando uma alteração no vínculo substituído impede localizar todos os vínculos relacionados. Conferir o histórico de substituição e os registros relacionados para impedir lacunas ou dupla contagem.",
        "pagina_anexo_v": 54,
        "severidade_padrao": "REVISAO_OBRIGATORIA",
        "bloqueia_previa": True,
        "efeito_preliminar": "VÍNCULO SUBSTITUTO INCONSISTENTE - RECONCILIAR",
    },
    {
        "classe": "CsPendencia",
        "grupo": "VÍNCULOS E REMUNERAÇÕES",
        "codigo": "PVIN-TRAB-INTERM",
        "titulo": "Vínculo com informações de trabalho intermitente",
        "descricao_oficial": "Pendência relacionada a Vínculo que possui informações de trabalho intermitente",
        "esclarecimentos": "O Anexo V informa que o CNIS ainda não trata o período efetivo de atividade intermitente. Desde 15/05/2025 o PRISMA recebe vínculos com esse indicador, não sendo mais necessária a desativação da FERR/CNIS, mas continua necessário conferir convocações, dias trabalhados e remunerações antes de projetar o período integral entre admissão e desligamento.",
        "pagina_anexo_v": 55,
        "severidade_padrao": "REVISAO_OBRIGATORIA",
        "bloqueia_previa": True,
        "efeito_preliminar": "PERÍODOS EFETIVOS INTERMITENTES EXIGEM APURAÇÃO",
    },
    {
        "classe": "CsPendencia",
        "grupo": "VÍNCULOS E REMUNERAÇÕES",
        "codigo": "PVIN-UNIC-CONTR-PROC-TRAB",
        "titulo": "Unicidade contratual de vínculo reconhecida em processo trabalhista",
        "descricao_oficial": "Pendência de Vínculo que possui Unicidade Contratual oriunda de Processo Trabalhista",
        "esclarecimentos": "Aplica-se ao vínculo unificador de empregado ou empregado doméstico quando as datas do evento S-2500 diferem das datas dos vínculos agrupados. O Anexo V exige comprovação da filiação nos intervalos entre a admissão mais antiga e a data inserida, e/ou entre o desligamento mais atual e a data informada.",
        "pagina_anexo_v": 56,
        "severidade_padrao": "REVISAO_OBRIGATORIA",
        "bloqueia_previa": True,
        "efeito_preliminar": "INTERVALOS DE UNICIDADE CONTRATUAL EXIGEM PROVA",
    },
    {
        "classe": "CsPendencia",
        "grupo": "VÍNCULOS E REMUNERAÇÕES",
        "codigo": "PVIN-UNIC-CONTR-TSVE-PROC-TRAB",
        "titulo": "Unicidade contratual de período TSVE reconhecida em processo trabalhista",
        "descricao_oficial": "Pendência de Vínculo que possui Unicidade Contratual do período de TSVE oriunda de Processo Trabalhista",
        "esclarecimentos": "Aplica-se ao vínculo unificador envolvendo TSVE, como contribuinte individual ou trabalhador avulso, com reconhecimento de vínculo de empregado, quando as datas do evento S-2500 diferem da primeira ou última competência de remuneração TSVE. O Anexo V exige comprovação da filiação dos intervalos entre as competências TSVE e as datas inseridas no evento.",
        "pagina_anexo_v": 56,
        "severidade_padrao": "REVISAO_OBRIGATORIA",
        "bloqueia_previa": True,
        "efeito_preliminar": "INTERVALOS DE TSVE/UNICIDADE EXIGEM PROVA",
    },
    {
        "classe": "CsPendencia",
        "grupo": "CONTRIBUIÇÕES",
        "codigo": "PREC-PMIG-DOM",
        "titulo": "Recolhimento de empregado doméstico sem comprovação de vínculo",
        "descricao_oficial": "Recolhimento de empregado doméstico sem comprovação de vínculo",
        "esclarecimentos": "Aplicado normalmente a contribuições de empregado doméstico por falta do vínculo correspondente no Portal CNIS, inclusive em recolhimentos da parte do empregador referentes ao salário-maternidade e/ou períodos anteriores à implantação da GPS declarados como atividade doméstica. O tratamento exige inclusão e validação do vínculo no Portal CNIS. A partir de 10/2015, somente remunerações que constarem do vínculo são válidas; contribuições GPS posteriores recebem PREC-LC150-DOM.",
        "pagina_anexo_v": 14,
        "severidade_padrao": "PENDENCIA_OFICIAL",
        "bloqueia_previa": True,
        "efeito_preliminar": "VÍNCULO DOMÉSTICO NÃO COMPROVADO - EXIGE ASSOCIAÇÃO/VALIDAÇÃO",
    },
    {
        "classe": "CsPendencia",
        "grupo": "VÍNCULOS E REMUNERAÇÕES",
        "codigo": "PADM-EMPR",
        "titulo": "Data de admissão anterior ao início da atividade do empregador",
        "descricao_oficial": "Data de admissão anterior ao início da atividade do empregador",
        "esclarecimentos": "A data de admissão do vínculo é anterior à data de existência da empresa registrada na RFB. O Anexo V esclarece que não há impacto automático no reconhecimento de direitos se o vínculo for comprovado e validado conforme a norma vigente. Conferir a data real de início, documentos constitutivos e registros de vínculos agrupados; usar o procedimento de validação do vínculo.",
        "pagina_anexo_v": 23,
        "severidade_padrao": "CONFERIR",
        "bloqueia_previa": False,
        "efeito_preliminar": "CONFERIR PROVA E VALIDAÇÃO - NÃO DESCARTAR AUTOMATICAMENTE",
    },
    {
        "classe": "CsPendencia",
        "grupo": "VÍNCULOS E REMUNERAÇÕES",
        "codigo": "PCEI-EQP-INV",
        "titulo": "Empregador com identificador inválido",
        "descricao_oficial": "Empregador com identificador inválido",
        "esclarecimentos": "Indicador aplicado quando o identificador CEI do empregador possui dígito verificador inválido. O Anexo V ressalva que CEI com finais /6 e /7 são considerados válidos, enquanto as regras de validade dependem do tipo de empregador e do identificador utilizado. Exigir conferência do cadastro do empregador e da fonte do vínculo antes de liberar a prévia.",
        "pagina_anexo_v": 24,
        "severidade_padrao": "REVISAO_OBRIGATORIA",
        "bloqueia_previa": True,
        "efeito_preliminar": "IDENTIFICADOR DO EMPREGADOR INVALIDADO - CONFERIR FONTE/CEI",
    },
    {
        "classe": "CsPendencia",
        "grupo": "VÍNCULOS E REMUNERAÇÕES",
        "codigo": "PRES-EMPR",
        "titulo": "Data de rescisão posterior à data de encerramento da atividade do empregador",
        "descricao_oficial": "Data de rescisão posterior à data de encerramento da atividade do empregador",
        "esclarecimentos": "A data de rescisão do vínculo é posterior à data de encerramento da empresa registrada na RFB. A data considerada é a mais recente entre as datas de encerramento existentes nos vínculos agrupados. O Anexo V informa que não há impacto automático no reconhecimento de direitos se o vínculo for comprovado e validado conforme a norma vigente. Como PRES-EMPR possui outra ocorrência com sentido inverso, o código sem contexto deve exigir identificação da ocorrência correta.",
        "pagina_anexo_v": 39,
        "severidade_padrao": "CONFERIR",
        "bloqueia_previa": False,
        "efeito_preliminar": "CONFERIR PROVA E VALIDAÇÃO - CÓDIGO COM CONTEXTO DUPLO",
    },
    {
        "classe": "CsPendencia",
        "codigo": "PREM-TSVE-PER-QUARENTENA",
        "grupo": "CONTRIBUIÇÕES",
        "titulo": "Remuneração informada após o término do TSVE referente ao período de quarentena",
        "descricao_oficial": "Remuneração informada após o término do TSVE referente ao período de Quarentena",
        "esclarecimentos": "Implementado em 16/12/2024. É aplicado ao período de remuneração compreendido entre a data de término do contrato do TSVE e a data final da quarentena (dtFimRemun). Conferir contrato, data de término e data final da quarentena; a pendência recai sobre as remunerações do intervalo, não autoriza excluir automaticamente todo o vínculo.",
        "pagina_anexo_v": 16,
        "severidade_padrao": "REVISAO_OBRIGATORIA",
        "bloqueia_previa": True,
        "efeito_preliminar": "REMUNERAÇÕES NO INTERVALO DE QUARENTENA - CONFERIR TSVE",
    },
    {
        "classe": "CsPendencia",
        "codigo": "PREM-TSVE-PER-TERM-JUD",
        "grupo": "CONTRIBUIÇÕES",
        "titulo": "Remuneração após o término do TSVE reconhecido judicialmente dentro do intervalo até o último dia trabalhado",
        "descricao_oficial": "Pendência de Remuneração após o término do TSVE reconhecido judicialmente com data anterior a competências de remunerações já informadas no eSocial",
        "esclarecimentos": "Aplicado às remunerações entre a data de término do contrato do TSVE reconhecido judicialmente e a data do último dia trabalhado. O Anexo V informa que não há tratamento para validar remunerações após o término do contrato judicial nem após o último dia trabalhado; corrigir os dados no eSocial com o contratante/cooperativa quando cabível.",
        "pagina_anexo_v": 16,
        "severidade_padrao": "REVISAO_OBRIGATORIA",
        "bloqueia_previa": True,
        "efeito_preliminar": "REMUNERAÇÃO APÓS TÉRMINO JUDICIAL - NÃO LIBERAR SEM RETIFICAÇÃO/PROVA",
    },
    {
        "classe": "CsPendencia",
        "codigo": "PREM-TSVE-POS-QUARENTENA",
        "grupo": "CONTRIBUIÇÕES",
        "titulo": "Remuneração informada para TSVE após o período de quarentena",
        "descricao_oficial": "Pendência de Remuneração informada para TSVE após o período de Quarentena",
        "esclarecimentos": "Substituiu o indicador PREM-POSQRT a partir de 23/08/2024. Aplica-se à remuneração posterior ao término do contrato e ao período de quarentena do TSVE (dtFimRemun). O Anexo V informa expressamente que essas remunerações não serão computadas para reconhecimento de direitos e que não há tratamento para validá-las; conferir eSocial e solicitar correção ao contratante/cooperativa.",
        "pagina_anexo_v": 17,
        "severidade_padrao": "PENDENCIA_OFICIAL",
        "bloqueia_previa": True,
        "efeito_preliminar": "REMUNERAÇÃO POSTERIOR À QUARENTENA - NÃO COMPUTAR",
    },
    {
        "classe": "CsPendencia",
        "codigo": "PREM-TSVE-POS-TERM-JUD",
        "grupo": "CONTRIBUIÇÕES",
        "titulo": "Remuneração de TSVE posterior ao término judicial do contrato e ao último dia trabalhado",
        "descricao_oficial": "Pendência de Remuneração após o período entre o término do TSVE e o último dia trabalhado",
        "esclarecimentos": "Aplicado às remunerações posteriores à data do término do contrato de TSVE reconhecido judicialmente e posteriores ao último dia trabalhado. O Anexo V informa que não há tratamento para validar essas remunerações; conferir os eventos do eSocial e solicitar correção ao contratante/cooperativa quando necessário.",
        "pagina_anexo_v": 17,
        "severidade_padrao": "PENDENCIA_OFICIAL",
        "bloqueia_previa": True,
        "efeito_preliminar": "REMUNERAÇÃO POSTERIOR AO TÉRMINO JUDICIAL - NÃO COMPUTAR",
    },
    {
        "classe": "CsPendencia",
        "codigo": "PREM-TSVE-PROC-TRAB",
        "grupo": "CONTRIBUIÇÕES",
        "titulo": "Reconhecimento de remuneração de trabalhador sem vínculo oriundo de processo trabalhista",
        "descricao_oficial": "Pendência de Reconhecimento de Remuneração de Trabalhador sem Vínculo oriundo de Processo Trabalhista",
        "esclarecimentos": "Aplica-se a remunerações informadas por GFIP 650 com característica 3 (reclamatória trabalhista sem reconhecimento de vínculo) ou pelo evento S-2500 com TpContr 6 (TSVE sem reconhecimento de vínculo empregatício), para contribuinte individual ou trabalhador avulso. As remunerações recebem tipo de parcela Reclamatória Trabalhista e exigem comprovação conforme a IN PRES/INSS 128/2022; não transformar automaticamente a remuneração em vínculo de emprego.",
        "pagina_anexo_v": 18,
        "severidade_padrao": "REVISAO_OBRIGATORIA",
        "bloqueia_previa": True,
        "efeito_preliminar": "REMUNERAÇÃO DE RECLAMATÓRIA TRABALHISTA - EXIGE COMPROVAÇÃO",
    },
    {
        "classe": "CsPendencia",
        "codigo": "PDT-NASC-FIL-INV",
        "grupo": "CONTRIBUIÇÕES/VÍNCULOS E REMUNERAÇÕES",
        "titulo": "Idade do filiado menor que a permitida pela legislação",
        "descricao_oficial": "Idade do filiado menor que a permitida pela legislação",
        "esclarecimentos": "Indica vínculos ou contribuições em períodos em que o titular do NIT/PIS/PASEP não possuía a idade mínima permitida pela legislação previdenciária (12, 14 e 16 anos). Confirmar a data de nascimento. Se estiver correta, os períodos e remunerações anteriores à idade mínima não serão considerados pelos sistemas de benefícios, salvo análise pontual e tratamento específico.",
        "pagina_anexo_v": 18,
        "severidade_padrao": "REVISAO_OBRIGATORIA",
        "bloqueia_previa": True,
        "efeito_preliminar": "PERÍODO ANTERIOR À IDADE MÍNIMA - CONFERIR NASCIMENTO E PROVA",
    },
    {
        "classe": "CsPendencia",
        "codigo": "PDT-NASC-FIL-MENOR-INV",
        "grupo": "CONTRIBUIÇÕES/VÍNCULOS E REMUNERAÇÕES",
        "titulo": "Idade de filiado menor aprendiz inferior à permitida pela legislação",
        "descricao_oficial": "Idade do filiado menor aprendiz menor que a permitida pela legislação",
        "esclarecimentos": "Aponta vínculos ou contribuições em períodos nos quais o filiado não possuía a idade mínima permitida especificamente para a condição de menor aprendiz (12 e 14 anos, conforme a hipótese). Confirmar nascimento e categoria; se a data estiver correta, os períodos anteriores à idade mínima não serão computados sem análise pontual e tratamento específico.",
        "pagina_anexo_v": 19,
        "severidade_padrao": "REVISAO_OBRIGATORIA",
        "bloqueia_previa": True,
        "efeito_preliminar": "IDADE INFERIOR À MÍNIMA DE APRENDIZ - CONFERIR",
    },
    {
        "classe": "CsPendencia",
        "codigo": "PREM-NASC",
        "grupo": "CONTRIBUIÇÕES/VÍNCULOS E REMUNERAÇÕES",
        "titulo": "Remuneração antes da data de nascimento do filiado",
        "descricao_oficial": "Remuneração antes da data de nascimento do Filiado",
        "esclarecimentos": "Aplicado quando a competência da remuneração é anterior à data de nascimento do filiado. O Anexo V orienta verificar possível erro na competência remuneratória ou nos dados cadastrais do segurado e retificar conforme os procedimentos normativos. Não utilizar a remuneração antes da conferência da titularidade e das datas.",
        "pagina_anexo_v": 19,
        "severidade_padrao": "REVISAO_OBRIGATORIA",
        "bloqueia_previa": True,
        "efeito_preliminar": "REMUNERAÇÃO ANTERIOR AO NASCIMENTO - NÃO UTILIZAR AUTOMATICAMENTE",
    },
    {
        "classe": "CsPendencia",
        "codigo": "PNIT-CRIT",
        "grupo": "GERAIS DO NIT OU DE DADOS CADASTRAIS",
        "titulo": "NIT em faixa crítica",
        "descricao_oficial": "NIT em faixa crítica",
        "esclarecimentos": "Indica situação em que o campo Situação do NIT apresenta faixa crítica porque, no cadastramento, o mesmo NIT foi atribuído indevidamente a mais de uma pessoa. A titularidade precisa ser resolvida antes de associar vínculos, contribuições ou remunerações à pessoa analisada.",
        "pagina_anexo_v": 20,
        "severidade_padrao": "REVISAO_OBRIGATORIA",
        "bloqueia_previa": True,
        "efeito_preliminar": "TITULARIDADE DO NIT AMBÍGUA - BLOQUEAR ASSOCIAÇÃO AUTOMÁTICA",
    },
    {
        "classe": "CsPendencia",
        "codigo": "PNIT-IND",
        "grupo": "GERAIS DO NIT OU DE DADOS CADASTRAIS",
        "titulo": "NIT indeterminado",
        "descricao_oficial": "NIT Indeterminado",
        "esclarecimentos": "Indica NIT sem dados cadastrais ou sem nome do trabalhador e/ou data de nascimento na base do CNIS. Havendo comprovação da titularidade, cabe complementar os dados da pessoa física no CNIS; não associar automaticamente períodos e remunerações ao cadastro do cliente enquanto a identificação não estiver resolvida.",
        "pagina_anexo_v": 20,
        "severidade_padrao": "REVISAO_OBRIGATORIA",
        "bloqueia_previa": True,
        "efeito_preliminar": "IDENTIDADE DO NIT INDETERMINADA - BLOQUEAR ASSOCIAÇÃO AUTOMÁTICA",
    },
    {
        "classe": "CsPendencia",
        "codigo": "PNIT-O094",
        "grupo": "GERAIS DO NIT OU DE DADOS CADASTRAIS",
        "titulo": "NIT invalidado pertencente à faixa crítica do tipo Ofício INSS 094",
        "descricao_oficial": "NIT invalidado pertencente à faixa crítica do tipo Ofício INSS 094",
        "esclarecimentos": "Refere-se a faixa de NITs fictícios de sete números utilizada internamente pela Caixa na recepção de GFIP em papel para trabalhadores sem NIT. O Anexo V informa que não há tratamento para o NIT da faixa 094. Não utilizar esses registros como identificação válida do segurado nem associar automaticamente remunerações.",
        "pagina_anexo_v": 21,
        "severidade_padrao": "REVISAO_OBRIGATORIA",
        "bloqueia_previa": True,
        "efeito_preliminar": "NIT FICTÍCIO/INVALIDADO - NÃO ASSOCIAR AO SEGURADO",
    },
    {
        "classe": "CsPendencia",
        "codigo": "PNIT-SC",
        "grupo": "GERAIS DO NIT OU DE DADOS CADASTRAIS",
        "titulo": "NIT não encontrado cadastrado/inexistente",
        "descricao_oficial": "NIT não encontrado cadastrado/inexistente",
        "esclarecimentos": "Indica ausência, na base do CNIS, de informações da pessoa física associadas ao NIT consultado. Havendo comprovação da titularidade do cadastro, cabe incluir os dados da pessoa no CNIS; até a identificação ser resolvida, não associar automaticamente os registros ao cliente.",
        "pagina_anexo_v": 21,
        "severidade_padrao": "REVISAO_OBRIGATORIA",
        "bloqueia_previa": True,
        "efeito_preliminar": "NIT SEM CADASTRO - EXIGIR COMPROVAÇÃO DA TITULARIDADE",
    },
    {
        "classe": "CsPendencia",
        "codigo": "PNIT-SUP",
        "grupo": "GERAIS DO NIT OU DE DADOS CADASTRAIS",
        "titulo": "NIT com indício de superposição de dados",
        "descricao_oficial": "NIT com indício de superposição de dados",
        "esclarecimentos": "Indica NIT com possível superposição de registros na base de pessoa física, associada a gravação incorreta no CADPF no período de 08/04 a 01/05/2002. O Anexo V orienta avaliar o caso concreto antes das providências; não presumir que todos os registros vinculados ao NIT pertençam à mesma pessoa.",
        "pagina_anexo_v": 21,
        "severidade_padrao": "REVISAO_OBRIGATORIA",
        "bloqueia_previa": True,
        "efeito_preliminar": "SUPERPOSIÇÃO DE IDENTIDADE - CONFERIR TITULARIDADE",
    },
    {
        "classe": "CsPendencia",
        "codigo": "PSE-NEG",
        "grupo": "SEGURADO ESPECIAL",
        "titulo": "Período de segurado especial negativo",
        "descricao_oficial": "Período Segurado Especial Negativo",
        "esclarecimentos": "Indica período migrado de CAFIR ou RGP como segurado especial negativo, ainda não ratificado. O Anexo V prevê tratamento no CNIS por ratificação ou exclusão, conforme declaração e pedido do filiado; não contar o período rural antes da decisão sobre o intervalo.",
        "pagina_anexo_v": 21,
        "severidade_padrao": "REVISAO_OBRIGATORIA",
        "bloqueia_previa": True,
        "efeito_preliminar": "PERÍODO RURAL NEGATIVO AINDA NÃO RATIFICADO",
    },
    {
        "classe": "CsPendencia",
        "codigo": "PSE-PEN",
        "grupo": "SEGURADO ESPECIAL",
        "titulo": "Período de segurado especial pendente",
        "descricao_oficial": "Período Segurado Especial Pendente",
        "esclarecimentos": "Indica período migrado de CAFIR ou RGP ainda não ratificado. O Anexo V o trata como pendente e prevê exclusão quando solicitado; enquanto o Módulo de Comprovação não estiver em produção, se o segurado comprovar a atividade, o período pode ser ratificado e incluído no CNIS. Não somar automaticamente sem conferir a ratificação e as datas.",
        "pagina_anexo_v": 22,
        "severidade_padrao": "REVISAO_OBRIGATORIA",
        "bloqueia_previa": True,
        "efeito_preliminar": "PERÍODO RURAL PENDENTE DE RATIFICAÇÃO",
    },
    {
        "classe": "CsPendencia",
        "codigo": "PSE-POS",
        "grupo": "SEGURADO ESPECIAL",
        "titulo": "Período de segurado especial positivo",
        "descricao_oficial": "Período Segurado Especial Positivo",
        "esclarecimentos": "Apesar do rótulo positivo, o próprio Anexo V esclarece que o período continua pendente de tratamento no CNIS, sujeito a ratificação ou exclusão conforme declaração e pedido do filiado. O sinal positivo não equivale a reconhecimento automático definitivo para a projeção previdenciária.",
        "pagina_anexo_v": 22,
        "severidade_padrao": "REVISAO_OBRIGATORIA",
        "bloqueia_previa": True,
        "efeito_preliminar": "PERÍODO RURAL POSITIVO MAS AINDA PENDENTE",
    },
    {
        "classe": "CsPendencia",
        "codigo": "NDET",
        "grupo": "VÍNCULOS E REMUNERAÇÕES",
        "titulo": "Data de início de atividade estimada na migração",
        "descricao_oficial": "Data de início de atividade foi estimada na migração",
        "esclarecimentos": "Aplica-se a vínculos migrados de RAIS antigas sem dia na data de início, contendo somente mês e ano. O CNIS estimou o dia como o último dia do mês informado. Para tratamento, apresentar comprovação do vínculo conforme a IN PRES/INSS 128/2022. Não usar o dia estimado como data exata sem comprovação, especialmente em contagem de dias, carência ou marco de filiação.",
        "pagina_anexo_v": 22,
        "severidade_padrao": "CONFERIR",
        "bloqueia_previa": True,
        "efeito_preliminar": "DATA EXATA ESTIMADA - EXIGIR PROVA ANTES DA CONTAGEM DIÁRIA",
    }
)

_CATALOGO_GERAL: tuple[dict[str, Any], ...] = tuple(
    {
        **item,
        "subindicador": None,
        "id": (
            f"{item['classe']}|{item['grupo']}|{item['codigo']}|"
            f"{item['descricao_oficial']}|2025-11-26"
        ),
        "versao_normativa": VERSAO_NORMATIVA,
        "data_versao_anexo": "2025-11-26",
        "fonte_url": FONTE_OFICIAL_ANEXO_V,
    }
    for item in _OCORRENCIAS_GERAIS
)

CATALOGO_INDICADORES_CNIS: tuple[dict[str, Any], ...] = _CATALOGO_FBR + _CATALOGO_GERAL

_OCORRENCIAS_POR_SUBINDICADOR = {
    item["subindicador"]: item
    for item in CATALOGO_INDICADORES_CNIS
    if item.get("subindicador")
}
_OCORRENCIAS_POR_CODIGO: dict[str, tuple[dict[str, Any], ...]] = {}
for _item in CATALOGO_INDICADORES_CNIS:
    _OCORRENCIAS_POR_CODIGO.setdefault(_item["codigo"], tuple())
    _OCORRENCIAS_POR_CODIGO[_item["codigo"]] += (_item,)


def localizar_ocorrencias_codigo(
    codigo: str | None,
    *,
    classe: str | None = None,
    grupo: str | None = None,
) -> list[dict[str, Any]]:
    """Retorna todas as ocorrências do código; preserva duplicidades e contexto."""
    normalized = re.sub(r"\s+", "", str(codigo or "").strip().upper())
    items = list(_OCORRENCIAS_POR_CODIGO.get(normalized, ()))
    if classe:
        wanted = str(classe).strip().casefold()
        items = [item for item in items if item["classe"].casefold() == wanted]
    if grupo:
        wanted = str(grupo).strip().casefold()
        items = [item for item in items if item["grupo"].casefold() == wanted]
    return [dict(item) for item in items]


def localizar_ocorrencia_codigo(
    codigo: str | None,
    *,
    classe: str | None = None,
    grupo: str | None = None,
) -> dict[str, Any] | None:
    """Retorna somente ocorrência única; código ambíguo exige contexto adicional."""
    matches = localizar_ocorrencias_codigo(codigo, classe=classe, grupo=grupo)
    return matches[0] if len(matches) == 1 else None


def listar_ocorrencias_prec_fbr() -> list[dict[str, Any]]:
    return [
        dict(item) for item in CATALOGO_INDICADORES_CNIS
        if item.get("codigo") == "PREC-FBR"
    ]


def listar_ocorrencias_catalogo() -> list[dict[str, Any]]:
    return [dict(item) for item in CATALOGO_INDICADORES_CNIS]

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


