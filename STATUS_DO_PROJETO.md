# Status geral do projeto — 0.5.0-dev

Atualizado em 01/12/2026. Este documento distingue código existente, validação automatizada e homologação jurídica/operacional.

## Implementado no código

- Banco SQLite local, migrações aditivas e cadastro de clientes.
- Leitura de PDF CNIS pesquisável e digitalizado, com extração por página e OCR local em português (RapidOCR/ONNX Runtime); preservação do PDF original e SHA-256.
- Em PDFs mistos, o OCR também é aplicado quando a página tem área relevante ocupada por imagem e menos de 1.200 caracteres extraíveis, mesmo que exista uma camada parcial de texto. Linhas abaixo de 90% de confiança técnica não alimentam a extração estruturada e ficam registradas para auditoria; itens oriundos de OCR têm confiança máxima MÉDIA e permanecem pendentes de revisão. A pontuação do OCR não certifica exatidão.
- O leitor preserva competências de tabelas de remunerações/contribuições sem valor legível, diferencia o título da seção do rótulo da coluna e não confunde contribuição recolhida isolada com salário de contribuição; registros sem salário ficam com confiança baixa e revisão pendente.
- A tela de competências destaca em amarelo registros ainda não revisados ou sem salário legível e apresenta o rótulo "SALÁRIO AUSENTE", mesmo quando a opção C (manter) está marcada.
- Extração de vínculos e competências com situação pendente de revisão.
- Interface desktop para clientes, vínculos, competências, documentos, fontes e prévia de planejamento.
- Seleção conservadora de vínculos C e remunerações revisadas.
- Registro de alíquotas, categorias e planos de contribuição; simulação nominal de diferença de 5%/11% para 20%, sem encargos nem validação de elegibilidade.
- Regras urbanas gerais preliminares e parâmetros anuais de transição com fontes cadastradas.
- Catálogo normativo e jurisprudencial versionado, com situação de homologação; atualização da regra especial permanente conforme ADI 6.309 (idade mínima declarada inconstitucional, embargos pendentes).
- Séries históricas mensais de teto RGPS (07/1994–12/2026, 390 competências) e salário mínimo (11/2019–12/2026, 86 competências), com vigência, fonte e fundamento registrados.
- Gerador/importador de pacote ZIP para INPC, salário mínimo e teto, com validação de SHA-256, fonte HTTPS, importação em cópia temporária e backup antes da substituição.
- Triagem de benefícios por incapacidade (31, 32, 91 e 92), com separação de recolhimentos facultativos concomitantes e precedentes STF/STJ cadastrados.
- Relatório PDF preliminar.
- Histórico versionado de planejamentos: grava fotografias imutáveis das prévias por cliente, com identificação da versão do motor e alertas; a fotografia não replica nome, CPF ou arquivos do segurado. O histórico é local e separado dos documentos originais. A interface permite excluir apenas uma versão selecionada, com escopo simultâneo por cliente e ID do planejamento; a operação preserva o cadastro, vínculos, remunerações, PDFs e demais versões.
- O relatório PDF preliminar informa as faixas e contagens efetivamente cadastradas para INPC, salário mínimo, teto RGPS e fatores MPS por referência, sem inferir completude apenas por datas inicial/final. Distingue o INPC estatístico dos fatores MPS e mantém a RMI bloqueada no PDF até homologação jurídica e matemática.
- Backup completo, validador e restauração assistida com cópia de segurança e rollback.
- Workflow Python no GitHub Actions; suíte atual: **153 testes aprovados e 2 avisos**, incluindo compilação dos módulos, OCR local, PDFs mistos, falhas técnicas, auditoria de extração e exclusão isolada do histórico sem apagar os dados do cliente, no commit `bfc5ada20f8c7b447ca09df22b9697550d6e992c` (153 testes também aprovados na execução `46774352023`).
- Script de build Windows com PyInstaller e Inno Setup; configuração do instalador com registro de desinstalação, atalhos e preservação de dados por padrão.
- Smoke test PowerShell de instalação/desinstalação Windows integrado aos workflows de pacote e build manual: instala em diretório temporário, valida registro do Windows e atalhos, cria um banco SQLite fictício, testa a reinstalação e a atualização sobre uma versão-base `0.4.9` para `0.5.0-dev`, compara o SHA-256 e consulta o registro do banco, desinstala e confirma a remoção do programa/atalhos com preservação dos dados. A extensão com banco SQLite e reinstalação do mesmo pacote foi aprovada na execução `46773130136`; a execução `46774351964` está testando a atualização entre as duas versões identificadas.
- Workflow de empacotamento Windows com smoke test PowerShell de instalação/desinstalação em runner descartável; build macOS reservado a tags de versão e execução manual para não bloquear o pacote Windows de desenvolvimento.
- Importador XLSX para fatores oficiais do MPS, art. 33 do Decreto 3.048/1999, com leitura da página oficial, validação de competência/fator, continuidade desde 07/1994, checksum, versionamento por mês de referência e bloqueio de lacunas.
- Tela Bases e regras com ação para buscar a planilha mensal mais recente do MPS; exige confirmação e backup local anterior à substituição.
- A tela Bases e regras também ganhou atualização online do pacote geral: o aplicativo consulta IBGE/SIDRA e BCB/SGS, monta o ZIP de INPC, salário mínimo e tetos, valida manifesto/hash e importa em banco temporário com backup completo antes da substituição. Não exige baixar/selecionar ZIP manualmente.
- Workflow agendado/manual para validar a estrutura real da planilha MPS mais recente. Em 01/12/2026, a execução ao vivo validou a planilha de referência 11/2026 com 388 competências, de 07/1994 a 10/2026, sem lacunas.

