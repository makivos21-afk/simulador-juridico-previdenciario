# Etapa 6 — Importador de séries oficiais

## Entregue

- Importação CSV de INPC mensal, salário mínimo, teto RGPS e tábua de mortalidade.
- Registro da fonte (órgão, título, URL HTTPS, data de publicação), conjunto, versão, vigência e SHA-256 do CSV.
- Validação de competências mensais sem lacunas no intervalo declarado.
- Validação de tábua com idades contínuas desde zero e as mesmas idades para os dois sexos.
- Valores monetários armazenados em centavos, sem conversão intermediária para float.
- Transação única: erro de validação ou conflito desfaz a importação.
- Não substitui competências existentes sem confirmação expressa na interface.
- A interface Bases e regras contém o botão **Importar tabela oficial CSV**.

## Formato dos arquivos

INPC:
```csv
competencia;numero_indice;variacao_mensal
AAAA-MM;numero-índice;variacao-percentual
```

Salário mínimo e teto RGPS:
```csv
competencia;valor_reais;fundamento_legal
AAAA-MM;valor em reais;norma
```
Também é aceito `valor_centavos` em vez de `valor_reais`.

Tábua de mortalidade:
```csv
ano_tabu;sexo;idade;expectativa_vida;prob_morte_por_mil;sobreviventes
AAAA;M;0;expectativa;;
AAAA;F;0;expectativa;;
```
A tábua precisa conter idades sem lacunas a partir de zero e uma linha por sexo/idade. Colunas de probabilidade e sobreviventes são opcionais.

## Cuidados

O campo `completo` significa apenas que o intervalo declarado foi importado sem lacunas. Um conjunto 2024–2025 pode ser completo dentro desse intervalo e continuar insuficiente para cálculo de RMI que exige histórico desde 07/1994.

A fonte é limitada a HTTPS em domínio `.gov.br`. A pessoa que importa deve conferir a publicação original, sua versão, retificações e vigência. O sistema registra a procedência declarada; não autentica automaticamente o conteúdo do CSV contra o site de origem.

A importação não atualiza automaticamente o motor de cálculo nem libera RMI. A cobertura total necessária deve ser examinada por modalidade e data de cálculo antes de qualquer liberação.
