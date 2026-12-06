# Simulador Jurídico Previdenciário

Aplicativo desktop local para organizar CNIS, revisar dados contributivos e apoiar a análise previdenciária do RGPS.

> **Versão de desenvolvimento publicada:** [v0.9.13-dev-73409b1](https://github.com/makivos21-afk/simulador-juridico-previdenciario/releases/tag/v0.9.13-dev-73409b1), de 06/12/2026. É uma pré-versão: resultados e funcionalidades dependem de conferência documental e homologação jurídica e matemática.

## Funcionalidades disponíveis

### CNIS e cadastro
- Leitura local de CNIS em PDF pesquisável, digitalizado ou misto, com OCR local em português.
- Extração estruturada de dados do segurado, vínculos, empregadores e identificadores, remunerações por competência e indicadores identificados.
- Leitura de tabelas com blocos de competências lado a lado, associação contextual/posicional de indicadores e preservação de códigos desconhecidos ou ambíguos para revisão.
- Preservação do PDF original, hash, páginas e origem dos dados importados.
- Auditoria de datas, vínculos, competências, salários ausentes ou conflitantes, concomitância, indicadores conhecidos e pendências; exportação dos achados em CSV/XLSX.
- Pré-análise do CNIS antes do cadastro definitivo. O usuário pode conferir os dados e a simulação preliminar, navegar entre telas e só depois escolher **Cadastrar pessoa e importar CNIS**. Cancelar a pré-análise não deve criar o cadastro no banco principal.
- Datas de dia no padrão brasileiro **DD/MM/AAAA** nas telas; competências mensais permanecem em **AAAA-MM**. O banco mantém datas normalizadas em ISO.

A extração automática não inventa salários nem transforma indicador desconhecido em conclusão jurídica. Dados com baixa confiança, divergência ou pendência bloqueante ficam fora da prévia automática e são apresentados para conferência.

### Cálculos e planejamento
- Análise preliminar de idade, tempo, carência e regras urbanas gerais implementadas, com requisitos atendidos, faltantes e alertas.
- Estudos de cálculo independentes, vinculados ou avulsos, com fotografia própria de vínculos/remunerações, parâmetros e verificação SHA-256; o estudo não é alterado quando o CNIS original é revisado.
- Comparação de cenários e histórico de planejamentos com versões imutáveis.
- Projeção futura mês a mês com opções de contribuição de **5%, 11% e 20%**, sujeitas às declarações e restrições do respectivo enquadramento. Os modos reduzidos não devem ser escolhidos sem confirmar os requisitos legais do contribuinte.
- Estimativa do custo de contribuição e comparador por datas e resultados projetados, sem gravar contribuições futuras no CNIS real.
- Organização documental e triagem para atividade especial, rural, professor, PcD e benefícios por incapacidade.
- Relatórios PDF com memória, premissas e pendências.
- Importação controlada de séries oficiais de INPC, salário mínimo, teto do RGPS e fatores de atualização MPS por mês de referência.

## Limites importantes

O aplicativo é uma ferramenta de organização, auditoria e simulação. Não concede benefício, não substitui a prova documental, a análise do advogado nem a decisão do INSS.

A pré-análise do CNIS é preliminar. A confiança técnica da extração não comprova a exatidão jurídica dos vínculos ou contribuições; o documento original deve ser conferido. Registros com baixa confiança ou pendências bloqueantes não são promovidos automaticamente a dados válidos.

A RMI **não está homologada como cálculo profissional definitivo para todos os cenários**. O resultado depende da completude dos salários, do enquadramento, do marco temporal do PBC, das bases oficiais aplicáveis, das regras e dos arredondamentos. Atividade especial, rural/híbrida, professor, PcD e incapacidade contam com triagem e organização documental, mas não devem ser tratados como módulos completos de reconhecimento de tempo, carência e RMI. A projeção futura não substitui validação individual de categoria, complementação, agrupamento ou recolhimentos em atraso.

## Instalação Windows

O instalador EXE está na [página de Releases](https://github.com/makivos21-afk/simulador-juridico-previdenciario/releases), incluindo a [versão v0.9.13-dev-73409b1](https://github.com/makivos21-afk/simulador-juridico-previdenciario/releases/tag/v0.9.13-dev-73409b1).

O fluxo de CI dessa versão compilou o instalador e passou pelo teste automatizado de instalação e desinstalação. Isso valida o pacote e o fluxo automatizado testado; não substitui a conferência visual e funcional em Windows limpo. A desinstalação deve preservar banco, documentos e backups por padrão; apagar esses dados exige confirmação explícita.

## Validação automatizada da versão publicada

- **Python 3.12:** 493 testes aprovados — [execução 47676067674](https://github.com/makivos21-afk/simulador-juridico-previdenciario/actions/runs/47676067674).
- **Windows:** compilação do EXE, teste de instalação e desinstalação aprovados — [execução 47676067605](https://github.com/makivos21-afk/simulador-juridico-previdenciario/actions/runs/47459966980).

Os testes automatizados aprovados não equivalem à homologação jurídica ou matemática de todos os cálculos.

## Auditoria adicional de cálculos e CNIS — PR #39

Está em validação uma auditoria que ainda **não faz parte da versão publicada**: [PR #39](https://github.com/makivos21-afk/simulador-juridico-previdenciario/pull/39). O trabalho corrige a propagação de pendências do CNIS para a carência, impede confirmar a primeira filiação quando existe vínculo anterior bloqueado, bloqueia possíveis duplicidades salariais na prévia automática, exclui salários descartados dos somatórios de auditoria e usa margem conservadora de 31 dias por competência no otimizador de descarte. Também atualiza o aviso do Tema 1.499/STF e o status do catálogo de atividade especial.

A PR ainda não foi integrada à versão principal e **não existe instalador novo dessa auditoria**. A RMI permanece bloqueada enquanto faltar homologação jurídica/matemática e bases oficiais completas. Consulte o estado do projeto antes de usar uma versão de desenvolvimento.

## Privacidade e segurança

CNIS reais, CPF, nomes, NIT, banco SQLite, documentos de clientes e backups não devem ser enviados ao repositório. Os testes usam dados sintéticos ou anonimizados. A leitura e o armazenamento ordinário do CNIS são locais; documentos de clientes não devem ser enviados a serviços externos.

## Desenvolvimento

Requisitos de desenvolvimento e dependências estão em `SimuladorPrevidenciario/requirements.txt`. Consulte [STATUS_DO_PROJETO.md](STATUS_DO_PROJETO.md) para funcionalidades, validações e pendências, e [GUIA_DE_BASES_OFICIAIS.md](GUIA_DE_BASES_OFICIAIS.md) para fontes e formatos das séries oficiais.
