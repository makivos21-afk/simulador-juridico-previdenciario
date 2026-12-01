# Etapa — Fatores oficiais MPS por referência mensal

## Fonte primária

O Ministério da Previdência Social mantém a página "Índice de atualização das contribuições para cálculo do salário-de-benefício", com links para planilhas XLSX mensais publicadas com fundamento no art. 33 do Decreto nº 3.048/1999.

Página de consulta:
https://www.gov.br/previdencia/pt-br/assuntos/previdencia-social/legislacao/indice-de-atualizacao-das-contribuicoes-para-calculo-do-salario-de-beneficio

Padrão do arquivo mensal:
`fatores_de_atualizacao_MM_AAAA_art_33.xlsx`

## O que o módulo faz

- Consulta o catálogo oficial do MPS usando HTTPS.
- Localiza exatamente o mês de referência solicitado; não substitui uma planilha ausente por outra referência.
- Baixa o XLSX somente de domínio oficial gov.br.
- Lê a coluna identificada como índice/fator, com apoio de openpyxl em modo somente leitura.
- Identifica competências em formato textual ou data.
- Rejeita planilhas sem coluna de índice/fator, início diferente de 07/1994, lacunas, duplicidades divergentes, fatores inválidos ou competências posteriores ao mês de referência.
- Calcula SHA-256 do XLSX e gera CSV temporário com competência/fator.
- Importa em `fatores_correcao_salarios` associado ao mês de referência, fonte, versão e checksum.
- Reimportar o mesmo XLSX é idempotente; trocar dados de uma referência já cadastrada exige confirmação explícita na interface.

## Referência do benefício

A tela prioriza o mês da DIB cadastrada; se ela estiver vazia, usa a DER. Sem cliente selecionado, consulta a última planilha disponível. Se DIB e a data de análise/DER estiverem em meses diferentes, o sistema exibe aviso e bloqueia a correção/RMI nesta prévia, até que as datas e o período básico de cálculo sejam conferidos.

## Testes adicionados

- Extração do mês de referência no nome do arquivo.
- Seleção da planilha mais recente do catálogo.
- Busca de referência exata, sem usar mês vizinho.
- Leitura de planilha XLSX com mês, remuneração e índice.
- Rejeição de arquivo com início incorreto, lacunas e mês posterior à referência.
- Importação vinculada ao mês de referência e idempotência.
- Verificação de conflito entre DER e DIB na camada de integração.

## Limites importantes

- O portal oficial disponibiliza somente os meses listados em seu catálogo. Se uma referência histórica não estiver publicada, a rotina não inventa nem aproxima fatores.
- O parser depende de a estrutura do XLSX conter cabeçalhos identificáveis como "Mês" e "Índice/Fator". Uma mudança de layout será recusada até o parser ser adaptado.
- A importação dos fatores não libera RMI por si só. Continuam pendentes homologação do período básico de cálculo, divisor, salários concomitantes, teto e mínimo por competência, descarte, coeficiente, regra legal aplicável e conferência contra cálculo oficial.
- A execução do GitHub Actions para esta alteração precisa ser consultada; os testes adicionados não são declarados aprovados até existir resultado atual.
