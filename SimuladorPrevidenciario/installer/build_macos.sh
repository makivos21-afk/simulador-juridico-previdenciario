#!/usr/bin/env bash
set -euo pipefail

APP_NAME="Simulador Jurídico Previdenciário"
APP_VERSION="${APP_VERSION:-0.6.1-dev}"
APP_BUNDLE="dist/${APP_NAME}.app"
DMG_PATH="release-assets/Simulador_Juridico_Previdenciario_${APP_VERSION}_macOS.dmg"

python -m pip install --upgrade pip
python -m pip install -r requirements.txt
python -m pytest -q
python -m py_compile app.py database.py leitor_cnis.py motor_calculo.py integracao_calculos.py gerador_pdf.py restauracao_backup.py restaurar_backup.py importador_tabelas.py base_juridica.py bases_oficiais.py pacote_bases.py dados_historicos_oficiais.py atualizador_fatores_mps.py

python -m PyInstaller --noconfirm --clean --windowed \
  --name "$APP_NAME" \
  --collect-all customtkinter \
  --collect-all fitz \
  --collect-all pdfplumber \
  --collect-all reportlab \
  --collect-all PIL \
  --collect-all openpyxl \
  --collect-all rapidocr \
  --collect-all onnxruntime \
  --hidden-import atualizador_fatores_mps \
  app.py

mkdir -p release-assets
hdiutil create -volname "$APP_NAME" -srcfolder "$APP_BUNDLE" -ov -format UDZO "$DMG_PATH"
echo "DMG criado: $DMG_PATH"
