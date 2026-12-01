# Etapa 4 — Interface desktop integrada

## Entregue nesta etapa

- Janela desktop com navegação por painel lateral.
- Cadastro, edição, busca, seleção e exclusão de clientes.
- Importação de PDF CNIS para o cliente selecionado.
- Bloqueio de importação quando o CPF identificado no extrato diverge do CPF do cadastro.
- Preservação do documento original, hash SHA-256, dados estruturados e avisos de leitura.
- Listagem e revisão manual de vínculos, com marcação C/E, categoria, datas, indicadores, atividade especial, rural, magistério e PcD.
- Listagem e revisão manual de competências, salários, contribuição, data de pagamento e indicadores.
- Histórico de alterações para operações de revisão pela interface.
- Migração SQLite aditiva para os campos de data de pagamento, valor de contribuição e tipo de lançamento.
- Tela de bases que identifica expressamente os conjuntos incompletos.
- Tela de planejamento com prévia de idade, tempo e carência usando somente vínculos C e remunerações revisadas.
- Identificação da primeira filiação encontrada no CNIS, separando a data extraída da data confirmada após revisão.
- Regras anuais de pontos e idade progressiva de 2026 a 2033 gravadas no SQLite com fundamento na EC 103/2019 e fonte oficial do MPS/INSS.
- Consulta das fontes registradas na tela de bases, com abertura do endereço oficial pelo navegador.

## Segurança de dados e tratamento do CNIS

A importação não inclui automaticamente vínculos ou remunerações no cálculo. Os registros começam com status pendente e o vínculo fica fora da simulação até revisão manual. PDF sem texto pesquisável não é convertido por OCR nesta versão. O arquivo bruto e os avisos de extração permanecem registrados para conferência.

O mesmo objeto de banco de dados utilizado pela interface é passado ao leitor CNIS, evitando gravar dados em um segundo caminho SQLite quando houver configuração customizada.

## Limitações atuais

Esta é uma interface integrada de desenvolvimento, não a versão final instalável. A tela de cálculo permanece deliberadamente bloqueada para resultados definitivos. O núcleo matemático tem testes preliminares, mas ainda não cobre todas as modalidades previdenciárias, índices históricos integrais, fator previdenciário completo, descarte com revalidação jurídica, DIB e atrasados.

As tabelas que acompanham o banco ainda são amostras incompletas. O cronograma anual de pontos/idade progressiva (2026–2033) está registrado como conjunto específico com fonte normativa e fonte de atualização oficial; INPC, tetos históricos e tábua de mortalidade permanecem incompletos e não podem ser tratados como série suficiente para cálculo de RMI.

## Testes executados

- Compilação dos módulos Python.
- Testes do motor de cálculo já existentes.
- Testes novos de migração SQLite, persistência do CNIS, bloqueio de duplicidade, preservação de contribuição sem salário identificado, leitura de requisitos anuais com fonte e funções de apresentação.
- Teste de abertura e navegação das telas em ambiente gráfico virtual (smoke test).

A interface gráfica ainda precisa de teste visual em Windows e macOS antes do empacotamento final. A instalação do usuário ficará para a entrega integrada, conforme a decisão do projeto.

## Complemento da etapa — relatório PDF e precisão da idade

- A tela de planejamento agora oferece exportação de relatório PDF por cliente.
- O relatório apresenta os dados cadastrais, data de referência, idade em anos/meses/dias, tempo e carência identificados, primeira filiação extraída e confirmada, regras gerais examinadas, vínculos marcados para análise, pendências, limitações e fontes registradas.
- O documento identifica expressamente que a RMI não foi calculada e que a triagem não substitui análise documental/jurídica ou decisão do INSS.
- Corrigida a decomposição da idade em anos, meses e dias completos para evitar exibir dias desde o último aniversário junto com meses já contabilizados.
- O gerador de PDF usa fontes Unicode e foi renderizado e inspecionado em duas páginas no teste de qualidade.
- Foram adicionados testes para cálculo exato da idade, backup e exportação do PDF.

## Testes mais recentes

- `python -m py_compile database.py leitor_cnis.py motor_calculo.py integracao_calculos.py gerador_pdf.py app.py`
- `python -m pytest -q` — 21 testes aprovados.
- Smoke test gráfico percorreu as sete telas principais sob servidor gráfico virtual.

Ainda não houve teste de instalação no Windows/macOS nem empacotamento final. O relatório PDF já foi integrado ao código, mas permanece limitado aos módulos e às séries de dados efetivamente implementados.

## Preservação de documentos e backup completo

- Na importação, o CNIS original é copiado para a pasta documental dentro da área de dados local do aplicativo, organizada por cliente.
- A cópia é conferida por SHA-256 contra o mesmo arquivo lido pelo parser; se o documento mudar entre leitura e gravação, a importação é bloqueada.
- A tela de documentos permite abrir o PDF armazenado no visualizador padrão do sistema.
- O backup completo é um arquivo ZIP com cópia consistente do SQLite, PDFs CNIS localizados, manifesto com IDs/caminhos/hashes e instrução de conteúdo.
- O pacote registra documentos que estavam ausentes ou divergentes no momento do backup em vez de afirmar que foram preservados.
- O backup completo ainda não inclui um assistente de restauração automática; a rotina de restauração/revinculação de documentos será tratada antes da versão final.
- A prévia somente conta vínculos marcados C quando também estiverem com status REVISADO. Vínculos C pendentes continuam aparecendo como alerta e não entram no tempo contado.

## Complemento posterior — restauração assistida de backup

- Implementada a função de restauração chamada pela interface desktop.
- Antes da troca, a rotina valida o ZIP, o manifesto, os hashes dos PDFs, a integridade do SQLite e a correspondência entre os IDs de documentos do banco e do manifesto.
- A rotina cria backup de segurança dos dados atuais, quando há banco local e a opção está habilitada.
- Arquivos são preparados em pasta temporária dentro do diretório de dados; não é usado o método de extração direta do ZIP.
- O caminho de cada PDF é atualizado no banco para o novo diretório local.
- Se a instalação do banco restaurado ou a reaplicação das migrações falhar, a rotina tenta devolver o banco e a pasta documental anteriores.
- O usuário precisa confirmar a substituição pela interface. A validação isolada não altera dados.

### Testes adicionados

- Backup válido com conferência de hash e SQLite.
- Rejeição de caminho inseguro, arquivo inválido e hash divergente.
- Rejeição de manifesto que omite documento registrado no banco.
- Restauração com atualização do caminho documental.
- Criação do backup de segurança anterior.
- Rollback de banco e documentos quando a inicialização da base restaurada falha.
- Preservação dos dados atuais quando a validação reprova.

A restauração ainda precisa passar pela execução automatizada no GitHub e por teste manual controlado no Windows antes da distribuição final.
