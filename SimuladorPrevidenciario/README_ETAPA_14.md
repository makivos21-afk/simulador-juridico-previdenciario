# Etapa 14 — Marco do período básico de cálculo (PBC)

## O que foi integrado

O cadastro do segurado agora registra DER, DIB e o marco temporal utilizado para determinar o fim do PBC:

- DER — data de entrada do requerimento;
- DAT — data do afastamento do trabalho;
- DII — data de início da incapacidade;
- acidente — para a hipótese de auxílio-acidente sem benefício temporário anterior;
- datas legais de aquisição do direito previstas para EC 20/1998, Lei 9.876/1999 e EC 103/2019;
- DICB — data de implementação das condições, quando aplicável.

A aplicação calcula o fim do PBC no último dia do mês anterior ao evento selecionado. A tela apresenta a orientação para benefícios por incapacidade: quando segurado empregado, se a DII for anterior à DAT, deve ser conferida a regra que utiliza a DAT. A aplicação não infere esse evento; exige que o usuário confira e escolha o marco com base na documentação.

## Proteções

- DER ausente não é substituída por uma data de simulação para confirmar o PBC.
- Quando há DER cadastrada e a DIB está ausente, usa-se provisoriamente o mês da DER para localizar a tabela MPS, com aviso.
- Em direito adquirido, a DIB deve corresponder à DER; ausência de DER ou divergência bloqueia a média corrigida.
- No marco DER, divergência de mês entre DER e DIB também bloqueia a média até conferência.
- Os marcos DAT, DII, acidente e datas de aquisição são registrados, mas não liberam uma média compartilhada: esta versão ainda não possui fórmulas segregadas e homologadas para cada hipótese.
- A conversão dos rótulos da tela em códigos estáveis é aplicada tanto no cadastro quanto na edição.
- Bancos de versões anteriores recebem colunas PBC por migração aditiva, preservando os clientes já cadastrados.

## Fundamento normativo

A IN PRES/INSS nº 128/2022, art. 222, disciplina os marcos de apuração do PBC. O § 1º determina a consideração das contribuições até o mês anterior ao marco aplicável; o § 2º determina que, no direito adquirido referido no inciso V, a DIB será a DER; os §§ 4º e 5º tratam de situações de incapacidade e auxílio-acidente. A aplicação mantém a conferência documental como responsabilidade do usuário. <https://www.in.gov.br/en/web/dou/-/instrucao-normativa-pres/inss-n-128-de-28-de-marco-de-2022-389275446>

## Testes

No commit `2b59d3fa57eed07880d17704f0e30b651da9e1b4`, o GitHub Actions concluiu compilação e suíte Python 3.12 com **133 testes aprovados e 2 avisos**.

Os testes cobrem migração aditiva do banco antigo, datas legais fixas, marcos inválidos, ausência de DER/DII, uso provisório do mês da DER, divergência de DER/DIB, cálculo do último dia do PBC e conversão dos rótulos da interface.

## Limitação desta etapa

A implementação é conservadora. Os marcos alternativos são armazenados e usados para a triagem temporal, mas a média corrigida e a RMI ficam bloqueadas enquanto não houver cálculo próprio e homologado para cada hipótese. O sistema não substitui análise previdenciária, cálculo oficial nem decisão do INSS.
