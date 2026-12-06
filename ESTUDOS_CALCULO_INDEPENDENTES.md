# Estudos de cálculo independentes — modelo de dados

## Finalidade

Um segurado poderá ter vários trabalhos previdenciários simultâneos: concessão, planejamento, revisão e hipóteses de acerto. Cada trabalho mantém sua própria fotografia dos fatos utilizados, independente do estado atual do cadastro.

## Dados persistidos

A tabela `estudos_calculo` registra:
- cadastro associado opcionalmente (`cliente_id` pode ser nulo);
- título, modalidade, situação, data de referência, DER e versão do motor;
- parâmetros próprios do estudo;
- fotografia do perfil previdenciário, vínculos, remunerações e documentos técnicos;
- resultado da execução, quando houver;
- SHA-256 dos parâmetros e da fotografia de entrada.

A tabela `estudos_calculo_versoes` preserva cada versão das entradas:
- número sequencial e motivo da alteração;
- parâmetros e fotografia completos de cada versão;
- hash SHA-256 próprio e data de criação;
- versões anteriores não são sobrescritas quando o advogado corrige dados.

## Edição e integridade

1. Criar um estudo associado copia os fatos disponíveis no momento da criação.
2. Estudos avulsos podem ser criados sem cliente, CPF ou cadastro definitivo.
3. O editor de vínculos/períodos e o editor de remunerações alteram somente a fotografia do estudo.
4. Datas civis são apresentadas no formato brasileiro `DD/MM/AAAA`; a persistência continua em ISO. Competências usam `AAAA-MM`.
5. Cada salvamento cria nova versão e registra o motivo; versões anteriores permanecem consultáveis.
6. O salvamento exige o hash esperado da versão atual. Uma edição concorrente ou uma fotografia adulterada bloqueia a gravação.
7. Quando as entradas mudam, o resultado anterior é invalidado e a situação volta para RASCUNHO.
8. Excluir um vínculo dentro do estudo remove também remunerações e documentos técnicos associados naquela fotografia; os registros originais permanecem intactos.
9. Alterações futuras no cadastro não modificam os estudos já salvos.
10. A fotografia não repete CPF ou nome completo; a associação local opcional é mantida pela chave do cadastro.
11. Se o cadastro for excluído, o estudo permanece e perde apenas a associação relacional (`ON DELETE SET NULL`).
12. Excluir um estudo remove somente aquele estudo e suas versões, com registro no histórico de alterações.

## Situações

- RASCUNHO: estudo criado ou entradas editadas, ainda sem resultado válido.
- EM_ANALISE: existe resultado preliminar em conferência.
- CONCLUIDO: resultado registrado, apenas quando o fluxo permitir conclusão.
- ARQUIVADO: estudo preservado, fora do fluxo ativo.

## Execução e limites atuais

