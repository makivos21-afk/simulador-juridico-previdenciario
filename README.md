# Simulador Jurídico Previdenciário

Aplicativo desktop local para organização de CNIS e apoio à análise previdenciária do RGPS.

> **Versão de desenvolvimento:** 0.5.0-dev. Ferramenta de apoio e simulação; não substitui análise jurídica, decisão do INSS ou cálculo oficial. A RMI permanece indisponível enquanto as séries históricas oficiais e os módulos jurídicos necessários não estiverem completos e validados.

## Repositório

O código-fonte fica na pasta `SimuladorPrevidenciario/`. O GitHub Actions executa compilação e testes Python a cada alteração nessa pasta.

## Segurança e privacidade

Não publique neste repositório CNIS reais, dados pessoais de segurados, banco SQLite de clientes, backups ou documentos do escritório. Esses arquivos são dados locais e devem permanecer fora do controle de versão.

## Conteúdo atual

- Cadastro de clientes em SQLite local.
- Importação de CNIS PDF pesquisável, com preservação do documento e hash SHA-256.
- Revisão manual de vínculos e competências; itens importados não entram automaticamente no cálculo.
- Prévia de idade, tempo de contribuição, carência e regras urbanas gerais, com alertas de limitações.
- Relatório PDF preliminar.
- Backup completo do SQLite e dos documentos CNIS encontrados.
- Validação do backup: manifesto, hashes, integridade SQLite, caminhos e links simbólicos.
- Restauração assistida: pré-validação, confirmação na interface, backup de segurança automático e revinculação dos documentos por ID.

## Restaurar um backup

Na tela **Visão geral**, use **Restaurar backup** e selecione um ZIP gerado pelo próprio aplicativo. O programa valida o arquivo antes de alterar os dados. A restauração exige que o backup esteja íntegro e sem documentos ausentes ou com hash divergente. Antes de substituir o banco atual, cria uma cópia de segurança automática na pasta local `backups/`.

A restauração substitui a base de clientes e a pasta documental pela versão do ZIP. Guarde o backup externo em local seguro e confira os clientes/documentos após a operação. Não interrompa o programa durante a restauração.

## Limitações conhecidas

- A série de INPC, tetos históricos e tábua de mortalidade ainda não é completa.
- Não liberar RMI, fator previdenciário, atrasados ou descarte como resultado definitivo.
- Professor, especial, PcD, rural/híbrida, benefícios por incapacidade e regras específicas ainda precisam de módulos próprios com fontes e testes jurídicos.
- Atualizações de bases oficiais ainda exigem processo controlado de importação e conferência.
- O instalador Windows/macOS e testes em máquinas limpas ainda não foram concluídos.

## Desenvolvimento

Requisitos: Python 3.12+. Dependências em `SimuladorPrevidenciario/requirements.txt`.

A partir da pasta do projeto:

```bash
python -m pip install -r requirements.txt
python -m pytest -q
python app.py
```

O uso normal da versão final deverá ocorrer pelo instalador nativo, sem exigir que o usuário final instale Python ou rode comandos.
\n\nConsulte [STATUS_DO_PROJETO.md](STATUS_DO_PROJETO.md) para ver o que está implementado e o que ainda depende de homologação.\n

Consulte também [GUIA_DE_BASES_OFICIAIS.md](GUIA_DE_BASES_OFICIAIS.md) para localizar as fontes públicas do INPC, salário mínimo, teto e fatores de atualização. A série oficial do INPC ainda não foi carregada no banco do aplicativo.
