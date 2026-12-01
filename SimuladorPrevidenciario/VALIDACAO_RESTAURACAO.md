# Validação da restauração assistida

Esta alteração reúne a validação técnica da restauração de backups.

## Cobertura automatizada prevista

O fluxo do GitHub Actions deve:
1. Instalar as dependências em Python 3.12.
2. Compilar os módulos da aplicação.
3. Executar os testes com pytest.

Os testes novos cobrem:
- Integridade do ZIP e do SQLite.
- Validação SHA-256 dos documentos.
- Bloqueio de caminhos inseguros.
- Correspondência entre o manifesto e os registros documentais do banco.
- Restauração e atualização dos caminhos locais dos documentos.
- Criação do backup de segurança anterior à substituição.
- Reversão para os dados anteriores quando a inicialização falhar.

## Critério para distribuição

Não distribuir o instalador como versão estável antes de:
- obter aprovação do fluxo automatizado;
- realizar teste de restauração em cópia descartável no Windows;
- confirmar a preservação dos dados locais em uma desinstalação de teste.

A automação não envia dados pessoais, CNIS ou banco de clientes para o GitHub.
