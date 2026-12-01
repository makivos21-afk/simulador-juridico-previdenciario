# Empacotamento e instalação

O build nativo do Windows usa PyInstaller + Inno Setup 6. O script build_windows.ps1 é executado na máquina de compilação ou no CI, não pelo usuário final.

## O instalador Windows está configurado para

- Instalar o aplicativo em pasta própria sob a área de programas do usuário.
- Registrar a desinstalação no Windows.
- Criar atalho no Menu Iniciar.
- Oferecer atalho na Área de Trabalho, marcado por padrão na primeira instalação.
- Oferecer abertura do aplicativo ao concluir a instalação.
- Manter banco SQLite, PDFs CNIS, documentos e backups em %LOCALAPPDATA%\SimuladorPrevidenciario, fora da pasta do programa.
- Preservar os dados por padrão durante a desinstalação. A exclusão exige duas confirmações explícitas. Em execução silenciosa de automação, ambas usam resposta padrão NÃO, sem bloquear o processo nem autorizar exclusão.

## Arquivo esperado

release-assets/Instalador_Simulador_Juridico_Previdenciario-<versão>.exe

## Antes da distribuição

O script realiza compileall, executa pytest, empacota a aplicação e só então chama o Inno Setup. Se a compilação ou qualquer teste falhar, o instalador não é gerado.

O workflow de empacotamento executa um teste em runner Windows descartável: instala em pasta temporária, confere executável, registro em Aplicativos Instalados e atalhos; cria um banco SQLite fictício e um arquivo-sentinela na pasta de dados; reinstala o mesmo pacote sobre a instalação existente para simular atualização in-place; compara o SHA-256 do banco antes/depois; desinstala em modo silencioso e verifica a remoção do programa/atalhos e a preservação do banco e do arquivo-sentinela. O teste aborta se a pasta de dados já existir no runner e remove somente os arquivos fictícios criados por ele. A reinstalação do mesmo pacote não substitui a validação de atualização entre versões diferentes. A escolha interativa de apagar dados e as duas confirmações continuam exigindo teste manual específico em ambiente descartável.

## Segurança e limites

- O executável ainda não tem assinatura digital; o Windows pode exibir aviso de editor desconhecido.
- Dados locais nunca devem ser incluídos no pacote nem publicados no repositório.
- A versão 0.5.0-dev não libera RMI definitiva.
