# Etapa — Pacote oficial de atualização de bases

## Fontes e conjuntos incluídos

- INPC número-índice e variação mensal: IBGE/SIDRA, tabela 1736, variáveis 2289 e 44, base dezembro de 1993 = 100.
- Salário mínimo mensal: Banco Central do Brasil, SGS 1619.
- Teto RGPS 1994–2017: AEPS 2017, Suplemento Histórico, tabela 1.1, coluna Limite Máximo do Salário-de-Contribuição.
- Teto RGPS 2018–2025: AEPS 2025.
- Teto RGPS 2026: Portaria Interministerial MPS/MF nº 13/2026.

Cada conjunto tem nome, versão, URL oficial, cobertura, contagem de registros e SHA-256 no manifesto. O ZIP não inclui banco de clientes, CNIS ou dados pessoais.

## Geração

O módulo `bases_oficiais.py` consulta as séries públicas e monta os CSVs. O script `scripts/gerar_pacote_bases.py` gera o pacote ZIP. O workflow `.github/workflows/series-oficiais.yml` está preparado para gerar o pacote por agenda, execução manual ou alteração dos arquivos fonte após integração à branch principal.

O INPC, salário mínimo e teto conservam suas próprias datas finais. O último mês publicado do INPC pode ser anterior ao último mês do salário mínimo.

## Aplicação no programa

Na tela Bases e regras, o botão "Atualizar séries oficiais (ZIP)":
1. valida estrutura do ZIP, limite de tamanho, caminhos, manifesto e fontes HTTPS oficiais;
2. confere SHA-256 de todos os CSVs;
3. apresenta cobertura e quantidade de registros ao usuário;
4. cria banco temporário e importa os conjuntos nessa cópia;
5. verifica integridade do SQLite;
6. cria backup local do banco e documentos CNIS atuais;
7. substitui o banco somente após a validação, com tentativa de rollback em caso de falha.

A importação é idempotente para pacote com mesma versão e checksum. Uma mesma versão com checksum diferente é recusada.

## Limites relevantes

- A cobertura é completa somente dentro do período de cada CSV, não em sentido histórico global.
- O teto histórico contém valores mensais de faixas oficiais; cada faixa tem sua fonte própria.
- O pacote ainda não inclui a tábua integral de mortalidade do IBGE.
- A tabela INPC não substitui os fatores oficiais mensais de atualização dos salários de contribuição usados em cálculos previdenciários por DER.
- A importação do pacote não libera RMI, fator previdenciário ou cálculo final.
- As séries e os cálculos ainda precisam de conferência amostral contra os documentos originais e homologação.

## Testes adicionados

- Conversão da resposta SIDRA para competência/valor.
- Rejeição de competências duplicadas e lacunas mensais.
- Conversão do salário mínimo BCB para centavos.
- Continuidade e conferência de pontos de controle da série de teto.
- Validação de manifesto, domínio oficial, conteúdo ZIP e hashes.
- Importação do pacote em banco temporário, backup anterior e idempotência.
- Garantia de que pacote inválido não altere o banco local.

A execução atual do GitHub Actions deve ser consultada antes de considerar os testes aprovados.
