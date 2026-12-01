# Guia de bases oficiais — INPC, salário mínimo e teto RGPS

Atualizado em 01/12/2026. Este guia registra origens oficiais e critérios de conferência. Não contém valores preenchidos por estimativa.

## 1. INPC mensal

Fonte: IBGE — Série Histórica do INPC.

- Diretório oficial: https://ftp.ibge.gov.br/Precos_Indices_de_Precos_ao_Consumidor/INPC/Serie_Historica/
- Arquivo listado: `inpc_SerieHist.zip`
- Última modificação indicada no diretório em 12/11/2026.
- A série do IBGE começa em abril de 1979 para o INPC; a tabela SIDRA 1736 identifica a série de número-índice e variação mensal.
- SIDRA tabela 1736: https://sidra.ibge.gov.br/tabela/1736
- API SIDRA para número-índice (variável 2289): https://apisidra.ibge.gov.br/values/t/1736/n1/all/v/2289/p/all

O importador do aplicativo recebe CSV normalizado com as colunas:

```csv
competencia;numero_indice;variacao_mensal
1979-04;...;...
```

Use o número-índice da série geral do INPC e a variação mensal correspondente. Não misture índices com base distinta sem conversão documentada. A série precisa ser contínua no intervalo declarado e deve registrar o SHA-256 do arquivo de origem.

## 2. Salário mínimo e teto previdenciário

Fontes oficiais de consulta:

- Tabela de contribuição mensal do INSS (valores atuais, faixas e remissão às tabelas anteriores): https://www.gov.br/inss/pt-br/direitos-e-deveres/inscricao-e-contribuicao/tabela-de-contribuicao-mensal
- Arquivos do Ministério da Previdência: https://www.gov.br/previdencia/pt-br/assuntos/previdencia-social/arquivos
- Legislação relacionada do MPS, que reúne também referências de atualização das remunerações de contribuição: https://www.gov.br/previdencia/pt-br/assuntos/rpps/legislacao-dos-rpps/legislacao-relacionada-aos-rpps

Para o salário mínimo, use a data de início exata de cada valor e a norma que o instituiu. Para o teto RGPS, use a competência de início de vigência do limite máximo do salário de contribuição e a portaria/ato aplicável. Mudanças no meio do ano não podem ser convertidas em um valor anual sem a data correta.

CSV esperado:

```csv
competencia;valor_reais;fundamento_legal
AAAA-MM;valor;ato normativo
```

O aplicativo armazena valores em centavos e exige uma linha por competência mensal no período declarado. Para alterações no meio do mês/competência, a linha deve seguir o critério temporal validado para aquele dado; não duplique nem prorrogue valores por presunção.

## 3. Índices oficiais de atualização do salário-de-benefício

Fonte primária do Ministério da Previdência Social:

- Página oficial: https://www.gov.br/previdencia/pt-br/assuntos/previdencia-social/legislacao/indice-de-atualizacao-das-contribuicoes-para-calculo-do-salario-de-beneficio
- Fundamentação apresentada pelo MPS: art. 33 do Decreto 3.048/1999.
- Página atualizada em 16/11/2026.
- A página lista arquivos mensais por ano; para 2026, a consulta atual apresenta janeiro a novembro. Para outras DER, deve-se escolher a tabela do mês de referência correspondente.

Os arquivos oficiais são publicados em XLSX. O importador do aplicativo nesta versão recebe CSV normalizado. Para cada arquivo mensal:
1. Preserve o XLSX oficial sem alterações, com data e checksum próprios.
2. Converta a coluna de competência e o fator de atualização para CSV, mantendo a precisão decimal de origem.
3. Não arredonde os fatores para duas casas; preserve as casas publicadas.
4. Importe como `FATOR_CORRECAO_SALARIOS`, usando o mês do arquivo como `data_referencia`.
5. Verifique se a série cobre todas as competências usadas no PBC.

Modelo:

```csv
competencia;fator_correcao
1994-07;fator oficial completo
1994-08;fator oficial completo
```

O aplicativo registra fator por competência de salário e por mês da tabela, permitindo que a prévia consulte a DER correspondente e liste as competências sem fator. A consulta da tabela oficial não implica que os valores tenham sido importados: **até esta atualização não foi carregada série histórica completa de fatores no banco do projeto**.

## 3. Atualização das remunerações e fatores de correção

Os índices de correção monetária usados na média dos salários de contribuição não devem ser confundidos com o número-índice do INPC isoladamente. É necessário apurar o fator aplicável a cada competência, com metodologia, mês de referência, ato que divulga a tabela e regra de arredondamento da competência/DER.

O aplicativo agora possui um conjunto separado para importar fatores oficiais de atualização por competência e mês de referência. Isso é diferente da série de número-índice do INPC: use a tabela oficial de atualização dos salários de contribuição divulgada para a DER/referência correspondente, observando metodologia, arredondamento e eventuais retificações.

### CSV de fatores de correção por competência e referência

```csv
competencia;fator_correcao
1994-07;fator oficial publicado
1994-08;fator oficial publicado
```

Na janela **Importar tabela oficial CSV**, escolha `FATOR_CORRECAO_SALARIOS` e preencha:
- período inicial e final em `AAAA-MM`;
- mês de referência da tabela (normalmente a competência da DER), também em `AAAA-MM`;
- órgão, título da publicação, URL oficial, versão e data de publicação.

O importador exige uma linha por competência contínua no período declarado, registra checksum SHA-256 e mantém os fatores separados por competência e mês de referência. Uma revisão para o mesmo mês de referência não substitui registros existentes sem confirmação expressa.

A prévia do cliente procura os fatores pela competência salarial e pelo mês da DER cadastrada. Ela informa as competências sem fator. **Os fatores oficiais ainda não foram importados para o banco de produção do projeto.** A RMI continua bloqueada: além desses fatores, ainda é necessário assegurar os tetos por competência, ajustes após 11/2019, regras de cálculo e homologação jurídica.

## 4. Processo de importação

1. Obtenha o arquivo diretamente do domínio oficial e guarde o original.
2. Confira o nome da série, variável, período, base, data de atualização e eventuais retificações.
3. Converta/normalize para o CSV indicado, sem preencher lacunas.
4. Na tela Bases e regras, selecione **Importar tabela oficial CSV**.
5. Informe fonte, órgão, publicação, versão e período. O sistema calcula SHA-256 e valida cobertura.
6. Não substitua competências já existentes sem conferir a nova publicação e confirmar a substituição.
7. Consulte o conjunto importado, a cobertura e a fonte antes de habilitar qualquer cálculo.

## 5. Limites importantes

- A indicação `COMPLETO_NO_PERIODO_DECLARADO` significa apenas cobertura contínua do período declarado.
- Uma série 1979–2026 não basta, por si só, para produzir fatores previdenciários válidos; é necessário validar o método legal e a data de atualização.
- O arquivo histórico de INPC encontrado no FTP do IBGE ainda não foi importado para o banco do projeto. A tentativa de transferência binária neste ambiente não foi concluída.
- Não há, nesta versão, um conjunto histórico integral de salário mínimo e teto RGPS importado e homologado.
- O aplicativo não libera RMI só porque uma tabela foi carregada. A liberação depende de testes de cálculo e homologação jurídica.
