import hashlib
import json
import sqlite3
import zipfile
from pathlib import Path

import pytest

from restauracao_backup import (
    BackupValidationError,
    restaurar_backup,
    validar_backup,
)


def _create_database(path: Path, old_marker: str | None = None) -> None:
    connection = sqlite3.connect(path)
    connection.execute("CREATE TABLE clientes (id INTEGER PRIMARY KEY, nome TEXT)")
    connection.execute(
        "CREATE TABLE documentos_cnis ("
        "id INTEGER PRIMARY KEY, cliente_id INTEGER NOT NULL, "
        "caminho_arquivo TEXT NOT NULL, sha256 TEXT NOT NULL)"
    )
    if old_marker:
        connection.execute("INSERT INTO clientes (id, nome) VALUES (1, ?)", (old_marker,))
    connection.commit()
    connection.close()


def _make_backup(path: Path, document: bytes = b"PDF CNIS DE TESTE") -> None:
    db_path = path.parent / "fixture.sqlite3"
    _create_database(db_path)
    connection = sqlite3.connect(db_path)
    connection.execute(
        "INSERT INTO clientes (id, nome) VALUES (1, 'Cliente do backup')"
    )
    connection.execute(
        "INSERT INTO documentos_cnis (id, cliente_id, caminho_arquivo, sha256) "
        "VALUES (1, 1, 'caminho-antigo.pdf', ?)",
        (hashlib.sha256(document).hexdigest(),),
    )
    connection.commit()
    connection.close()

    manifest = {
        "formato": "SIMULADOR_PREVIDENCIARIO_BACKUP",
        "versao_formato": 1,
        "gerado_em": "2026-12-01T12:00:00-03:00",
        "arquivo_banco": "banco/simulador_previdenciario.sqlite3",
        "documentos": [{
            "documento_id": 1,
            "cliente_id": 1,
            "incluido": True,
            "caminho_no_backup": "documentos/cliente_1/cnis.pdf",
            "sha256_copiado": hashlib.sha256(document).hexdigest(),
        }],
    }
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.write(db_path, "banco/simulador_previdenciario.sqlite3")
        archive.writestr("documentos/cliente_1/cnis.pdf", document)
        archive.writestr("manifesto.json", json.dumps(manifest))
        archive.writestr("LEIA-ME.txt", "Backup de teste")


class FakeDatabase:
    def __init__(self, db_path: Path, fail_initialize: bool = False):
        self.db_path = db_path
        self.fail_initialize = fail_initialize
        self.initialize_calls = 0
        self.security_backup_path = None

    def backup_complete(self, destination: str | Path) -> Path:
        target = Path(destination)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(b"backup de seguranca")
        self.security_backup_path = target
        return target

    def initialize(self, seed: bool = True) -> Path:
        self.initialize_calls += 1
        if self.fail_initialize:
            raise RuntimeError("falha simulada durante inicializacao")
        return self.db_path


def test_validar_backup_e_hashes(tmp_path):
    archive = tmp_path / "backup.zip"
    _make_backup(archive)
    result = validar_backup(archive)
    assert result["valido"] is True
    assert result["documentos_verificados"] == 1
    assert result["sqlite_integridade"] == "ok"
    assert result["restauracao_executada"] is False


def test_rejeita_zip_com_path_traversal(tmp_path):
    archive = tmp_path / "malicioso.zip"
    with zipfile.ZipFile(archive, "w") as z:
        z.writestr("../fora.txt", "nao")
        z.writestr("manifesto.json", "{}")
        z.writestr("LEIA-ME.txt", "x")
    with pytest.raises(BackupValidationError, match="caminho inseguro"):
        validar_backup(archive)


def test_identifica_hash_divergente(tmp_path):
    archive = tmp_path / "backup_hash.zip"
    _make_backup(archive)
    with zipfile.ZipFile(archive, "r") as original:
        entries = {name: original.read(name) for name in original.namelist()}
    entries["documentos/cliente_1/cnis.pdf"] = b"arquivo adulterado"
    with zipfile.ZipFile(archive, "w", zipfile.ZIP_DEFLATED) as changed:
        for name, payload in entries.items():
            changed.writestr(name, payload)
    with pytest.raises(BackupValidationError, match="hash inválido"):
        validar_backup(archive)


