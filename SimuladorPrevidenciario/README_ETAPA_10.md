# Etapa 10 — Salários concomitantes, carência e bloqueios de RMI

## Implementado no código

- A carência soma as remunerações válidas e revisadas da mesma competência antes de comparar com o salário mínimo.
- A competência é contada uma única vez, mesmo com vários vínculos/remunerações no mesmo mês.
- Competências pós-10/2019 sem salário mínimo cadastrado ou com total inferior ao mínimo ficam fora da carência conservadora.
- A média soma os salários concomitantes por competência e conta cada mês uma única vez.
- A média aplica o teto informado para cada competência.
- A média considera o PBC a partir de 07/1994.
- A média de 80% para direito adquirido pré-reforma foi limitada, na função, às competências até 10/2019.
- A análise consulta a tabela local de teto RGPS por competência.
- A média/RMI fica bloqueada quando falta fator de correção, teto histórico, salário mínimo ou ajuste devido em qualquer competência que compõe a base.
- O motor não exibe RMI em regra para a qual os requisitos de elegibilidade não foram preenchidos.

## Testes adicionados

- Soma de salários concomitantes para carência.
- Contagem única da competência.
- Aplicação do teto por competência na média.
- Exclusão de competências anteriores a 07/1994 do PBC.
- Bloqueio quando fatores de correção divergem dentro de competência concomitante.
- Bloqueio da RMI quando falta teto histórico.
- Bloqueio da RMI quando a soma mensal permanece abaixo do mínimo.
- Bloqueio da RMI para regra sem elegibilidade.

## Limitações remanescentes

- As séries históricas completas de INPC, teto RGPS e salário mínimo ainda não estão integralmente disponíveis no banco inicial.
- Complementação, agrupamento e utilização de contribuições abaixo do mínimo exigem módulo próprio e regras por categoria/competência; não são presumidos por esta etapa.
- A média de 80% é uma base técnica preliminar, ainda sujeita a validação jurídica e documental do direito adquirido e do período básico de cálculo.
- A RMI continua indisponível enquanto houver lacunas de bases ou regras não homologadas.
- Os testes adicionados nesta etapa ainda precisam de execução automatizada atual; não se declara aprovação sem evidência do GitHub Actions.

## Segurança de cálculo

Não presumir complementação, não usar competência abaixo do mínimo como regularizada, não superar o teto do RGPS e não liberar RMI com índice ou teto ausente. A aplicação deve explicar qual competência bloqueou o cálculo.
