import hashlib
import json
import sqlite3
import zipfile
from pathlib import Path
from types import SimpleNamespace

import pytest

from restauracao_backup import BackupValidationError
from restaurar_backup import restaurar_backup


def _database(path: Path, document_path: str, name='Cliente do backup'):
    connection = sqlite3.connect(path)
    connection.execute("CREATE TABLE clientes (id INTEGER PRIMARY KEY, nome TEXT)")
    connection.execute("INSERT INTO clientes VALUES (1, ?)", (name,))
    connection.execute(
        "CREATE TABLE documentos_cnis (id INTEGER PRIMARY KEY, cliente_id INTEGER, "
        "nome_arquivo TEXT, caminho_arquivo TEXT, sha256 TEXT)"
    )
    connection.execute(
        "INSERT INTO documentos_cnis VALUES (1, 1, 'cnis.pdf', ?, ?)",
        (document_path, hashlib.sha256(b'CNIS BACKUP').hexdigest()),
    )
    connection.commit()
    connection.close()


def _backup(path: Path, document_content=b"CNIS BACKUP"):
    db_path = path.parent / "backup.sqlite3"
    _database(db_path, "caminho-antigo.pdf")
    manifest = {
        "formato": "SIMULADOR_PREVIDENCIARIO_BACKUP",
        "versao_formato": 1,
        "gerado_em": "2026-12-01T12:00:00-03:00",
        "arquivo_banco": "banco/simulador.sqlite3",
        "documentos": [{
            "documento_id": 1,
            "cliente_id": 1,
            "nome_arquivo": "cnis.pdf",
            "incluido": True,
            "caminho_no_backup": "documentos/cliente_1/cnis.pdf",
            "sha256_copiado": hashlib.sha256(document_content).hexdigest(),
        }],
    }
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.write(db_path, "banco/simulador.sqlite3")
        archive.writestr("documentos/cliente_1/cnis.pdf", document_content)
        archive.writestr("manifesto.json", json.dumps(manifest))
        archive.writestr("LEIA-ME.txt", "Backup de teste")


def test_restauracao_recria_banco_e_referencia_documentos(tmp_path):
    backup = tmp_path / "origem.zip"
    _backup(backup)
    current_db = tmp_path / "dados" / "simulador.sqlite3"
    current_db.parent.mkdir()
    _database(current_db, "dados-antigos.pdf", name="Cliente atual")
    database = SimpleNamespace(db_path=current_db)

    result = restaurar_backup(backup, database, criar_backup_seguranca=False)

    assert result["restaurado"] is True
    assert result["documentos_revinculados"] == 1
    document = current_db.parent / "documentos" / "cliente_1" / "cnis.pdf"
    assert document.read_bytes() == b"CNIS BACKUP"
    connection = sqlite3.connect(current_db)
    try:
        name = connection.execute("SELECT nome FROM clientes WHERE id=1").fetchone()[0]
        saved_path = connection.execute("SELECT caminho_arquivo FROM documentos_cnis WHERE id=1").fetchone()[0]
    finally:
        connection.close()
    assert name == "Cliente do backup"
    assert saved_path == str(document)
    assert Path(saved_path).is_file()


def test_backup_com_hash_invalido_nao_altera_banco_atual(tmp_path):
    backup = tmp_path / "invalido.zip"
    _backup(backup)
    with zipfile.ZipFile(backup, "r") as source:
        items = {name: source.read(name) for name in source.namelist()}
    items["documentos/cliente_1/cnis.pdf"] = b"arquivo adulterado"
    with zipfile.ZipFile(backup, "w", zipfile.ZIP_DEFLATED) as target:
        for name, payload in items.items():
            target.writestr(name, payload)

    current_db = tmp_path / "dados" / "simulador.sqlite3"
    current_db.parent.mkdir()
    _database(current_db, "preservar.pdf", name="Cliente atual")
    database = SimpleNamespace(db_path=current_db)

    with pytest.raises(BackupValidationError):
        restaurar_backup(backup, database, criar_backup_seguranca=False)

    connection = sqlite3.connect(current_db)
    try:
        name = connection.execute("SELECT nome FROM clientes WHERE id=1").fetchone()[0]
    finally:
        connection.close()
    assert name == "Cliente atual"


def test_restauracao_com_backup_seguranca_cria_copia_previa(tmp_path):
    backup = tmp_path / "origem.zip"
    _backup(backup)
    current_db = tmp_path / "dados" / "simulador.sqlite3"
    current_db.parent.mkdir()
    _database(current_db, "dados-antigos.pdf")

    class FakeDatabase:
        db_path = current_db

        def backup_complete(self, destination):
            with zipfile.ZipFile(destination, "w") as archive:
                archive.writestr("pre-restauracao.txt", "copia de seguranca")
            return destination

    result = restaurar_backup(backup, FakeDatabase(), criar_backup_seguranca=True)
    assert result["backup_seguranca"]
    assert Path(result["backup_seguranca"]).is_file()
