# Status geral do projeto — 0.5.0-dev

Atualizado em 01/12/2026. Este documento distingue código existente, validação automatizada e homologação jurídica/operacional.

## Implementado no código

- Banco SQLite local, migrações aditivas e cadastro de clientes.
- Leitura de PDF CNIS pesquisável, preservação do original e SHA-256.
- Extração de vínculos e competências com situação pendente de revisão.
- Interface desktop para clientes, vínculos, competências, documentos, fontes e prévia de planejamento.
- Seleção conservadora de vínculos C e remunerações revisadas.
- Regras urbanas gerais preliminares e parâmetros anuais de transição com fontes cadastradas.
- Catálogo normativo e jurisprudencial versionado, com situação de homologação; atualização da regra especial permanente conforme ADI 6.309 (idade mínima declarada inconstitucional, embargos pendentes).
- Importador CSV controlado de INPC, salário mínimo, teto RGPS e tábua de mortalidade.
- Triagem de possíveis intercalamentos de benefícios por incapacidade.
- Relatório PDF preliminar.
- Backup completo, validador e restauração assistida com cópia de segurança e rollback.
- Workflow Python no GitHub Actions (53 testes aprovados na execução identificada acima).
- Script de build Windows com PyInstaller e Inno Setup; configuração do instalador com registro de desinstalação, atalhos e preservação de dados por padrão.
- Workflows de empacotamento Windows e macOS, executados em alterações relevantes da branch principal ou manualmente.

## Validação conhecida

Na execução GitHub Actions do commit 89f60bbd554afdaa36f8cdf3416aa5ae20dc85b0, o pipeline Python 3.12 concluiu com **53 testes aprovados e 2 avisos**. Depois desse commit foram alterados apenas scripts/workflows e documentação de build; os próximos builds de Windows/macOS estão sendo executados separadamente.

O build Windows já ultrapassou instalação de dependências e testes em uma execução anterior e entrou no empacotamento PyInstaller. O workflow atualizado passou a usar um script de build repetível que também verifica o EXE final. Ainda não há confirmação final de compilação/instalador nesta revisão.

## Ainda não homologado ou incompleto

- RMI e correção monetária histórica completa por competência.
- Fator previdenciário ligado à tábua oficial integral e aos parâmetros legais por DER.
- Direito adquirido completo, 85/95 histórico e transições com todos os requisitos e exceções.
- Professor, aposentadoria especial, PcD, rural/híbrida e incapacidade como módulos completos de cálculo; a ADI 6.309 e os embargos pendentes exigem acompanhamento específico para o regime especial.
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
