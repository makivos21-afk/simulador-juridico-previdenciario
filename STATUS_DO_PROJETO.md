# Status geral do projeto — 0.9.13-dev

Atualizado em 03/12/2026. Este documento distingue código existente, validação automatizada e homologação jurídica/operacional.

## Atualização 0.9.13-dev — primeira camada de projeção futura

- Nova camada `projecao_previdenciaria.py` simula competências futuras em memória, sem inserir salários, vínculos ou contribuições no CNIS/banco do cliente.
- A projeção usa somente períodos e remunerações aceitos pela prévia automática atual; não promove registros pendentes ou bloqueados.
- Primeira modalidade disponível: plano normal de 20% para contribuinte individual ou facultativo. Planos de 11%, MEI/facultativo de baixa renda de 5% e contribuição de empregado não são simulados nesta etapa.
- O usuário informa salário de contribuição em reais da data-base, crescimento real anual e horizonte de até 50 anos.
- O motor percorre mês a mês as regras urbanas gerais já implementadas, obtendo alternativas de primeira data possível e de maior RMI estimada no horizonte.
- Quando fatores MPS, salários mínimos e tetos estão completos, a projeção apresenta RMI estimada em poder de compra da data-base. Não é valor nominal futuro nem cálculo oficial.
- O custo projetado considera somente os recolhimentos futuros simulados; o sistema não presume nem inventa o desembolso histórico.
- A recuperação simples é custo de contribuições futuras dividido pela RMI mensal estimada; não equivale a análise atuarial ou financeira completa.
- A tela identifica em cores a alternativa mais rápida, a maior renda estimada e a recuperação simples mais curta.
- A RMI oficial do sistema permanece sem homologação. A projeção ainda não abrange aposentadoria especial, rural, professor, PcD e incapacidade, nem regras de planos de 5%/11% ou contribuições de empregado.
- O percentual da aposentadoria especial não é parâmetro livre: os tempos de exposição e fórmulas de cálculo dependem da lei vigente no período, inclusive dos arts. 57 e 58 da Lei 8.213/1991 e dos arts. 19, 21 e 26 da EC 103/2019.

## Atualização 0.9.12-dev — interpretação temporal de indicadores e expansão das fontes oficiais

- A auditoria passa a reconhecer os indicadores IREC-INDPEND, PREC-FACULTCONC, PREC-COD1821, IREC-LC123 e PREM-EXT, além dos códigos anteriormente catalogados.
- Indicadores genéricos IREC-INDPEND e IREM-INDPEND deixam de bloquear isoladamente a prévia; passam a exigir abertura da competência e identificação do código específico.
- PREC-FACULTCONC passa a ser classificado como CONFERIR, pois a descrição oficial do Anexo V não autoriza presumir invalidade quando os vínculos obrigatórios estão confirmados. A auditoria aponta datas de desligamento e código de recolhimento como verificações.
- PREC-MENOR-MIN passa a exibir orientação diferente antes e a partir de 11/2019. A regra destaca que, para determinadas categorias de contribuinte individual, o Anexo V indica o PSC-MEN-SM-EC103 no período pós-Reforma. Um código não é convertido automaticamente em outro.
- PSC-MEN-SM-EC103 em competência anterior a 11/2019 gera alerta temporal para conferência, em vez de aplicar retroativamente a EC 103/2019.
- Os relatórios CSV/XLSX incluem fundamento normativo e fonte oficial do indicador, além da regra temporal identificada.
- O catálogo jurídico recebe a IN PRES/INSS nº 128/2022 (alterações até IN 212/2026), Portaria DIRBEN/INSS nº 990/2022 e Anexo V (atualizado pela Portaria 1.316/2025), Portaria MPS nº 125/2026 e IN CRPS nº 1/2022 com anexos.
- Enunciados CRPS nº 5, 8, 13, 18 e 19 entram como precedentes administrativos versionados. O Enunciado 19 original (2025) e a redação alterada em julho de 2026 são registros separados.
- O Regimento CRPC (Portaria MPS nº 282/2011, alterada pela Portaria ME nº 422/2020), LC 108/2001, LC 109/2001 e Decretos 7.123/2010 e 4.942/2003 são cadastrados em área de previdência complementar, sem misturar com RGPS/CNIS.
- Nenhuma nova regra é ativada no motor de cálculo. Todo indicador permanece sujeito à leitura do documento original, categoria, competência e revisão profissional. Esta atualização não homologa RMI nem substitui a análise jurídica do caso.

## Atualização 0.9.11-dev — cobertura completa de seções CNIS inválidas

- O teste agora valida separadamente todas as seções inválidas encontradas em um mesmo documento, sem sobrescrever achados que compartilham o mesmo código.

## Atualização 0.9.10-dev — tolerância segura a seções extraídas malformadas

- A leitura preliminar verifica o tipo da seção de remunerações antes de percorrê-la.
- Uma seção malformada não interrompe a auditoria; fica registrada como estrutura inválida e bloqueia a prévia.
- Os testes cobrem JSON ilegível, raiz não objeto, seção com tipo incorreto e item malformado.

## Atualização 0.9.9-dev — proteção contra dados extraídos inválidos

- A auditoria identifica JSON ilegível, raiz com tipo inesperado e seções/registros que não seguem a estrutura de lista/dicionário esperada.
- Cada achado informa o arquivo e a seção/posição quando aplicável, sem copiar o conteúdo bruto do CNIS para a mensagem.
- Dados operacionais válidos continuam sendo auditados; a seção inválida não interrompe a conferência dos demais documentos.
- Estruturas que impedem conferir possíveis registros rejeitados bloqueiam a prévia até reimportação ou conferência do documento original.

## Atualização 0.9.8-dev — lacunas entre competências remuneratórias

- A auditoria localiza intervalos sem lançamento entre competências com salário de contribuição positivo dentro do mesmo vínculo.
- Só compara meses dentro do período cadastrado, com vínculo e associação identificáveis; não usa mera proximidade de datas nem sequências CNIS repetidas.
- Competências documentadas no JSON bruto também são consideradas, inclusive lançamentos negativos que não foram importados para a tabela operacional.
- A lacuna é classificada como CONFERIR, nunca como prova de falta de contribuição ou de tempo perdido. Não cria competências, não altera salários e não bloqueia a prévia.

