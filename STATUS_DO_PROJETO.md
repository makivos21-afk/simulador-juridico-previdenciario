# Status geral do projeto — 0.5.0-dev

Atualizado em 01/12/2026. Este documento distingue código existente, validação automatizada e homologação jurídica/operacional.

## Implementado no código

- Banco SQLite local, migrações aditivas e cadastro de clientes.
- Leitura de PDF CNIS pesquisável, preservação do original e SHA-256.
- Extração de vínculos e competências com situação pendente de revisão.
- Interface desktop para clientes, vínculos, competências, documentos, fontes e prévia de planejamento.
- Seleção conservadora de vínculos C e remunerações revisadas.
- Regras urbanas gerais preliminares e parâmetros anuais de transição com fontes cadastradas.
- Catálogo normativo e jurisprudencial versionado, com situação de homologação.
- Importador CSV controlado de INPC, salário mínimo, teto RGPS e tábua de mortalidade.
- Triagem de possíveis intercalamentos de benefícios por incapacidade.
- Relatório PDF preliminar.
- Backup completo, validador e restauração assistida com cópia de segurança e rollback.
- Workflow Python no GitHub Actions.
- Script de build Windows com PyInstaller e Inno Setup; configuração do instalador com registro de desinstalação, atalhos e preservação de dados por padrão.
- Workflow de empacotamento Windows e macOS por tag ou execução manual.

## Validação conhecida

O status anterior do projeto registrou 51 testes automatizados aprovados em uma execução. Depois dessa referência, houve mudanças no importador, restauração, interface e testes; a nova contagem ainda precisa ser confirmada em execução atual do GitHub Actions.

A ferramenta de consulta disponível nesta revisão não retornou um status de execução atual para os últimos commits. Portanto, não declaro os testes novos como aprovados nem afirmo que os instaladores foram compilados.

## Ainda não homologado ou incompleto

- RMI e correção monetária histórica completa por competência.
- Fator previdenciário ligado à tábua oficial integral e aos parâmetros legais por DER.
- Direito adquirido completo, 85/95 histórico e transições com todos os requisitos e exceções.
- Professor, aposentadoria especial, PcD, rural/híbrida e incapacidade como módulos completos de cálculo.
- Complementação/agrupamento abaixo do mínimo, descarte com revalidação, concomitâncias salariais, DIB e atrasados.
- Importação integral e conferência das séries históricas oficiais.
- Validação do leitor em vários leiautes reais de CNIS e eventual OCR.
- Teste da restauração com volumes grandes, arquivos reais anonimizados e interrupções controladas.
- Teste visual/funcional do app, instalação, atualização e desinstalação em Windows limpo.
- Geração e teste de pacote macOS em equipamento compatível.
- Assinatura digital Windows e assinatura/notarização macOS.

## Critérios de liberação

Nenhuma RMI, DIB, retroativo ou modalidade não homologada pode ser apresentada como cálculo definitivo. A aplicação deve exibir fonte, vigência, versão, cobertura da base e incertezas. O INSS continua responsável pela análise e concessão oficiais.

O instalador só deve ser publicado após: testes atuais aprovados, instalação e atualização testadas em Windows limpo, desinstalação com preservação de dados confirmada, exclusão de dados com dupla confirmação testada e pacote macOS validado em máquina compatível.