def test_rejeita_arquivo_que_nao_e_zip(tmp_path):
    file = tmp_path / "backup.txt"
    file.write_text("nao e zip")
    with pytest.raises(BackupValidationError):
        validar_backup(file)


def test_restaurar_backup_reaponta_documento_e_cria_backup_seguranca(tmp_path):
    data_root = tmp_path / "dados"
    data_root.mkdir()
    live_db = data_root / "simulador.sqlite3"
    _create_database(live_db, "Dados antigos")
    docs_root = data_root / "documentos"
    docs_root.mkdir()
    (docs_root / "antigo.pdf").write_bytes(b"documento anterior")

    archive = tmp_path / "backup.zip"
    _make_backup(archive)
    database = FakeDatabase(live_db)

    result = restaurar_backup(archive, database, criar_backup_seguranca=True)

    assert result["restauracao_executada"] is True
    assert result["documentos_revinculados"] == 1
    assert result["backup_seguranca"]
    assert Path(result["backup_seguranca"]).is_file()
    restored_doc = docs_root / "cliente_1" / "cnis.pdf"
    assert restored_doc.read_bytes() == b"PDF CNIS DE TESTE"
    connection = sqlite3.connect(live_db)
    try:
        name = connection.execute("SELECT nome FROM clientes WHERE id=1").fetchone()[0]
        saved_path = connection.execute(
            "SELECT caminho_arquivo FROM documentos_cnis WHERE id=1"
        ).fetchone()[0]
    finally:
        connection.close()
    assert name == "Cliente do backup"
    assert Path(saved_path) == restored_doc
    assert database.initialize_calls == 1


def test_falha_na_inicializacao_reverte_banco_e_documentos(tmp_path):
    data_root = tmp_path / "dados"
    data_root.mkdir()
    live_db = data_root / "simulador.sqlite3"
    _create_database(live_db, "BASE ORIGINAL")
    docs_root = data_root / "documentos"
    docs_root.mkdir()
    (docs_root / "original.pdf").write_bytes(b"ORIGINAL")

    archive = tmp_path / "backup.zip"
    _make_backup(archive)
    database = FakeDatabase(live_db, fail_initialize=True)

    with pytest.raises(RuntimeError, match="falha simulada"):
        restaurar_backup(archive, database, criar_backup_seguranca=False)

    connection = sqlite3.connect(live_db)
    try:
        name = connection.execute("SELECT nome FROM clientes WHERE id=1").fetchone()[0]
    finally:
        connection.close()
    assert name == "BASE ORIGINAL"
    assert (docs_root / "original.pdf").read_bytes() == b"ORIGINAL"
    assert not (docs_root / "cliente_1" / "cnis.pdf").exists()


def test_nao_altera_dados_atuais_quando_hash_e_invalido(tmp_path):
    data_root = tmp_path / "dados"
    data_root.mkdir()
    live_db = data_root / "simulador.sqlite3"
    _create_database(live_db, "NAO ALTERAR")
    archive = tmp_path / "backup.zip"
    _make_backup(archive)

    with zipfile.ZipFile(archive, "a") as changed:
        with pytest.warns(UserWarning, match="Duplicate name"):
            changed.writestr("documentos/cliente_1/cnis.pdf", b"conteudo adulterado")
    database = FakeDatabase(live_db)

    with pytest.raises(BackupValidationError):
        restaurar_backup(archive, database)

    connection = sqlite3.connect(live_db)
    try:
        name = connection.execute("SELECT nome FROM clientes WHERE id=1").fetchone()[0]
    finally:
        connection.close()
    assert name == "NAO ALTERAR"
    assert database.initialize_calls == 0

def test_rejeita_manifesto_que_omite_documento_existente_no_banco(tmp_path):
    archive = tmp_path / "backup_manifesto_incompleto.zip"
    _make_backup(archive)
    with zipfile.ZipFile(archive, "r") as original:
        entries = {name: original.read(name) for name in original.namelist()}
    manifest = json.loads(entries["manifesto.json"])
    manifest["documentos"] = []
    entries["manifesto.json"] = json.dumps(manifest).encode("utf-8")
    with zipfile.ZipFile(archive, "w", zipfile.ZIP_DEFLATED) as changed:
        for name, payload in entries.items():
            changed.writestr(name, payload)
    with pytest.raises(BackupValidationError, match="não corresponde"):
        validar_backup(archive)
