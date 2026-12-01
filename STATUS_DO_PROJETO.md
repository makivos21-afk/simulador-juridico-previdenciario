# Status geral do projeto — 0.5.0-dev

Atualizado em 01/12/2026. Este documento separa funcionalidades implementadas de itens ainda pendentes de homologação.

## Implementado no código

- Estrutura SQLite local e migrações aditivas.
- Cadastro e gestão de clientes.
- Leitura de PDF CNIS pesquisável, preservação do PDF original, hash e extração estruturada.
- Importação de vínculos/competências em estado pendente de revisão; não entram automaticamente no cálculo.
- Edição de categorias, datas, indicadores, C/E, salários e campos de benefício.
- Prévia limitada de idade, tempo, carência e regras urbanas gerais.
- Relatório PDF preliminar.
- Backup completo, validação e restauração assistida com backup de segurança.
- Importador CSV versionado de INPC, salário mínimo, teto RGPS e tábua de mortalidade.
- Catálogo normativo e jurisprudencial com vigência, versão, força jurídica e estado de homologação.
- Triagem de possíveis intercalamentos de benefícios por incapacidade; sem reconhecimento automático.
- Pipeline de testes Python no GitHub Actions.

## Verificação automatizada

O pipeline Python passou em execução recente com 51 testes aprovados, antes dos dois testes adicionais da migração de espécie do benefício e das atualizações mais recentes do importador/restauração. A execução mais atual deve ser consultada em GitHub Actions para confirmar a contagem e o resultado final.

A aprovação em Ubuntu/Python 3.12 não substitui teste de interface, restauração, leitor CNIS e instalador em Windows/macOS.

## Ainda não homologado

- RMI e correção monetária histórica completa.
- Fator previdenciário com tábua oficial completa e parâmetros por DER.
- Cálculos completos de direito adquirido, regras 85/95 históricas e todas as transições.
- Professor, especial, PcD, rural/híbrida e incapacidade como módulos de cálculo integrados.
- Complementação/agrupamento abaixo do mínimo, descarte revalidando carência e coeficiente, DIB e atrasados.
- Base histórica completa de INPC, tetos e salário mínimo; o importador está pronto, mas os conjuntos oficiais precisam ser importados e conferidos.
- Homologação de cada regra jurídica e do direito intertemporal.
- Teste visual/funcional em Windows e macOS, criação e instalação do EXE/DMG, assinatura e notarização macOS.
- Teste de restauração com CNIS real anonimizado, volumes grandes, queda de energia e diferentes sistemas de arquivos.
- Assistente final de instalação e desinstalação testado em máquinas limpas.

## Regra de liberação

Nenhuma RMI, DIB, retroativo ou modalidade ainda não homologada pode aparecer como cálculo definitivo. O aplicativo deve exibir alertas, fonte, vigência, versão e limitações. O INSS é responsável pela análise e concessão oficiais.
