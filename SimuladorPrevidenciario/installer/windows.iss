#ifndef AppVersion
  #if GetEnv("APP_VERSION") != ""
    #define AppVersion GetEnv("APP_VERSION")
  #else
    #define AppVersion "0.5.1-dev"
  #endif
#endif

#define AppName "Simulador Jurídico Previdenciário"
#define AppExe "SimuladorJuridicoPrevidenciario.exe"

[Setup]
AppId={{2D8BC890-72D5-4FB1-9F30-5F9A6C7A8D21}
AppName={#AppName}
AppVersion={#AppVersion}
AppVerName={#AppName} {#AppVersion}
AppPublisher=Simulador Jurídico Previdenciário
DefaultDirName={autopf}\Simulador Jurídico Previdenciário
DefaultGroupName={#AppName}
UninstallDisplayName={#AppName}
UninstallDisplayIcon={app}\{#AppExe}
OutputDir=..\release-assets
OutputBaseFilename=SimuladorJuridicoPrevidenciarioSetup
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
Name: "{group}\{#AppName}"; Filename: "{app}\{#AppExe}"; WorkingDir: "{app}"
Name: "{autodesktop}\{#AppName}"; Filename: "{app}\{#AppExe}"; WorkingDir: "{app}"; Tasks: desktopicon

[Run]
Filename: "{app}\{#AppExe}"; Description: "Abrir {#AppName}"; Flags: postinstall nowait skipifsilent

[Code]
var
  DeleteUserData: Boolean;

function InitializeUninstall(): Boolean;
var
  DataDir: String;
begin
  Result := True;
  DeleteUserData := False;
  DataDir := ExpandConstant('{localappdata}\SimuladorPrevidenciario');

  if DirExists(DataDir) then
  begin
    if SuppressibleMsgBox(
      'Deseja apagar também o banco de clientes, os CNIS, documentos e backups locais? ' +
      'Selecione NÃO para preservar seus dados (recomendado).',
      mbConfirmation, MB_YESNO or MB_DEFBUTTON2, IDNO) = IDYES then
    begin
      DeleteUserData :=
        SuppressibleMsgBox(
          'CONFIRMAÇÃO FINAL: todos os dados locais do Simulador serão apagados e não poderão ser recuperados pelo desinstalador. Deseja apagar mesmo assim?',
          mbCriticalError, MB_YESNO or MB_DEFBUTTON2, IDNO) = IDYES;
    end;
  end;
end;

procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
var
  DataDir: String;
begin
  if (CurUninstallStep = usUninstall) and DeleteUserData then
  begin
    DataDir := ExpandConstant('{localappdata}\SimuladorPrevidenciario');
    if DirExists(DataDir) then
      DelTree(DataDir, True, True, True);
  end;
end;
