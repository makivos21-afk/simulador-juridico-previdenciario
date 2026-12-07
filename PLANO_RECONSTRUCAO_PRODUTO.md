# Reconstrução do produto — Simulador Jurídico Previdenciário

**Objetivo:** evoluir o aplicativo para uma plataforma previdenciária de escritório, com fluxo integrado de documentos, histórico contributivo, concessão, planejamento, revisão e liquidação. A referência é a amplitude funcional de softwares profissionais do mercado; a implementação, o código, a identidade visual e os relatórios serão próprios.

## Princípios obrigatórios

1. **Fato, hipótese e projeção separados.** Dados importados, dados corrigidos pelo advogado, períodos alegados e contribuições futuras não podem ser misturados.
2. **Memória reproduzível.** Todo resultado deve mostrar entradas, período considerado, fórmulas, índices, arredondamentos, regra legal, vigência e versão do motor.
3. **Sem conclusões inventadas.** OCR incerto, salário ausente, vínculo sem prova ou indicador desconhecido precisa virar pendência, não dado presumido.
4. **Motor separado da interface.** A interface organiza o trabalho; os cálculos ficam em módulos Python independentes, testáveis sem abrir janelas.
5. **Base jurídica temporal.** Normas, índices e fórmulas precisam ter início/fim de vigência e fonte. Alteração legislativa não pode modificar cálculos antigos silenciosamente.
6. **Dados locais.** CNIS, CPF, documentos, banco e backups permanecem no computador. O CI usa apenas dados sintéticos ou anonimizados.
7. **Validação de ponta a ponta.** Testes automatizados são necessários, mas não substituem casos de referência revisados juridicamente e matematicamente.

## Fluxo principal do caso — CNIS como ponto de partida

1. Selecionar o PDF CNIS, sem exigir cadastro nem outros documentos para a primeira análise.
2. Extrair os dados disponíveis e criar uma fotografia avulsa do histórico, preservando hash, página, confiança e origem de cada registro.
3. Executar prévia automática de tempo, carência e requisitos com os dados utilizáveis; manter dados ausentes, incertos ou bloqueados como pendências visíveis, sem presumir valores.
4. Apresentar auditoria dos problemas e seu efeito no cálculo inicial.
5. Permitir ao advogado construir um cenário hipotético: corrigir datas/salários/categorias/indicadores, associar remunerações, excluir registros somente da hipótese ou incluir períodos/competências informados pelo segurado.
6. Recalcular após cada conjunto de hipóteses e comparar CNIS original com CNIS hipoteticamente ajustado.
7. Versionar entradas, parâmetros e resultados com hash, memória reproduzível e retorno à fotografia original; nunca alterar o PDF ou o CNIS de origem.
8. Somente quando decidir, cadastrar o segurado e importar o CNIS original. Outros documentos podem ser adicionados depois para comprovar, confirmar ou refutar as hipóteses.
9. Habilitar RMI e valor da causa apenas para modalidades cujos requisitos, bases e fórmulas tenham homologação jurídica e matemática própria.

## Mapa de módulos

| Área | Módulos |
|---|---|
| Cadastro | Painel, clientes e segurados |
| Documentos e CNIS | Análise CNIS, vínculos, competências/salários, documentos, PPP/LTCAT e carta de concessão |
| Concessão RGPS | Aposentadoria programável/transições, especial, rural/híbrida, professor, PcD, incapacidade, pensão por morte e auxílio-reclusão |
| Planejamento | Cenários, contribuições futuras, melhor data, custo, retorno e relatórios |
| Revisão | Revisão de benefício, comparação CNIS x carta, análise da memória do INSS e teses revisionais |
| Outros benefícios | BPC/LOAS e restabelecimento |
| Financeiro/processual | Atrasados, atualização monetária, juros, honorários e valor da causa |
| Contribuições | Atraso, indenização, complementação, agrupamento e utilização de competências |
| Gestão | Bases oficiais, legislação, jurisprudência, relatórios, histórico, backup e restauração |

## Fases de desenvolvimento

### Fase 0 — Estrutura profissional do aplicativo
- Catálogo único de módulos e status real de cada funcionalidade.
- Navegação por áreas de trabalho.
- Telas de módulo futuro descrevem escopo e critérios; não simulam cálculos ainda inexistentes.

### Fase 1 — Núcleo de cálculo e histórico
- Entidade própria de cálculo, separada do cadastro do segurado.
- Snapshot dos períodos/salários usados em cada cálculo.
- Editor completo de períodos e salários com origem, documento, página, categoria, indicadores, confiança e status de revisão.
- Cenários independentes e imutáveis, com auditoria das alterações.

### Fase 2 — Concessão RGPS com cobertura homologada
- Contagem civil de tempo por anos/meses/dias, concomitância, carência e qualidade de segurado.
- Direito adquirido, regras de transição da EC 103/2019 e regras permanentes, por marco temporal.
- Requisitos e memória por regra, com casos de referência para cada hipótese.
- RMI por PBC, salários, fatores oficiais do mês de referência, divisor, coeficiente, fator previdenciário quando aplicável e arredondamentos.
- Não habilitar uma modalidade até passar por testes de referência.

### Fase 3 — Planejamento
- Projeção mês a mês e cenários editáveis.
- Comparação por DER/DIB, RMI, custo total, valor presente e ponto de equilíbrio.
- Projeções separadas do CNIS real e alertas de elegibilidade.

### Fase 4 — Benefícios com requisitos próprios
- Especial, rural/híbrido, professor, PcD, incapacidade, pensão e auxílio-reclusão.
- Cada módulo possui documentos necessários, regras temporais e testes próprios.

### Fase 5 — Revisão e liquidação
- Carta de concessão e memória do INSS.
- Revisões de fato e de direito, decadência e prescrição.
- BPC e restabelecimento.
- Atrasados, valor da causa e critérios financeiros/judiciais.

## Critérios para considerar um módulo pronto

- Escopo legal definido e fontes primárias registradas.
- Cobertura de dados e limitações explícitas.
- Casos sintéticos dourados cobrindo bordas temporais, exceções e valores nulos.
- Testes unitários, de integração e regressão.
- Memória de cálculo legível e reproduzível.
- Conferência por cenários independentes de cálculo.
- Teste visual/manual do fluxo no Windows, além do CI.
- Documentação de o que entra, o que fica pendente e o que nunca deve ser presumido.

## Estado de implementação

A navegação e o catálogo desta primeira etapa **não significam que todos os módulos estejam prontos**. A concessão/planejamento RGPS, CNIS, salários, documentos e bases ainda estão em cobertura parcial. Revisões, BPC, benefícios por incapacidade, atividade especial/rural, pensão, valor da causa e liquidação serão implementados por etapas e não podem ser usados como se já calculassem.