## Atualização 0.9.7-dev — associação de remunerações e datas de pagamento

- A auditoria sinaliza remunerações que não possuem vínculo associado nem sequência CNIS; não tenta ligar o lançamento a outro vínculo por data, valor ou proximidade.
- Também valida a estrutura e a existência da data de pagamento quando esse campo foi informado. Data ausente continua permitida, pois nem todo extrato apresenta esse dado.
- Associação ausente bloqueia a prévia; data de pagamento malformada exige revisão. A auditoria não presume que meses sem remuneração registrada signifiquem ausência de contribuição.
- As novas verificações preservam IDs, competência e valores originais, sem alteração automática do cadastro.

## Atualização 0.9.6-dev — auditoria de registros rejeitados na importação

- A auditoria consulta o JSON original armazenado no documento CNIS e identifica vínculos que não foram gravados por ausência de data inicial.
- Também identifica remunerações cujo salário de contribuição veio negativo e que, por segurança, não foram gravadas na tabela operacional.
- Os achados indicam o PDF original, sequência/competência e trecho capturado quando disponíveis. Página só é informada se o extrator a tiver preservado.
- Ambos são classificados como bloqueadores da prévia até conferência profissional; o aplicativo não inventa datas, não transforma valor negativo em positivo e não altera o CNIS.

## Atualização 0.9.5-dev — relatório Excel estruturado da auditoria

- A janela de auditoria passa a oferecer exportação XLSX, além do CSV, com aba de resumo por gravidade e aba detalhada dos achados.
- A planilha detalhada possui filtros, cabeçalho congelado, colunas dimensionadas, quebra de linha, destaque visual de severidade e impressão em paisagem.
- O relatório preserva código, descrição, vínculo, remuneração, sequência, competência, indicador, origem, documento, arquivo, páginas e trecho original quando disponíveis.
- Os valores textuais são neutralizados contra interpretação como fórmulas; a exportação é local e não altera os registros originais.

## Atualização 0.9.4-dev — exportação da auditoria do CNIS

- A janela de auditoria permite exportar os achados reais para CSV local compatível com Excel (UTF-8 com BOM e separador ponto e vírgula).
- O relatório contém gravidade, código, ocorrência, descrição, IDs, sequência CNIS, competência, indicador, origem, documento, arquivo, páginas e trecho de origem.
- Exportar é somente leitura: não corrige nem altera vínculos, remunerações ou resultados da auditoria. Valores textuais que poderiam ser interpretados como fórmulas pelo Excel recebem proteção no CSV.
- O CSV não inclui dados cadastrais gerais do segurado; exporta somente os campos que compõem os achados da auditoria.


- A versão 0.6.2-dev detecta datas impossíveis nos blocos de vínculo CNIS. Datas inválidas no início não desaparecem sem explicação e datas finais inválidas não são tratadas silenciosamente como vínculo em aberto: o leitor registra sequência, campo afetado e texto da data para conferência. Não corrige datas nem inclui vínculos sem data inicial válida.

- A versão 0.6.1-dev acrescenta validação de consistência da extração CNIS: identifica salários divergentes na mesma sequência/competência sem escolher um valor, sinaliza competências fora do período do vínculo, detecta sequência CNIS repetida e período de vínculo invertido. Alertas são mostrados nos detalhes do documento e armazenados no JSON de auditoria; valores/datas permanecem inalterados e pendentes de revisão. Quando a sequência de vínculo aparece em mais de um registro, a remuneração fica sem vínculo associado automaticamente.


## Implementado no código

- Na versão 0.5.2-dev, a tela de competências permite filtrar todas, competências sem vínculo, com vínculo e pendentes de revisão. Os filtros usam condições SQL predefinidas e não incorporam texto livre do usuário.
- A versão 0.6.0-dev amplia a conferência do CNIS com seleção múltipla, ações de revisão/reabertura em lote, atualização transacional restrita ao cliente, auditoria individual de cada competência e bloqueio da marcação em lote quando o salário de contribuição está ausente. O painel e a tela de competências exibem totais de pendências, salários ausentes e vínculos não associados. Foram acrescentados testes para atomicidade, isolamento entre clientes, trilha de auditoria e preservação dos dados; a validação de CI desta versão depende da execução dos workflows.
- Na versão 0.5.3-dev, a revisão de uma competência pode ser reaberta: a ação muda apenas o estado para PENDENTE_CONFERENCIA, mantém salário, vínculo, indicadores e demais campos intactos e registra a alteração no histórico auditável. A ação inversa marca como REVISADO; o filtro de pendências continua sinalizando salário ausente mesmo quando a revisão descritiva foi concluída.

