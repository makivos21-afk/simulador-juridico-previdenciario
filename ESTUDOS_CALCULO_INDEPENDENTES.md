# Estudos de cálculo independentes — modelo de dados

## Finalidade

Um mesmo segurado poderá ter vários trabalhos previdenciários simultâneos: concessão, planejamento, revisão e hipóteses de acerto. Cada trabalho precisa manter sua própria fotografia dos fatos utilizados, em vez de depender silenciosamente do estado atual do cadastro.

## Dados persistidos

A tabela estudos_calculo registra:
- cadastro associado opcionalmente (cliente_id pode ser nulo);
- título, modalidade, situação, data de referência, DER e versão do motor;
- parâmetros próprios do estudo;
- fotografia dos dados do segurado, vínculos, remunerações e documentos técnicos;
- resultado da execução, quando houver;
- hash SHA-256 calculado sobre os parâmetros e o JSON da fotografia.

## Integridade e preservação

1. Criar um estudo associado a um cadastro copia os fatos disponíveis na hora da criação.
2. Alterações futuras no cadastro não modificam a fotografia já salva.
3. A fotografia não repete CPF ou nome do cadastro; a relação se mantém pela chave local opcional.
4. Se o cadastro for excluído, o estudo permanece e perde apenas a associação relacional (ON DELETE SET NULL).
5. Excluir um estudo remove somente aquele estudo e registra o evento no histórico de alterações.
6. A leitura recalcula o hash e informa divergência sem tentar corrigir ou reescrever os dados.

## Situações

- RASCUNHO: estudo criado, ainda sem execução concluída.
- EM_ANALISE: estudo em conferência ou com resultado preliminar.
- CONCLUIDO: resultado registrado.
- ARQUIVADO: estudo preservado, fora do fluxo ativo.

## Limite funcional da primeira entrega

A etapa oferece criação, captura, listagem, verificação de integridade, mudança de título/situação e exclusão protegida. Ainda não oferece editor interno de vínculos e remunerações nem executa o motor de cálculo sobre o snapshot congelado. A interface deixa essa limitação explícita para não confundir persistência de estudo com cálculo previdenciário concluído.

## Próximo passo técnico

Criar um executor que receba somente o snapshot e os parâmetros do estudo, além de pacotes de bases oficiais versionados e identificados por hash. O executor deverá produzir memória reproduzível sem reler o CNIS atual e sem alterar o cadastro de origem.