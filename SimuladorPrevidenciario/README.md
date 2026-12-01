# Simulador Jurídico Previdenciário — versão de desenvolvimento 0.4.0

Aplicativo desktop local para organização de CNIS e triagem de requisitos previdenciários do RGPS. O sistema é uma ferramenta de apoio e simulação: não reconhece vínculos perante o INSS, não concede benefícios e não substitui análise jurídica ou cálculo oficial.

## Conteúdo implementado até aqui

- Banco SQLite local, com cadastro de clientes, vínculos, remunerações, documentos, bases de referência e histórico de alterações.
- Leitor de CNIS em PDF pesquisável, com preservação de texto bruto e indicadores; PDFs só imagem são sinalizados (não há OCR nesta versão).
- Cópia do PDF CNIS original para a pasta de dados local do aplicativo, organizada por cliente e validada por SHA-256.
- Importação inicialmente pendente de conferência; CPF divergente e arquivos duplicados são bloqueados.
- Interface desktop com telas de visão geral, clientes, vínculos, competências/salários, documentos, bases/regras e planejamento.
- Auditoria das alterações feitas na interface e marcação C/E nos vínculos e competências.
- Prévia conservadora: só usa vínculos marcados C e REVISADOS; salários precisam estar REVISADOS e não descartados.
- Regras urbanas gerais preliminares e cronograma anual parametrizado 2026–2033 para pontos e idade progressiva, com fonte normativa e fonte oficial cadastradas.
- Relatório PDF preliminar exportável por cliente, com resumo, regras, vínculos revisados, alertas, limitações e fontes.
- Backup completo ZIP com cópia consistente do banco, PDFs localizados e manifesto com IDs/caminhos/hashes.

## Local dos dados

O banco e os documentos são mantidos fora da pasta de instalação:

- Windows: `%LOCALAPPDATA%\\SimuladorPrevidenciario\\`
- macOS: `~/Library/Application Support/SimuladorPrevidenciario/`
- Linux: `~/.local/share/SimuladorPrevidenciario/`

O CNIS original copiado pelo aplicativo fica em `documentos/cliente_<id>/`. A remoção futura do programa deverá preservar esta pasta por padrão; apagar os dados deverá ser uma escolha explícita do usuário.

## Limitações que bloqueiam cálculo previdenciário definitivo

- As séries INPC, salário mínimo, teto RGPS e tábua de mortalidade ainda não são historicamente completas.
- Não há correção monetária completa por competência; por isso, a RMI permanece indisponível.
- O fator previdenciário não está integrado a uma tábua IBGE integral e aos parâmetros históricos completos.
- Descarte de salários, direito adquirido, complementação/agrupamento abaixo do mínimo, concomitâncias em salários, DIB e atrasados precisam de validação e implementação adicional.
- Regras de professor, especial, PcD, rural/híbrida e benefícios por incapacidade ainda não estão implementadas na prévia.
- A leitura CNIS precisa de validação contra extratos reais de diferentes leiautes; não há OCR.
- O backup completo cria o ZIP e manifesto; o assistente automático de restauração/revinculação de caminhos ainda será desenvolvido.

## Qualidade nesta etapa

- Compilação dos módulos Python concluída.
- 21 testes automatizados aprovados.
- Teste de navegação das sete telas sob ambiente gráfico virtual concluído.
- Relatório PDF gerado, renderizado e inspecionado em duas páginas.
- Ainda não houve teste de instalação em Windows ou macOS, validação com CNIS real do usuário ou empacotamento final. Esta pasta contém código-fonte de desenvolvimento, não um instalador.

## Componentes

- `app.py` — interface desktop
- `database.py` — persistência SQLite e backup
- `leitor_cnis.py` — extração/importação do CNIS
- `motor_calculo.py` — motor preliminar de regras e cálculos
- `integracao_calculos.py` — seleção dos dados revisados e prévia
- `gerador_pdf.py` — relatório preliminar PDF
- `testes/` — testes automatizados

O instalador final só deverá ser produzido após completar as regras, abastecer e validar as séries históricas, implementar a restauração de backup, validar CNIS em amostras reais e realizar testes específicos nos sistemas operacionais de destino.
