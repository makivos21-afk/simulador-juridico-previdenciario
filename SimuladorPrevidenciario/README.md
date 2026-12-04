# Desenvolvimento do Simulador Jurídico Previdenciário

Este diretório contém o código do aplicativo desktop. O estado atual das funcionalidades, dos testes e das pendências fica centralizado em [STATUS_DO_PROJETO.md](../STATUS_DO_PROJETO.md). A visão geral para uso e instalação está no [README principal](../README.md).

## Preparar ambiente de desenvolvimento

Requisitos: Python 3.12 ou superior.

Na pasta `SimuladorPrevidenciario`:

```powershell
python -m pip install -r requirements.txt
python -m pytest -q
python app.py
```

A aplicação distribuída não exige Python instalado pelo usuário final; esses comandos são apenas para desenvolvimento e diagnóstico.

## Privacidade e dados

O banco SQLite, os CNIS, documentos e backups do escritório ficam fora da pasta do programa, na área de dados local do usuário. Não inclua arquivos reais de clientes, CPF, NIT, nomes ou backups no repositório. Os testes devem usar dados sintéticos ou anonimizados.

## Empacotamento

A geração do instalador Windows e os testes de instalação/desinstalação seguem o fluxo único `.github/workflows/package-release.yml` e os scripts da pasta `installer/`. Consulte [installer/README.md](installer/README.md) antes de alterar esse processo.
