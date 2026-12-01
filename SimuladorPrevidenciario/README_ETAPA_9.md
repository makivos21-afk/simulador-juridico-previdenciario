# Etapa 9 — Dados de benefícios por incapacidade e triagem de intercalamento

## Alterações entregues

- Migração SQLite aditiva com colunas próprias para espécie, situação, sequência CNIS e confiança da extração.
- Leitor CNIS persiste a espécie e situação estruturadas e também conserva esses campos no JSON de auditoria.
- Tela de vínculos exibe e permite corrigir espécie e situação antes de marcar C/E.
- Tela de planejamento inclui a ação **Triagem de benefícios por incapacidade**.
- Relatório PDF passa a exibir espécie, período e resultado da triagem.
- A integração localiza atividade laborativa revisada antes e depois do período de benefício e identifica concomitâncias.
- Espécies 31/91 são sinalizadas como possíveis candidatas para carência à luz do Tema 1.125 do STF; espécies 31/32/91/92 podem ser candidatas a análise de tempo conforme art. 55, II, da Lei 8.213/1991.
- Recolhimentos facultativos isolados não são tratados como atividade laborativa nesta triagem.
- Nenhum período de benefício é somado automaticamente ao tempo ou à carência.

## Classificações da triagem

- `CANDIDATO_A_INTERCALAMENTO`: há períodos revisados de atividade antes e depois; exige conferência documental e jurídica.
- `CONCOMITANCIA_REQUER_ANALISE`: há sobreposição com atividade; não é classificada como intercalamento.
- `INTERCALAMENTO_NAO_DEMONSTRADO`: foi identificada atividade em apenas um dos lados.
- `SEM_ATIVIDADE_LABORATIVA_IDENTIFICADA`: não foi encontrado vínculo laborativo revisado; recolhimentos facultativos isolados não satisfazem esta triagem.
- `PENDENTE_REVISAO`, `DADOS_INCOMPLETOS` ou espécie não identificada: falta de revisão ou dado confiável.

## Base jurídica de referência

- Lei 8.213/1991, art. 55, II: período em gozo de auxílio-doença ou aposentadoria por invalidez intercalado entre períodos de atividade.
- STF, Tema 1.125 (RE 1.298.832): para carência, auxílio-doença deve estar intercalado com atividade laborativa.
- STJ, AgInt no REsp 2.113.564/RS: acórdão de Turma, persuasivo e restrito à identidade fática, não equiparado a tema vinculante.

## Limitações

A triagem não examina todos os documentos do benefício, não reconhece atividade por mera contribuição facultativa e não decide situações em que a tese ou a prova exige interpretação individual. A concessão e o reconhecimento final dependem de conferência profissional e do INSS/Judiciário conforme o caso.
