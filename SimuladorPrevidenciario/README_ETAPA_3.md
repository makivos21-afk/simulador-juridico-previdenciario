# Etapa 3 — Motor de Cálculos Previdenciários (núcleo preliminar)

O arquivo `motor_calculo.py` implementa funções isoladas para tempo, concomitância, carência, salários, coeficiente EC 103, fator previdenciário, regras urbanas e descarte preliminar.

## Integração

- Datas: `AAAA-MM-DD`.
- Salários: centavos inteiros.
- Períodos: `Periodo(inicio, fim, categoria, especial_grau, contar)`.
- Salários: `Salario(competencia, valor_centavos, indice_correcao, descartar, valido)`.
- Segurado: `Segurado(nascimento, sexo, primeira_filiacao)`.

## Testes

Com o ambiente Python preparado, execute `python -m pytest -q testes`.

## Limites desta versão

Esta versão ainda não é apta a emitir parecer ou indicar RMI definitiva. A média exige fatores oficiais completos de correção monetária; o fator previdenciário exige tábua IBGE completa e fórmula/legalidade parametrizadas para a DER; atrasados exigem série de atualização e juros conforme o título/espécie/período. Regras de professor, especial pura, PcD, rural/híbrida, direito adquirido detalhado, carência com agrupamento/complementação e descarte juridicamente validado serão implementadas e testadas antes de habilitar cálculo profissional.

O motor nunca deve preencher dados ausentes com presunções. O usuário deve validar vínculos, salários, carência, indicadores e categorias antes da simulação.
