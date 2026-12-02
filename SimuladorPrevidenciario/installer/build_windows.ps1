$ErrorActionPreference = "Stop"

$ProjectRoot = Split-Path -Parent $PSScriptRoot
Set-Location $ProjectRoot

if (-not $env:APP_VERSION) {
    $env:APP_VERSION = "0.5.0-dev"
}

Write-Host "Preparando Simulador Jurídico Previdenciário $env:APP_VERSION"
python -m pip install --upgrade pip
python -m pip install -r requirements.txt

Write-Host "Compilando e executando testes..."
python -m compileall -q .
if ($LASTEXITCODE -ne 0) { throw "Falha na compilação dos módulos Python." }
python -m pytest -q
if ($LASTEXITCODE -ne 0) { throw "Os testes automatizados falharam. O instalador não será gerado." }

Write-Host "Gerando aplicação standalone..."
$PyInstallerArgs = @(
    "--noconfirm",
    "--clean",
    "--windowed",
    "--onedir",
    "--name", "SimuladorJuridicoPrevidenciario",
    "--collect-all", "customtkinter",
    "--collect-all", "fitz",
    "--collect-all", "pdfplumber",
    "--collect-all", "reportlab",
    "--collect-all", "PIL",
    "--collect-all", "openpyxl",
    "--collect-all", "rapidocr",
    "--collect-all", "onnxruntime",
    "--hidden-import", "atualizador_fatores_mps",
    "--hidden-import", "base_juridica",
    "--hidden-import", "bases_oficiais",
    "--hidden-import", "pacote_bases",
    "--hidden-import", "importador_tabelas",
    "--hidden-import", "restauracao_backup",
    "--hidden-import", "restaurar_backup",
    "app.py"
)
python -m PyInstaller @PyInstallerArgs
if ($LASTEXITCODE -ne 0) { throw "PyInstaller falhou. O instalador não será gerado." }

# O OCR é executado localmente; os três modelos ONNX precisam estar no pacote.
$OcrModelsDirectory = Join-Path $ProjectRoot "dist\\SimuladorJuridicoPrevidenciario\\_internal\\rapidocr\\models"
$RequiredOcrModels = @(
    "PP-OCRv6_det_small.onnx",
    "PP-OCRv6_rec_small.onnx",
    "ch_ppocr_mobile_v2.0_cls_mobile.onnx"
)
foreach ($model in $RequiredOcrModels) {
    $modelPath = Join-Path $OcrModelsDirectory $model
    if (-not (Test-Path -LiteralPath $modelPath -PathType Leaf)) {
        throw "Modelo OCR obrigatório ausente no pacote PyInstaller: $modelPath"
    }
    if ((Get-Item -LiteralPath $modelPath).Length -le 0) {
        throw "Modelo OCR obrigatório está vazio: $modelPath"
    }
    Write-Host "Modelo OCR conferido: $model"
}

$Iscc = (Get-Command ISCC.exe -ErrorAction SilentlyContinue).Source
if (-not $Iscc) {
    $ProgramFilesX86 = [Environment]::GetFolderPath("ProgramFilesX86")
    $Candidate = Join-Path $ProgramFilesX86 "Inno Setup 6\ISCC.exe"
    if (Test-Path $Candidate) { $Iscc = $Candidate }
}
if (-not $Iscc) {
    throw "Inno Setup 6 não foi encontrado. Instale-o na máquina de compilação."
}

$InstallerScript = Join-Path $PSScriptRoot "windows.iss"
Write-Host "Compilando instalador Inno Setup com APP_VERSION=$env:APP_VERSION..."
$OutputDirectory = Join-Path $ProjectRoot "release-assets"
New-Item -ItemType Directory -Force -Path $OutputDirectory | Out-Null
& $Iscc $InstallerScript
if ($LASTEXITCODE -ne 0) { throw "Inno Setup falhou com código $LASTEXITCODE." }

$ExpectedInstaller = Join-Path $ProjectRoot "release-assets\SimuladorJuridicoPrevidenciarioSetup.exe"
if (-not (Test-Path $ExpectedInstaller)) {
    throw "O instalador esperado não foi criado: $ExpectedInstaller"
}
Write-Host "Instalador criado: $ExpectedInstaller"
