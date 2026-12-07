# Empacotamento e instalação

## Fluxo oficial

O único fluxo de distribuição mantido é `.github/workflows/package-release.yml`. O instalador Windows é compilado com PyInstaller e Inno Setup 6 pelo script `build_windows.ps1`; não use workflows antigos de build separados nem instaladores gerados por revisões anteriores.

O script de build executa a compilação Python, os testes e o empacotamento. Se a compilação ou a suíte de testes falhar, a etapa de geração do instalador não deve ser considerada válida.

## Instalação Windows

O instalador:

- Instala o aplicativo em pasta própria.
- Registra a desinstalação em Aplicativos Instalados/Programas e Recursos.
- Cria atalho no Menu Iniciar e oferece atalho na Área de Trabalho.
- Mantém banco SQLite, PDFs CNIS, documentos e backups em `%LOCALAPPDATA%\SimuladorPrevidenciario`, fora da pasta do programa.
- Preserva os dados por padrão durante a desinstalação. Apagá-los exige duas confirmações explícitas.

O nome do executável de distribuição é `SimuladorJuridicoPrevidenciarioSetup.exe`, publicado como ativo da página de [Releases do GitHub](https://github.com/makivos21-afk/simulador-juridico-previdenciario/releases).

## Atualizador automático no aplicativo

Em builds Windows empacotados, o aplicativo consulta a página pública de Releases em segundo plano ao iniciar. O cabeçalho também oferece o botão **Verificar atualizações** para consulta manual. Se houver uma versão mais recente, o usuário escolhe se deseja baixar e instalar; a checagem não bloqueia a abertura do sistema.

O atualizador:

- Consulta somente metadados públicos de versão do repositório GitHub. Não lê nem envia nome, CPF, NIT, CNIS, banco SQLite, documentos ou backups dos clientes.
- Usa a data de publicação e o identificador do commit para distinguir builds de desenvolvimento que compartilham o mesmo número de versão.
- Baixa o instalador oficial Windows da Release, confere tamanho, formato executável e SHA-256 antes de abri-lo.
- Inicia o instalador Inno Setup existente. O banco e os documentos ficam em `%LOCALAPPDATA%\SimuladorPrevidenciario`, fora da pasta substituída pelo instalador.

A checagem depende de conexão HTTPS com GitHub. Se a rede estiver indisponível, o aplicativo continua funcionando normalmente e a consulta manual pode ser repetida depois. O SHA-256 detecta alterações ou corrupção do arquivo em trânsito; ele não substitui uma assinatura digital Authenticode do editor, que ainda não está configurada.

## Teste automatizado em Windows

O workflow usa um runner descartável para instalar o pacote, conferir o executável, o registro de desinstalação e os atalhos, criar dados fictícios, simular uma reinstalação e comparar o SHA-256 do banco antes/depois. Em seguida, desinstala e confere que o programa foi removido e que os dados fictícios foram preservados.

Esse smoke test verifica a instalação e a reinstalação do mesmo pacote; não substitui o teste de atualização entre duas versões distintas. A escolha interativa de apagar dados e as duas confirmações devem ser testadas apenas em ambiente descartável.

O smoke test também executa o próprio EXE instalado com o argumento `--self-test`, em uma pasta de dados temporária e isolada. O autoteste inicializa o esquema e a base jurídica, executa `PRAGMA quick_check` e `PRAGMA foreign_key_check`, confere a versão do esquema e exige as tabelas essenciais. O runner valida novamente o banco criado pelo executável. Esse caminho detecta falhas de importação/empacotamento e de inicialização sem abrir a interface gráfica; não substitui a homologação manual dos fluxos visuais.

## macOS

O fluxo único de pacotes também contém uma etapa macOS, executada em tags de versão ou por acionamento manual. A existência da etapa não significa que há um pacote macOS homologado; consulte os resultados reais em Actions antes de distribuir.

## Segurança e limites

- O executável Windows não tem assinatura digital; o sistema pode exibir aviso de editor desconhecido.
- Dados locais nunca devem ser incluídos no pacote nem publicados no repositório.
- A aprovação do empacotamento não homologa os cálculos previdenciários. Consulte o quadro de limites e validação no [status do projeto](../../STATUS_DO_PROJETO.md).
