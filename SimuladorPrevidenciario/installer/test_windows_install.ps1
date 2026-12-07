$ErrorActionPreference = "Stop"

# Executado somente no runner descartável do GitHub Actions após a compilação.
# Não deve ser apontado para uma instalação ou pasta de dados de usuário real.
$Installer = Join-Path (Join-Path $PSScriptRoot "..\release-assets") "SimuladorJuridicoPrevidenciarioSetup.exe"
if (-not (Test-Path $Installer)) {
    throw "Instalador Windows não encontrado para o teste de instalação."
}

$DataRoot = Join-Path $env:LOCALAPPDATA "SimuladorPrevidenciario"
if (Test-Path $DataRoot) {
    throw "A pasta de dados já existe no runner. O teste foi interrompido para não tocar em dados preexistentes."
}

$InstallRoot = Join-Path $env:RUNNER_TEMP ("SJP-Install-Smoke-" + [guid]::NewGuid().ToString("N"))
$AppName = "Simulador Jurídico Previdenciário"
$CurrentAppVersion = if ($env:APP_VERSION) { $env:APP_VERSION } else { "0.6.3-dev" }
$AppExe = Join-Path $InstallRoot "SimuladorJuridicoPrevidenciario.exe"
$Uninstaller = Join-Path $InstallRoot "unins000.exe"
$Marker = Join-Path $DataRoot "ci-preserve-data-smoke-test.txt"
$DataDb = Join-Path $DataRoot "simulador_previdenciario.sqlite3"
$SelfTestDataRoot = Join-Path $env:RUNNER_TEMP "SJP-Startup-SelfTest-Data"
$CurrentInstallerBackup = Join-Path $env:RUNNER_TEMP "SJP-current-setup.exe"
$BaselineInstaller = Join-Path $env:RUNNER_TEMP "SJP-baseline-0.4.9-setup.exe"
$Uninstalled = $false
$CurrentInstallerStaged = $false

function Assert-TestDatabase {
    $value = & python -c "import sqlite3; c=sqlite3.connect(r'$DataDb'); print(c.execute('SELECT valor FROM ci_preservacao WHERE id=1').fetchone()[0]); c.close()"
    if ($LASTEXITCODE -ne 0 -or ($value -join '').Trim() -ne "registro preservado") {
        throw "O banco SQLite de teste não manteve o registro esperado."
    }
}

