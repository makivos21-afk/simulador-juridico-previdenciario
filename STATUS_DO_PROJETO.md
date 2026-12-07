# Estado atual do projeto — 0.9.13-dev

**Atualização: 07/12/2026 — PR #55 integrado; 818 testes automatizados aprovados; Release Windows `v0.9.13-dev-1af5521` publicada e testada.**

## Versão publicada

- Release mais recente: [v0.9.13-dev-1af5521](https://github.com/makivos21-afk/simulador-juridico-previdenciario/releases/tag/v0.9.13-dev-1af5521), publicada em 07/12/2026.
- Commit empacotado: `1af5521d017e207c65bcf0963825090c60a9ad11` (inclui o painel operacional do CNIS, PR #55).
- Instalador Windows: [baixar SimuladorJuridicoPrevidenciarioSetup.exe](https://github.com/makivos21-afk/simulador-juridico-previdenciario/releases/download/v0.9.13-dev-1af5521/SimuladorJuridicoPrevidenciarioSetup.exe).
- Tamanho do EXE: 169.014.999 bytes. O SHA-256 desta nova compilação não foi incorporado ao status porque o hash disponível no histórico pertencia ao instalador anterior.
- Testes Python 3.12 do commit empacotado: **818 aprovados** na execução [47931042523](https://github.com/makivos21-afk/simulador-juridico-previdenciario/actions/runs/47931042523).
- Windows: compilação, instalação, atualização sobre a versão 0.4.9, verificação do registro e atalhos, smoke test, preservação do SQLite fictício e desinstalação aprovados na execução [47931042173](https://github.com/makivos21-afk/simulador-juridico-previdenciario/actions/runs/47931042173).
- A interface agora mostra `VALOR INVÁLIDO` em vez de truncar remunerações e alíquotas corrompidas; o editor exige substituição explícita e a simulação de complementação é bloqueada até correção.

A aprovação do CI vale para os cenários automatizados. Ainda não significa homologação jurídica/matemática de todas as regras nem teste visual manual completo em diferentes computadores Windows.

## Funcionalidades atualmente integradas

### CNIS, pré-cadastro e auditoria
- Leitura de PDF pesquisável, digitalizado e misto, com OCR local em português.
- Extração de segurado, vínculos, empregadores e identificadores disponíveis no documento, remunerações por competência e indicadores.
- Leitura de blocos tabulares lado a lado, associação posicional/contextual de indicadores e remontagem de códigos quebrados entre linhas.
- Preservação de indicadores desconhecidos, registros ambíguos, ausência de salário legível, origem e referência à página; não inventar valor ou categoria.
- Auditoria de estrutura, datas, sequências, associações, remunerações ausentes/conflitantes, concomitância e indicadores conhecidos; exportação CSV/XLSX.
- Fluxo **Analisar CNIS sem cadastro** integrado pelo PR [#41](https://github.com/makivos21-afk/simulador-juridico-previdenciario/pull/41): converte a extração diretamente em fotografia avulsa de cálculo. Não cria cliente temporário, não copia o banco inteiro do escritório e não grava vínculos/remunerações nas tabelas de cadastro. O estudo é salvo com hash e histórico próprios.
- A prévia automática aceita registros com confiança ALTA ou MÉDIA quando não há bloqueio ou inconsistência impeditiva. Baixa confiança e pendências bloqueantes continuam fora dos cálculos.
- Datas civis exibidas em **DD/MM/AAAA** nas telas e relatórios cobertos; competência mensal em **AAAA-MM**. A persistência usa ISO.

### Fluxo CNIS → prévia → acerto hipotético — integrado à main; publicação Windows em andamento

- PR [#41 — CNIS como origem: prévia automática, auditoria e recálculo de acertos](https://github.com/makivos21-afk/simulador-juridico-previdenciario/pull/41) foi integrado à `main` em 07/12/2026.
- Commit da integração: `1a07acc3047dcc71005fea0e1de55ae7dd0e2bd6`.
- O CNIS é o ponto de partida; CTPS, carnês, PPP e outros documentos não são exigidos para a primeira prévia. Se nascimento/sexo não forem extraídos, o advogado informa esses dados mínimos na tela.
- A extração alimenta uma fotografia avulsa e local. A prévia automática utiliza registros com confiança ALTA/MÉDIA e sem bloqueios conhecidos; o restante fica identificado como pendência e não é presumido.
- O botão **Problemas do CNIS** consulta a auditoria da fotografia avulsa. O advogado pode adicionar vínculo/competência hipotética, corrigir data, categoria, tipo de filiado, grau especial, salário, competência, associação ou indicador, revisar vínculo/remuneração e simular confirmação de carência.
- Prova documental não é obrigatória para simular a hipótese; quando não informada, o registro recebe a situação `SEM_DOCUMENTO_ANEXADO` e texto de pendência de comprovação.
- O recálculo utiliza todas as operações acumuladas sobre a cópia do CNIS e mostra comparação com o cálculo original: tempo, carência, vínculos, remunerações e regras com requisitos identificados.
- Cada novo conjunto de entradas cria uma versão imutável do estudo avulso, com SHA-256 e histórico. **Voltar ao CNIS original** cria uma nova versão restaurando as entradas originais; não reescreve as versões anteriores.
- A pessoa só é cadastrada por ação separada. A importação posterior grava o documento e os registros originais; o cenário hipotético não é promovido automaticamente a fato comprovado.
- Python 3.12: **556 testes aprovados**, compilação integral e dependências consistentes — [execução 47831583697](https://github.com/makivos21-afk/simulador-juridico-previdenciario/actions/runs/47831583697).
- Windows no PR: compilação, instalação, atualização sobre versão 0.4.9, execução do autoteste do EXE, preservação do banco/sentinela e desinstalação aprovadas — [execução 47831797482](https://github.com/makivos21-afk/simulador-juridico-previdenciario/actions/runs/47831797482).
- A nova Release ainda não foi publicada. O workflow da `main` está gerando e validando o instalador integrado — [execução 47833017782](https://github.com/makivos21-afk/simulador-juridico-previdenciario/actions/runs/47833017782). Até sua conclusão e publicação, o instalador disponível permanece [`v0.9.13-dev-ca67d00`](https://github.com/makivos21-afk/simulador-juridico-previdenciario/releases/download/v0.9.13-dev-ca67d00/SimuladorJuridicoPrevidenciarioSetup.exe).

### Painel operacional do CNIS — PR #55

- O painel abre após a prévia avulsa e também pode ser consultado para cliente já cadastrado.
- Exibe identificação e origem, resumo preliminar de tempo/carência, vínculos, remunerações, indicadores e pendências; permite consultar significado, efeito, severidade e providência de cada indicador catalogado.
- Distingue salário ausente de valor inválido; consolida remunerações concomitantes por competência e compara com o salário mínimo histórico oficial.
- A área de mínimo/regularização passa a ser a primeira aba exibida e usa situação legível e orientação prática, preservando também o código interno para auditoria.
- A estimativa principal não inclui juros/multa, não emite guia e não otimiza excedentes ou agrupamentos anuais. CI exige confirmação de plano; MEI, facultativo e planos simplificados seguem procedimentos específicos. Conflitos e salários ausentes bloqueiam estimativas indevidas.
- Edição de vínculos/remunerações do cadastro gera histórico antes/depois; no painel de cliente cadastrado, o botão do rodapé apenas atualiza a análise, em vez de abrir o fluxo de correções avulsas.
- PR #55: [painel operacional de análise do CNIS](https://github.com/makivos21-afk/simulador-juridico-previdenciario/pull/55). CI: **818 testes aprovados** e instalador Windows validado.

### Planejamento e projeção
- Análise preliminar de idade, tempo, carência e regras urbanas gerais implementadas, com requisitos e pendências.
- Conversão de tempo especial em comum disponível mediante seleção expressa, com fatores por sexo/grau e limite até 13/11/2019; não acrescenta carência e não reconhece aposentadoria especial.
- Comparação de cenários e histórico de planejamentos com snapshots imutáveis; é possível excluir um planejamento individual sem excluir o cliente e seus documentos.
- Projeção futura mês a mês em modalidades de contribuição **5%, 11% e 20%**, sujeitas a declaração e restrições do enquadramento. O modo de 5% exige enquadramento admitido (MEI ou facultativo de baixa renda, conforme a opção); o de 11% tem limitações próprias. A projeção não lança competências futuras no CNIS real.
- Estimativa de custo e comparação de cenários; não equivale a análise atuarial.
- Triagem e organização documental de atividade especial, rural/híbrida, professor, PcD e incapacidade.

### Bases, relatórios e proteção dos dados
- Bases locais de salário mínimo, teto RGPS, INPC e fatores oficiais MPS com referência temporal.
- Relatórios PDF com premissas e pendências.
- Banco SQLite, CNIS, documentos e backups locais, fora da pasta de instalação.
- Backup com manifesto e hashes; restauração assistida com cópia de segurança anterior e possibilidade de rollback.
- Atualização do aplicativo por instalador oficial publicado na Release; dados locais não devem ser incluídos no pacote nem enviados ao GitHub.

## Validação automatizada da versão publicada

| Verificação | Resultado | Execução |
|---|---|---|
| Suíte Python 3.12 do commit empacotado `70ff8be` | **762 aprovados** | [47865435336](https://github.com/makivos21-afk/simulador-juridico-previdenciario/actions/runs/47865435336) |
| Build Windows e teste de instalação/atualização/desinstalação | **Aprovado** | [47865435323](https://github.com/makivos21-afk/simulador-juridico-previdenciario/actions/runs/47865435323) |
| Auditoria de remunerações com centavos inválidos — PR #49 | **717 aprovados** | [47860742228](https://github.com/makivos21-afk/simulador-juridico-previdenciario/actions/runs/47860742228) |
| Auditoria de bases oficiais na integração — PR #50 | **718 aprovados** | [47861883612](https://github.com/makivos21-afk/simulador-juridico-previdenciario/actions/runs/47861883612) |
| Auditoria de bases oficiais no motor puro — PR #51 | **744 aprovados** | [47863167902](https://github.com/makivos21-afk/simulador-juridico-previdenciario/actions/runs/47863167902) |
| Correção da interface para não truncar valores — PR #52 | **762 aprovados** | [47865435336](https://github.com/makivos21-afk/simulador-juridico-previdenciario/actions/runs/47865435336) |


Os testes cobrem, entre outros temas, leitura e layout do CNIS, OCR, indicadores, pré-cadastro, normalização de datas, projeções de 5/11/20%, motor de cálculo, bases, backup e restauração. A suíte não prova, por si só, a correção de todos os cenários previdenciários.

## Pendências e limites conhecidos

- A RMI não está homologada como cálculo profissional definitivo para todos os cenários. É necessário validar cobertura integral de salários, fatores por referência, marco PBC, tratamento de concomitância, arredondamentos, coeficientes e cada hipótese legal.
- O módulo autônomo de aposentadoria especial foi integrado pelo PR #38, com confirmação profissional separada da conversão para tempo comum. O resultado pós-Reforma permanece preliminar e não calcula RMI. A triagem documental de PPP/LTCAT não reconhece automaticamente exposição. Rural/híbrida, magistério e PcD continuam exigindo módulos específicos e homologação.
- Contribuições abaixo do mínimo, complementação/agrupamento, descarte de salários com revalidação de carência e coeficiente, fator previdenciário, atrasados e regras específicas exigem conferência individual.
- OCR e associação espacial de indicadores podem falhar em PDFs de qualidade baixa, layouts fora dos padrões cobertos ou documentos incompletos. Conferir sempre o PDF original.
- O smoke test Windows não substitui homologação visual/funcional manual em Windows limpo, incluindo pré-cadastro CNIS, atualização sobre versão anterior e fluxos de preservação/exclusão de dados.

## Segurança, integridade e distribuição

- Nunca versionar CNIS real, CPF, nome, NIT, banco de clientes, documentos ou backups.
- Testes devem usar dados sintéticos ou devidamente anonimizados.
- Migrações devem ser aditivas e preservar os bancos existentes.
- A desinstalação padrão deve preservar os dados; exclusão exige confirmação explícita.
- A liberação para produção exige validação jurídica e matemática, bases oficiais corretas para a DIB, e homologação manual dos fluxos em Windows. Um EXE ou uma suíte aprovada isoladamente não satisfaz esses critérios.


## Reconstrução para padrão profissional — início em 05/12/2026

- Criado catálogo único de módulos com status explícito: disponível, parcial ou planejado.
- Navegação reorganizada por áreas: clientes/documentos, concessão/planejamento, revisão/liquidação e bases/gestão.
- Módulos ainda não implementados apresentam escopo e critérios de liberação; não simulam cálculos nem emitem resultados fictícios.
- Painel ganhou atalhos de início de trabalho e descrição atualizada do estado real do produto.
- Plano técnico e etapas: `PLANO_RECONSTRUCAO_PRODUTO.md`.
- Próxima prioridade: tornar cada cálculo um objeto independente do cadastro do segurado, com snapshot dos períodos/salários, configurações legais e memória de cálculo reproduzível.
- Esta entrega é a estrutura inicial da reconstrução. Não transforma os módulos parciais ou planejados em cálculos homologados.


## Estudos de cálculo independentes — nova etapa

- A aplicação publicada utiliza schema 16; estudos vinculados ou avulsos possuem tabela de versões imutáveis das entradas. A confirmação profissional de atividade especial é persistida sem alterar a flag distinta de conversão.
- Cada estudo preserva parâmetros, data de referência, DER, versão do motor e fotografia própria dos dados previdenciários.
- A fotografia mantém perfil previdenciário, vínculos, remunerações e documentos de atividade especial, sem duplicar CPF ou nome completo.
- A fotografia e os parâmetros recebem SHA-256; a leitura informa se os dados armazenados permanecem íntegros.
- Alterações no cadastro após a criação não reescrevem o estudo. Excluir um estudo não exclui o segurado nem seus documentos.
- Estudos podem ser arquivados e têm histórico de metadados, versões e exclusão.
- A interface permite criar estudo vinculado ou avulso, listar, inspecionar, editar vínculos e remunerações, consultar versões e excluir somente o estudo selecionado.
- A edição de vínculos e salários é isolada da base de clientes; cada salvamento cria nova versão e invalida a prévia anterior.
- Estudos vinculados, avulsos e desvinculados após exclusão do cadastro podem executar prévia automática preliminar a partir da fotografia congelada; o resultado é salvo no próprio estudo como EM_ANALISE.
- Estudos avulsos exigem dados pessoais previdenciários mínimos válidos, mas não criam cadastro fictício nem alteram o CNIS original.
- **Limites mantidos:** as bases oficiais ainda não são congeladas integralmente no snapshot; categorias especiais/rurais e outros benefícios precisam de módulos próprios; a RMI definitiva permanece bloqueada até homologação jurídica e matemática por modalidade.


## Estudos avulsos e concomitância — integrados em 06/12/2026

- PR [#35 — executar prévias de estudos avulsos sem cadastro](https://github.com/makivos21-afk/simulador-juridico-previdenciario/pull/35) integrado à branch principal.
- A correção de concomitância e do marco da conversão especial até 13/11/2019, inclusive, foi integrada pelo PR [#36](https://github.com/makivos21-afk/simulador-juridico-previdenciario/pull/36).
- A suíte Python da etapa de cálculo passou com **462 testes**; a compilação e o smoke test de instalação/desinstalação Windows também foram aprovados.
- A etapa posterior de conversão especial foi publicada na Release [v0.9.13-dev-de51014](https://github.com/makivos21-afk/simulador-juridico-previdenciario/releases/tag/v0.9.13-dev-de51014); esta seção registra a validação histórica dos PRs #35 e #36.

## Conversão especial em tempo comum — integrada pelo PR #37

- PR [#37 — integrar conversão especial confirmada ao tempo e à projeção](https://github.com/makivos21-afk/simulador-juridico-previdenciario/pull/37) integrado em 06/12/2026.
- A versão publicada `v0.9.13-dev-73409b1` utiliza schema 16. A conversão especial-em-comum exige categoria ESPECIAL, grau de 15, 20 ou 25 anos e confirmação expressa no editor do vínculo ou do estudo versionado; o reconhecimento especial autônomo permanece uma opção independente.
- Os fatores do art. 70, § 5º, do Decreto 3.048/1999 são aplicados somente ao tempo cumprido até 13/11/2019, inclusive. A carência não recebe acréscimo.
- A escolha é preservada nos snapshots dos estudos, nas projeções e nos relatórios. O instalador atualizado está na Release [v0.9.13-dev-de51014](https://github.com/makivos21-afk/simulador-juridico-previdenciario/releases/tag/v0.9.13-dev-de51014).

## Aposentadoria especial autônoma — integrada pelo PR #38

- PR [#38 — implementar módulo autônomo de aposentadoria especial](https://github.com/makivos21-afk/simulador-juridico-previdenciario/pull/38) integrado à `main` em 06/12/2026; commit `73409b1ffdb00b1a5d535f23c730376b3c866cbe`.
- Motor isolado para direito adquirido até 12/11/2019, transição do art. 21 da EC 103/2019 e regra permanente do art. 19.
- O art. 66 do Decreto 3.048/1999 só converte graus quando nenhum deles atinge individualmente o próprio tempo mínimo. Se mais de um grau atingir o mínimo, a ferramenta apresenta as hipóteses e exige escolha/revisão; sobreposição entre graus diferentes e empate na atividade preponderante bloqueiam a conclusão automática.
- A pontuação do art. 21 soma idade e tempo total de contribuição sem multiplicador especial-em-comum.
- Para direito adquirido de segurados inscritos até 24/07/1991, utiliza a tabela progressiva do art. 142 no ano em que todos os requisitos foram completados; histórico anual incompleto gera pendência, não presunção.
- A confirmação profissional de atividade especial é independente da conversão em tempo comum. Somente vínculo especial revisado, selecionado e com grau 15/20/25 confirmado entra no tempo de exposição; registros antigos recebem confirmação desmarcada.
- PPP/LTCAT e OCR são evidências documentais, não reconhecimento automático. O motor não decide sozinho agente nocivo, limites, metodologia, habitualidade ou EPI/EPC.
- A regra permanente aparece como preliminar em razão do acompanhamento processual da ADI 6.309/STF. Esta entrega não calcula RMI nem homologa enquadramento ou prova.
- **Validação do PR:** 493 testes Python aprovados; compilação do instalador Windows e smoke test de instalação/desinstalação aprovados na execução [47675482165](https://github.com/makivos21-afk/simulador-juridico-previdenciario/actions/runs/47675482165).
- **Validação na `main`:** suíte Python 493/493 aprovada; compilação, instalação, atualização sobre versão anterior, desinstalação com preservação de dados e publicação da Release aprovadas em [47676067605](https://github.com/makivos21-afk/simulador-juridico-previdenciario/actions/runs/47676067605).



## Auditoria integral de cálculos, CNIS e bloqueios — integrada em 06/12/2026

- PR [#39 — auditoria integral: corrigir CNIS, carência, cálculos e bloqueios](https://github.com/makivos21-afk/simulador-juridico-previdenciario/pull/39) foi integrada à `main` em 06/12/2026.
- Commit da integração: `ca67d000cf7a9e82a55131f2da94cac991a9d56c`.
- A suíte passou de 529 testes aprovados e 10 falhas na etapa inicial da auditoria para **549 testes aprovados**, após as correções e regressões.
- As correções incluíram: limites históricos conforme a DER solicitada; proteção contra presumir tempo pós-Reforma sem remuneração válida e categoria conhecida; propagação de pendências de vínculos e salários para tempo, carência, diagnóstico e projeção; bloqueio de competências com duplicidade/conflito; exclusão de salários descartados dos somatórios; tratamento de vínculos sem remuneração; e bloqueio conservador de conversão especial quando há sobreposição de graus diferentes.
- O instalador Windows da integração foi publicado na Release [v0.9.13-dev-ca67d00](https://github.com/makivos21-afk/simulador-juridico-previdenciario/releases/tag/v0.9.13-dev-ca67d00).

## Auditorias integradas — PRs #45 a #52

- **PR #45 — memória da média:** valida fatores MPS como positivos, finitos e dentro do limite aceito; bloqueia fatores ausentes em concomitância; valida teto histórico e salário mínimo em centavos; rejeita divisores inválidos. Suíte: **599 testes aprovados**.
- **PR #46 — aposentadoria especial:** rejeita truncamento de tempo em dias, carência e grau de atividade especial; valida histórico anual do art. 142 sem destruir contagens acumuladas; exige flag booleana. Suíte: **623 testes aprovados**.
- **PR #47 — projeção:** rejeita strings como `"false"` e `"0"` em flags; valida salários, tetos e mínimos como centavos positivos e inteiros; valida competências e datas. Suíte: **681 testes aprovados**.
- **PR #48 — wrapper da projeção:** valida ID, horizonte, salário inicial, declaração e data de referência antes de acessar o banco; remove conversões `int()` que poderiam truncar dados oficiais lidos do banco. Suíte: **704 testes aprovados**.
- **PR #49 — salários do CNIS e motor:** rejeita valores de remuneração fracionários, negativos, booleanos e não finitos em centavos; preserva os demais indicadores da linha; bloqueia a remuneração na média/carência sem excluir o tempo do vínculo; valida a classe `Salario` também para uso direto do motor. Suíte: **717 testes aprovados**.
- **PR #50 — bases oficiais na integração:** valida salário mínimo e teto RGPS locais como valores positivos e inteiros em centavos; retira competências corrompidas dos mapas usados na auditoria e na média. Suíte: **718 testes aprovados**.
- **PR #51 — motor puro:** valida bases oficiais em tempo, carência, soma concomitante e otimizador de descarte; exige piso/teto do benefício como inteiros positivos em centavos em `avaliar_regras`. Suíte: **744 testes aprovados**.
- **PR #52 — interface e editores:** mostra remunerações, contribuições e alíquotas inválidas sem truncar; não preenche o editor com um valor enganoso; exige substituição explícita; bloqueia complementação com base/alíquota inválida. Suíte principal: **762 testes aprovados**.
- Os PRs #45 a #52 endurecem validação, rastreabilidade e bloqueios de dados; não alteram fórmulas legais ou coeficientes. A RMI continua sem homologação jurídica e matemática completa.
- O commit principal empacotado é `70ff8be4e8e1eb94834f0ce019092b1363fed91e`; a Release Windows passou nos testes automatizados de instalação, atualização e desinstalação.


## Pendências críticas para padrão profissional

1. **RMI:** continua bloqueada como cálculo profissional definitivo. Faltam homologação jurídica e matemática de todas as modalidades, bases completas por competência e referência, fator previdenciário, marco do PBC, coeficientes, concomitância e arredondamentos.
2. **Art. 29-C:** regra histórica de pontos/afastamento do fator previdenciário ainda não está implementada de forma autônoma e homologada.
3. **Novembro de 2019:** a implementação separa a contagem diária até 12/11/2019 e a competência integral 11/2019 a partir de 13/11/2019, quando atingido o mínimo, conforme IN PRES/INSS 128/2022, art. 206, §§ 1º e 2º. Testes de regressão cobrem a interpretação atual (12 dias pré-Reforma + 30 dias da competência, ou apenas os 12 dias quando o salário fica abaixo do mínimo). A carência tem exceção própria pelo art. 189, §§ 8º e 9º: empregado, doméstico e avulso com atividade iniciada antes de 14/11/2019 podem contar novembro de 2019 abaixo do mínimo; CI e facultativo não recebem essa exceção, também coberto por testes. **Pendência de homologação:** comparar este resultado de transição com caso oficial de concessão/memória do INSS antes de tratar o total de 42 dias na competência como validação definitiva. Casos com vínculos distintos, remunerações concorrentes e ajustes da competência devem continuar cobertos por testes próprios.
4. **Contribuições individuais/facultativas:** categoria, recolhimento, complementação, agrupamento, competências abaixo do mínimo e carência exigem revisão específica; nem todo recolhimento é automaticamente válido para todo fim.
5. **Benefícios especiais:** reconhecimento de atividade especial, rural/híbrida, professor, PcD, incapacidade, pensão e BPC não estão todos implementados como motores completos de concessão e RMI.
6. **Interface:** os testes automatizados cobrem funções e fluxos simulados, mas ainda é necessário executar homologação visual/manual sistemática em Windows limpo, com diferentes escalas de tela e fluxos completos.
7. **Distribuição:** o executável não tem assinatura digital Authenticode; o Windows pode exibir aviso de editor não reconhecido.

## Critério de liberação

Uma versão só deve ser distribuída quando a suíte completa e a compilação passarem, o instalador for testado em instalação/atualização/desinstalação, os dados locais forem preservados, e cada funcionalidade anunciada tiver casos de referência e revisão própria. Teste aprovado não autoriza anunciar uma modalidade não homologada como pronta. O objetivo é eliminar falhas conhecidas e reduzir regressões; nenhum processo sério garante matematicamente ausência absoluta de defeitos.
