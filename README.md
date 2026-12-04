# Simulador Jurídico Previdenciário

Aplicativo desktop local para organizar CNIS, revisar dados contributivos e apoiar a análise previdenciária do RGPS.

> **Versão publicada de desenvolvimento:** 0.9.13-dev (03/12/2026). É uma pré-versão; funcionalidades e estimativas ainda dependem de revisão documental e homologação jurídica e matemática.

## O que o aplicativo já oferece

- Cadastro local de clientes, vínculos, remunerações, documentos e planejamentos.
- Leitura de CNIS em PDF pesquisável, digitalizado ou misto, com OCR local em português. O documento original e os dados de origem são preservados.
- Revisão de vínculos, competências, salários, categorias, alíquotas e indicadores, sem inventar valores que não estejam legíveis.
- Auditoria de inconsistências do CNIS, associação de remunerações, datas, salários ausentes ou conflitantes e indicadores conhecidos; exportação dos achados em CSV/XLSX.
- Prévia de idade, tempo, carência e regras urbanas gerais, com alertas e bloqueios quando faltam dados.
- Comparação de cenários por datas de referência e histórico de versões do planejamento.
- Primeira camada de projeção futura para contribuição normal de 20% de contribuinte individual ou facultativo, nas regras urbanas gerais disponíveis.
- Importação controlada de séries oficiais de INPC, salário mínimo, teto RGPS e fatores de atualização MPS por mês de referência.
- Triagem documental para atividade especial, rural, professor, PcD e benefícios por incapacidade.
- Relatórios PDF, backup completo e restauração assistida.

## Limites importantes

O aplicativo é uma ferramenta de organização, auditoria e simulação. Não concede benefício nem substitui a análise profissional ou o cálculo oficial do INSS.

A RMI ainda não está homologada como cálculo profissional definitivo para todos os cenários. A disponibilidade de estimativas depende da cobertura das bases oficiais, do marco legal correto e da validação de cada hipótese. Atividade especial, rural, professor, PcD e incapacidade possuem triagem documental, mas não devem ser tratados como módulos completos de cálculo. A projeção futura atual não simula ainda os planos de 5%/11% nem contribuições de empregado.

## Instalação Windows

O instalador é gerado pelo fluxo existente de PyInstaller e Inno Setup. A versão publicada está na [página de Releases](https://github.com/makivos21-afk/simulador-juridico-previdenciario/releases). O teste automatizado mais recente da versão principal compilou o EXE, instalou o aplicativo, verificou registro e atalhos e concluiu a desinstalação preservando os dados de teste.

Os dados do escritório ficam fora da pasta de instalação. A desinstalação preserva banco, documentos e backups por padrão; a remoção desses dados exige confirmações explícitas.

## Validação automatizada mais recente da versão principal

- **Python 3.12:** 316 testes aprovados e 2 avisos — [execução 47173255544](https://github.com/makivos21-afk/simulador-juridico-previdenciario/actions/runs/47173255544).
- **Windows:** compilação do EXE e smoke test de instalação/desinstalação aprovados — [execução 47173255548](https://github.com/makivos21-afk/simulador-juridico-previdenciario/actions/runs/47173255548).
- **Pacote de bases oficiais:** geração e validação dos dados concluídas, mas o upload falhou porque a cota de armazenamento de artefatos do GitHub Actions foi atingida — [execução 47173255449](https://github.com/makivos21-afk/simulador-juridico-previdenciario/actions/runs/47173255449). A retenção e as cópias redundantes estão sendo reduzidas.

A aprovação dos testes automatizados não equivale à homologação jurídica ou matemática de todos os cálculos.

## Privacidade

CNIS reais, CPF, dados pessoais, banco SQLite, documentos de clientes e backups não devem ser enviados ao repositório. Os testes automatizados devem usar dados sintéticos ou devidamente anonimizados. A leitura e o armazenamento ordinário do CNIS são locais; não envie documentos de clientes para serviços externos.

## Desenvolvimento

Requisitos de desenvolvimento: Python 3.12 ou superior. Dependências em `SimuladorPrevidenciario/requirements.txt`.

Consulte [STATUS_DO_PROJETO.md](STATUS_DO_PROJETO.md) para o estado das funcionalidades, validações e pendências. Consulte [GUIA_DE_BASES_OFICIAIS.md](GUIA_DE_BASES_OFICIAIS.md) para fontes e formatos das séries oficiais.
