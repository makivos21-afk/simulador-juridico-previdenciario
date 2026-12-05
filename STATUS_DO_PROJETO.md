# Estado atual do projeto — 0.9.13-dev

**Atualização: 05/12/2026.**

## Versão publicada
- Release: [v0.9.13-dev-ba1182c](https://github.com/makivos21-afk/simulador-juridico-previdenciario/releases/tag/v0.9.13-dev-ba1182c).
- Commit principal: `ba1182cc46ed0f4987b09467cf7841d46b81bcab`.
- Instalador Windows: publicado como ativo da Release.
- O pacote passou pela compilação e pelo smoke test automatizado de instalação/desinstalação. A validação não é homologação jurídica/matemática nem substitui teste manual visual em Windows limpo.

## Funcionalidades atualmente integradas

### CNIS, pré-cadastro e auditoria
- Leitura de PDF pesquisável, digitalizado e misto, com OCR local em português.
- Extração de segurado, vínculos, empregadores e identificadores disponíveis no documento, remunerações por competência e indicadores.
- Leitura de blocos tabulares lado a lado, associação posicional/contextual de indicadores e remontagem de códigos quebrados entre linhas.
- Preservação de indicadores desconhecidos, registros ambíguos, ausência de salário legível, origem e referência à página; não inventar valor ou categoria.
- Auditoria de estrutura, datas, sequências, associações, remunerações ausentes/conflitantes, concomitância e indicadores conhecidos; exportação CSV/XLSX.
- Fluxo **Analisar CNIS sem cadastro**: lê o documento, prepara os dados e executa uma prévia preliminar em banco temporário derivado da base local. A prévia não cria cliente no banco principal. O cadastro/importação definitiva ocorre somente após ação explícita do usuário; a prévia pode ser cancelada.
- A prévia automática aceita registros com confiança ALTA ou MÉDIA quando não há bloqueio ou inconsistência impeditiva. Baixa confiança e pendências bloqueantes continuam fora dos cálculos.
- Datas civis exibidas em **DD/MM/AAAA** nas telas e relatórios cobertos; competência mensal em **AAAA-MM**. A persistência usa ISO.

### Planejamento e projeção
- Análise preliminar de idade, tempo, carência e regras urbanas gerais implementadas, com requisitos e pendências.
- Comparação de cenários e histórico de planejamentos com snapshots imutáveis; é possível excluir um planejamento individual sem excluir o cliente e seus documentos.
- Projeção futura mês a mês em modalidades de contribuição **5%, 11% e 20%**, sujeitas a declaração e restrições do enquadramento. O modo de 5% exige enquadramento admitido (MEI ou facultativo de baixa renda, conforme a opção); o de 11% tem limitações próprias. A projeção não lança competências futuras no CNIS real.
- Estimativa de custo e comparação de cenários; não equivale a análise atuarial.
- Triagem e organização documental de atividade especial, rural/híbrida, professor, PcD e incapacidade.

### Bases, relatórios e proteção dos dados
- Bases locais de salário mínimo, teto RGPS, INPC e fatores oficiais MPS com referência temporal.
- Relatórios PDF com premissas e pendências.
- Banco SQLite, CNIS, documentos e backups locais, fora da pasta de instalação.
- Backup com manifesto e hashes; restauração assistida com cópia de segurança anterior e possibilidade de rollback.
- Atualização do aplicativo por instalador oficial publicado na Release; dados locais não devem ser incluídos no pacote nem enviados ao GitHub.

## Validação automatizada da versão publicada

| Verificação | Resultado | Execução |
|---|---|---|
| Suíte Python 3.12 | **431 aprovados, 2 avisos** | [47459967117](https://github.com/makivos21-afk/simulador-juridico-previdenciario/actions/runs/47459967117) |
| Build Windows e teste de instalação/desinstalação | **Aprovado** | [47459966980](https://github.com/makivos21-afk/simulador-juridico-previdenciario/actions/runs/47459966980) |

Os testes cobrem, entre outros temas, leitura e layout do CNIS, OCR, indicadores, pré-cadastro, normalização de datas, projeções de 5/11/20%, motor de cálculo, bases, backup e restauração. A suíte não prova, por si só, a correção de todos os cenários previdenciários.

## Pendências e limites conhecidos

- A RMI não está homologada como cálculo profissional definitivo para todos os cenários. É necessário validar cobertura integral de salários, fatores por referência, marco PBC, tratamento de concomitância, arredondamentos, coeficientes e cada hipótese legal.
- O reconhecimento de atividade especial, rural/híbrida, magistério, PcD e incapacidade ainda exige desenvolvimento e validação específicos; as telas atuais são de triagem/organização documental, não reconhecimento automático definitivo.
- Contribuições abaixo do mínimo, complementação/agrupamento, descarte de salários com revalidação de carência e coeficiente, fator previdenciário, atrasados e regras específicas exigem conferência individual.
- OCR e associação espacial de indicadores podem falhar em PDFs de qualidade baixa, layouts fora dos padrões cobertos ou documentos incompletos. Conferir sempre o PDF original.
- O smoke test Windows não substitui homologação visual/funcional manual em Windows limpo, incluindo pré-cadastro CNIS, atualização sobre versão anterior e fluxos de preservação/exclusão de dados.

## Segurança, integridade e distribuição

- Nunca versionar CNIS real, CPF, nome, NIT, banco de clientes, documentos ou backups.
- Testes devem usar dados sintéticos ou devidamente anonimizados.
- Migrações devem ser aditivas e preservar os bancos existentes.
- A desinstalação padrão deve preservar os dados; exclusão exige confirmação explícita.
- A liberação para produção exige validação jurídica e matemática, bases oficiais corretas para a DIB, e homologação manual dos fluxos em Windows. Um EXE ou uma suíte aprovada isoladamente não satisfaz esses critérios.


## Reconstrução para padrão profissional — início em 05/12/2026

- Criado catálogo único de módulos com status explícito: disponível, parcial ou planejado.
- Navegação reorganizada por áreas: clientes/documentos, concessão/planejamento, revisão/liquidação e bases/gestão.
- Módulos ainda não implementados apresentam escopo e critérios de liberação; não simulam cálculos nem emitem resultados fictícios.
- Painel ganhou atalhos de início de trabalho e descrição atualizada do estado real do produto.
- Plano técnico e etapas: `PLANO_RECONSTRUCAO_PRODUTO.md`.
- Próxima prioridade: tornar cada cálculo um objeto independente do cadastro do segurado, com snapshot dos períodos/salários, configurações legais e memória de cálculo reproduzível.
- Esta entrega é a estrutura inicial da reconstrução. Não transforma os módulos parciais ou planejados em cálculos homologados.


## Estudos de cálculo independentes — schema 14

- Banco SQLite recebeu a tabela estudos_calculo (schema 14), com estudos vinculados a um segurado ou avulsos.
- Cada estudo preserva parâmetros, data de referência, DER, versão do motor e fotografia própria dos dados previdenciários.
- A fotografia do cliente inclui perfil previdenciário, vínculos, remunerações e documentos de atividade especial, sem duplicar CPF no snapshot.
- A fotografia e os parâmetros recebem SHA-256; a leitura informa se os dados armazenados permanecem íntegros.
- Alterações no cadastro após a criação não reescrevem o estudo. Excluir um estudo não exclui o segurado nem seus documentos.
- Estudos podem ser arquivados e têm histórico de metadados e exclusão.
- A interface permite criar estudo vinculado ou avulso, listar, inspecionar e excluir somente o estudo selecionado.
- Estudos vinculados podem executar prévia preliminar a partir do perfil, vínculos, remunerações e documentos técnicos congelados; o resultado é salvo no próprio estudo como EM_ANALISE.
- Estudos avulsos agora executam prévia preliminar diretamente da fotografia pessoal, sem criar cliente fictício; a prévia permanece em análise e não libera RMI.
- Bases oficiais (salário mínimo, teto, fatores MPS, INPC e regras) ainda são consultadas do banco local e precisam de versionamento para reprodução integral.
- Categorias sem regra homologada permanecem sinalizadas e não são convertidas automaticamente em tempo reconhecido.


## Editor versionado dos estudos — integrado à main (schema 14)

- Schema 14 com tabela de versões imutáveis das entradas de cada estudo; estudos anteriores recebem versão inicial na migração.
- Editor de vínculos/períodos e editor de remunerações dentro do estudo; datas civis no formato brasileiro e competências em AAAA-MM.
- Cada alteração salva uma nova versão, registra o motivo e recalcula SHA-256; alterações concorrentes ou fotografia adulterada bloqueiam o salvamento.
- A alteração das entradas invalida o resultado anterior, evitando exibir cálculo baseado em premissas antigas.
- A edição é isolada da base de clientes: as tabelas originais de CNIS, vínculos, remunerações e documentos não são atualizadas.
- Estudos avulsos podem ser estruturados, editados e executar prévia preliminar sem cadastro definitivo; RMI homologada e reprodução integral das bases oficiais seguem pendentes.
- A execução avulsa sem cadastro permanente está implementada neste fluxo e depende da aprovação dos testes de integração e do pacote Windows antes da publicação.
