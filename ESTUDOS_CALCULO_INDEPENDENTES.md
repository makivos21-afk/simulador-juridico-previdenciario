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

A etapa oferece criação, captura, listagem, verificação de integridade, mudança de título/situação, exclusão protegida e prévia preliminar para estudos vinculados. A prévia usa o perfil e as listas de vínculos/remunerações/documentos congeladas, e grava o resultado no próprio estudo como EM_ANALISE. Estudos avulsos ainda não podem ser executados porque não existe editor interno de períodos e salários. A RMI definitiva continua bloqueada.

## Próximo passo técnico

Criar editor de períodos/remunerações para estudos avulsos e versionar também as bases oficiais utilizadas por cada execução. A próxima evolução deverá identificar hashes e coberturas das séries de teto, salário mínimo, fatores MPS e regras jurídicas, além de permitir reproduzir a memória sem consultar versões posteriores.