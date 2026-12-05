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
- A prévia urbana geral atual trata COMUM e RECOLHIMENTO. Outras categorias ficam registradas e sinalizadas para regras próprias; não são automaticamente reconhecidas como tempo.
- Salário ausente, competência ilegível, baixa confiança, indicadores impeditivos e registros pendentes continuam bloqueados conforme as regras do motor.
- Bases oficiais (salário mínimo, teto, fatores MPS, INPC e regras) ainda são consultadas da base local do aplicativo durante a execução. Elas não estão integralmente congeladas no hash do estudo; por isso a reprodução jurídica/matemática perfeita entre versões do aplicativo ainda depende do versionamento dessas bases.
- A RMI definitiva permanece bloqueada até homologação jurídica, matemática e documental por modalidade.
- A mudança está no PR [#35 — executar prévias de estudos avulsos sem cadastro](https://github.com/makivos21-afk/simulador-juridico-previdenciario/pull/35), ainda aguardando CI Windows e integração à branch principal. Suíte Python na branch: **457 testes aprovados**.

## Próximas etapas

1. Versionar os conjuntos oficiais utilizados por cada cálculo, com fonte, período de cobertura e checksum.
2. Expandir e homologar regras de aposentadoria, benefícios e RMI por modalidade.
3. Gerar memória de cálculo reproduzível que detalhe os vínculos e as competências efetivamente usados, excluídos ou bloqueados.
