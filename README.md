# Simulador Jurídico Previdenciário

Aplicativo desktop local para organizar CNIS e apoiar a análise previdenciária do RGPS.

> **Versão de desenvolvimento:** 0.5.0-dev. Ferramenta de apoio e triagem; não substitui análise jurídica, decisão do INSS ou cálculo oficial. A RMI permanece bloqueada enquanto as séries históricas e os módulos jurídicos necessários não estiverem completos e homologados.

## Funcionalidades existentes

- Cadastro local de clientes, vínculos, remunerações e documentos.
- Leitura de CNIS em PDF pesquisável, digitalizado e misto, com OCR local em português (RapidOCR/ONNX Runtime), sem envio dos documentos a serviços externos.
- Registro de páginas em que o OCR foi solicitado, concluído ou falhou. Linhas com confiança técnica abaixo de 90% são guardadas para auditoria e não alimentam a extração estruturada; itens extraídos por OCR têm confiança máxima MÉDIA e continuam pendentes de revisão.
- Preservação do PDF original, hash SHA-256 e dados de origem da extração.
- Revisão manual de vínculos, competências, salários, alíquotas, categorias, planos contributivos e indicadores.
- Preservação de competências quando o salário não está legível, sem inventar valores nem liberar esses dados para cálculo.
- Prévia conservadora de idade, tempo, carência e regras urbanas gerais, com alertas e bloqueios para dados incompletos.
- Catálogo normativo/jurisprudencial versionado e importação controlada de bases oficiais.
- Séries mensais locais de teto RGPS e salário mínimo, com fontes e vigências registradas.
- Importador de pacotes de INPC, salário mínimo e teto com validação de cobertura, manifesto e SHA-256, além de backup antes da substituição.
- Importador de fatores oficiais MPS (art. 33 do Decreto 3.048/1999) por mês de referência, com validação de continuidade e bloqueio de lacunas.
- Cadastro separado de DER, DIB e marco temporal do PBC, com alertas para hipóteses que exigem análise própria.
- Relatório PDF preliminar.
- Histórico de versões de planejamento, com fotografia dos resultados, versão do motor e alertas. É possível excluir uma versão individual sem apagar o cliente, os documentos ou as demais versões.
- Backup completo e restauração assistida com verificação e cópia de segurança.
- Triagem de benefícios por incapacidade e de possíveis períodos intercalados, ainda sujeita à conferência documental.

## Privacidade

Os dados de clientes e documentos são armazenados localmente, fora do diretório do programa. Não publique CNIS reais, CPF, dados pessoais, banco SQLite, backups ou documentos do escritório neste repositório. Os testes usam dados sintéticos.

## Testes automatizados

O commit principal `371835e62645ac228d722a1f93dc7fd4d6f5adc7` passou pela suíte Python 3.12 no GitHub Actions: **153 testes aprovados e 2 avisos** (execução [46770532135](https://github.com/makivos21-afk/simulador-juridico-previdenciario/actions/runs/46770532135)). A validação automatizada não substitui testes com CNIS reais anonimizados, conferência dos PDFs originais ou homologação jurídica e matemática.

## Instalador Windows

O build usa PyInstaller e Inno Setup. O instalador registra a desinstalação no Windows, cria atalhos no Menu Iniciar e na Área de Trabalho e preserva o banco e os documentos por padrão. A exclusão de dados na desinstalação requer duas confirmações explícitas.

O workflow também inclui um smoke test PowerShell em runner descartável: instala o programa em diretório temporário, verifica o registro de desinstalação e os atalhos, cria um arquivo-sentinela fictício e verifica que a desinstalação padrão remova o programa sem apagar a pasta de dados. A primeira tentativa foi cancelada quando uma nova versão entrou na fila. A execução atual é [46770532164](https://github.com/makivos21-afk/simulador-juridico-previdenciario/actions/runs/46770532164); até sua conclusão, o smoke test não deve ser considerado aprovado.

**Compilação Windows 0.5.0-dev:** o job Windows da execução [46757744844](https://github.com/makivos21-afk/simulador-juridico-previdenciario/actions/runs/46757744844) terminou com sucesso e publicou o artefato `instalador-windows`. O ZIP tem 167.994.332 bytes e SHA-256 `696b4542426466e71174050d6b5b31c93ce35653ac06dab4b2855680e5b5aa0a`. A compilação foi verificada, mas ainda faltam instalação, atualização e desinstalação validadas em Windows limpo.

O job macOS dessa execução foi cancelado antes de iniciar as etapas de compilação; portanto, não há DMG validado. O workflow foi ajustado para executar o job macOS em tags de versão ou por acionamento manual, sem bloquear a geração cotidiana do artefato Windows.

## Limitações que bloqueiam uso como cálculo definitivo

- RMI, fator previdenciário, descarte, DIB e atrasados ainda não foram homologados.
- Correção monetária histórica e fatores oficiais MPS precisam estar completos para cada período e mês de referência aplicável.
- Direito adquirido, regras históricas 85/95 e transições ainda exigem validação integral.
- Professor, aposentadoria especial, PcD, rural/híbrida e benefícios por incapacidade ainda não estão integrados como módulos completos de cálculo.
- O OCR foi exercitado com documentos sintéticos; ainda precisa de homologação com CNIS anonimizados de diferentes leiautes e qualidades de digitalização.
- Faltam testes visuais/funcionais da instalação e desinstalação em Windows limpo, pacote macOS em equipamento compatível e assinatura digital/notarização.

## Documentação

Consulte [STATUS_DO_PROJETO.md](STATUS_DO_PROJETO.md) para o quadro de implementação, validação e pendências. Consulte [SimuladorPrevidenciario/README.md](SimuladorPrevidenciario/README.md) para instruções de desenvolvimento e [GUIA_DE_BASES_OFICIAIS.md](GUIA_DE_BASES_OFICIAIS.md) para fontes e formatos de atualização das bases.
