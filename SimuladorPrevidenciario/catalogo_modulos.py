"""Catálogo central dos módulos do Simulador Jurídico Previdenciário.

O catálogo separa o que já existe no aplicativo do que ainda será desenvolvido.
Módulos em planejamento abrem uma especificação funcional, nunca um cálculo fictício.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable


@dataclass(frozen=True, slots=True)
class ModuleDefinition:
    key: str
    group: str
    title: str
    description: str
    status: str
    route: str | None
    phase: int
    deliverables: tuple[str, ...]
    acceptance_criteria: tuple[str, ...]

    @property
    def is_implemented(self) -> bool:
        return self.route is not None and self.status in {"DISPONIVEL", "PARCIAL"}

    @property
    def is_planned(self) -> bool:
        return self.status == "PLANEJADO"


MODULES: tuple[ModuleDefinition, ...] = (
    ModuleDefinition(
        "dashboard", "INÍCIO", "Painel do escritório",
        "Visão geral da carteira, clientes, documentos e tarefas de conferência.",
        "DISPONIVEL", "dashboard", 0,
        ("Indicadores da base local", "Acesso rápido aos fluxos do escritório", "Backup e restauração"),
        ("Os totais refletem o banco local", "Ações de backup preservam a integridade dos dados"),
    ),
    ModuleDefinition(
        "clients", "CLIENTES E DOCUMENTOS", "Clientes e segurados",
        "Cadastro, seleção, histórico e dados pessoais do segurado.",
        "DISPONIVEL", "clients", 0,
        ("Cadastro e edição de segurados", "Importação assistida de dados do CNIS"),
        ("CPF duplicado é tratado com segurança", "Datas são exibidas em DD/MM/AAAA"),
    ),
    ModuleDefinition(
        "cnis", "CLIENTES E DOCUMENTOS", "Análise do CNIS",
        "Importação, leitura, identificação de indicadores, auditoria e revisão dos vínculos.",
        "PARCIAL", "vinculos", 1,
        ("Leitura de CNIS PDF pesquisável e OCR local", "Identificação de vínculos, empregadores e indicadores",
         "Auditoria de inconsistências e rastreabilidade por página", "Revisão manual antes de usar registros no cálculo"),
        ("Não inventar dados ausentes", "Preservar o PDF original e a origem de cada informação",
         "Conferir vínculos e indicadores com o documento original"),
    ),
    ModuleDefinition(
        "salarios", "CLIENTES E DOCUMENTOS", "Períodos e salários",
        "Linha do tempo contributiva com remunerações, contribuições e vínculos relacionados.",
        "PARCIAL", "remuneracoes", 1,
        ("Grade de competências e remunerações", "Associação revisável entre salário e vínculo",
         "Marcação de competências pendentes ou excluídas do cenário"),
        ("Competências sem salário não recebem valores inventados",
         "Alterações ficam registradas no histórico de auditoria"),
    ),
    ModuleDefinition(
        "documentos", "CLIENTES E DOCUMENTOS", "Documentos previdenciários",
        "Organização de CNIS, CTPS, PPP, LTCAT, cartas de concessão, carnês e processos.",
        "PARCIAL", "documentos", 1,
        ("Consulta dos documentos importados", "Vínculo do documento ao segurado e ao cálculo",
         "Checklist de documentos faltantes por benefício"),
        ("Documento original permanece preservado", "Origem, data e integridade podem ser verificadas"),
    ),
    ModuleDefinition(
        "concessao_rgps", "CONCESSÃO E PLANEJAMENTO", "Concessão e planejamento RGPS",
        "Cálculo integrado de tempo, requisitos, RMI, valor da causa e cenários de aposentadoria.",
        "PARCIAL", "calculos", 2,
        ("Configuração do cálculo e marcos legais", "Apuração de períodos e salários",
         "Requisitos por espécie e regra de transição", "RMI com memória de cálculo e fontes",
         "Comparação de datas e cenários"),
        ("Cada regra tem vigência e fundamento legal", "A memória permite reproduzir cada etapa",
         "Resultados são testados contra casos de referência independentes"),
    ),
    ModuleDefinition(
        "planejamento", "CONCESSÃO E PLANEJAMENTO", "Planejamento previdenciário",
        "Projeções de contribuições, datas futuras, valores estimados e comparação de cenários.",
        "PARCIAL", "calculos", 3,
        ("Cenários editáveis e independentes", "Estudos com fotografia isolada do histórico contributivo e parâmetros próprios", "Projeção mensal de contribuições futuras",
         "Comparação por DIB, RMI, custo e retorno do investimento",
         "Relatório para apresentar ao segurado"),
        ("Projeções não alteram o CNIS original", "Hipóteses ficam separadas dos fatos comprovados",
         "Premissas, índices e datas ficam visíveis"),
    ),
    ModuleDefinition(
        "especial", "CONCESSÃO E PLANEJAMENTO", "Atividade especial",
        "Motor preliminar autônomo de aposentadoria especial e conversão de tempo especial em comum, com confirmação expressa do profissional. A gestão probatória completa de PPP/LTCAT e a RMI ainda não estão homologadas.",
        "PARCIAL", "calculos", 4,
        ("Motor preliminar para direito adquirido, transição e regra permanente", "Confirmação separada entre reconhecimento especial e conversão para comum",
         "Cobertura documental preliminar de PPP/LTCAT sem reconhecimento automático", "Memória das pendências e fundamentos legais"),
        ("Não reconhecer especialidade apenas por cargo ou OCR", "Exigir revisão/confirmação expressa e fundamento por período",
         "Não liberar RMI nem conclusão definitiva sem homologação jurídica e matemática"),
    ),
    ModuleDefinition(
        "rural", "CONCESSÃO E PLANEJAMENTO", "Atividade rural e híbrida",
        "Organização de prova rural, períodos, categoria de segurado e regras de aposentadoria.",
        "PLANEJADO", None, 4,
        ("Linha do tempo rural e documentos", "Análise de segurado especial e períodos concomitantes",
         "Carência e requisitos da aposentadoria rural/híbrida"),
        ("Separar tempo rural comprovado de alegação", "Não contar períodos em duplicidade",
         "Aplicar a regra adequada ao marco temporal"),
    ),
    ModuleDefinition(
        "professor", "CONCESSÃO E PLANEJAMENTO", "Professor e magistério",
        "Cálculo de requisitos e transições próprias do professor, com comprovação da atividade.",
        "PLANEJADO", None, 4,
        ("Períodos de efetivo magistério", "Regras anteriores e posteriores à Reforma",
         "Requisitos próprios e projeção futura"),
        ("Validar nível de ensino e natureza das funções", "Não presumir magistério por cargo"),
    ),
    ModuleDefinition(
        "pcd", "CONCESSÃO E PLANEJAMENTO", "Pessoa com deficiência (PcD)",
        "Análise de grau, datas, avaliação biopsicossocial e regras da LC 142/2013.",
        "PLANEJADO", None, 4,
        ("Linha do tempo da deficiência", "Grau e documentos de avaliação",
         "Requisitos por idade e tempo", "Cálculo conforme a modalidade aplicável"),
        ("Não inferir deficiência ou grau automaticamente", "Respeitar prova, datas e carência específicas"),
    ),
    ModuleDefinition(
        "incapacidade", "CONCESSÃO E PLANEJAMENTO", "Benefícios por incapacidade",
        "Análise de qualidade de segurado, carência, DII, DID, DCB e períodos intercalados.",
        "PLANEJADO", None, 4,
        ("Auxílio por incapacidade temporária", "Aposentadoria por incapacidade permanente",
         "Auxílio-acidente e análise de intercalamento"),
        ("DII/DID/DER/DAT não são intercambiáveis", "Requisitos e cálculo variam conforme a espécie e o fato gerador"),
    ),
    ModuleDefinition(
        "pensao_morte", "CONCESSÃO E PLANEJAMENTO", "Pensão por morte e auxílio-reclusão",
        "Análise de dependentes, qualidade de segurado, duração e cálculo da renda.",
        "PLANEJADO", None, 4,
        ("Cadastro de dependentes e vínculos", "Regras de duração e cotas",
         "Cálculo da renda e rateio entre dependentes"),
        ("Distinguir dependência presumida e comprovada", "Aplicar a lei da data do óbito ou prisão"),
    ),
    ModuleDefinition(
        "revisao_rgps", "REVISÃO E LIQUIDAÇÃO", "Revisão de benefício RGPS",
        "Auditoria de benefício concedido, salários, períodos, coeficientes e teses revisionais.",
        "PLANEJADO", None, 5,
        ("Importação da carta de concessão e memória do INSS", "Comparação CNIS x carta",
         "Revisões de fato e de direito", "Análise de decadência e prescrição",
         "Comparação de renda atual e revisada"),
        ("Reproduzir o cálculo original antes de revisar", "Separar tese jurídica de divergência documental",
         "Exibir decadência, prescrição e fonte jurídica"),
    ),
    ModuleDefinition(
        "carta_concessao", "REVISÃO E LIQUIDAÇÃO", "Análise da carta de concessão",
        "Leitura da carta, salários considerados, coeficientes e memória de cálculo do benefício.",
        "PLANEJADO", None, 5,
        ("Importação de carta e memória", "Extração dos salários utilizados",
         "Comparação visual e detalhada com o CNIS", "Identificação de divergências"),
        ("Não substituir valores ilegíveis por estimativas", "Manter referência à página e ao campo de origem"),
    ),
    ModuleDefinition(
        "restabelecimento", "REVISÃO E LIQUIDAÇÃO", "Restabelecimento de benefício",
        "Análise de cessação, requisitos, períodos e valores para pedido de restabelecimento.",
        "PLANEJADO", None, 5,
        ("Histórico de concessão e cessação", "Análise de requisitos e provas",
         "Cálculo de parcelas vencidas e vincendas"),
        ("Identificar espécie e datas do benefício", "Separar direito ao restabelecimento de liquidação financeira"),
    ),
    ModuleDefinition(
        "bpc", "REVISÃO E LIQUIDAÇÃO", "BPC / LOAS",
        "Análise de deficiência ou idade, grupo familiar, renda e despesas relevantes.",
        "PLANEJADO", None, 5,
        ("Composição do grupo familiar", "Renda e despesas por pessoa",
         "Critérios legais e documentos socioeconômicos", "Relatório de pendências"),
        ("Aplicar as exclusões legais de renda conforme o caso", "Não concluir miserabilidade apenas por um campo isolado"),
    ),
    ModuleDefinition(
        "valor_causa", "REVISÃO E LIQUIDAÇÃO", "Valor da causa",
        "Cálculo das parcelas vencidas e doze vincendas, conforme o rito e a espécie.",
        "PLANEJADO", None, 6,
        ("Parcelas vencidas por competência", "Parcelas vincendas", "Memória e parâmetros de cálculo"),
        ("Documentar DER/DIB e data de ajuizamento", "Aplicar critérios processuais e financeiros corretos"),
    ),
    ModuleDefinition(
        "atrasados", "REVISÃO E LIQUIDAÇÃO", "Liquidação de atrasados",
        "Atualização monetária, juros, honorários e memória de liquidação previdenciária.",
        "PLANEJADO", None, 6,
        ("Cálculo por competência", "Índices e juros com vigência", "Cenários de cálculo e memória exportável"),
        ("Índices dependem do período e do título judicial", "Não aplicar critério genérico sem conferir a decisão"),
    ),
    ModuleDefinition(
        "contribuicoes", "REVISÃO E LIQUIDAÇÃO", "Atrasos e complementação",
        "Análise de recolhimentos em atraso, indenização, complementação e agrupamento.",
        "PLANEJADO", None, 6,
        ("Cálculo de diferenças e encargos", "Análise de categoria e possibilidade de recolhimento",
         "Complementação de plano simplificado/MEI", "Agrupamento e utilização de competências"),
        ("Validar a categoria e a legislação da competência", "Distinguir cálculo estimado de guia oficial de pagamento"),
    ),
    ModuleDefinition(
        "bases", "BASES E GESTÃO", "Bases oficiais e legislação",
        "Gestão de índices, fatores, tetos, salários mínimos, normas e jurisprudência.",
        "PARCIAL", "regras", 1,
        ("Importação de séries oficiais", "Catálogo de normas e jurisprudência",
         "Controle de período de validade e fonte"),
        ("Cada série informa cobertura e referência", "Fonte oficial e integridade são registradas"),
    ),
    ModuleDefinition(
        "relatorios", "BASES E GESTÃO", "Relatórios profissionais",
        "Relatórios de análise, memória de cálculo e apresentação de cenários ao cliente.",
        "PARCIAL", "calculos", 3,
        ("Relatório de auditoria CNIS em PDF", "Relatório previdenciário preliminar",
         "Memória de cálculo e comparação de cenários"),
        ("Premissas, fontes, pendências e limitações aparecem no relatório",
         "Não emitir conclusão além da cobertura validada"),
    ),
)

MODULES_BY_KEY: dict[str, ModuleDefinition] = {module.key: module for module in MODULES}
MODULE_GROUPS: tuple[tuple[str, tuple[ModuleDefinition, ...]], ...] = tuple(
    (group, tuple(module for module in MODULES if module.group == group))
    for group in dict.fromkeys(module.group for module in MODULES)
)
ROUTE_KEYS = frozenset({"dashboard", "clients", "vinculos", "remuneracoes", "documentos", "regras", "calculos"})


def get_module(key: str) -> ModuleDefinition:
    try:
        return MODULES_BY_KEY[str(key)]
    except KeyError as exc:
        raise KeyError(f"Módulo não cadastrado: {key}") from exc


def iter_group(group: str) -> Iterable[ModuleDefinition]:
    return (module for module in MODULES if module.group == group)
