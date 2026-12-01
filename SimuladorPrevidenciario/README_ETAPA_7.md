# Etapa 7 — Catálogo normativo previdenciário

## Estrutura criada

- `normas_previdenciarias`: tipo, número, ano, título, órgão, URL oficial, data de publicação, início/fim de vigência, versão do texto e status.
- `regras_previdenciarias`: código, versão, modalidade, dispositivo, descrição, parâmetros estruturados, vigência, natureza/força da fonte, status de homologação e controle de uso no motor.
- Relação entre regra, norma e fonte registrada em `fontes_dados`.
- Checksum dos parâmetros semânticos da versão de cada regra.
- Catálogo jurídico acessível na tela Bases e regras.

## Referências iniciais cadastradas

- EC 103/2019: transição por pontos (art. 15), idade progressiva (art. 16), pedágio de 50% (art. 17) e pedágio de 100% (art. 20).
- Lei 8.213/1991: texto compilado oficial do Planalto consultado em 01/12/2026.
- LC 142/2013: referência inicial para aposentadoria da pessoa com deficiência (arts. 2º a 9º).
- Decreto 3.048/1999: texto compilado do Regulamento da Previdência Social.

## Política de ativação

Todas as cinco regras estruturadas iniciam com `PENDENTE_HOMOLOGACAO` e `usar_no_motor=0`. A homologação exige identificação do revisor e justificativa documental. A ativação é uma operação separada e só aceita regras homologadas.

A existência de um registro no catálogo não significa que todos os incisos, exceções, alterações, decisões judiciais ou interpretações estejam implementados. O motor atual continua separado e limitado às regras expressamente implementadas nele.

## Próximos trabalhos jurídicos obrigatórios

- Consolidar cada alteração normativa com início/fim de vigência e regra de direito intertemporal.
- Cadastrar jurisprudência vinculante e qualificar sua força e alcance.
- Desenvolver e testar módulos específicos de professor, especial, PcD, rural/híbrida e benefícios por incapacidade.
- Validar carência, intercalamento, recolhimentos abaixo do mínimo, complementações e concomitâncias.
- Homologar fórmulas de cálculo, descarte, fator previdenciário, RMI, DIB e atrasados antes de ativar qualquer resultado.
