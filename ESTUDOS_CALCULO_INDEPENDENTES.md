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

- Estudos vinculados podem executar uma prévia automática preliminar usando perfil, vínculos, remunerações e documentos congelados.
- Estudos avulsos já podem receber vínculos e remunerações no próprio estudo, mas a execução automática ainda não está liberada. O integrador atual exige uma chave de cliente para consultar dados do perfil; a próxima etapa deverá desacoplar o motor e as consultas de referência dessa chave, sem criar cliente fictício.
- A prévia urbana geral atual trata COMUM e RECOLHIMENTO. Outras categorias ficam registradas e sinalizadas para regras próprias; não são automaticamente reconhecidas como tempo.
- Salário ausente, competência ilegível, baixa confiança, indicadores impeditivos e registros pendentes continuam bloqueados conforme as regras do motor.
- Bases oficiais (salário mínimo, teto, fatores MPS, INPC e regras) ainda são consultadas da base local do aplicativo durante a execução. Elas não estão integralmente congeladas no hash do estudo; por isso a reprodução jurídica/matemática perfeita entre versões do aplicativo ainda depende do versionamento dessas bases.
- A RMI definitiva permanece bloqueada até homologação jurídica, matemática e documental por modalidade.

## Próximas etapas

1. Desacoplar a execução do motor do identificador de cliente e liberar estudos avulsos sem cadastro fictício.
2. Versionar os conjuntos oficiais utilizados por cada cálculo, com fonte, período de cobertura e checksum.
3. Expandir e homologar regras de aposentadoria, benefícios e RMI por modalidade.
4. Gerar memória de cálculo reproduzível que detalhe os vínculos e as competências efetivamente usados, excluídos ou bloqueados.
