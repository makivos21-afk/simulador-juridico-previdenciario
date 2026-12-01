# Simulador Jurídico Previdenciário — versão 0.5.0-dev

Aplicativo desktop local para organizar CNIS e apoiar a análise previdenciária do RGPS. É ferramenta de triagem e simulação: não reconhece vínculos perante o INSS, não concede benefícios e não substitui análise jurídica ou cálculo oficial.

## O que está implementado no código

- Banco SQLite local, cadastro de clientes, vínculos, remunerações, documentos e histórico de alterações.
- Leitor de PDF CNIS pesquisável, com texto bruto, indicadores, avisos, hash do arquivo e preservação do PDF original.
- Preservação de competências em tabelas de remunerações/contribuições mesmo quando o salário não está legível; o valor fica ausente, com confiança baixa e revisão pendente, sem participar automaticamente dos cálculos.
- Importação de vínculos e competências pendentes de revisão; os registros não entram automaticamente nos cálculos.
- Interface desktop com telas de clientes, vínculos, competências, documentos, bases jurídicas e planejamento.
- Edição e auditoria de dados, inclusive classificação C/E, datas, categorias, indicadores e salários.
- Prévia conservadora de idade, tempo, carência e regras urbanas gerais.
- Soma de remunerações concomitantes por competência para carência e média, com aplicação do teto mensal disponível e bloqueio quando faltam índices, tetos ou ajustes ao mínimo.
- Catálogo normativo e jurisprudencial com fonte, dispositivo, versão, vigência, força jurídica e situação de homologação.
- Importador CSV versionado para INPC, salário mínimo, teto RGPS e tábua de mortalidade; valida cobertura declarada, fonte, checksum e duplicidades.
- Importador de planilhas XLSX de fatores oficiais do MPS por mês de referência da DIB, com validação da série desde 07/1994, backup de segurança e rejeição de lacunas; a planilha real de referência 11/2026 foi validada no GitHub Actions com 388 competências, de 07/1994 a 10/2026.
- Prévia separa DER, DIB e fim provisório do PBC. O PBC geral usa, por ora, o mês anterior à DER; outros marcos legais (DAT, DII, acidente ou aquisição do direito) ainda exigem parametrização e revisão.
- A interface pode gerar e aplicar diretamente um pacote de bases gerais usando IBGE/SIDRA e BCB/SGS, com importação transacional, SHA-256 e backup integral de banco/documentos. O fluxo de ZIP manual permanece disponível.
- Triagem de benefícios por incapacidade (31, 32, 91 e 92), com alerta separado para recolhimentos facultativos concomitantes; não há reconhecimento automático.
- Relatório PDF preliminar por cliente.
- Backup completo do banco e documentos CNIS, com manifesto e hashes.
- Validação e restauração assistida de backup, com cópia de segurança anterior, atualização dos caminhos dos documentos e tentativa de rollback.

## Local dos dados

Os dados do escritório ficam fora da pasta de instalação:

- Windows: %LOCALAPPDATA%\SimuladorPrevidenciario\
- macOS: ~/Library/Application Support/SimuladorPrevidenciario/
- Linux: ~/.local/share/SimuladorPrevidenciario/

O banco, os CNIS, os documentos e os backups não devem ser enviados ao GitHub. O aplicativo funciona localmente; atualização de séries oficiais depende de importação e conferência controladas.

## Instalação e distribuição

A configuração Inno Setup e o script de empacotamento Windows estão em installer/. O script executa compilação e testes antes de gerar o instalador. O instalador está preparado para criar atalho no Menu Iniciar e, opcionalmente, na Área de Trabalho; na desinstalação, preserva os dados por padrão e exige duas confirmações para apagá-los.

O workflow package-release.yml prepara artefatos Windows e macOS por execução manual ou tag de versão. Em 01/12/2026, o instalador Windows 0.5.0-dev foi gerado com sucesso e publicado no artefato da [execução 46729082578](https://github.com/makivos21-afk/simulador-juridico-previdenciario/actions/runs/46729082578). Ainda faltam testes de instalação, atualização e desinstalação em Windows limpo. O pacote macOS dessa execução ainda não foi concluído. Não considerar o instalador homologado para distribuição até esses testes.

## O que ainda impede uma versão previdenciária definitiva

- RMI e correção monetária histórica completa por competência; cada mês de referência MPS precisa ser atualizado/importado e validado.
- Fator previdenciário com tábua IBGE integral e parâmetros legais por DER.
- Validação completa de direito adquirido, regra 85/95 histórica e todas as transições.
- Professor, aposentadoria especial, PcD, rural/híbrida e benefícios por incapacidade como módulos completos de cálculo.
- Complementação e agrupamento de contribuições abaixo do mínimo.
- Descarte de salários com revalidação de carência, coeficiente e melhor benefício.
- Complementação/agrupamento abaixo do mínimo, descarte com revalidação de carência e coeficiente, DIB, cálculo de atrasados e atualização de valores devidos.
- Importação e conferência de séries oficiais históricas completas.
- Validação do leitor em diferentes leiautes reais e pesquisáveis de CNIS; OCR ainda não está implementado.
- Testes de interface e instalação/desinstalação em Windows/macOS, incluindo cenários de falha e atualização.

## Desenvolvimento

Requisitos de desenvolvimento: Python 3.12+. Dependências em requirements.txt.

Na pasta SimuladorPrevidenciario:

```bash
python -m pip install -r requirements.txt
python -m pytest -q
python app.py
```

A versão final deverá ser usada pelo instalador nativo, sem exigir que o usuário instale Python ou execute comandos.
