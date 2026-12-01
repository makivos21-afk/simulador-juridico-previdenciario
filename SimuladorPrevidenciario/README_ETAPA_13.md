# Etapa 13 — Relatório PDF com situação real das bases

## Alteração

O relatório preliminar deixou de usar avisos genéricos que poderiam ficar desatualizados após a importação de novas séries.

Na geração do PDF, o aplicativo consulta o banco local e informa:
- quantidade e intervalo de competências cadastradas no INPC;
- quantidade e intervalo de competências cadastradas do salário mínimo;
- quantidade e intervalo de competências cadastradas do teto do RGPS;
- quantidade de registros da tábua de mortalidade;
- quantidade e intervalo de fatores MPS para o mês de referência/DIB da prévia.

As faixas e contagens são apresentadas como situação cadastral, não como certificação automática de completude.

## Distinção importante

O INPC é uma série estatística mensal. Ele não substitui os fatores de atualização das contribuições publicados pelo Ministério da Previdência Social para o cálculo do salário-de-benefício.

O relatório continua sem exibir valor de RMI. A existência de fatores MPS não basta, isoladamente, para liberar o cálculo: é necessário homologar o marco do PBC/DIB, coeficientes, ajustes posteriores a 2019 e as fórmulas aplicáveis a cada regra.

## Teste

O teste de geração de PDF verifica que:
- o relatório é produzido;
- o alerta de RMI não calculada permanece;
- a referência de fatores MPS é informada;
- o aviso reflete a ausência de fatores para aquela referência;
- o relatório não repete a mensagem desatualizada de que todas as bases históricas são parciais.

## Limite

O PDF é um relatório de triagem e planejamento baseado nos dados revisados no banco local. Não é cálculo oficial nem decisão do INSS.
