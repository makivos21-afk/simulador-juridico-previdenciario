# Empacotamento e instalação

O build nativo do Windows usa PyInstaller + Inno Setup 6. O script build_windows.ps1 é executado na máquina de compilação ou no CI, não pelo usuário final.

## O instalador Windows está configurado para

- Instalar o aplicativo em pasta própria sob a área de programas do usuário.
- Registrar a desinstalação no Windows.
- Criar atalho no Menu Iniciar.
- Oferecer atalho na Área de Trabalho, marcado por padrão na primeira instalação.
- Oferecer abertura do aplicativo ao concluir a instalação.
- Manter banco SQLite, PDFs CNIS, documentos e backups em %LOCALAPPDATA%\SimuladorPrevidenciario, fora da pasta do programa.
- Preservar os dados por padrão durante a desinstalação. A exclusão exige duas confirmações explícitas.

## Arquivo esperado

release-assets/Instalador_Simulador_Juridico_Previdenciario-<versão>.exe

## Antes da distribuição

O script realiza compileall, executa pytest, empacota a aplicação e só então chama o Inno Setup. Se a compilação ou qualquer teste falhar, o instalador não é gerado.

A configuração de CI ainda precisa ser executada em runner Windows e o instalador precisa ser instalado/desinstalado em uma máquina limpa. O código-fonte do instalador não prova, por si só, que o EXE foi compilado ou validado.

## Segurança e limites

- O executável ainda não tem assinatura digital; o Windows pode exibir aviso de editor desconhecido.
- Dados locais nunca devem ser incluídos no pacote nem publicados no repositório.
- A versão 0.5.0-dev não libera RMI definitiva.
