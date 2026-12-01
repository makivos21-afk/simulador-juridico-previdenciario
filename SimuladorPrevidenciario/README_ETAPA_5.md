# Etapa 5 — Backup e restauração assistida

## Entregue

- Validação prévia de ZIP: estrutura, tamanho total, nomes duplicados, caminhos perigosos, links simbólicos, hash dos CNIS e integridade do SQLite.
- Restauração em pasta temporária, sem extração direta sobre os dados atuais.
- Revinculação dos documentos por `documento_id` e `cliente_id`, atualizando os caminhos para a pasta documental local.
- Consolidação do banco restaurado antes da substituição.
- Backup automático dos dados atuais antes da restauração, por padrão.
- Troca do banco e da pasta documental com tentativa de rollback se a substituição falhar.
- Botão **Restaurar backup** na tela Visão geral, com pré-validação e confirmação explícita.
- Migrações aditivas e seleção do primeiro cliente após a restauração.

## Limites de segurança

A restauração só prossegue com backup marcado como íntegro e completo. Se houver CNIS ausente, hash divergente ou estrutura inválida, a operação é bloqueada antes de alterar o banco local. O backup de segurança é gravado em `<pasta de dados>/backups/`.

A rotina não deve ser usada simultaneamente por duas instâncias do aplicativo. Feche outras instâncias antes de restaurar. Em falha de disco ou interrupção de energia, confira a cópia de segurança antes de nova tentativa.

## Testes adicionados

- Restauração banco/documento e atualização do caminho documental.
- Bloqueio de backup com hash divergente sem alterar o banco atual.
- Criação do backup de segurança anterior.
- A validação de backup inclui teste de path traversal, arquivo não ZIP e hash divergente.

## Ainda não concluído

- Teste em Windows/macOS com arquivos reais e bases grandes.
- Teste de interrupção forçada durante troca de diretórios e arquivos em sistemas de arquivos distintos.
- Interface de escolha entre restaurar somente banco ou banco + documentos (atualmente a operação é completa).
- Assinatura digital e criptografia do backup em repouso.