- Banco SQLite local, migrações aditivas e cadastro de clientes.
- Leitura de PDF CNIS pesquisável e digitalizado, com extração por página e OCR local em português (RapidOCR/ONNX Runtime); preservação do PDF original e SHA-256.
- Em PDFs mistos, o OCR também é aplicado quando a página tem área relevante ocupada por imagem e menos de 1.200 caracteres extraíveis, mesmo que exista uma camada parcial de texto. Linhas abaixo de 90% de confiança técnica não alimentam a extração estruturada e ficam registradas para auditoria; itens oriundos de OCR têm confiança máxima MÉDIA e permanecem pendentes de revisão. A pontuação do OCR não certifica exatidão.
- O leitor preserva competências de tabelas de remunerações/contribuições sem valor legível, diferencia o título da seção do rótulo da coluna e não confunde contribuição recolhida isolada com salário de contribuição; registros sem salário ficam com confiança baixa e revisão pendente. Em tabelas extensas, mantém a leitura do cabeçalho até as competências finais e recupera a sequência do vínculo mesmo quando ela está a mais de 700 caracteres; valor isolado em coluna de contribuição não é promovido a salário.
- A tela de competências destaca em amarelo registros ainda não revisados ou sem salário legível e apresenta o rótulo "SALÁRIO AUSENTE", mesmo quando a opção C (manter) está marcada.
- Extração de vínculos e competências com situação pendente de revisão.
- Primeira filiação ao RGPS só é confirmada por vínculo cuja data mais antiga esteja revisada, sem competências remuneratórias/contributivas anteriores ainda não reconciliadas. Salário isolado não comprova filiação; vínculo anterior pendente ou competência anterior sem associação impedem promover uma data posterior a primeira filiação. O motor preserva a hipótese conservadora e apresenta alerta para reconciliação. Testes de integração cobrem esses cenários.
- Interface desktop para clientes, vínculos, competências, documentos, fontes e prévia de planejamento.
- Seleção conservadora de vínculos C e remunerações revisadas.
- Registro de alíquotas, categorias e planos de contribuição; simulação nominal de diferença de 5%/11% para 20%, sem encargos nem validação de elegibilidade.
- Regras urbanas gerais preliminares e parâmetros anuais de transição com fontes cadastradas, incluindo a separação entre a transição etária do art. 18 (filiação até 12/11/2019, idade feminina progressiva de 60 a 62 anos e 15 anos de contribuição para ambos os sexos) e a regra permanente do art. 19 (primeira filiação pós-Reforma confirmada; 15 anos para mulher e 20 para homem). O cronograma do art. 18 é parametrizado separadamente e coberto por testes de 2020 a 2026.
- O motor `0.5.0` exige piso previdenciário e teto RGPS oficiais na competência da DIB para exibir qualquer RMI; sem um dos valores, a RMI permanece bloqueada. Quando disponíveis, o resultado é limitado entre o piso e o teto do benefício da DIB. O coeficiente do art. 26, § 2º, aplica 60% + 2 pontos percentuais por ano excedente sem limitador interno artificial de 100% nas hipóteses abrangidas, incluindo regras dos arts. 15, 16, 18 e 19; para mulheres do RGPS, o § 5º fixa o excedente a partir de 15 anos. O resultado final continua limitado pelo teto RGPS da DIB. Os valores oficiais usados ficam registrados na prévia para auditoria. Fundamento: EC 103/2019, art. 26, §§ 1º, 2º e 5º (https://www.planalto.gov.br/ccivil_03/constituicao/emendas/emc/emc103.htm), e Lei 8.213/1991, art. 33, para os limites mínimo e máximo da renda mensal (https://www.planalto.gov.br/ccivil_03/leis/l8213compilado.htm).
- Catálogo normativo e jurisprudencial versionado, com situação de homologação; atualização da regra especial permanente conforme ADI 6.309 (idade mínima declarada inconstitucional, embargos pendentes).
- Séries históricas mensais de teto RGPS (07/1994–12/2026, 390 competências) e salário mínimo (11/2019–12/2026, 86 competências), com vigência, fonte e fundamento registrados.
- Gerador/importador de pacote ZIP para INPC, salário mínimo e teto, com validação de SHA-256, fonte HTTPS, importação em cópia temporária e backup antes da substituição.
- Triagem de benefícios por incapacidade (31, 32, 91 e 92), com separação de recolhimentos facultativos concomitantes e precedentes STF/STJ cadastrados.
- Relatório PDF preliminar, com memória mensal da média salarial (100% e seleção histórica de 80%) e pendências por competência.
- O relatório PDF inclui memória mensal separada da média de 100% do PBC e da seleção histórica dos 80% maiores salários. Exibe lançamentos concomitantes, soma mensal, salário mínimo, teto histórico, fator MPS, salário corrigido, seleção na média e pendências; mantém o status bloqueado quando faltam fatores, tetos, validação de mínimo ou marco PBC. Os registros fora do recorte também são contabilizados. A média matemática prévia não é apresentada como RMI nem como cálculo homologado.
- Comparador de cenários por data de referência: compara de 2 a 5 datas, ordena os cenários e recalcula idade, tempo, carência registrada e triagem das regras urbanas gerais. Vínculos revisados sem data fim podem ser considerados contínuos até a data simulada; salários e carência futuros não são inventados. A comparação não altera DER/DIB nem grava vínculos, remunerações ou planejamentos. Datas anteriores à DER cadastrada são bloqueadas para não misturar o cenário com o PBC oficial. A média/RMI permanece indisponível e modalidades especial, rural, magistério, PcD e incapacidade continuam fora da comparação geral. A janela permite exportar relatório PDF comparativo com as datas, idade, tempo, carência registrada, regras identificadas, pendências e premissas; o relatório não projeta média/RMI nem cria dados futuros. A janela de detalhes também discrimina, por regra, os requisitos ainda não identificados como preenchidos e mostra as observações registradas pelo motor, sem declarar direito adquirido ou elegibilidade definitiva.
- Divisor mínimo da média incluído na memória de 100%: o sistema exige primeira filiação documentalmente confirmada, data do fato gerador informada e espécie cadastrada. Para aposentadoria não excluída, filiação até 31/07/1994 e fato gerador a partir de 05/05/2022, o denominador da média não fica abaixo de 108 meses. O divisor não altera a memória histórica de 80%. Para fatos anteriores à EC 103/2019, a prévia sinaliza análise separada do divisor histórico de 60%; para fatos de 13/11/2019 a 04/05/2022, segue o entendimento do STJ no REsp 2.193.427/RS (Segunda Turma, 18/08/2026, publicação 02/09/2026), que afasta os divisores de 60% e 108 nesses benefícios programados baseados na EC 103. RMI permanece bloqueada; verifique o caso concreto e o alcance do precedente antes de parecer definitivo.
- Histórico versionado de planejamentos: grava fotografias imutáveis das prévias por cliente, com identificação da versão do motor e alertas; a fotografia não replica nome, CPF ou arquivos do segurado. O histórico é local e separado dos documentos originais. A interface permite excluir apenas uma versão selecionada, com escopo simultâneo por cliente e ID do planejamento; a operação preserva o cadastro, vínculos, remunerações, PDFs e demais versões.
- O relatório PDF preliminar informa as faixas e contagens efetivamente cadastradas para INPC, salário mínimo, teto RGPS e fatores MPS por referência, sem inferir completude apenas por datas inicial/final. Distingue o INPC estatístico dos fatores MPS e mantém a RMI bloqueada no PDF até homologação jurídica e matemática.
- Backup completo, validador e restauração assistida com cópia de segurança e rollback.
- Workflow Python no GitHub Actions; `main` no commit `72a9173986dca2e645b05233ef26d6b75b462096` passou com **221 testes aprovados e 2 avisos** (execução [46916254025](https://github.com/makivos21-afk/simulador-juridico-previdenciario/actions/runs/46916254025)). Inclui auditoria documental parcial do divisor histórico, relatório PDF comparativo, detalhamento dos motivos pendentes na comparação e bloqueio conservador da RMI.
- Script de build Windows com PyInstaller e Inno Setup; configuração do instalador com registro de desinstalação, atalhos e preservação de dados por padrão.
- O build Windows verifica a presença e o tamanho maior que zero dos três modelos ONNX usados pelo OCR local (detecção PP-OCRv6, reconhecimento PP-OCRv6 e classificação mobile); o smoke test confere os mesmos modelos após instalar a versão-base e atualizar para a versão corrente. A execução `46779944277` aprovou as três verificações no build, na instalação-base e após a atualização. O teste OCR também exige reconhecimento real de “EXTRATO” e “CNIS” em imagem sintética, aprovado na execução Python `46782160326`.
- Smoke test PowerShell de instalação/desinstalação Windows integrado ao workflow de pacote: instala uma versão-base 0.4.9 em diretório temporário, verifica DisplayVersion, registro de desinstalação e atalhos; cria banco SQLite e arquivo-sentinela fictícios; atualiza para 0.5.0-dev; compara SHA-256 e consulta o conteúdo do banco antes/depois; desinstala silenciosamente e confirma remoção do programa/atalhos com preservação dos dados. A atualização entre versões distintas e a desinstalação padrão foram aprovadas na execução 46778354780 (commit b48e5c2f95bfbb6e429b3aba6fbd1812e54b007d), incluindo o registro correto de 0.4.9 e 0.5.0-dev no Windows.
- Workflow de empacotamento Windows com smoke test PowerShell de instalação/desinstalação em runner descartável; build macOS reservado a tags de versão e execução manual para não bloquear o pacote Windows de desenvolvimento.
- Importador XLSX para fatores oficiais do MPS, art. 33 do Decreto 3.048/1999, com leitura da página oficial, validação de competência/fator, continuidade desde 07/1994, checksum, versionamento por mês de referência e bloqueio de lacunas.
- Tela Bases e regras com ação para buscar a planilha mensal mais recente do MPS; exige confirmação e backup local anterior à substituição.
- A tela Bases e regras também ganhou atualização online do pacote geral: o aplicativo consulta IBGE/SIDRA e BCB/SGS, monta o ZIP de INPC, salário mínimo e tetos, valida manifesto/hash e importa em banco temporário com backup completo antes da substituição. Não exige baixar/selecionar ZIP manualmente.
- Workflow agendado/manual para validar a estrutura real da planilha MPS mais recente. Em 01/12/2026, a execução ao vivo validou a planilha de referência 11/2026 com 388 competências, de 07/1994 a 10/2026, sem lacunas.

## Validação conhecida

- Memória auditável da média salarial: a prévia gera trilhas separadas de 100% do PBC e 80% para o cálculo histórico de direito adquirido; registra salários concomitantes, teto de cada competência, fator MPS, salário corrigido, competências selecionadas/descartadas e pendências. A memória é exibida ao selecionar uma regra e preservada no snapshot do histórico. Fatores, tetos, salário mínimo pós-10/2019 ou marco PBC ausentes mantêm a média bloqueada; a funcionalidade não homologa por si só a RMI.


A suíte Python 3.12 da versão principal foi aprovada em `72a9173986dca2e645b05233ef26d6b75b462096`: **221 testes aprovados e 2 avisos** ([execução 46916254025](https://github.com/makivos21-afk/simulador-juridico-previdenciario/actions/runs/46916254025)). A auditoria do divisor histórico conta apenas competências com remuneração positiva revisada e não reconhece automaticamente o total jurídico de contribuições; concomitâncias são contadas uma única vez, meses sem lançamento não são presumidos como ausência de contribuição e o divisor final permanece bloqueado.

Instalador Windows 0.5.0-dev do commit `893a548c3876dc09f2a59af87319abcece09aa44`: execução [46913158797](https://github.com/makivos21-afk/simulador-juridico-previdenciario/actions/runs/46913158797) concluiu compilação, instalação, atualização e desinstalação padrão com preservação do banco SQLite fictício e do arquivo-sentinela. O artefato `instalador-windows` ID `15624768479`, com 168.156.316 bytes, SHA-256 do ZIP `a1b9d0ad72ad0ffd6f39bbb3943dee6be3efd5a24062f672ac9a113c39a402bc`, expira em 02/03/2027. O executável extraído foi conferido: 168.661.671 bytes, SHA-256 `311791364de8be0b74f74e3a1c196d165eeda1334e76f592464acce703541c1e`. Esse pacote contém o relatório comparativo em PDF. A versão atual com detalhamento de pendências está sendo empacotada no workflow [46916253803](https://github.com/makivos21-afk/simulador-juridico-previdenciario/actions/runs/46916253803). O smoke test automatizado não substitui validação visual pelo usuário nem exercita as duas confirmações interativas de exclusão de dados. Não há assinatura digital nem homologação em máquina física do usuário.
## Ainda não homologado ou incompleto

- RMI e correção monetária histórica completa por competência. A integração com a interface agora suprime qualquer RMI numérica interna do motor enquanto a homologação jurídica, matemática e documental não estiver concluída; a proteção também impede salvar valores em snapshots quando `rmi_disponivel` não for explicitamente verdadeiro. A avaliação do divisor mínimo de 108 meses está implementada de forma preliminar, mas não homologa média/RMI nem substitui a análise da modalidade.
- Trilha de auditoria do divisor histórico de 60% (Lei 9.876/1999, art. 3º, § 2º; IN 128/2022, art. 230): para filiação até 28/11/1999, fato gerador anterior à EC 103/2019 e espécie explicitamente identificada como aposentadoria por idade, por tempo de contribuição ou especial, a aplicação usa a **DIB separada** e calcula os meses desde 07/1994, mostrando 60% como piso teórico. A trilha não calcula nem aplica divisor final: aguarda contagem documental completa do período contributivo (limite de 100%) e análise do § 1º do art. 230 para hipóteses com 60%–80% de contribuições. Ausência de DIB, espécie genérica, filiação posterior ou data coincidente com 13/11/2019 ficam pendentes/não aplicáveis; sem RMI. Fontes: [Lei 9.876/1999, art. 3º](https://www.planalto.gov.br/ccivil_03/leis/l9876.htm); [INSS, IN 128/2022 atualizada](https://www.gov.br/inss/pt-br/centrais-de-conteudo/legislacao/instrucao-normativa-pres-inss-128-2022); [STF, ADIs 2.110 e 2.111](https://www.stf.jus.br/arquivo/informativo/documento/informativo1129.htm).
- Auditoria documental parcial do período julho/1994 até a DIB: agrupa lançamentos revisados por competência, conta concomitâncias uma única vez e identifica competências com salários ausentes, registros pendentes ou vínculos não revisados. A contagem é um piso documental, não prova a completude do CNIS nem reconhece juridicamente contribuições; meses sem lançamento não são tratados como ausência de contribuição. A flag de descarte da média não apaga o registro da trilha, e o divisor final/RMI continuam bloqueados. A faixa de 60%–80% e o limite de 100% do período contributivo não são classificados automaticamente. Fundamentos: Lei 9.876/1999, art. 3º, § 2º; IN PRES/INSS 128/2022, art. 230, §§ 1º e 2º.
- Divisor mínimo do art. 135-A da Lei 8.213/1991 (Lei 14.331/2022): a avaliação exige espécie de benefício, primeira filiação documentalmente confirmada e data do fato gerador informada separadamente. Aplica 108 meses somente quando a filiação ocorreu até 31/07/1994, o fato gerador é a partir de 05/05/2022 e não é aposentadoria por incapacidade permanente. O denominador da memória de 100% passa a ser o maior entre as competências salariais válidas e 108; a memória histórica de 80% permanece separada. Para fatos geradores de 13/11/2019 a 04/05/2022, o status é `PENDENTE_TEMA_1499_STF`: o STJ afastou o divisor mínimo no REsp 2.193.427/RS, mas o STF reconheceu repercussão geral no RE 1.624.991 e o andamento público consultado em 02/12/2026 registra um pedido de suspensão nacional, sem decisão expressa de deferimento na última movimentação listada (27/11/2026); o mérito continua pendente. Não se presume divisor de 60% ou 108 meses nessa janela. Fatos anteriores à EC 103 exigem análise separada do divisor histórico de 60%. Ausência/inconsistência dos dados deixa a avaliação pendente e não interrompe a prévia. Fundamentos: [Lei 14.331/2022, art. 3º](https://www.planalto.gov.br/ccivil_03/_ato2019-2022/2022/lei/l14331.htm); [Lei 8.213/1991](https://www.planalto.gov.br/ccivil_03/leis/l8213compilado.htm); [INSS, IN 128/2022, art. 228, § 4º](https://www.gov.br/inss/pt-br/centrais-de-conteudo/legislacao/instrucao-normativa-pres-inss-128-2022); STJ, REsp 2.193.427/RS. O intervalo de 13/11/2019 a 04/05/2022 agora recebe status `PENDENTE_TEMA_1499_STF`, sem conclusão automática sobre divisor de 60% ou 108 meses, em razão da repercussão geral reconhecida; o pedido de suspensão nacional ainda não aparece deferido no andamento público consultado em 02/12/2026 ([Tema 1.499](https://portal.stf.jus.br/jurisprudenciaRepercussao/verAndamentoProcesso.asp?classeProcesso=RE&incidente=7697625&numeroProcesso=1624991&numeroTema=1499)).
- Fator previdenciário ligado à tábua oficial integral e aos parâmetros legais por DER. O motor agora dispõe das funções `tempo_para_fator_previdenciario` e `fator_previdenciario_rgps`: aplicam os acréscimos do art. 29, § 9º, da Lei 8.213/1991 (5 anos para mulher; 5 para professor exclusivo; 10 para professora exclusiva, sem cumulação indevida) e a alíquota legal fixa de 31%. A expectativa de sobrevida ainda precisa vir da tábua completa IBGE aplicável ao fato gerador; não há busca/interpolação automática da tábua nem liberação de RMI.
- Direito adquirido completo, 85/95 histórico, pedágio de 50% com fator previdenciário e transições com todas as exceções; a transição etária do art. 18 e a regra permanente do art. 19 agora estão separadas na prévia urbana geral, mas ainda exigem homologação matemática e documental integral.
- Professor, aposentadoria especial, PcD, rural/híbrida e incapacidade como módulos completos de cálculo; a ADI 6.309 e os embargos pendentes exigem acompanhamento específico para o regime especial.
- Complementação/agrupamento abaixo do mínimo com atualização, juros/multa e validação legal; descarte com revalidação; DIB e atrasados. A soma mensal de remunerações concomitantes para carência/média está implementada de forma preliminar, ainda sem homologação do cálculo integral.
- Série INPC completa no banco local, após geração/importação e conferência do pacote.
- O motor passou a separar a data de referência da análise (DER), o mês de referência dos fatores MPS (DIB) e o fim provisório do PBC (último dia do mês anterior à DER). A tela avisa quando a DIB difere da DER e alerta para os marcos alternativos do art. 222 da IN 128/2022 (DAT, DII, acidente e aquisição do direito); a seleção automática desses marcos ainda não está implementada.
- Cadastro de DER, DIB e marco do PBC (DER, DAT, DII, acidente e datas de aquisição do direito) com migração aditiva para bancos legados. O fim do PBC é definido pelo mês anterior ao evento escolhido. Para direito adquirido, a DIB deve corresponder à DER; ausência de DER ou divergência de DIB bloqueia a média. Quando DER e DIB diferem de mês no marco DER, a média também é bloqueada até conferência. A tela converte os rótulos para códigos estáveis ao criar e editar clientes.
- O divisor mínimo de 108 meses está implementado como trilha preliminar da média de 100%, condicionado a filiação e fato gerador confirmados. Não está homologado para todos os cenários, não é aplicado à memória histórica de 80% e não libera RMI. Fatos anteriores à EC 103/2019 continuam exigindo análise autônoma do divisor histórico de 60%; a classificação dos benefícios e a data do fato gerador precisam de conferência documental.
- Fatores oficiais completos de atualização dos salários de contribuição para cada DER ainda não estão disponíveis na base local. O importador consulta e importa uma referência mensal por vez; a tabela de outro mês não pode ser reutilizada como se fosse da DER solicitada.
- O parser XLSX passou nos testes com planilhas sintéticas e também na validação ao vivo da planilha MPS de referência 11/2026 (388 competências: 07/1994–10/2026). A importação é por mês de referência e não extrapola a última competência publicada. A RMI continua bloqueada até importar a tabela do mês exato da DER, confirmar o tratamento do último mês do PBC e homologar o arredondamento/método e as demais fórmulas.
- A importação dos fatores MPS confere também se o nome do arquivo corresponde exatamente ao mês de referência solicitado e se a série alcança o mês imediatamente anterior à DIB/referência. Planilhas contínuas, mas truncadas, ou arquivos de outro mês são recusados; testes automatizados cobrem os dois bloqueios.
- **Limitação expressa do PBC:** a aplicação registra e calcula o marco temporal escolhido, mas não infere automaticamente DII/DAT nem aplica médias específicas para cada hipótese de incapacidade, acidente ou direito adquirido. Nesses marcos alternativos, a média corrigida/RMI permanece bloqueada; a prévia ainda apresenta tempo e carência com ressalvas.
- Metodologia completa para ligar a idade civil à idade usada para consultar a tábua no fator previdenciário, vigência da tábua por DER e homologação jurídica/matemática da fórmula ainda pendentes. A tábua oficial de ambos os sexos 2025 já foi baixada e validada estruturalmente em workflow separado, mas não está conectada à emissão da RMI.
- Importador da tábua IBGE 2025 de ambos os sexos: cria tabela local separada com 81 idades exatas (0–80), expectativa de vida, SHA-256 e fonte. A importação manual fica em status pendente e não pode ser consultada pelo fator; o download automático usa o endereço HTTPS fixo do IBGE, confere domínio/redirecionamento, assinatura XLSX e limite de 5 MB. A planilha real foi baixada e validada no workflow [46892231032](https://github.com/makivos21-afk/simulador-juridico-previdenciario/actions/runs/46892231032): 81 idades importadas, E(60)=22,7410668461682 e SHA-256 `a92c26a614c0b736ca4b4a9ddfe538d3c2eb6b6ee21b55bbf8c9877b4dad4319`. Isso valida a estrutura e a importação da fonte, não a metodologia legal de escolha da idade para cada DER nem a RMI.
- Homologação do OCR com CNIS anonimizados de diversos leiautes e qualidades de digitalização; conferência de competências, datas, salários, vínculos e indicadores contra o PDF original.
- Teste da restauração com volumes grandes, arquivos reais anonimizados e interrupções controladas.
- Teste visual/funcional do aplicativo em Windows limpo, abertura e uso com dados fictícios; teste interativo do caminho de exclusão de dados com as duas confirmações. O smoke test automatizado já cobre atualização entre versões distintas (0.4.9 para 0.5.0-dev), registro, atalhos, integridade do SQLite fictício e desinstalação padrão com preservação dos dados.
- Geração e teste de pacote macOS em equipamento compatível.
- Assinatura digital Windows e assinatura/notarização macOS.

## Critérios de liberação

Nenhuma RMI, DIB, retroativo ou modalidade não homologada pode ser apresentada como cálculo definitivo. A aplicação deve exibir fonte, vigência, versão, cobertura da base e incertezas. O INSS continua responsável pela análise e concessão oficiais.

A versão final de produção só deve ser considerada liberada após: testes atuais aprovados, instalação e atualização testadas em Windows limpo, desinstalação com preservação de dados confirmada, exclusão de dados com dupla confirmação testada e pacote macOS validado em máquina compatível. A publicação de um artefato de CI para validação não equivale à homologação nem à liberação de produção.


## Pacote offline de séries oficiais

- Pacote offline de dados oficiais gerado: INPC 1994-07 a 2026-10; salário mínimo e teto RGPS 1994-07 a 2026-12, com manifesto e checksums.

O pacote ZIP já foi gerado e pode ser importado no aplicativo. Ainda não foi aplicado ao banco local do computador do usuário. Os fatores de atualização mensal do MPS não estão incluídos e seguem em trilha separada.


## Atualização funcional — 02/12/2026

- Revisão manual de remunerações: a tela de competências passa a exibir o vínculo associado e permite ao advogado escolher, corrigir ou remover a associação ao editar/inserir uma competência. A lista contém apenas vínculos do cliente selecionado; a camada de banco valida novamente a titularidade antes de gravar. A alteração integra o histórico auditável de antes/depois. Remunerações sem vínculo reconhecido continuam preservadas sem associação automática indevida.
- Próxima versão de desenvolvimento do pacote: 0.5.1-dev. O teste de atualização do instalador passou a comparar a versão-base 0.4.9 com a versão corrente informada pelo workflow.


## Atualização funcional — 02/12/2026 (segunda etapa)

- A tela de competências ganhou filtros rápidos: todas, sem vínculo associado, com vínculo associado e pendentes de revisão. O filtro de pendências considera o status de validação e a ausência de salário identificado; nenhum registro é alterado ao filtrar. Os fragmentos SQL são de uma lista fechada e valores desconhecidos são rejeitados.
- Próxima versão de desenvolvimento do pacote: 0.5.2-dev.



## Atualização funcional — 02/12/2026 (0.6.3-dev)

- A classificação automática do tipo de filiado passou a exigir marcadores textuais específicos. A palavra "rural", isoladamente, não é mais interpretada como prova de segurado especial; "empregado rural" continua classificado como empregado.
- O leitor reconhece MEI/microempreendedor individual como contribuinte individual quando a expressão consta no bloco do CNIS.
- Marcadores simultâneos de categorias diferentes e menções rurais sem categoria previdenciária expressa geram alerta de revisão obrigatória, reduzem a confiança do vínculo e deixam o tipo de filiado sem classificação automática.
- A tela de importação agora mostra os primeiros alertas detalhados de consistência, além da quantidade, para que o advogado veja o motivo concreto da pendência.
- Nenhuma categoria é corrigida por inferência; o texto original permanece disponível para conferência.



## Atualização funcional — 02/12/2026 (0.7.0-dev)

- Criado diagnóstico numérico por regra urbana geral: tempo apurado/faltante, carência conservadora apurada/faltante, idade mínima com data exata, pontuação atual/faltante e conferência da primeira filiação.
- O diagnóstico detalha direito adquirido, transição por pontos, idade progressiva, pedágios de 50% e 100%, transição etária do art. 18 e regra permanente do art. 19.
- Para o pedágio de 50%, informa a janela de mais de zero e menos de dois anos faltantes em 12/11/2019.
- A tela de cálculos mostra a quantidade de pendências e detalha requisito por requisito ao selecionar uma regra.
- O diagnóstico é salvo na fotografia do planejamento. Não projeta contribuições futuras, não cria carência, não inclui períodos pendentes/especiais/rurais e não libera RMI.
- Nova versão de desenvolvimento: 0.7.0-dev.


## Atualização funcional — 02/12/2026 (0.8.0-dev)

- O diagnóstico de carência agora registra uma trilha documental por competência, identificando meses contados, meses abaixo do salário mínimo cadastrado, meses sem tabela mínima disponível e competências concomitantes.
- A contagem é confrontada automaticamente com a função de carência do motor; qualquer divergência interrompe o diagnóstico em vez de exibir números incompatíveis.
- Nas regras de direito adquirido, a interface exibe a trilha limitada a 31/10/2019; nas demais regras, exibe a trilha até a data de referência.
- A trilha não presume contribuição em competência sem lançamento, não atribui valor zero à tabela ausente e não transforma o demonstrativo em prova de carência ou concessão.
- A interface continua sem liberar RMI; a auditoria lista somente os salários válidos recebidos pela análise, mantendo os filtros de revisão e seleção de vínculos existentes.
- Próxima versão de desenvolvimento: 0.8.0-dev. A homologação jurídica e o teste visual em Windows permanecem pendentes.


## Evolução de triagem documental — 02/12/2026 (0.8.0-dev)

- A lista de períodos fora da prévia urbana ganhou triagem por modalidade para atividade especial, rural, magistério, PcD e benefício.
- Cada vínculo informa status da revisão-base, inconsistências de datas, dados jurídicos a conferir, documentos de apoio e fundamento legal oficial.
- A marcação de atividade especial, rural, magistério ou PcD no cadastro não prova a condição previdenciária nem reconhece período. As modalidades seguem fora do cálculo geral e recebem zero tempo reconhecido nesta triagem.
- A tela de detalhes e a fotografia salva do planejamento passam a mostrar/preservar essas pendências por vínculo, sem copiar nome, CPF ou empregador.
- Atividade especial: checklist de PPP, LTCAT, agentes nocivos, permanência, EPI/EPC e grau de 15/20/25 anos; fundamento nos arts. 57 e 58 da Lei 8.213/1991 e EC 103/2019.
- Rural: separa a necessidade de identificar categoria previdenciária, regime de economia familiar, cadastro/autodeclaração e provas conforme o período; fundamento nos arts. 11, 38-A, 38-B, 48, 55 e 106 da Lei 8.213/1991.
- Professor: exige prova das funções efetivas de magistério e do nível de ensino previsto na regra; fundamento nos arts. 15, 16, 19 e 20 da EC 103/2019.
- PcD: destaca início provável, grau e alterações, períodos com/sem deficiência e avaliação médica e funcional; fundamento nos arts. 2º a 7º da LC 142/2013.
- Esta etapa não calcula direito, tempo especial/rural/professor/PcD, carência dessas modalidades ou RMI. Os checklists organizam a análise profissional e não substituem a prova e a perícia legalmente exigidas.


## Relatório PDF com triagem de modalidades — 02/12/2026 (0.8.1-dev)

- O relatório previdenciário passou a exibir a triagem de atividade especial, rural, professor e PcD por vínculo, com período, status, dados a conferir, documentos e fundamento legal.
- O PDF informa explicitamente que a triagem não reconhece tempo nem carência e que nenhum período foi somado automaticamente.
- A nova seção usa os mesmos dados e status produzidos pela integração do aplicativo, evitando um relatório divergente da tela.
- Foi acrescentado teste que gera o PDF, extrai seu texto e confirma a presença dos quatro checklists e do aviso de não reconhecimento automático.
- A versão do aplicativo e os workflows de pacote passam a usar 0.8.1-dev. A emissão de RMI permanece bloqueada.


## Cadastro técnico de atividade especial — 02/12/2026 (0.8.2-dev)

- Adicionado registro de múltiplos documentos técnicos por vínculo: PPP, LTCAT, formulários antigos, laudos judiciais, PGR, PPRA e outros.
- Para cada documento, o aplicativo organiza identificação, emissor, data e período analisado, agente informado, critério qualitativo/quantitativo, intensidade/concentração, unidade, metodologia, habitualidade/permanência, informação sobre EPI/EPC e responsável técnico.
- A conferência chamada **METADADOS_CONFERIDOS** significa somente que os campos transcritos foram verificados no documento; não significa exposição comprovada, enquadramento especial, reconhecimento de tempo ou carência.
- PGR e PPRA aparecem como registros de apoio, não como substitutos automáticos do PPP/LTCAT.
- Banco atualizado por migração aditiva para o schema 11, sem apagar dados anteriores. Inclusão, alteração e exclusão dos registros deixam trilha de auditoria antes/depois; cada documento pertence a um vínculo e é removido com ele.
- A etapa é documental e preparatória. Não altera o motor, não soma dias e não libera RMI.
- Referências oficiais consultadas: [Lei 8.213/1991, arts. 57 e 58](https://www.planalto.gov.br/ccivil_03/leis/l8213compilado.htm); [Decreto 3.048/1999, arts. 65 e 68](https://www.planalto.gov.br/ccivil_03/decreto/d3048compilado.htm); [INSS — Aposentadoria Especial](https://www.gov.br/inss/pt-br/direitos-e-deveres/aposentadorias/aposentadoria-especial-1); [Ministério do Trabalho — FAQ PGR/LTCAT/PPP](https://www.gov.br/trabalho-e-emprego/pt-br/assuntos/inspecao-do-trabalho/pgr/faq-perguntas-e-respostas-gro-e-pgr-da-nr-01.pdf).


## Relatório PDF com documentação técnica — 02/12/2026 (0.8.3-dev)

- O relatório passa a listar os PPPs, LTCATs, formulários antigos, laudos e documentos de apoio registrados por vínculo.
- O anexo exibe referência, período analisado, agente informado, critério, medições, metodologia, habitualidade/permanência, informações de EPI/EPC, responsável técnico e status da conferência.
- O texto do PDF esclarece que **METADADOS_CONFERIDOS** significa somente conferência da transcrição. Não afirma exposição comprovada, eficácia de proteção, enquadramento especial ou tempo reconhecido.
- A emissão não altera a prévia urbana, o tempo, a carência ou a RMI. Teste automatizado gera o PDF e confere os dados e ressalvas.


### Correção de saída do relatório técnico — 02/12/2026

- A consulta de documentos técnicos foi centralizada na camada de banco e o PDF passou a renderizar cada registro como um bloco textual próprio, evitando depender de uma tabela larga para exibir dados extensos.
- O teste verifica primeiro a recuperação do documento por cliente e, depois, sua presença no texto extraído do PDF.


## Auditoria automática e prévia CNIS — 02/12/2026 (0.9.0-dev)

- Criada auditoria por vínculo, sequência, competência, remuneração, indicador oficial e qualidade do OCR.
- O catálogo local explica indicadores frequentes: PREM-IVIN, PREM-OBITO, PEXT, PRPPS, PREC-MENOR-MIN, PSC-MEN-SM-EC103, PREM-BLOQ-EC103, PREC-FBR, PREC-LC150-DOM, IREM-INDPEND, IEAN e IREM-ACD. Códigos não reconhecidos são exibidos para conferência, sem serem ignorados.
- A auditoria identifica datas inválidas/invertidas, sequência repetida, remuneração anterior/posterior ao vínculo, salário ausente ou conflitante, possível duplicidade, concomitância, soma mensal abaixo do mínimo após EC 103, soma acima do teto, indicadores e linhas/páginas de OCR recusadas.
- Concomitância é classificada como informativa, não como erro. A soma acima do teto é um aviso de consolidação e não reduz valores automaticamente. O programa não apaga, corrige, complementa ou escolhe salários.
- A prévia automática preliminar pode usar, em memória, registros CNIS de confiança ALTA/MÉDIA sem indicadores ou inconsistências bloqueantes. Os dados continuam pendentes no banco; o status de revisão não é alterado. Registros de baixa confiança, sem salário, com indicador impeditivo ou inconsistência relevante permanecem fora da prévia automática.
- A primeira filiação continua sem confirmação automática a partir de registros pendentes; a RMI permanece bloqueada. A auditoria e a prévia são auxiliares para revisão profissional, não prova de erro nem decisão do INSS.
- Fundamentos e catálogo consultados: art. 29-A da Lei 8.213/1991; Anexo V da Portaria DIRBEN/INSS 990/2022, com alterações disponíveis no portal oficial do INSS. As descrições locais são parciais e identificam códigos ainda não catalogados.


## Auditoria de integridade das associações CNIS — 02/12/2026 (0.9.1-dev)

- As datas inicial e final do vínculo são validadas separadamente. Uma data final ilegível não transforma o vínculo em aberto nem gera, por engano, aviso de início ausente.
- A checagem de remuneração agora identifica referência a vínculo inexistente, divergência entre sequência da remuneração e sequência do vínculo, sequência inválida e sequência sem vínculo correspondente.
- O relatório não associa remuneração órfã a outro vínculo por semelhança ou proximidade. Casos sem vínculo são apenas sinalizados para conferência, quando há sequência CNIS disponível.
- A detecção de salários conflitantes e duplicidades considera a associação por ID de vínculo ou, quando ausente, a sequência CNIS. Registros sem qualquer identificador não são agrupados artificialmente.
- A competência da remuneração só é comparada com datas válidas do vínculo, evitando falsos alertas criados por datas malformadas.
- Testes novos cobrem os casos acima e a preservação de registros. A prévia automática continua bloqueando associações inconsistentes; RMI permanece não homologada e indisponível.


## Sequência CNIS estruturada e bloqueios preventivos — 02/12/2026 (0.9.2-dev)

- A sequência de origem de cada remuneração agora é armazenada em coluna própria `remuneracoes.sequencia_cnis`, além da cópia no JSON de origem. Isso inclui remunerações sem vínculo único; o importador só associa `vinculo_id` quando a sequência corresponde a um único vínculo no documento.
- A migração é aditiva e compatível com bancos anteriores; nenhum registro existente é apagado. Registros antigos podem permanecer sem a sequência estruturada quando o extrato anterior não a armazenava.
- A auditoria utiliza a sequência estruturada e, como fallback, o campo JSON quando disponível.
- A prévia automática agora consulta a auditoria antes de incluir registros. Sequências repetidas bloqueiam todos os vínculos daquela sequência; remunerações com sequência divergente, sequência inválida ou vínculo inexistente ficam fora da prévia automática.
- Os bloqueios são apenas em memória: não mudam o status de revisão, não excluem e não corrigem dados do CNIS.
- Testes novos cobrem a migração, importação de sequência única/ambígua, bloqueio da sequência repetida e bloqueio isolado de remuneração divergente. A RMI permanece não homologada e indisponível.


## Auditoria com referência ao documento de origem — 02/12/2026 (0.9.3-dev)

- A lista de achados passa a identificar o arquivo CNIS que originou o registro, quando a relação com o documento foi preservada na importação.
- O painel de detalhes apresenta o trecho original extraído, limitado para facilitar a leitura, e a página ou páginas quando essa informação está expressamente disponível.
- Para as ocorrências OCR recusadas, são exibidas as páginas efetivamente registradas e amostras das linhas rejeitadas.
- Quando a página ou o trecho não foi preservado, o programa informa essa limitação em vez de inferir uma posição no PDF.
- A mudança é somente de rastreabilidade e apresentação; não altera salários, vínculos, indicadores, tempo, carência ou RMI.
- Testes cobrem documento/trecho de origem e a recuperação de páginas reais de OCR.
