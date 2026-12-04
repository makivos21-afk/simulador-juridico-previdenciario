# Estado atual do projeto — 0.9.13-dev

**Atualização: 04/12/2026.** Este documento substitui o acúmulo de registros repetidos de cada etapa. O histórico completo de código permanece no Git; aqui ficam apenas o estado atual, as validações e as pendências.

## Versão disponível

- Versão: `0.9.13-dev`.
- Commit da versão publicada 0.9.13-dev: `1431333d17bcf696c636e9f4fd7d97028acab0f2`. O commit `3e696858a08460ff8535dc4208968f6cfd75a480` contém apenas a consolidação documental e a limpeza dos fluxos/artefatos.
- Release Windows: [v0.9.13-dev-1431333](https://github.com/makivos21-afk/simulador-juridico-previdenciario/releases/tag/v0.9.13-dev-1431333).
- O instalador Windows dessa versão foi compilado e passou pelo teste automatizado de instalação e desinstalação. Isso valida o pacote e o fluxo de instalação testado, não a homologação jurídica de todos os cálculos.

## Funcionalidades existentes no código principal

### Cadastro, CNIS e auditoria

- Banco SQLite local, cadastro de clientes, vínculos, remunerações, documentos e histórico de alterações.
- Leitura de PDFs pesquisáveis, digitalizados e mistos, com OCR local em português; preservação do PDF original, hash, páginas e dados de origem.
- Competências sem salário legível são preservadas como pendentes, sem atribuição de valor fictício.
- Revisão de vínculos, competências, salários, categorias, planos contributivos e indicadores.
- Auditoria de estrutura do documento, datas, sequências CNIS, associações, remunerações ausentes ou conflitantes, lacunas, concomitância e indicadores conhecidos.
- Exportação dos achados da auditoria em CSV e XLSX, com referência ao documento de origem quando disponível.
- A prévia automática exclui dados de baixa confiança ou com pendências bloqueantes; não corrige nem apaga o CNIS automaticamente.

### Planejamento e simulação

- Prévia conservadora de idade, tempo, carência e regras urbanas gerais, com detalhamento dos requisitos faltantes.
- Cadastro separado de DER, DIB e marco temporal do PBC.
- Comparador de cenários por datas de referência, sem gravar contribuições futuras no CNIS.
- Histórico de planejamentos com fotografias imutáveis; é possível excluir uma versão individual sem apagar o cliente ou os documentos.
- Primeira camada de projeção futura, mês a mês, para contribuição normal de 20% de contribuinte individual ou facultativo, nas regras urbanas gerais implementadas. Projeção de custo e recuperação simples não equivale a análise atuarial.
- Relatórios PDF com memória e pendências, triagem documental por modalidade e informações das bases usadas.

### Bases oficiais e fontes

- Banco local com séries de salário mínimo e teto RGPS, além de importação controlada de INPC e fatores oficiais MPS por mês de referência.
- O pacote gerado em 03/12/2026 validou INPC de 07/1994 a 10/2026 (388 competências), salário mínimo de 07/1994 a 12/2026 (390) e teto RGPS de 07/1994 a 12/2026 (390), totalizando 1.168 registros declarados no manifesto.
- A planilha MPS de referência 11/2026 foi validada estruturalmente com 388 competências, de 07/1994 a 10/2026. A tabela precisa corresponder ao mês de referência aplicável à DIB; uma referência não deve ser reutilizada como se fosse outra.
- O cadastro normativo e jurisprudencial mantém fonte, vigência, versão e situação de homologação.

## Validações automatizadas mais recentes da versão principal

| Verificação | Resultado | Execução |
|---|---|---|
| Suíte Python 3.12 | **316 aprovados, 2 avisos** | [47173255544](https://github.com/makivos21-afk/simulador-juridico-previdenciario/actions/runs/47173255544) |
| Build Windows e teste de instalação/desinstalação | **Aprovado** | [47173255548](https://github.com/makivos21-afk/simulador-juridico-previdenciario/actions/runs/47173255548) |
| Gerar e validar pacote de séries oficiais | Geração concluída; upload não realizado | [47173255449](https://github.com/makivos21-afk/simulador-juridico-previdenciario/actions/runs/47173255449) |

### Falha de armazenamento identificada

O workflow das séries oficiais gerou e validou o ZIP, mas o passo `actions/upload-artifact` foi recusado com a mensagem **“Artifact storage quota has been hit”**. Portanto, não foi falha na leitura ou geração das tabelas. Esta revisão reduz a retenção do pacote de bases para 7 dias e remove cópias de instaladores mantidas como artefatos do Actions, pois o EXE de distribuição já é publicado diretamente como ativo da Release.

A cota de armazenamento pertence à conta/repositório do GitHub. Após a integração da limpeza, os workflows do commit `3e696858a08460ff8535dc4208968f6cfd75a480` também terminaram sem alocação de runner (`runner_id=0`, sem etapas), então a exclusão automática ainda não executou. O artefato redundante `instalador-windows` (168.237.861 bytes) continua listado. A atualização das métricas de uso do GitHub pode levar algumas horas após a exclusão.

## Trabalho em andamento — CNIS

O [PR 22](https://github.com/makivos21-afk/simulador-juridico-previdenciario/pull/22) contém melhorias propostas para leitura de tabelas CNIS com duas ou três colunas, associação de indicadores por competência, reconstrução de códigos quebrados entre linhas e identificação de CNPJ/CEI/CPF de empregadores.

**Essas melhorias ainda não integram a versão principal.** O PR permanece em revisão e não deve ser considerado validado até que os testes Python e o smoke test Windows executem com sucesso no commit atualizado. Os jobs recentes dessa branch falharam antes de alocar runner; isso é diferente de uma falha de teste do código.

## Limites de cálculo e homologação

- A RMI não está homologada como cálculo profissional definitivo para todos os cenários. A média corrigida depende de cobertura completa das bases, enquadramento e marco PBC corretos, arredondamento e fórmulas juridicamente validadas.
- A projeção futura atual não contempla contribuição de empregado, planos de 5%/11%, nem todos os cenários de categoria ou modalidade.
- Atividade especial, rural/híbrida, magistério, PcD e incapacidade possuem triagem e organização documental, mas não devem ser tratadas como módulos completos de reconhecimento de tempo, carência e RMI.
- Complementação/agrupamento de contribuições abaixo do mínimo, descarte de salários com revalidação de carência e coeficiente, fator previdenciário, atrasados e outras hipóteses específicas exigem validação própria.
- OCR e leitura automática precisam continuar sendo conferidos com o PDF original. A confiança técnica não prova a exatidão jurídica ou documental.
- Nenhuma prévia substitui a conferência do advogado, a prova documental, o cálculo oficial ou a decisão do INSS.

## Segurança, dados e instalação

- Banco SQLite, CNIS, documentos e backups ficam fora da pasta de instalação, em diretórios locais do usuário.
- Backups incluem manifesto e hashes; restauração assistida cria cópia de segurança anterior e prevê rollback.
- Migrações de banco devem ser aditivas e preservar bases já existentes.
- A desinstalação padrão deve preservar os dados. Apagá-los exige confirmação explícita.
- Nunca incluir CNIS real, CPF, nome, NIT, banco de clientes ou backup no GitHub. Testes devem usar dados sintéticos ou anonimizados.

## Critérios para liberar versão de produção

A versão só poderá ser tratada como produção após testes atuais aprovados, validação visual/funcional em Windows limpo, atualização entre versões, preservação e exclusão de dados testadas, bases oficiais completas para cada referência aplicável e homologação jurídica e matemática dos módulos anunciados. Um EXE compilado ou uma suíte automatizada aprovada, isoladamente, não satisfaz esses critérios.
