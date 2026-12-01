# Etapa 12 — Integridade da importação de fatores mensais MPS

## Objetivo

Evitar que a aplicação cadastre fatores oficiais de um mês diferente da DIB solicitada ou aceite uma planilha que contenha apenas parte da série histórica.

## Validações aplicadas

- A URL deve ser HTTPS e pertencer ao domínio oficial gov.br.
- O nome do arquivo deve seguir o padrão publicado pelo Ministério da Previdência Social: `fatores_de_atualizacao_MM_AAAA_art_33.xlsx`.
- O mês e o ano identificados no nome do arquivo devem coincidir com o mês de referência selecionado.
- A planilha deve conter fatores desde 07/1994, início do PBC geral considerado pelo módulo.
- A última competência da série deve ser exatamente o mês imediatamente anterior à referência da planilha.
- Todas as competências entre 07/1994 e esse mês final devem estar presentes, sem lacunas.
- O arquivo é validado como XLSX, limitado a 25 MB, e seu SHA-256 fica vinculado à fonte e ao conjunto de referência.
- A substituição de uma referência já cadastrada continua exigindo confirmação explícita e backup local.

## Por que o último mês é conferido

Uma planilha pode apresentar meses consecutivos e ainda assim estar incompleta para a DIB selecionada. Por exemplo, a tabela de referência 11/2026 precisa alcançar 10/2026. Uma série que termine em 09/2026 não deve ser aceita como completa para novembro.

## Testes automatizados

Foram incluídos testes que:

1. importam a série sintética completa de 07/1994 a 10/2026 (388 competências);
2. rejeitam uma série contínua que termina antes de 10/2026;
3. rejeitam o arquivo de 10/2026 quando a referência solicitada é 11/2026;
4. preservam a rejeição de lacunas internas e o bloqueio de substituição sem confirmação.

## Fonte normativa e operacional

- Ministério da Previdência Social — [Índice de atualização das contribuições para cálculo do salário-de-benefício](https://www.gov.br/previdencia/pt-br/assuntos/previdencia-social/legislacao/indice-de-atualizacao-das-contribuicoes-para-calculo-do-salario-de-beneficio).
- Decreto nº 3.048/1999, art. 33.

## Limite desta etapa

A importação de fatores oficiais não homologa o cálculo completo da RMI. Permanecem necessárias a conferência do PBC, os ajustes legalmente cabíveis, os tetos históricos, o coeficiente aplicável e a validação jurídica e matemática de cada regra. O aplicativo continua sendo ferramenta de simulação, e não cálculo oficial do INSS.
