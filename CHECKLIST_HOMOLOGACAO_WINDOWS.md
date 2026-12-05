# Checklist de homologação manual — Windows

**Versão de referência:** v0.9.13-dev-ba1182c  
**Finalidade:** complementar os testes automatizados do GitHub Actions.  
**Ambiente obrigatório:** Windows Sandbox, máquina virtual ou computador de teste descartável, sem dados reais de clientes.

> Não execute testes de exclusão no computador principal nem em instalação que contenha CNIS, documentos ou banco de clientes reais. Use dados sintéticos e faça backup antes dos ensaios.

## 1. Preparação
- [ ] Conferir a versão e o SHA-256 do instalador na página da Release.
- [ ] Registrar a versão anterior instalada, se o teste incluir atualização.
- [ ] Confirmar que o ambiente não contém dados de outro teste em `%LOCALAPPDATA%\SimuladorPrevidenciario`.
- [ ] Separar um CNIS sintético ou anonimizado com dados de segurado, vínculos, remunerações e indicadores.
- [ ] Fechar o aplicativo antes de atualizar ou desinstalar.

## 2. Instalação limpa
- [ ] Executar o instalador com as opções padrão.
- [ ] Confirmar a instalação em pasta própria do usuário.
- [ ] Confirmar o registro em **Configurações → Aplicativos → Aplicativos instalados** (ou **Programas e Recursos**).
- [ ] Confirmar os atalhos do Menu Iniciar e da Área de Trabalho, conforme as opções escolhidas.
- [ ] Abrir e fechar o aplicativo sem erro.
- [ ] Confirmar que banco e documentos ficam fora da pasta do programa, em `%LOCALAPPDATA%\SimuladorPrevidenciario`.

## 3. Pré-análise do CNIS antes do cadastro
- [ ] Abrir a opção **Analisar CNIS sem cadastro**.
- [ ] Selecionar o CNIS sintético/anonimizado e confirmar que o PDF original não é alterado.
- [ ] Conferir dados extraídos do segurado, vínculos, empregadores/identificadores, competências, remunerações e indicadores.
- [ ] Confirmar que indicadores desconhecidos, datas ambíguas, salários ausentes e registros de baixa confiança aparecem como pendências, sem valores inventados.
- [ ] Conferir que a prévia distingue dados utilizáveis de dados bloqueados por confiança ou pendência impeditiva.
- [ ] Quando faltar sexo ou data de nascimento, confirmar que a aplicação pede a informação em vez de adivinhá-la.
- [ ] Conferir a simulação preliminar, seus requisitos faltantes e avisos de que ela não é homologação definitiva.
- [ ] Navegar para outra tela e retornar; confirmar que a prévia permanece disponível antes do cadastro.
- [ ] Cancelar a pré-análise e confirmar que nenhum cliente foi criado no banco principal.
- [ ] Repetir a análise e escolher **Cadastrar pessoa e importar CNIS**; confirmar, somente no banco sintético, a criação do cadastro e a importação.

## 4. Formato das datas
- [ ] Conferir que datas civis são exibidas como **DD/MM/AAAA**.
- [ ] Usar casos de teste não ambíguos e ambíguos, por exemplo 05/01/1980 e 01/05/1980, e confirmar que dia e mês não se invertem.
- [ ] Conferir início e fim dos vínculos, data de nascimento, datas de documentos e pagamentos.
- [ ] Confirmar que competências mensais continuam em **AAAA-MM**.
- [ ] Confirmar que a persistência interna mantém datas ISO e que a reabertura dos registros não altera o dia e o mês.

## 5. Atualização sobre versão anterior
- [ ] Instalar a versão anterior de teste e criar dados fictícios.
- [ ] Fazer backup pelo próprio aplicativo e registrar o SHA-256 do SQLite fictício.
- [ ] Executar o novo instalador sobre a instalação existente.
- [ ] Confirmar que cliente fictício, vínculos, remunerações, CNIS, documentos e histórico continuam acessíveis.
- [ ] Confirmar que a versão exibida corresponde ao pacote novo.

## 6. Desinstalação com preservação
- [ ] Desinstalar pelo registro do Windows.
- [ ] Escolher preservar os dados.
- [ ] Confirmar que programa, atalhos e registro de desinstalação foram removidos.
- [ ] Confirmar que banco, CNIS, documentos e backups continuam na pasta de dados.
- [ ] Reinstalar e conferir que os dados preservados continuam acessíveis.

## 7. Exclusão intencional — somente ambiente descartável
> Esta etapa apaga permanentemente banco, CNIS, documentos e backups da pasta de dados. Execute exclusivamente em VM/Sandbox contendo dados fictícios.

- [ ] Recriar dados fictícios e confirmar que o backup também é descartável.
- [ ] Desinstalar o programa e escolher a opção de apagar os dados.
- [ ] Ler a confirmação final e só então confirmar a exclusão.
- [ ] Confirmar que a pasta de dados foi removida, além do programa, atalhos e registro de desinstalação.

## 8. Registro do resultado
- [ ] Registrar data, edição/versão do Windows, versão do instalador e SHA-256.
- [ ] Marcar cada item como aprovado, reprovado ou não executado.
- [ ] Guardar logs e capturas sem CPF, nome, NIT, CNIS real ou qualquer dado pessoal.
- [ ] Em caso de falha, preservar logs e interromper a distribuição até a correção.

## Limites dos testes automatizados

A suíte automatizada da versão de referência registrou **431 testes aprovados e 2 avisos** ([execução Python](https://github.com/makivos21-afk/simulador-juridico-previdenciario/actions/runs/47459967117)). O workflow Windows compilou o instalador e passou pelo teste automatizado de instalação/desinstalação ([execução Windows](https://github.com/makivos21-afk/simulador-juridico-previdenciario/actions/runs/47459966980)). Isso não substitui os testes manuais acima, especialmente os passos de pré-cadastro CNIS e os diálogos interativos de preservação ou exclusão dos dados.
