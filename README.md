# Simulador Jurídico Previdenciário

Aplicativo desktop local para organizar CNIS, revisar dados contributivos e apoiar a análise previdenciária do RGPS.

> **Última pré-versão publicada:** [v0.9.13-dev-1af5521](https://github.com/makivos21-afk/simulador-juridico-previdenciario/releases/tag/v0.9.13-dev-1af5521), de 07/12/2026. Builds com sufixo `-dev` são versões de desenvolvimento; não equivalem à homologação jurídica e matemática de todas as modalidades.

## Instalação Windows

[**Baixar instalador Windows (.exe)**](https://github.com/makivos21-afk/simulador-juridico-previdenciario/releases/download/v0.9.13-dev-1af5521/SimuladorJuridicoPrevidenciarioSetup.exe)

Versão: `0.9.13-dev-ca67d00` · Tamanho publicado: 169.014.999 bytes.

O instalador foi compilado e passou pelo teste automatizado de instalação, atualização sobre versão anterior e desinstalação com preservação dos dados. O teste automatizado não substitui a conferência visual e funcional em Windows limpo.

## Funcionalidades disponíveis

### CNIS e cadastro

- Leitura local de CNIS em PDF pesquisável, digitalizado ou misto, com OCR local em português.
- Extração estruturada de dados do segurado, vínculos, empregadores e identificadores, remunerações por competência e indicadores identificados.
- Leitura de tabelas com blocos de competências lado a lado, associação contextual/posicional de indicadores e preservação de códigos desconhecidos ou ambíguos para revisão.
- Preservação do PDF original, hash, páginas e origem dos dados importados.
- Auditoria de datas, vínculos, competências, salários ausentes ou conflitantes, concomitância, indicadores conhecidos e pendências; exportação dos achados em CSV/XLSX.
- Pré-análise do CNIS antes do cadastro definitivo. O usuário pode conferir os dados e a simulação preliminar antes de escolher **Cadastrar pessoa e importar CNIS**; cancelar a pré-análise não cria cadastro no banco principal.
- Datas civis em **DD/MM/AAAA** nas telas cobertas; competências mensais em **AAAA-MM**. O banco mantém datas normalizadas em ISO.
- Painel operacional pós-leitura com resumo de vínculos, competências, indicadores, remunerações, confiança de extração e texto de origem; consulta de significado/efeito de indicadores e edição auditada dos dados do cliente.
- Área **Mínimo e regularização** aberta inicialmente, com consolidação mensal de vínculos concomitantes, comparação com o mínimo histórico, diferença de base, situação em linguagem clara e orientação do que conferir. A estimativa de complemento só aparece quando categoria e dados permitem; conflitos, salários ausentes e enquadramentos específicos ficam explicados, sem valor presumido.

A extração automática não inventa salários nem transforma indicador desconhecido em conclusão jurídica. Dados com baixa confiança, divergência ou pendência bloqueante ficam fora da prévia automática e são apresentados para conferência.

### Fluxo principal: CNIS → prévia → acerto hipotético

O objetivo central do simulador é começar pelo **CNIS**, antes de exigir a reunião de outros documentos:

1. O advogado seleciona o PDF do CNIS. O leitor estrutura os vínculos, remunerações, competências, indicadores e dados pessoais que conseguir identificar.
2. O sistema executa uma prévia automática com os dados do CNIS que tenham confiança suficiente e não estejam bloqueados por inconsistências conhecidas. Não inventa datas, salários, categorias ou contribuições ausentes.
3. A auditoria destaca problemas, informações ausentes, conflitos, indicadores e registros que ficaram fora da contagem. Data de nascimento, sexo ou data-base podem ser informados na tela quando não forem identificados no CNIS; CTPS, carnês, PPP e outros documentos não são exigidos para esta primeira prévia.
4. O advogado pode adicionar períodos e competências hipotéticas, corrigir datas, categorias, salários, associações e indicadores, ou excluir registros apenas do cenário. A prova documental é opcional para simular, mas a hipótese sem referência é marcada como **pendente de comprovação**.
5. A cada conjunto de hipóteses, o simulador recalcula e compara tempo, carência, requisitos e pendências com a fotografia original do CNIS.
6. Cada versão do estudo tem hash e histórico. É possível voltar à fotografia original sem modificar o PDF, os dados do cadastro ou o CNIS importado.
7. Somente depois da análise o advogado decide cadastrar a pessoa e importar o CNIS original. O cadastro não é requisito para executar ou salvar a prévia avulsa.

A prévia e o cenário corrigido são **simulações**, não reconhecimento jurídico de períodos nem prova de que o acerto foi aceito pelo INSS. A RMI permanece bloqueada enquanto a modalidade e seus componentes não estiverem homologados.

> **Estado desta entrega:** o fluxo CNIS → prévia → auditoria → acerto hipotético → recálculo foi integrado à `main` em 07/12/2026 pelo commit `1a07acc3047dcc71005fea0e1de55ae7dd0e2bd6`. O instalador público indicado no início ainda é a versão anterior; a nova compilação Windows e sua publicação estão em validação no workflow [47833017782](https://github.com/makivos21-afk/simulador-juridico-previdenciario/actions/runs/47833017782).

### Cálculos e planejamento

- Análise preliminar de idade, tempo, carência e regras urbanas gerais implementadas, com requisitos atendidos, faltantes e alertas.
- Estudos de cálculo independentes, vinculados ou avulsos, com fotografia própria de vínculos/remunerações, parâmetros e verificação SHA-256.
- Comparação de cenários e histórico de planejamentos com versões imutáveis.
- Projeção futura mês a mês com opções de contribuição de **5%, 11% e 20%**, sujeitas às declarações e restrições do enquadramento.
- Estimativa de custo de contribuição e comparador de cenários, sem gravar contribuições futuras no CNIS real.
- Organização documental e triagem de atividade especial, rural, professor, PcD e benefícios por incapacidade.
- Relatórios PDF com memória, premissas e pendências.
- Importação controlada de séries oficiais de INPC, salário mínimo, teto do RGPS e fatores de atualização MPS por referência temporal.

## Limites que impedem uso como cálculo definitivo

O aplicativo é uma ferramenta de organização, auditoria e simulação. Não concede benefício, não substitui a prova documental, a análise do advogado nem a decisão do INSS.

A RMI **não está homologada como cálculo profissional definitivo para todos os cenários**. O resultado depende da completude dos salários, do enquadramento, do marco temporal do PBC, das bases oficiais aplicáveis, das regras e dos arredondamentos. O fator previdenciário e o art. 29-C não estão integralmente automatizados. A atividade especial, rural/híbrida, professor, PcD e incapacidade ainda exigem módulos específicos, validação documental e homologação própria. Contribuições abaixo do mínimo, complementação, agrupamento, recolhimentos em atraso e descarte de salários exigem conferência individual.

O OCR pode falhar em PDFs de baixa qualidade ou layouts não cobertos. A extração não substitui a conferência do CNIS original.

## Validação automatizada da versão publicada

- **Python 3.12:** 549 testes aprovados — [execução 47702052021](https://github.com/makivos21-afk/simulador-juridico-previdenciario/actions/runs/47702052021).
- **Windows:** compilação do EXE, instalação, atualização sobre versão anterior e desinstalação com preservação dos dados aprovadas — [execução 47702052068](https://github.com/makivos21-afk/simulador-juridico-previdenciario/actions/runs/47702052068).

Esses resultados verificam somente os cenários cobertos pelos testes. Não provam ausência absoluta de defeitos, não homologam todos os cálculos e não substituem testes visuais e casos de referência revisados juridicamente e matematicamente.

## Auditoria integral mais recente

A auditoria do [PR #39](https://github.com/makivos21-afk/simulador-juridico-previdenciario/pull/39) foi integrada à `main` no commit `ca67d000cf7a9e82a55131f2da94cac991a9d56c`. Ela reforçou a propagação de pendências documentais, carência, períodos históricos, conflitos de remuneração, concomitância e bloqueios de cálculo. Consulte [o estado detalhado do projeto](STATUS_DO_PROJETO.md) para correções e limitações conhecidas.

## Privacidade e segurança

CNIS reais, CPF, nomes, NIT, banco SQLite, documentos de clientes e backups não devem ser enviados ao repositório. Os testes usam dados sintéticos ou anonimizados. A leitura e o armazenamento ordinário do CNIS são locais; documentos de clientes não devem ser enviados a serviços externos.

## Desenvolvimento

Requisitos e dependências estão em `SimuladorPrevidenciario/requirements.txt`. Consulte [STATUS_DO_PROJETO.md](STATUS_DO_PROJETO.md) para funcionalidades, validações e pendências, [PLANO_RECONSTRUCAO_PRODUTO.md](PLANO_RECONSTRUCAO_PRODUTO.md) para os critérios de evolução e [GUIA_DE_BASES_OFICIAIS.md](GUIA_DE_BASES_OFICIAIS.md) para fontes e formatos das séries oficiais.