function Assert-PackagedStartup {
    param([string]$Stage)

    if (Test-Path -LiteralPath $SelfTestDataRoot) {
        Remove-Item -LiteralPath $SelfTestDataRoot -Recurse -Force
    }
    New-Item -ItemType Directory -Path $SelfTestDataRoot -Force | Out-Null

    $previousDbDir = $env:SIMULADOR_PREV_DB_DIR
    try {
        # O autoteste usa uma base temporária isolada e nunca toca nos dados
        # fictícios usados para verificar a preservação durante atualização.
        $env:SIMULADOR_PREV_DB_DIR = $SelfTestDataRoot
        $process = Start-Process -FilePath $AppExe -ArgumentList @("--self-test") -Wait -PassThru
        if ($process.ExitCode -ne 0) {
            throw "Autoteste do executável falhou em '$Stage' com código $($process.ExitCode)."
        }

        $selfTestDb = Join-Path $SelfTestDataRoot "simulador_previdenciario.sqlite3"
        if (-not (Test-Path -LiteralPath $selfTestDb -PathType Leaf)) {
            throw "O autoteste '$Stage' terminou sem criar o banco isolado esperado."
        }
        $pythonCheck = @'
import sqlite3, sys
connection = sqlite3.connect(sys.argv[1])
try:
    integrity = connection.execute("PRAGMA quick_check").fetchone()[0]
    tables = {row[0] for row in connection.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    required = {"clientes", "vinculos", "remuneracoes", "normas_previdenciarias", "regras_previdenciarias", "jurisprudencia_previdenciaria"}
    valid = integrity == "ok" and required.issubset(tables)
    if valid:
        valid = connection.execute("SELECT COUNT(*) FROM regras_previdenciarias").fetchone()[0] > 0
    sys.exit(0 if valid else 1)
finally:
    connection.close()
'@
        & python -c $pythonCheck $selfTestDb
        if ($LASTEXITCODE -ne 0) {
            throw "O banco criado pelo autoteste '$Stage' não passou na verificação independente."
        }
        Write-Host "SUCESSO: executável empacotado inicializou banco, esquema e catálogo jurídico em '$Stage'."
    }
    finally {
        if ($null -eq $previousDbDir) {
            Remove-Item Env:SIMULADOR_PREV_DB_DIR -ErrorAction SilentlyContinue
        }
        else {
            $env:SIMULADOR_PREV_DB_DIR = $previousDbDir
        }
        if (Test-Path -LiteralPath $SelfTestDataRoot) {
            Remove-Item -LiteralPath $SelfTestDataRoot -Recurse -Force
        }
    }
}

function Assert-InstalledOcrModels {
    $modelsDirectory = Join-Path $InstallRoot "_internal\rapidocr\models"
    $requiredModels = @(
        "PP-OCRv6_det_small.onnx",
        "PP-OCRv6_rec_small.onnx",
        "ch_ppocr_mobile_v2.0_cls_mobile.onnx"
    )
    foreach ($model in $requiredModels) {
        $modelPath = Join-Path $modelsDirectory $model
        if (-not (Test-Path -LiteralPath $modelPath -PathType Leaf)) {
            throw "Modelo OCR obrigatório ausente após a instalação: $modelPath"
        }
        if ((Get-Item -LiteralPath $modelPath).Length -le 0) {
            throw "Modelo OCR obrigatório está vazio após a instalação: $modelPath"
        }
        Write-Host "Modelo OCR instalado e conferido: $model"
    }
}

try {
    $installArgs = @(
        "/VERYSILENT",
        "/SUPPRESSMSGBOXES",
        "/NORESTART",
        "/SP-",
        ('/DIR="' + $InstallRoot + '"')
    )

    # Gera um instalador-base 0.4.9 usando os mesmos arquivos do aplicativo,
    # mas com metadados de versão anteriores, para exercitar a atualização.
    $ProgramFilesX86 = [Environment]::GetFolderPath("ProgramFilesX86")
    $Iscc = (Get-Command ISCC.exe -ErrorAction SilentlyContinue).Source
    if (-not $Iscc) {
        $Candidate = Join-Path $ProgramFilesX86 "Inno Setup 6\ISCC.exe"
        if (Test-Path $Candidate) { $Iscc = $Candidate }
    }
    if (-not $Iscc) {
        throw "Inno Setup 6 não foi encontrado para gerar o pacote-base de atualização."
    }

    $InstallerScript = Join-Path $PSScriptRoot "windows.iss"
    Copy-Item -LiteralPath $Installer -Destination $CurrentInstallerBackup -Force
    $CurrentInstallerStaged = $true
    Remove-Item -LiteralPath $Installer -Force
    # Define a versão-base pelo ambiente, igual ao fluxo de compilação normal.
    # O Inno Setup lê APP_VERSION como texto via GetEnv no windows.iss.
    $PreviousAppVersion = $env:APP_VERSION
    $BaselineCompileExitCode = 0
    try {
        $env:APP_VERSION = "0.4.9"
        & $Iscc $InstallerScript
        $BaselineCompileExitCode = $LASTEXITCODE
    }
    finally {
        if ($null -eq $PreviousAppVersion) {
            Remove-Item Env:APP_VERSION -ErrorAction SilentlyContinue
        }
        else {
            $env:APP_VERSION = $PreviousAppVersion
        }
    }
    if ($BaselineCompileExitCode -ne 0 -or -not (Test-Path $Installer)) {
        throw "Não foi possível gerar o instalador-base 0.4.9 para o teste de atualização."
    }
    Move-Item -LiteralPath $Installer -Destination $BaselineInstaller -Force
    Copy-Item -LiteralPath $CurrentInstallerBackup -Destination $Installer -Force

    Write-Host "Instalando a versão-base 0.4.9 em pasta temporária: $InstallRoot"
    $process = Start-Process -FilePath $BaselineInstaller -ArgumentList $installArgs -Wait -PassThru
    if ($process.ExitCode -ne 0) {
        throw "Instalador-base 0.4.9 terminou com código $($process.ExitCode)."
    }

    if (-not (Test-Path $AppExe)) {
        throw "Executável principal não foi instalado no destino esperado."
    }
    if (-not (Test-Path $Uninstaller)) {
        throw "Desinstalador Inno Setup não foi criado."
    }
    Assert-InstalledOcrModels

    $uninstallEntries = @(
        Get-ItemProperty -Path "HKCU:\Software\Microsoft\Windows\CurrentVersion\Uninstall\*" -ErrorAction SilentlyContinue |
            Where-Object {
                $_.DisplayName -like "*Simulador Jurídico Previdenciário*" -or
                $_.UninstallString -like "*SimuladorJuridicoPrevidenciario*"
            }
    )
    foreach ($entry in $uninstallEntries) {
        Write-Host ("Registro detectado: DisplayName='{0}'; DisplayVersion='{1}'; UninstallString='{2}'" -f $entry.DisplayName, $entry.DisplayVersion, $entry.UninstallString)
    }
    $uninstallEntry = $uninstallEntries | Select-Object -First 1
    if (-not $uninstallEntry) {
        throw "O pacote-base 0.4.9 não criou registro em HKCU\\Software\\Microsoft\\Windows\\CurrentVersion\\Uninstall."
    }
    if ([string]$uninstallEntry.DisplayVersion -ne "0.4.9") {
        throw ("Versão registrada inesperada. Esperado 0.4.9; encontrado '{0}'." -f $uninstallEntry.DisplayVersion)
    }

    $programsRoot = Join-Path $env:APPDATA "Microsoft\Windows\Start Menu\Programs"
    $startMenuShortcut = Get-ChildItem -Path $programsRoot -Filter "*.lnk" -File -Recurse -ErrorAction SilentlyContinue |
        Where-Object { $_.BaseName -eq $AppName } |
        Select-Object -First 1
    if (-not $startMenuShortcut) {
        throw "Atalho do Menu Iniciar não foi encontrado."
    }

    $desktopRoot = [Environment]::GetFolderPath("Desktop")
    $desktopShortcut = Join-Path $desktopRoot ($AppName + ".lnk")
    if (-not (Test-Path $desktopShortcut)) {
        throw "Atalho da Área de Trabalho, habilitado por padrão, não foi criado."
    }

    Write-Host "Instalação-base 0.4.9, registro de desinstalação e atalhos verificados."

    # Cria um arquivo-sentinela fictício para comprovar que a desinstalação
    # silenciosa usa a opção padrão de preservar a pasta de dados.
    New-Item -ItemType Directory -Path $DataRoot -Force | Out-Null
    Set-Content -Path $Marker -Value "Dado descartável criado pelo teste automatizado." -Encoding UTF8
    & python -c "import sqlite3; c=sqlite3.connect(r'$DataDb'); c.execute('CREATE TABLE ci_preservacao (id INTEGER PRIMARY KEY, valor TEXT NOT NULL)'); c.execute('INSERT INTO ci_preservacao(valor) VALUES (?)', ('registro preservado',)); c.commit(); c.close()"
    if ($LASTEXITCODE -ne 0) {
        throw "Não foi possível criar o banco SQLite fictício para o teste."
    }
    Assert-TestDatabase
    $dbHashBeforeReinstall = (Get-FileHash -LiteralPath $DataDb -Algorithm SHA256).Hash

    Write-Host "Atualizando de 0.4.9 para $CurrentAppVersion sobre a instalação existente."
    $process = Start-Process -FilePath $Installer -ArgumentList $installArgs -Wait -PassThru
    if ($process.ExitCode -ne 0) {
        throw "A atualização 0.4.9 para $CurrentAppVersion terminou com código $($process.ExitCode)."
    }
    if (-not (Test-Path $AppExe) -or -not (Test-Path $Uninstaller)) {
        throw "A atualização removeu ou deixou de criar os arquivos principais do programa."
    }
    Assert-InstalledOcrModels
    Assert-PackagedStartup -Stage "versão atualizada $CurrentAppVersion"
    if (-not (Test-Path $Marker)) {
        throw "A atualização apagou o arquivo-sentinela dos dados."
    }
    $updatedEntry = Get-ItemProperty -Path "HKCU:\Software\Microsoft\Windows\CurrentVersion\Uninstall\*" -ErrorAction SilentlyContinue |
        Where-Object { $_.DisplayName -like "$AppName*" } |
        Select-Object -First 1
    if (-not $updatedEntry -or $updatedEntry.DisplayVersion -ne $CurrentAppVersion) {
        throw "O registro do Windows não foi atualizado para a versão $CurrentAppVersion."
    }
    Assert-TestDatabase
    $dbHashAfterReinstall = (Get-FileHash -LiteralPath $DataDb -Algorithm SHA256).Hash
    if ($dbHashAfterReinstall -ne $dbHashBeforeReinstall) {
        throw "A atualização alterou o arquivo do banco SQLite de teste."
    }
    Write-Host "SUCESSO: atualização 0.4.9 para $CurrentAppVersion manteve o banco SQLite e o arquivo-sentinela."

    Write-Host "Desinstalando silenciosamente; as caixas suprimidas usam a resposta padrão NÃO."
    $process = Start-Process -FilePath $Uninstaller -ArgumentList @(
        "/VERYSILENT",
        "/SUPPRESSMSGBOXES",
        "/NORESTART"
    ) -Wait -PassThru
    if ($process.ExitCode -ne 0) {
        throw "Desinstalador terminou com código $($process.ExitCode)."
    }
    $Uninstalled = $true

    if (Test-Path $InstallRoot) {
        throw "A pasta do programa permaneceu após a desinstalação."
    }
    if (-not (Test-Path $Marker)) {
        throw "A desinstalação apagou a pasta de dados, contrariando a opção padrão de preservação."
    }
    Assert-TestDatabase
    $dbHashAfterUninstall = (Get-FileHash -LiteralPath $DataDb -Algorithm SHA256).Hash
    if ($dbHashAfterUninstall -ne $dbHashBeforeReinstall) {
        throw "A desinstalação alterou o arquivo do banco SQLite de teste."
    }

    $remainingEntry = Get-ItemProperty -Path "HKCU:\Software\Microsoft\Windows\CurrentVersion\Uninstall\*" -ErrorAction SilentlyContinue |
        Where-Object { $_.DisplayName -like "$AppName*" } |
        Select-Object -First 1
    if ($remainingEntry) {
        throw "O registro de desinstalação permaneceu após remover o programa."
    }

    if (Test-Path $desktopShortcut) {
        throw "O atalho da Área de Trabalho permaneceu após a desinstalação."
    }
    $remainingShortcut = Get-ChildItem -Path $programsRoot -Filter "*.lnk" -File -Recurse -ErrorAction SilentlyContinue |
        Where-Object { $_.BaseName -eq $AppName } |
        Select-Object -First 1
    if ($remainingShortcut) {
        throw "O atalho do Menu Iniciar permaneceu após a desinstalação."
    }

    Write-Host "SUCESSO: atualização 0.4.9 para $CurrentAppVersion e desinstalação preservaram o banco SQLite fictício e os dados por padrão."
}
finally {
    # O runner é descartável. Remove apenas os artefatos criados por este teste;
    # não remove a pasta de dados se algum conteúdo inesperado tiver surgido.
    if (Test-Path $Marker) {
        Remove-Item -LiteralPath $Marker -Force
    }
    if (Test-Path $DataDb) {
        Remove-Item -LiteralPath $DataDb -Force
    }
    if ((Test-Path $DataRoot) -and -not (Get-ChildItem -LiteralPath $DataRoot -Force | Select-Object -First 1)) {
        Remove-Item -LiteralPath $DataRoot -Force
    }
    if ((Test-Path $Uninstaller) -and -not $Uninstalled) {
        try {
            Start-Process -FilePath $Uninstaller -ArgumentList @(
                "/VERYSILENT",
                "/SUPPRESSMSGBOXES",
                "/NORESTART"
            ) -Wait | Out-Null
        }
        catch {
            Write-Warning "Não foi possível concluir a limpeza do programa temporário: $_"
        }
    }
    if ($CurrentInstallerStaged -and (Test-Path $CurrentInstallerBackup) -and -not (Test-Path $Installer)) {
        Copy-Item -LiteralPath $CurrentInstallerBackup -Destination $Installer -Force
    }
    if (Test-Path $CurrentInstallerBackup) {
        Remove-Item -LiteralPath $CurrentInstallerBackup -Force
    }
    if (Test-Path $BaselineInstaller) {
        Remove-Item -LiteralPath $BaselineInstaller -Force
    }
    if (Test-Path $InstallRoot) {
        Remove-Item -LiteralPath $InstallRoot -Recurse -Force -ErrorAction SilentlyContinue
    }
}
