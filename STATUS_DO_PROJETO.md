# Estado atual do projeto — 0.9.13-dev

**Atualização: 06/12/2026.**

## Versão publicada
- Release: [v0.9.13-dev-de51014](https://github.com/makivos21-afk/simulador-juridico-previdenciario/releases/tag/v0.9.13-dev-de51014).
- Commit principal integrado: `73409b1ffdb00b1a5d535f23c730376b3c866cbe`.
- Release atual: [v0.9.13-dev-73409b1](https://github.com/makivos21-afk/simulador-juridico-previdenciario/releases/tag/v0.9.13-dev-73409b1), publicada em 06/12/2026 com schema 16 e o módulo autônomo de aposentadoria especial.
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
- Conversão de tempo especial em comum disponível mediante seleção expressa, com fatores por sexo/grau e limite até 13/11/2019; não acrescenta carência e não reconhece aposentadoria especial.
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
| Suíte Python 3.12 do commit integrado | **493 aprovados** | [47676067674](https://github.com/makivos21-afk/simulador-juridico-previdenciario/actions/runs/47676067674) |
| Build Windows e teste de instalação/desinstalação da versão atual | **Aprovado** | [47676067605](https://github.com/makivos21-afk/simulador-juridico-previdenciario/actions/runs/47676067605) |

Os testes cobrem, entre outros temas, leitura e layout do CNIS, OCR, indicadores, pré-cadastro, normalização de datas, projeções de 5/11/20%, motor de cálculo, bases, backup e restauração. A suíte não prova, por si só, a correção de todos os cenários previdenciários.

## Pendências e limites conhecidos

- A RMI não está homologada como cálculo profissional definitivo para todos os cenários. É necessário validar cobertura integral de salários, fatores por referência, marco PBC, tratamento de concomitância, arredondamentos, coeficientes e cada hipótese legal.
- O módulo autônomo de aposentadoria especial foi integrado pelo PR #38, com confirmação profissional separada da conversão para tempo comum. O resultado pós-Reforma permanece preliminar e não calcula RMI. A triagem documental de PPP/LTCAT não reconhece automaticamente exposição. Rural/híbrida, magistério e PcD continuam exigindo módulos específicos e homologação.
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


## Estudos de cálculo independentes — nova etapa

- A aplicação publicada utiliza schema 16; estudos vinculados ou avulsos possuem tabela de versões imutáveis das entradas. A confirmação profissional de atividade especial é persistida sem alterar a flag distinta de conversão.
- Cada estudo preserva parâmetros, data de referência, DER, versão do motor e fotografia própria dos dados previdenciários.
- A fotografia mantém perfil previdenciário, vínculos, remunerações e documentos de atividade especial, sem duplicar CPF ou nome completo.
- A fotografia e os parâmetros recebem SHA-256; a leitura informa se os dados armazenados permanecem íntegros.
- Alterações no cadastro após a criação não reescrevem o estudo. Excluir um estudo não exclui o segurado nem seus documentos.
- Estudos podem ser arquivados e têm histórico de metadados, versões e exclusão.
- A interface permite criar estudo vinculado ou avulso, listar, inspecionar, editar vínculos e remunerações, consultar versões e excluir somente o estudo selecionado.
- A edição de vínculos e salários é isolada da base de clientes; cada salvamento cria nova versão e invalida a prévia anterior.
- Estudos vinculados, avulsos e desvinculados após exclusão do cadastro podem executar prévia automática preliminar a partir da fotografia congelada; o resultado é salvo no próprio estudo como EM_ANALISE.
- Estudos avulsos exigem dados pessoais previdenciários mínimos válidos, mas não criam cadastro fictício nem alteram o CNIS original.
- **Limites mantidos:** as bases oficiais ainda não são congeladas integralmente no snapshot; categorias especiais/rurais e outros benefícios precisam de módulos próprios; a RMI definitiva permanece bloqueada até homologação jurídica e matemática por modalidade.


## Estudos avulsos e concomitância — integrados em 06/12/2026

- PR [#35 — executar prévias de estudos avulsos sem cadastro](https://github.com/makivos21-afk/simulador-juridico-previdenciario/pull/35) integrado à branch principal.
- A correção de concomitância e do marco da conversão especial até 13/11/2019, inclusive, foi integrada pelo PR [#36](https://github.com/makivos21-afk/simulador-juridico-previdenciario/pull/36).
- A suíte Python da etapa de cálculo passou com **462 testes**; a compilação e o smoke test de instalação/desinstalação Windows também foram aprovados.
- A etapa posterior de conversão especial foi publicada na Release [v0.9.13-dev-de51014](https://github.com/makivos21-afk/simulador-juridico-previdenciario/releases/tag/v0.9.13-dev-de51014); esta seção registra a validação histórica dos PRs #35 e #36.

## Conversão especial em tempo comum — integrada pelo PR #37

- PR [#37 — integrar conversão especial confirmada ao tempo e à projeção](https://github.com/makivos21-afk/simulador-juridico-previdenciario/pull/37) integrado em 06/12/2026.
- A versão publicada `v0.9.13-dev-73409b1` utiliza schema 16. A conversão especial-em-comum exige categoria ESPECIAL, grau de 15, 20 ou 25 anos e confirmação expressa no editor do vínculo ou do estudo versionado; o reconhecimento especial autônomo permanece uma opção independente.
- Os fatores do art. 70, § 5º, do Decreto 3.048/1999 são aplicados somente ao tempo cumprido até 13/11/2019, inclusive. A carência não recebe acréscimo.
- A escolha é preservada nos snapshots dos estudos, nas projeções e nos relatórios. O instalador atualizado está na Release [v0.9.13-dev-de51014](https://github.com/makivos21-afk/simulador-juridico-previdenciario/releases/tag/v0.9.13-dev-de51014).

## Aposentadoria especial autônoma — integrada pelo PR #38

- PR [#38 — implementar módulo autônomo de aposentadoria especial](https://github.com/makivos21-afk/simulador-juridico-previdenciario/pull/38) integrado à `main` em 06/12/2026; commit `73409b1ffdb00b1a5d535f23c730376b3c866cbe`.
- Motor isolado para direito adquirido até 12/11/2019, transição do art. 21 da EC 103/2019 e regra permanente do art. 19.
- O art. 66 do Decreto 3.048/1999 só converte graus quando nenhum deles atinge individualmente o próprio tempo mínimo. Se mais de um grau atingir o mínimo, a ferramenta apresenta as hipóteses e exige escolha/revisão; sobreposição entre graus diferentes e empate na atividade preponderante bloqueiam a conclusão automática.
- A pontuação do art. 21 soma idade e tempo total de contribuição sem multiplicador especial-em-comum.
- Para direito adquirido de segurados inscritos até 24/07/1991, utiliza a tabela progressiva do art. 142 no ano em que todos os requisitos foram completados; histórico anual incompleto gera pendência, não presunção.
- A confirmação profissional de atividade especial é independente da conversão em tempo comum. Somente vínculo especial revisado, selecionado e com grau 15/20/25 confirmado entra no tempo de exposição; registros antigos recebem confirmação desmarcada.
- PPP/LTCAT e OCR são evidências documentais, não reconhecimento automático. O motor não decide sozinho agente nocivo, limites, metodologia, habitualidade ou EPI/EPC.
- A regra permanente aparece como preliminar em razão do acompanhamento processual da ADI 6.309/STF. Esta entrega não calcula RMI nem homologa enquadramento ou prova.
- **Validação do PR:** 493 testes Python aprovados; compilação do instalador Windows e smoke test de instalação/desinstalação aprovados na execução [47675482165](https://github.com/makivos21-afk/simulador-juridico-previdenciario/actions/runs/47675482165).
- **Validação na `main`:** suíte Python 493/493 aprovada; compilação, instalação, atualização sobre versão anterior, desinstalação com preservação de dados e publicação da Release aprovadas em [47676067605](https://github.com/makivos21-afk/simulador-juridico-previdenciario/actions/runs/47676067605).



## Auditoria integral de cálculos, CNIS e bloqueios — iniciada em 06/12/2026

- PR [#39 — auditoria de regras, cálculos, CNIS, projeções e bloqueios](https://github.com/makivos21-afk/simulador-juridico-previdenciario/pull/39) está aberta na branch `audit/full-previdenciario-20261206`; não está integrada à `main` nem à Release publicada.
- Corrigida a padronização de anos RGPS para 365 dias, com cálculo da pontuação por idade e tempo em dias. A aplicação conserva datas ISO no banco e apresenta datas civis DD/MM/AAAA nas telas cobertas.
- Corrigido o direito adquirido para filiados até 24/07/1991 com uso da tabela progressiva do art. 142 no ano em que os requisitos são completados em conjunto. Sem histórico anual suficiente, mantém pendência.
- Pendências de salários e vínculos bloqueados do CNIS agora chegam ao indicador de carência da prévia e da projeção. Vínculo anterior bloqueado permanece como evidência de histórico e impede confirmação automática de uma primeira filiação posterior.
- Possíveis remunerações duplicadas são bloqueadas por competência na prévia automática sem excluir o período de vínculo. Registros que o profissional já marcou para descarte deixam de participar dos alertas de duplicidade e dos somatórios da auditoria.
- Otimizador de descarte: margem conservadora de 31 dias por competência, agrupamento de concomitantes e preservação das escolhas manuais; sem margem comprovada, não sugere descarte.
- Tema 1.499/STF: o texto do motor passou a registrar a suspensão nacional dos processos determinada em 19/11/2026, sem tratá-la como julgamento do mérito nem presumir o divisor aplicável ao cálculo administrativo.
- O catálogo foi alinhado ao estado real: aposentadoria especial autônoma é **PARCIAL** (motor preliminar disponível); gestão probatória integral de PPP/LTCAT e RMI seguem sem homologação.
- A suíte do commit de auditoria em validação contém testes de regressão para os pontos acima. O status do último CI e do instalador deve ser verificado no PR antes de integrar ou distribuir.
- **Limites mantidos:** RMI profissional definitiva ainda não homologada; atividade rural/híbrida, professor, PcD, incapacidade, pensão, BPC, revisão, atrasados, valor da causa e complementação/indenização permanecem planejados ou parciais conforme o catálogo. OCR não substitui conferência do CNIS original; dados não legíveis não são inferidos.

