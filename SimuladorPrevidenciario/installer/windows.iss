#define AppName "Simulador Jurídico Previdenciário"
#define AppVersion "0.5.0-dev"
#define AppExe "SimuladorJuridicoPrevidenciario.exe"

[Setup]
AppId={{2D8BC890-72D5-4FB1-9F30-5F9A6C7A8D21}
AppName={#AppName}
AppVersion={#AppVersion}
AppPublisher=Simulador Jurídico Previdenciário
DefaultDirName={localappdata}\Programs\Simulador Jurídico Previdenciário
DefaultGroupName={#AppName}
UninstallDisplayIcon={app}\{#AppExe}
OutputDir=..\release-assets
OutputBaseFilename=Instalador_Simulador_Juridico_Previdenciario_{#AppVersion}
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
PrivilegesRequired=lowest
ArchitecturesInstallIn64BitMode=x64
DisableProgramGroupPage=yes
SetupLogging=yes
CloseApplications=yes
RestartApplications=no
Uninstallable=yes

[Languages]
Name: "brazilianportuguese"; MessagesFile: "compiler:Languages\BrazilianPortuguese.isl"

[Tasks]
Name: "desktopicon"; Description: "Criar atalho na Área de Trabalho"; GroupDescription: "Atalhos:"; Flags: checkedonce

[Files]
Source: "..\dist\SimuladorJuridicoPrevidenciario\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{group}\{#AppName}"; Filename: "{app}\{#AppExe}"
Name: "{autodesktop}\{#AppName}"; Filename: "{app}\{#AppExe}"; Tasks: desktopicon

[Run]
Filename: "{app}\{#AppExe}"; Description: "Abrir {#AppName}"; Flags: postinstall nowait skipifsilent

[Code]
procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
var
  DataDir: String;
begin
  if CurUninstallStep = usUninstall then
  begin
    DataDir := ExpandConstant('{localappdata}\SimuladorPrevidenciario');
    if DirExists(DataDir) then
    begin
      if MsgBox(
        'Deseja apagar também o banco de clientes, os CNIS, documentos e backups locais? ' +
        'Selecione NÃO para preservar seus dados (recomendado).',
        mbConfirmation, MB_YESNO or MB_DEFBUTTON2) = IDYES then
      begin
        DelTree(DataDir, True, True, True);
      end;
    end;
  end;
end;
