# Simulador Jurídico Previdenciário

Aplicativo desktop local para organização de CNIS e apoio à análise previdenciária do RGPS.

> **Status:** versão de desenvolvimento 0.4.0. Esta ferramenta é de apoio e simulação; não substitui análise jurídica, decisão do INSS ou cálculo oficial. A RMI permanece indisponível enquanto as séries históricas oficiais e os módulos jurídicos necessários não estiverem completos e validados.

## Conteúdo do repositório

O pacote de código-fonte da versão 0.4.0 será publicado em `releases/`. O desenvolvimento continuará com histórico de commits e versões identificadas.

## Segurança e privacidade

Este repositório não deve receber CNIS reais, dados pessoais de segurados, banco SQLite de clientes, backups ou documentos do escritório. Esses arquivos são dados locais e devem permanecer fora do controle de versão.

## Requisitos previstos

- Python 3.12+
- CustomTkinter
- PyMuPDF e pdfplumber
- ReportLab
- SQLite

## Limitações atuais

As séries de INPC, salário mínimo, teto RGPS e tábua de mortalidade ainda não são históricas completas; a correção monetária integral, o fator previdenciário completo e diversos regimes/modalidades ainda precisam de implementação e validação. Esta versão ainda não é instalador final nem software de cálculo previdenciário definitivo.