## Validação conhecida

A suíte Python 3.12 foi executada com sucesso no commit `bfc5ada20f8c7b447ca09df22b9697550d6e992c`: **153 testes aprovados e 2 avisos** (execução [46774352023](https://github.com/makivos21-afk/simulador-juridico-previdenciario/actions/runs/46774352023)). Além das verificações de OCR, PDFs mistos e trilha de auditoria, o teste novo comprova que excluir uma versão preserva o cadastro, documento CNIS, vínculo, remuneração e demais versões; também impede apagar uma versão usando o ID de outro cliente. A suíte sintética não equivale à homologação de extração previdenciária com CNIS reais anonimizados de diferentes leiautes e conferência manual contra os originais.

Instalador Windows 0.5.0-dev: a execução `46757744844` gerou o artefato `instalador-windows` para o commit `9028efd51e219cb905b04fda40f859b8848ba5df`. O ZIP publicado tem 167.994.332 bytes e SHA-256 `696b4542426466e71174050d6b5b31c93ce35653ac06dab4b2855680e5b5aa0a`; o conteúdo foi baixado e verificado. O job Windows concluiu com sucesso. O workflow geral foi cancelado porque o job macOS foi cancelado antes de executar suas etapas de build; uma repetição também foi cancelada sem produzir DMG. O artefato Windows continua disponível, mas não foi instalado/desinstalado em máquina física limpa. O smoke test PowerShell inicial foi aprovado na execução `46771827595`. A versão ampliada foi aprovada na execução `46773130136`, commit `42f6212c7649efd4fce5693900f8290798a5660e`: instalou em diretório temporário, conferiu registro em Aplicativos Instalados e atalhos; criou banco SQLite e arquivo-sentinela fictícios; reinstalou o mesmo pacote sobre a instalação; comparou o SHA-256 do banco e consultou o registro; desinstalou e confirmou remoção do programa/atalhos com preservação do banco e dos dados. Logs contêm as mensagens `SUCESSO: reinstalação in-place manteve o banco SQLite e o arquivo-sentinela` e `SUCESSO: instalação, reinstalação in-place e desinstalação preservaram o banco SQLite fictício e os dados por padrão`. O artefato `instalador-windows` (ID `15553207153`) tem 167.991.188 bytes e SHA-256 `93205f85d394cfb922a1d1739c3977ed26d99936d51390cf2be5e90f4a232f7a`; ZIP baixado e verificado. O executável interno tem 168.497.434 bytes e SHA-256 `3f480aa1d059141fbf73434f4caa75d8e434a8389ec7a26a6ed50ae8f67ca00c`. A suíte Python passou com 153 testes e 2 avisos no commit `42f6212c7649efd4fce5693900f8290798a5660e` (execução `46773130191`). A tentativa da atualização entre duas versões distintas na execução `46776215041` (commit `c733013cb310de7978ec9a0c9d99765c068dcbaf`) compilou os pacotes, mas falhou na comparação de `DisplayVersion`: o parâmetro `/DAppVersion=0.4.9` gerou o valor `\0.4.9\` no Registro. A correção remove esse parâmetro e obtém `APP_VERSION` como texto com `GetEnv("APP_VERSION")` em `windows.iss`; o build normal e o teste da versão-base agora usam a mesma variável de ambiente. A alteração está nos commits `f49ba5ec92a0db0d0f3c852e6063811f3340c0b6`, `310363c727547948d3c2d235df5c988fb90a7fbb` e `b48e5c2f95bfbb6e429b3aba6fbd1812e54b007d`. Na nova revisão, a suíte Python passou novamente com 153 testes e 2 avisos na execução `46778354869`; a compilação e o smoke test Windows da execução `46778354780` ainda estão em andamento e ainda não há novo artefato publicado. Homologação visual em máquina física limpa e escolha interativa de exclusão de dados com as duas confirmações ainda exigem testes específicos. O job macOS foi ignorado em builds de desenvolvimento e permanece reservado a tags ou execução manual. A rotina não cobre o fluxo interativo de exclusão com dupla confirmação nem substitui homologação visual em máquina Windows limpa. O job macOS foi restringido a tags de versão e acionamento manual.

## Ainda não homologado ou incompleto

- RMI e correção monetária histórica completa por competência.
- Fator previdenciário ligado à tábua oficial integral e aos parâmetros legais por DER.
- Direito adquirido completo, 85/95 histórico e transições com todos os requisitos e exceções.
- Professor, aposentadoria especial, PcD, rural/híbrida e incapacidade como módulos completos de cálculo; a ADI 6.309 e os embargos pendentes exigem acompanhamento específico para o regime especial.
- Complementação/agrupamento abaixo do mínimo com atualização, juros/multa e validação legal; descarte com revalidação; DIB e atrasados. A soma mensal de remunerações concomitantes para carência/média está implementada de forma preliminar, ainda sem homologação do cálculo integral.
- Série INPC completa no banco local, após geração/importação e conferência do pacote.
- O motor passou a separar a data de referência da análise (DER), o mês de referência dos fatores MPS (DIB) e o fim provisório do PBC (último dia do mês anterior à DER). A tela avisa quando a DIB difere da DER e alerta para os marcos alternativos do art. 222 da IN 128/2022 (DAT, DII, acidente e aquisição do direito); a seleção automática desses marcos ainda não está implementada.
- Cadastro de DER, DIB e marco do PBC (DER, DAT, DII, acidente e datas de aquisição do direito) com migração aditiva para bancos legados. O fim do PBC é definido pelo mês anterior ao evento escolhido. Para direito adquirido, a DIB deve corresponder à DER; ausência de DER ou divergência de DIB bloqueia a média. Quando DER e DIB diferem de mês no marco DER, a média também é bloqueada até conferência. A tela converte os rótulos para códigos estáveis ao criar e editar clientes.
- Fatores oficiais completos de atualização dos salários de contribuição para cada DER ainda não estão disponíveis na base local. O importador consulta e importa uma referência mensal por vez; a tabela de outro mês não pode ser reutilizada como se fosse da DER solicitada.
- O parser XLSX passou nos testes com planilhas sintéticas e também na validação ao vivo da planilha MPS de referência 11/2026 (388 competências: 07/1994–10/2026). A importação é por mês de referência e não extrapola a última competência publicada. A RMI continua bloqueada até importar a tabela do mês exato da DER, confirmar o tratamento do último mês do PBC e homologar o arredondamento/método e as demais fórmulas.
- A importação dos fatores MPS confere também se o nome do arquivo corresponde exatamente ao mês de referência solicitado e se a série alcança o mês imediatamente anterior à DIB/referência. Planilhas contínuas, mas truncadas, ou arquivos de outro mês são recusados; testes automatizados cobrem os dois bloqueios.
- **Limitação expressa do PBC:** a aplicação registra e calcula o marco temporal escolhido, mas não infere automaticamente DII/DAT nem aplica médias específicas para cada hipótese de incapacidade, acidente ou direito adquirido. Nesses marcos alternativos, a média corrigida/RMI permanece bloqueada; a prévia ainda apresenta tempo e carência com ressalvas.
- Tábua integral de mortalidade do IBGE, quando necessária ao cálculo.
- Homologação do OCR com CNIS anonimizados de diversos leiautes e qualidades de digitalização; conferência de competências, datas, salários, vínculos e indicadores contra o PDF original.
- Teste da restauração com volumes grandes, arquivos reais anonimizados e interrupções controladas.
- Teste visual/funcional do aplicativo em Windows limpo; atualização entre duas versões distintas; teste interativo do caminho de exclusão de dados com as duas confirmações. O smoke test automatizado já cobre instalação, reinstalação do mesmo pacote, registro, atalhos e desinstalação padrão com preservação do SQLite fictício.
- Geração e teste de pacote macOS em equipamento compatível.
- Assinatura digital Windows e assinatura/notarização macOS.

## Critérios de liberação

Nenhuma RMI, DIB, retroativo ou modalidade não homologada pode ser apresentada como cálculo definitivo. A aplicação deve exibir fonte, vigência, versão, cobertura da base e incertezas. O INSS continua responsável pela análise e concessão oficiais.

A versão final de produção só deve ser considerada liberada após: testes atuais aprovados, instalação e atualização testadas em Windows limpo, desinstalação com preservação de dados confirmada, exclusão de dados com dupla confirmação testada e pacote macOS validado em máquina compatível. A publicação de um artefato de CI para validação não equivale à homologação nem à liberação de produção.


## Pacote offline de séries oficiais

- Pacote offline de dados oficiais gerado: INPC 1994-07 a 2026-10; salário mínimo e teto RGPS 1994-07 a 2026-12, com manifesto e checksums.

O pacote ZIP já foi gerado e pode ser importado no aplicativo. Ainda não foi aplicado ao banco local do computador do usuário. Os fatores de atualização mensal do MPS não estão incluídos e seguem em trilha separada.
