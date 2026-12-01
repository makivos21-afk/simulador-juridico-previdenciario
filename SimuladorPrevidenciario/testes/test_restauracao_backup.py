import json
import sqlite3
import zipfile

import pytest

from restauracao_backup import BackupValidationError, validar_backup


def _make_db(path):
    db = sqlite3.connect(path)
    db.execute("CREATE TABLE clientes (id INTEGER PRIMARY KEY)")
    db.execute("CREATE TABLE documentos_cnis (id INTEGER PRIMARY KEY)")
    db.commit()
    db.close()


def _make_backup(path, document=b"CNIS PDF TESTE"):
    db_path = path.parent / "fixture.sqlite3"
    _make_db(db_path)
    import hashlib
    manifest = {
        "formato": "SIMULADOR_PREVIDENCIARIO_BACKUP",
        "versao_formato": 1,
        "gerado_em": "2026-12-01T12:00:00-03:00",
        "arquivo_banco": "banco/simulador_previdenciario.sqlite3",
        "documentos": [{
            "documento_id": 1,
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


def test_valida_backup_e_hashes(tmp_path):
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
    with pytest.raises(BackupValidationError, match="caminho absoluto"):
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
    result = validar_backup(archive)
    assert result["valido"] is False
    assert result["documentos_com_erro"] == 1


def test_rejeita_arquivo_que_nao_e_zip(tmp_path):
    file = tmp_path / "backup.txt"
    file.write_text("nao e zip")
    with pytest.raises(BackupValidationError):
        validar_backup(file)
