# Status geral do projeto — 0.5.0-dev

Atualizado em 01/12/2026. Este documento distingue código existente, validação automatizada e homologação jurídica/operacional.

## Implementado no código

- Banco SQLite local, migrações aditivas e cadastro de clientes.
- Leitura de PDF CNIS pesquisável, preservação do original e SHA-256.
- Extração de vínculos e competências com situação pendente de revisão.
- Interface desktop para clientes, vínculos, competências, documentos, fontes e prévia de planejamento.
- Seleção conservadora de vínculos C e remunerações revisadas.\n- Registro de alíquotas, categorias e planos de contribuição; simulação nominal de diferença de 5%/11% para 20%, sem encargos nem validação de elegibilidade.
- Regras urbanas gerais preliminares e parâmetros anuais de transição com fontes cadastradas.
- Catálogo normativo e jurisprudencial versionado, com situação de homologação; atualização da regra especial permanente conforme ADI 6.309 (idade mínima declarada inconstitucional, embargos pendentes).
- Importador CSV controlado de INPC, salário mínimo, teto RGPS, tábua de mortalidade e fatores oficiais por competência/DER.
- Gerador de ZIP de atualização oficial (IBGE/SIDRA, BCB/SGS e tetos RGPS de fontes AEPS/Portaria), validador de manifesto/SHA-256 e importador transacional em cópia temporária do SQLite.
- Tela Bases e regras com ação para validar e aplicar pacote ZIP, criar backup de segurança anterior e atualizar as séries locais.
- Triagem de benefícios por incapacidade (31, 32, 91 e 92), com separação de recolhimentos facultativos concomitantes e precedentes STF/STJ cadastrados.
- Relatório PDF preliminar.
- Backup completo, validador e restauração assistida com cópia de segurança e rollback.
- Workflow Python no GitHub Actions; a execução anterior de referência registrou 53 testes aprovados, mas os testes acrescentados depois dessa referência ainda não têm resultado atual confirmado.
- Script de build Windows com PyInstaller e Inno Setup; configuração do instalador com registro de desinstalação, atalhos e preservação de dados por padrão.
- Workflows de empacotamento Windows e macOS, ainda pendentes de execução/homologação em máquinas limpas.
- Workflow mensal de geração de pacote de séries oficiais, pendente da primeira execução confirmada após integração à branch principal.

## Validação conhecida

O repositório registra uma execução anterior do workflow Python 3.12 no commit `89f60bbd554afdaa36f8cdf3416aa5ae20dc85b0`, com **53 testes aprovados e 2 avisos**. Essa execução é uma linha de base anterior às últimas alterações.

Depois dessa referência foram adicionados ou modificados: restauração assistida, regras de filiação pré-reforma, triagem de facultativo concomitante, agregação mensal de salários, verificação de teto e bloqueios de RMI, geração/importação de pacote oficial de bases. **Não há confirmação recuperada nesta revisão de que todos esses novos testes tenham sido executados e aprovados.** O status combinado dos commits mais recentes não retornou resultados de CI pela integração consultada.

Nenhum instalador Windows/macOS foi confirmado como gerado e testado nesta revisão. O script e os workflows de empacotamento existem, mas precisam de execução concluída, instalação limpa e testes de desinstalação/atualização.

## Ainda não homologado ou incompleto

- RMI e correção monetária histórica completa por competência.
- Fator previdenciário ligado à tábua oficial integral e aos parâmetros legais por DER.
- Direito adquirido completo, 85/95 histórico e transições com todos os requisitos e exceções.
- Professor, aposentadoria especial, PcD, rural/híbrida e incapacidade como módulos completos de cálculo; a ADI 6.309 e os embargos pendentes exigem acompanhamento específico para o regime especial.
- Complementação/agrupamento abaixo do mínimo com atualização, juros/multa e validação legal; descarte com revalidação; DIB e atrasados. A soma mensal de remunerações concomitantes para carência/média está implementada de forma preliminar, ainda sem homologação do cálculo integral.
- Importação e conferência da tábua integral de mortalidade do IBGE.
- Fatores oficiais completos de atualização dos salários de contribuição por DER, com conferência de método e arredondamento. O pacote de bases atual oferece INPC, salário mínimo e teto, mas não resolve esses fatores.
- Validação do leitor em vários leiautes reais de CNIS e eventual OCR.
- Teste da restauração com volumes grandes, arquivos reais anonimizados e interrupções controladas.
- Teste visual/funcional do app, instalação, atualização e desinstalação em Windows limpo.
- Geração e teste de pacote macOS em equipamento compatível.
- Assinatura digital Windows e assinatura/notarização macOS.

## Critérios de liberação

Nenhuma RMI, DIB, retroativo ou modalidade não homologada pode ser apresentada como cálculo definitivo. A aplicação deve exibir fonte, vigência, versão, cobertura da base e incertezas. O INSS continua responsável pela análise e concessão oficiais.

O instalador só deve ser publicado após: testes atuais aprovados, instalação e atualização testadas em Windows limpo, desinstalação com preservação de dados confirmada, exclusão de dados com dupla confirmação testada e pacote macOS validado em máquina compatível.
