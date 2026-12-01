import hashlib
import json
import sqlite3
import zipfile
from pathlib import Path

import pytest

from restaurar_backup import BackupValidationError, restaurar_backup


def _database(path: Path, name: str, document_path: str):
    connection = sqlite3.connect(path)
    connection.execute("CREATE TABLE clientes (id INTEGER PRIMARY KEY, nome TEXT)")
    connection.execute("INSERT INTO clientes VALUES (1, ?)", (name,))
    connection.execute(
        "CREATE TABLE documentos_cnis (id INTEGER PRIMARY KEY, cliente_id INTEGER, "
        "nome_arquivo TEXT, caminho_arquivo TEXT, sha256 TEXT)"
    )
    connection.execute(
        "INSERT INTO documentos_cnis VALUES (1, 1, 'cnis.pdf', ?, ?)",
        (document_path, hashlib.sha256(b"CNIS TESTE").hexdigest()),
    )
    connection.commit()
    connection.close()


def _make_backup(path: Path):
    db_path = path.parent / "origem.sqlite3"
    _database(db_path, "Cliente do backup", "caminho-antigo.pdf")
    document = b"CNIS TESTE"
    manifest = {
        "formato": "SIMULADOR_PREVIDENCIARIO_BACKUP",
        "versao_formato": 1,
        "gerado_em": "2026-12-01T12:00:00-03:00",
        "arquivo_banco": "banco/simulador.sqlite3",
        "documentos": [{
            "documento_id": 1,
            "cliente_id": 1,
            "incluido": True,
            "caminho_no_backup": "documentos/cliente_1/cnis.pdf",
            "sha256_copiado": hashlib.sha256(document).hexdigest(),
        }],
    }
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.write(db_path, "banco/simulador.sqlite3")
        archive.writestr("documentos/cliente_1/cnis.pdf", document)
        archive.writestr("manifesto.json", json.dumps(manifest))
        archive.writestr("LEIA-ME.txt", "Backup de teste")


class FakeDatabase:
    def __init__(self, path: Path, fail_initialize: bool = False):
        self.db_path = path
        self.fail_initialize = fail_initialize
        self.initialized = 0

    def initialize(self, seed=True):
        self.initialized += 1
        if self.fail_initialize:
            raise RuntimeError("falha simulada na inicialização")
        return self.db_path

    def backup_complete(self, destination):
        target = Path(destination)
        target.parent.mkdir(parents=True, exist_ok=True)
        with zipfile.ZipFile(target, "w") as archive:
            archive.writestr("backup-seguranca.txt", "dados anteriores")
        return target


def test_restauracao_recria_banco_e_documento(tmp_path):
    backup = tmp_path / "backup.zip"
    _make_backup(backup)
    data_root = tmp_path / "dados"
    data_root.mkdir()
    live_db = data_root / "simulador.sqlite3"
    _database(live_db, "Cliente atual", "atual.pdf")
    database = FakeDatabase(live_db)

    result = restaurar_backup(backup, database, criar_backup_seguranca=False)

    assert result["restauracao_executada"] is True
    assert result["documentos_revinculados"] == 1
    restored_doc = data_root / "documentos" / "cliente_1" / "cnis.pdf"
    assert restored_doc.read_bytes() == b"CNIS TESTE"
    connection = sqlite3.connect(live_db)
    try:
        assert connection.execute("SELECT nome FROM clientes WHERE id=1").fetchone()[0] == "Cliente do backup"
        linked = connection.execute("SELECT caminho_arquivo FROM documentos_cnis WHERE id=1").fetchone()[0]
    finally:
        connection.close()
    assert Path(linked) == restored_doc
    assert database.initialized == 1


def test_backup_invalido_nao_altera_banco_atual(tmp_path):
    backup = tmp_path / "backup.zip"
    _make_backup(backup)
    with zipfile.ZipFile(backup, "r") as original:
        entries = {name: original.read(name) for name in original.namelist()}
    entries["documentos/cliente_1/cnis.pdf"] = b"adulterado"
    with zipfile.ZipFile(backup, "w", zipfile.ZIP_DEFLATED) as changed:
        for name, data in entries.items():
            changed.writestr(name, data)

    data_root = tmp_path / "dados"
    data_root.mkdir()
    live_db = data_root / "simulador.sqlite3"
    _database(live_db, "Preservar cliente atual", "atual.pdf")
    database = FakeDatabase(live_db)

    with pytest.raises(BackupValidationError):
        restaurar_backup(backup, database)

    connection = sqlite3.connect(live_db)
    try:
        name = connection.execute("SELECT nome FROM clientes WHERE id=1").fetchone()[0]
    finally:
        connection.close()
    assert name == "Preservar cliente atual"
    assert database.initialized == 0


def test_cria_backup_de_seguranca_antes_da_restauracao(tmp_path):
    backup = tmp_path / "backup.zip"
    _make_backup(backup)
    data_root = tmp_path / "dados"
    data_root.mkdir()
    live_db = data_root / "simulador.sqlite3"
    _database(live_db, "Cliente atual", "atual.pdf")
    database = FakeDatabase(live_db)

    result = restaurar_backup(backup, database, criar_backup_seguranca=True)

    assert result["backup_seguranca"]
    assert Path(result["backup_seguranca"]).is_file()
