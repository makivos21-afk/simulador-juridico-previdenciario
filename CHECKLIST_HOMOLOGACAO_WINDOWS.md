# Checklist de homologação manual — Windows

**Versão de referência:** 0.5.0-dev  
**Finalidade:** complementar o smoke test automatizado do GitHub Actions.  
**Ambiente obrigatório:** Windows Sandbox, máquina virtual ou computador de teste descartável, sem dados reais de clientes.

> Não execute os testes de exclusão de dados no computador principal nem em uma instalação que contenha CNIS, documentos ou bancos de clientes reais. Faça uma cópia de segurança antes de qualquer ensaio.

## 1. Preparação

- [ ] Conferir a versão e o SHA-256 do instalador que será avaliado.
- [ ] Registrar a versão anterior instalada, se o teste incluir atualização.
- [ ] Confirmar que o ambiente não contém a pasta `%LOCALAPPDATA%\SimuladorPrevidenciario` de outro teste ou usuário.
- [ ] Criar somente dados fictícios: um cliente de homologação, um vínculo, uma remuneração e um PDF sintético sem dados pessoais reais.
- [ ] Fechar o aplicativo antes de atualizar ou desinstalar.

## 2. Instalação limpa

- [ ] Executar o instalador com as opções padrão.
- [ ] Confirmar a instalação em pasta própria do usuário.
- [ ] Confirmar o registro em **Configurações → Aplicativos → Aplicativos instalados** (ou **Programas e Recursos**).
- [ ] Confirmar o atalho no Menu Iniciar.
- [ ] Confirmar o atalho na Área de Trabalho, se a tarefa estiver marcada.
- [ ] Abrir e fechar o aplicativo sem erro.
- [ ] Confirmar que o banco e os documentos ficam fora da pasta do programa, em `%LOCALAPPDATA%\SimuladorPrevidenciario`.

## 3. Atualização sobre versão anterior

- [ ] Instalar a versão anterior de teste e criar os dados fictícios.
- [ ] Fazer backup pelo próprio aplicativo.
- [ ] Registrar o SHA-256 do arquivo SQLite de teste.
- [ ] Executar o novo instalador sobre a instalação existente, mantendo o diretório anterior.
- [ ] Abrir o aplicativo e confirmar que o cliente fictício, vínculos, remunerações, CNIS e histórico continuam acessíveis.
- [ ] Confirmar que a versão exibida corresponde ao pacote novo.
- [ ] Confirmar que o banco SQLite continua íntegro e que os documentos continuam presentes.

## 4. Desinstalação com preservação

- [ ] Desinstalar pelo registro do Windows.
- [ ] Na primeira pergunta sobre apagar os dados, escolher **Não**.
- [ ] Confirmar que o programa e os atalhos foram removidos.
- [ ] Confirmar que o banco, os CNIS, documentos e backups continuam na pasta de dados.
- [ ] Reinstalar o programa e repetir o teste escolhendo **Sim** na primeira pergunta e **Não** na confirmação final.
- [ ] Confirmar novamente que os dados foram preservados.

## 5. Exclusão intencional — somente ambiente descartável

> Esta etapa apaga permanentemente o banco, os CNIS, documentos e backups da pasta de dados. Não a execute fora de uma VM/Sandbox descartável contendo exclusivamente dados fictícios.

- [ ] Recriar dados fictícios e confirmar que o backup também é descartável.
- [ ] Desinstalar o programa.
- [ ] Escolher **Sim** na primeira pergunta.
- [ ] Ler a confirmação final e escolher **Sim** somente para concluir este ensaio.
- [ ] Confirmar que a pasta `%LOCALAPPDATA%\SimuladorPrevidenciario` foi removida.
- [ ] Confirmar que programa, registro de desinstalação e atalhos também foram removidos.

## 6. Registro do resultado

- [ ] Registrar data, Windows (edição/versão), versão do instalador e SHA-256.
- [ ] Registrar cada etapa como aprovada, reprovada ou não executada.
- [ ] Guardar logs e capturas sem CPF, nome, CNIS ou qualquer dado pessoal.
- [ ] Em caso de falha, preservar logs e interromper a distribuição até a correção.

## Limites conhecidos

O smoke test do GitHub Actions valida a instalação da versão-base 0.4.9, a atualização para 0.5.0-dev, o registro correto das versões no Windows, os atalhos, a integridade do banco SQLite fictício por SHA-256 e conteúdo, e a desinstalação silenciosa com preservação dos dados. A atualização entre versões distintas foi aprovada na execução https://github.com/makivos21-afk/simulador-juridico-previdenciario/actions/runs/46778354780. Este teste automatizado não substitui a abertura visual do aplicativo em Windows limpo nem as duas confirmações interativas de exclusão de dados, que continuam exigindo homologação em ambiente descartável.

O instalador 0.5.0-dev ainda não tem assinatura digital. A ausência de assinatura pode gerar avisos de editor não reconhecido; não desative o antivírus nem crie exceções para concluir a homologação.
