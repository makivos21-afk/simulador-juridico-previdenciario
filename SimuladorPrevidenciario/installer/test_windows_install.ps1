$ErrorActionPreference = "Stop"

# Executado somente no runner descartável do GitHub Actions após a compilação.
# Não deve ser apontado para uma instalação ou pasta de dados de usuário real.
$Installer = Get-ChildItem -Path (Join-Path $PSScriptRoot "..\release-assets") -Filter "SimuladorJuridicoPrevidenciarioSetup.exe" -File |
    Select-Object -First 1 -ExpandProperty FullName

if (-not $Installer -or -not (Test-Path $Installer)) {
    throw "Instalador Windows não encontrado para o teste de instalação."
}

$DataRoot = Join-Path $env:LOCALAPPDATA "SimuladorPrevidenciario"
if (Test-Path $DataRoot) {
    throw "A pasta de dados já existe no runner. O teste foi interrompido para não tocar em dados preexistentes."
}

$InstallRoot = Join-Path $env:RUNNER_TEMP ("SJP-Install-Smoke-" + [guid]::NewGuid().ToString("N"))
$AppName = "Simulador Jurídico Previdenciário"
$AppExe = Join-Path $InstallRoot "SimuladorJuridicoPrevidenciario.exe"
$Uninstaller = Join-Path $InstallRoot "unins000.exe"
$Marker = Join-Path $DataRoot "ci-preserve-data-smoke-test.txt"
$DataDb = Join-Path $DataRoot "simulador_previdenciario.sqlite3"
$Uninstalled = $false

function Assert-TestDatabase {
    $value = & python -c "import sqlite3; c=sqlite3.connect(r'$DataDb'); print(c.execute('SELECT valor FROM ci_preservacao WHERE id=1').fetchone()[0]); c.close()"
    if ($LASTEXITCODE -ne 0 -or ($value -join '').Trim() -ne "registro preservado") {
        throw "O banco SQLite de teste não manteve o registro esperado."
    }
}

try {
    Write-Host "Instalando silenciosamente em pasta temporária: $InstallRoot"
    $installArgs = @(
        "/VERYSILENT",
        "/SUPPRESSMSGBOXES",
        "/NORESTART",
        "/SP-",
        ('/DIR="' + $InstallRoot + '"')
    )
    $process = Start-Process -FilePath $Installer -ArgumentList $installArgs -Wait -PassThru
    if ($process.ExitCode -ne 0) {
        throw "Instalador terminou com código $($process.ExitCode)."
    }

    if (-not (Test-Path $AppExe)) {
        throw "Executável principal não foi instalado no destino esperado."
    }
    if (-not (Test-Path $Uninstaller)) {
        throw "Desinstalador Inno Setup não foi criado."
    }

    $uninstallEntry = Get-ItemProperty -Path "HKCU:\Software\Microsoft\Windows\CurrentVersion\Uninstall\*" -ErrorAction SilentlyContinue |
        Where-Object { $_.DisplayName -like "$AppName*" } |
        Select-Object -First 1
    if (-not $uninstallEntry) {
        throw "O aplicativo não foi registrado em Aplicativos Instalados do usuário."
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

    Write-Host "Instalação, registro de desinstalação e atalhos verificados."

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

    Write-Host "Reinstalando a mesma versão sobre a instalação existente para simular atualização in-place."
    $process = Start-Process -FilePath $Installer -ArgumentList $installArgs -Wait -PassThru
    if ($process.ExitCode -ne 0) {
        throw "A reinstalação terminou com código $($process.ExitCode)."
    }
    if (-not (Test-Path $AppExe) -or -not (Test-Path $Uninstaller)) {
        throw "A reinstalação removeu ou deixou de criar os arquivos principais do programa."
    }
    if (-not (Test-Path $Marker)) {
        throw "A reinstalação apagou o arquivo-sentinela dos dados."
    }
    Assert-TestDatabase
    $dbHashAfterReinstall = (Get-FileHash -LiteralPath $DataDb -Algorithm SHA256).Hash
    if ($dbHashAfterReinstall -ne $dbHashBeforeReinstall) {
        throw "A reinstalação alterou o arquivo do banco SQLite de teste."
    }
    Write-Host "SUCESSO: reinstalação in-place manteve o banco SQLite e o arquivo-sentinela."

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

    Write-Host "SUCESSO: instalação, reinstalação in-place e desinstalação preservaram o banco SQLite fictício e os dados por padrão."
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
    if (Test-Path $InstallRoot) {
        Remove-Item -LiteralPath $InstallRoot -Recurse -Force -ErrorAction SilentlyContinue
    }
}
