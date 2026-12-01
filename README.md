# Simulador Jurídico Previdenciário

Aplicativo desktop local para organizar CNIS e apoiar a análise previdenciária do RGPS.

> **Versão de desenvolvimento:** 0.5.0-dev. Ferramenta de apoio e triagem; não substitui análise jurídica, decisão do INSS ou cálculo oficial. A RMI continua bloqueada enquanto as séries históricas e os módulos jurídicos necessários não estiverem completos e homologados.

## Repositório

O código-fonte fica na pasta SimuladorPrevidenciario/. O GitHub Actions está configurado para compilar e executar os testes Python em alterações do projeto e gerar pacotes offline de bases oficiais.

## Funcionalidades existentes

- Cadastro local de clientes.
- Importação de CNIS PDF pesquisável e digitalizado, com OCR local em português por página, preservação do original e hash SHA-256.
- Linhas de OCR abaixo de 90% não entram na extração estruturada; são registradas para auditoria. Resultados de OCR ficam com confiança máxima MÉDIA e exigem revisão.
- Revisão manual de vínculos, competências, salários, alíquota, categoria/plano contributivo e indicadores.
- Simulação exclusivamente aritmética de diferença nominal de 5%/11% para 20%, sem juros/multa e sem validação automática da elegibilidade.
- Soma de remunerações concomitantes por competência para carência e média, com bloqueio conservador quando faltam dados mínimos.
- Prévia conservadora de idade, tempo, carência e regras urbanas gerais.
- Catálogo normativo/jurisprudencial versionado, incluindo ADI 6.309 do STF com embargos pendentes, e importador CSV controlado de bases oficiais.
- Séries mensais locais de teto RGPS de 07/1994 a 12/2026 e salário mínimo de 11/2019 a 12/2026, com fontes e vigências intranuais.
- Geração de pacote oficial ZIP para INPC, salário mínimo e teto, com validação de fontes, cobertura e SHA-256, e importação transacional com backup de segurança.
- Importador de planilhas XLSX dos fatores oficiais MPS, por mês da DIB, com validação de continuidade, checksum e backup antes da substituição. A planilha real de referência 11/2026 foi validada no GitHub Actions: 388 competências de 07/1994 a 10/2026, sem lacunas.
- Prévia passa a separar DER, DIB e fim provisório do PBC (mês anterior à DER). DAT, DII, acidente ou aquisição de direito, que podem alterar o marco, ainda precisam de análise específica (IN 128/2022, art. 222).
- A tela Bases e regras permite baixar e aplicar automaticamente as séries gerais do IBGE/SIDRA e Banco Central (INPC, salário mínimo e teto RGPS), com validação e backup local. O INPC continua separado dos fatores MPS específicos da DIB.
- Relatório PDF preliminar.
- Histórico local de versões dos planejamentos: salva cada prévia com data de referência, versão do motor, regras, tempo, idade, carência e alertas; não duplica nome, CPF ou documentos no JSON da fotografia.
- Backup completo, validação e restauração assistida com cópia de segurança e tentativa de rollback.
- Triagem de benefícios por incapacidade, inclusive destaque de recolhimentos facultativos concomitantes.

## Privacidade

Não publique CNIS reais, CPF, dados pessoais, banco SQLite, backups ou documentos do escritório neste repositório. Os dados ficam no computador local, fora do diretório de instalação.

## Empacotamento

A pasta SimuladorPrevidenciario/installer contém o script de build Windows e o Inno Setup. O workflow `.github/workflows/package-release.yml` prepara artefatos Windows e macOS em runners próprios quando há alterações relevantes na branch principal, por execução manual ou tag de versão. Os builds incluem RapidOCR e ONNX Runtime para processar páginas digitalizadas localmente.

**Instalador Windows 0.5.0-dev gerado com sucesso em 01/12/2026** pelo GitHub Actions (execução [46729082578](https://github.com/makivos21-afk/simulador-juridico-previdenciario/actions/runs/46729082578)). O artefato está disponível na execução em Actions. A compilação passou, mas ainda falta homologar instalação, atualização e desinstalação em Windows limpo. O pacote macOS dessa execução ainda não foi concluído. As versões não são assinadas/notarizadas.

## Limitações que bloqueiam uso como cálculo definitivo

- Séries históricas de INPC, salário mínimo, teto RGPS e tábua de mortalidade incompletas.
- RMI, fator previdenciário, descarte, DIB e atrasados ainda não homologados.
- Regras de professor, especial, PcD, rural/híbrida e benefícios por incapacidade ainda não integradas como módulos completos; intercalamento por incapacidade é apenas uma triagem.
- CNIS em layouts variados e PDFs somente imagem ainda precisam de validação adicional; OCR não está implementado.

## Documentação

Consulte STATUS_DO_PROJETO.md para o quadro de implementação, validação e pendências. Consulte SimuladorPrevidenciario/README.md para instruções de desenvolvimento.


Consulte [GUIA_DE_BASES_OFICIAIS.md](GUIA_DE_BASES_OFICIAIS.md) para os formatos de importação e fontes públicas.


## Pacote oficial de dados

- Pacote offline de séries oficiais gerado por GitHub Actions: INPC, salário mínimo e teto RGPS, com manifesto e SHA-256.

Cobertura do pacote gerado em 01/12/2026: INPC de 1994-07 a 2026-10; salário mínimo e teto RGPS de 1994-07 a 2026-12. O pacote é separado do instalador e precisa ser importado no aplicativo pela opção **Bases e regras → Atualizar séries oficiais (ZIP)**. A importação cria backup do banco e documentos antes de substituir a base local. Fatores mensais MPS não estão incluídos no pacote ZIP geral. O aplicativo possui ação separada para buscar a planilha mais recente no portal do MPS; cada mês de referência deve ser importado separadamente e a validação real da planilha ainda está pendente.