- Estudos vinculados, avulsos e desvinculados após a exclusão do cadastro podem executar uma prévia automática preliminar usando a fotografia congelada do perfil, vínculos, remunerações e documentos.
- A execução avulsa exige os dados previdenciários necessários na fotografia, inclusive data de nascimento e sexo válido para as regras avaliadas. Dados ausentes não são presumidos.
- O motor aceita a ausência de `cliente_id` somente quando recebe fotografias explícitas do segurado e do CNIS. Não cria cliente temporário ou fictício. Estudos vinculados continuam validando a correspondência entre cliente e registros.
- A prévia avulsa usa cópias em memória dos registros; não grava alterações nas tabelas originais de clientes, vínculos e remunerações. O resultado preliminar é salvo no estudo e permanece em `EM_ANALISE`.
- A prévia de tempo comum trata COMUM e RECOLHIMENTO. Vínculos ESPECIAIS entram de data a data; o advogado pode selecionar expressamente a conversão em tempo comum, desde que informe o grau de 15, 20 ou 25 anos após conferência documental. A conversão usa os fatores legais e somente períodos até 13/11/2019, inclusive. A carência não recebe acréscimo.
- A confirmação de conversão especial em tempo comum e a confirmação profissional de atividade especial são opções independentes. A primeira altera o tempo comum dentro dos limites legais; a segunda alimenta o módulo autônomo de aposentadoria especial após revisão expressa, inclusão do vínculo e grau 15/20/25 válido. Nenhuma das duas opções substitui o reconhecimento administrativo ou judicial.
- A confirmação profissional de atividade especial integra a fotografia imutável e o hash SHA-256; alterações geram nova versão e não alteram o vínculo original do cadastro. Vínculos importados automaticamente, pendentes ou excluídos da simulação não entram como tempo especial reconhecido.
- Salário ausente, competência ilegível, baixa confiança, indicadores impeditivos e registros pendentes continuam bloqueados conforme as regras do motor.
- Bases oficiais (salário mínimo, teto, fatores MPS, INPC e regras) ainda são consultadas da base local do aplicativo durante a execução. Elas não estão integralmente congeladas no hash do estudo; por isso a reprodução jurídica/matemática perfeita entre versões do aplicativo ainda depende do versionamento dessas bases.
- A RMI definitiva permanece bloqueada até homologação jurídica, matemática e documental por modalidade.
- A conversão especial confirmada ao tempo comum foi integrada pelo PR [#37](https://github.com/makivos21-afk/simulador-juridico-previdenciario/pull/37), preservada na migração para schema 16, com fatores legais, limite de 13/11/2019 e persistência em snapshots e projeções.
- O módulo autônomo de aposentadoria especial foi integrado à `main` pelo PR [#38](https://github.com/makivos21-afk/simulador-juridico-previdenciario/pull/38), com schema 16 e opção independente de confirmação profissional. A versão publicada `v0.9.13-dev-73409b1` já incorpora essa migração.
- O módulo separa direito adquirido (até 12/11/2019), transição do art. 21 da EC 103/2019 e regra permanente do art. 19. Antes de aplicar o art. 66 do Decreto 3.048/1999, verifica se algum grau atingiu isoladamente seu tempo mínimo; se vários graus o atingirem, bloqueia a escolha automática e apresenta as hipóteses para revisão.
- Se nenhum grau atingir o tempo mínimo individual, o art. 66 permite a conversão entre graus conforme a atividade preponderante. Períodos concomitantes do mesmo grau são unificados; sobreposição de graus diferentes e empate na preponderância bloqueiam o cálculo automático.
- A pontuação do art. 21 usa idade e tempo total de contribuição em dias, incluindo tempos comum e especial, sem fator de conversão especial-em-comum.
- Para direito adquirido e segurados inscritos até 24/07/1991, o motor consulta a tabela progressiva do art. 142 da Lei 8.213/1991 no ano em que os requisitos especiais e a carência foram completados. O integrador entrega a carência acumulada por ano; histórico ausente gera pendência, não presunção. Para filiação posterior e regras pós-Reforma, a carência considerada é de 180 contribuições.
- A ADI 6.309/STF afastou a idade mínima do art. 19; o resultado pós-Reforma é apresentado como preliminar, com os embargos de declaração sob monitoramento. O módulo não calcula RMI.
- A execução de estudos avulsos sem cadastro foi integrada pelo PR [#35](https://github.com/makivos21-afk/simulador-juridico-previdenciario/pull/35). A correção da contagem de concomitância está integrada pelo PR [#36](https://github.com/makivos21-afk/simulador-juridico-previdenciario/pull/36).

## Integração do módulo autônomo — PR #38

- Integrado à branch principal em 06/12/2026, com schema 16.
- A confirmação profissional de atividade especial permanece independente da conversão especial-em-comum e é preservada na fotografia versionada e no hash SHA-256.
- A análise contempla direito adquirido, transição do art. 21 e regra permanente preliminar do art. 19; não calcula RMI e não substitui o reconhecimento administrativo/judicial.
- A suíte Python passou com 493 testes; o instalador Windows compilou, atualizou instalação anterior, preservou o banco SQLite de teste e passou pela desinstalação. A Release `v0.9.13-dev-73409b1` foi publicada: https://github.com/makivos21-afk/simulador-juridico-previdenciario/releases/tag/v0.9.13-dev-73409b1.

## Próximas etapas

1. Versionar os conjuntos oficiais utilizados por cada cálculo, com fonte, período de cobertura e checksum.
2. Expandir e homologar regras de aposentadoria, benefícios e RMI por modalidade.
3. Gerar memória de cálculo reproduzível que detalhe os vínculos e as competências efetivamente usados, excluídos ou bloqueados.
