# Etapa 11 — Séries mensais de teto RGPS e salário mínimo

## Base incorporada à inicialização local

O banco passa a gerar registros mensais, com valor em centavos, fonte e fundamento legal, por evento de vigência:

- Teto RGPS: 07/1994 a 12/2026 — 390 competências.
- Salário mínimo: 11/2019 a 12/2026 — 86 competências.

Os meses de alteração no meio do ano são preservados. Exemplos:
- Teto: maio de 1995, maio de 1996, junho de 1997, dezembro de 1998, fevereiro e maio de 2004, abril/agosto de 2006, março de 2008 e março de 2011.
- Mínimo: janeiro/fevereiro de 2020 e abril/maio de 2023.

A inicialização mantém as amostras anteriores marcadas como substituídas, não apaga o histórico e atualiza os registros de forma idempotente.

## Fontes

- AEPS 2017, Suplemento Histórico, tabela 1.1, para tetos até 2017.
- Tabela histórica de contribuição do INSS para tetos de 2018 a 2021.
- Portarias interministeriais para 2022 a 2026.
- Decretos e leis/MPs federais de fixação do salário mínimo para 2019 a 2026.

## Testes

A suíte de teste verifica:
- contagem das competências mensais;
- valores nos meses de mudança de vigência;
- fontes registradas;
- idempotência da inicialização;
- substituição das amostras antigas;
- rejeição de vigências duplicadas e intervalos sem valor inicial.

## Limitações

A série não cobre tetos anteriores a julho de 1994. A série de salário mínimo foi disponibilizada desde novembro de 2019, suficiente para as verificações pós-reforma atualmente usadas pelo motor, mas não para estudos de salário mínimo de períodos anteriores. O INPC e, principalmente, os fatores mensais oficiais de atualização do salário-de-benefício ainda precisam ser importados para liberar média corrigida/RMI.
