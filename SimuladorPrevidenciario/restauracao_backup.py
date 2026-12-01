"""Validação e restauração controlada de backups do Simulador Previdenciário.

A restauração nunca é silenciosa: exige confirmação da interface, cria backup de
segurança dos dados atuais quando solicitado e tenta reverter a troca em caso de
falha. A validação não extrai arquivos para a pasta definitiva.
"""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import sqlite3
import tempfile
import zipfile
from datetime import datetime
from pathlib import Path, PurePosixPath
from typing import Any

MAX_ENTRIES = 10000
MAX_UNCOMPRESSED_BYTES = 2 * 1024 * 1024 * 1024
BACKUP_FORMAT = "SIMULADOR_PREVIDENCIARIO_BACKUP"


class BackupValidationError(ValueError):
    """Backup inválido, incompleto ou inseguro."""


def _safe_member(name: str) -> bool:
    if not name or "\\" in name or "\x00" in name:
        return False
    path = PurePosixPath(name)
    if path.is_absolute() or (path.parts and ":" in path.parts[0]):
        return False
    return all(part not in ("", ".", "..") for part in path.parts)


def _is_symlink(info: zipfile.ZipInfo) -> bool:
    return ((info.external_attr >> 16) & 0o170000) == 0o120000


def _sha256_member(archive: zipfile.ZipFile, member: str) -> str:
    digest = hashlib.sha256()
    with archive.open(member, "r") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _copy_member(archive: zipfile.ZipFile, member: str, destination: Path) -> None:
    destination.parent.mkdir(parents=True, exist_ok=True)
    with archive.open(member, "r") as source, destination.open("wb") as target:
        shutil.copyfileobj(source, target, length=1024 * 1024)


def _check_sqlite(path: Path) -> None:
    connection = sqlite3.connect(f"file:{path.as_posix()}?mode=ro", uri=True)
    try:
        integrity = connection.execute("PRAGMA integrity_check").fetchone()
        if not integrity or integrity[0] != "ok":
            raise BackupValidationError("O banco SQLite do backup não passou no integrity_check.")
        tables = {
            row[0] for row in connection.execute(
                "SELECT name FROM sqlite_master WHERE type='table'"
            ).fetchall()
        }
        if "clientes" not in tables or "documentos_cnis" not in tables:
            raise BackupValidationError("O SQLite não tem as tabelas esperadas do aplicativo.")
    finally:
        connection.close()


def _read_and_check(archive: zipfile.ZipFile) -> tuple[dict[str, Any], str, list[zipfile.ZipInfo]]:
    infos = archive.infolist()
    if len(infos) > MAX_ENTRIES:
        raise BackupValidationError("O backup excede o limite de arquivos permitido.")
    total = sum(item.file_size for item in infos)
    if total > MAX_UNCOMPRESSED_BYTES:
        raise BackupValidationError("O conteúdo descompactado excede o limite de segurança.")

    names = [item.filename for item in infos]
    if len(names) != len(set(names)):
        raise BackupValidationError("O ZIP contém nomes de arquivos duplicados.")
    for info in infos:
        if not _safe_member(info.filename) or _is_symlink(info):
            raise BackupValidationError("O ZIP contém caminho inseguro ou link simbólico.")
    corrupt = archive.testzip()
    if corrupt:
        raise BackupValidationError(f"O arquivo {corrupt} está corrompido dentro do ZIP.")

    if not {"manifesto.json", "LEIA-ME.txt"}.issubset(set(names)):
        raise BackupValidationError("O pacote não contém manifesto e instruções.")
    try:
        manifest = json.loads(archive.read("manifesto.json").decode("utf-8"))
    except (json.JSONDecodeError, UnicodeDecodeError) as exc:
        raise BackupValidationError("O manifesto do backup não é um JSON UTF-8 válido.") from exc
    if not isinstance(manifest, dict) or manifest.get("formato") != BACKUP_FORMAT:
        raise BackupValidationError("Formato de backup desconhecido.")
    if manifest.get("versao_formato") != 1:
        raise BackupValidationError("Versão de formato de backup não suportada.")

    db_member = manifest.get("arquivo_banco")
    if (
        not isinstance(db_member, str)
        or not _safe_member(db_member)
        or db_member not in names
        or not db_member.startswith("banco/")
    ):
        raise BackupValidationError("O caminho do banco no manifesto é inválido ou está ausente.")

    documents = manifest.get("documentos")
    if not isinstance(documents, list):
        raise BackupValidationError("A lista de documentos do manifesto é inválida.")
    seen_ids: set[tuple[Any, Any]] = set()
    missing = 0
    bad_hash = 0
    for document in documents:
        if not isinstance(document, dict):
            raise BackupValidationError("O manifesto contém registro documental inválido.")
        identity = (document.get("cliente_id"), document.get("documento_id"))
        if identity in seen_ids:
            raise BackupValidationError("O manifesto contém IDs de documentos duplicados.")
        seen_ids.add(identity)

        if not document.get("incluido"):
            missing += 1
            continue
        member = document.get("caminho_no_backup")
        digest = document.get("sha256_copiado")
        if (
            not isinstance(member, str)
            or not _safe_member(member)
            or not member.startswith("documentos/")
            or member not in names
            or not isinstance(digest, str)
            or len(digest) != 64
        ):
            bad_hash += 1
            continue
        if _sha256_member(archive, member).lower() != digest.lower():
            bad_hash += 1

    if missing or bad_hash:
        raise BackupValidationError(
            f"Backup incompleto ou divergente: {missing} documento(s) ausente(s) e "
            f"{bad_hash} documento(s) com caminho/hash inválido."
        )

    return manifest, db_member, infos


def _check_manifest_database_links(db_path: Path, manifest: dict[str, Any]) -> None:
    """Impede restaurar banco com registro documental não mapeado pelo manifesto."""
    connection = sqlite3.connect(f"file:{db_path.as_posix()}?mode=ro", uri=True)
    try:
        rows = connection.execute(
            "SELECT id, cliente_id FROM documentos_cnis"
        ).fetchall()
    finally:
        connection.close()
    database_ids = {(int(row[1]), int(row[0])) for row in rows}
    manifest_ids = {
        (int(item["cliente_id"]), int(item["documento_id"]))
        for item in manifest["documentos"]
        if item.get("incluido")
    }
    if database_ids != manifest_ids:
        raise BackupValidationError(
            "O manifesto não corresponde à lista de documentos gravada no banco SQLite."
        )


def validar_backup(arquivo: str | Path) -> dict[str, Any]:
    """Valida estrutura, manifesto, hashes dos documentos e integridade SQLite."""
    source = Path(arquivo).expanduser().resolve()
    if not source.is_file() or source.suffix.lower() != ".zip":
        raise BackupValidationError("Selecione um arquivo ZIP de backup existente.")

    try:
        with zipfile.ZipFile(source, "r") as archive:
            manifest, db_member, _ = _read_and_check(archive)
            with tempfile.TemporaryDirectory(prefix="simprev_backup_check_") as temp:
                db_path = Path(temp) / "backup.sqlite3"
                _copy_member(archive, db_member, db_path)
                _check_sqlite(db_path)
                _check_manifest_database_links(db_path, manifest)

            docs_count = sum(1 for item in manifest["documentos"] if item.get("incluido"))
            return {
                "valido": True,
                "arquivo": str(source),
                "versao_formato": manifest.get("versao_formato"),
                "gerado_em": manifest.get("gerado_em"),
                "documentos_verificados": docs_count,
                "documentos_ausentes": 0,
                "documentos_com_erro": 0,
                "avisos": [],
                "sqlite_integridade": "ok",
                "restauracao_executada": False,
            }
    except (zipfile.BadZipFile, OSError, sqlite3.DatabaseError) as exc:
        raise BackupValidationError(f"Não foi possível ler o backup: {exc}") from exc


def restaurar_backup(
    arquivo: str | Path,
    database: Any,
    *,
    criar_backup_seguranca: bool = True,
) -> dict[str, Any]:
    """Restaura banco e documentos após validação, com rollback em caso de falha.

    A função espera um objeto Database do aplicativo, com db_path,
    backup_complete() e initialize(). Nenhum dado é enviado à internet.
    """
    source = Path(arquivo).expanduser().resolve()
    check = validar_backup(source)
    if not check["valido"]:
        raise BackupValidationError("O backup não foi aprovado para restauração.")

    db_path = Path(database.db_path).expanduser().resolve()
    data_root = db_path.parent
    data_root.mkdir(parents=True, exist_ok=True)
    docs_root = data_root / "documentos"
    security_backup: str | None = None

    if criar_backup_seguranca and db_path.is_file():
        backups_dir = data_root / "backups"
        backups_dir.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
        backup_target = backups_dir / f"antes_da_restauracao_{stamp}.zip"
        database.backup_complete(backup_target)
        security_backup = str(backup_target)

    with zipfile.ZipFile(source, "r") as archive:
        manifest, db_member, infos = _read_and_check(archive)
        with tempfile.TemporaryDirectory(prefix="simprev_restore_", dir=str(data_root)) as temp:
            stage = Path(temp)
            staged_db = stage / "restored.sqlite3"
            staged_docs = stage / "documentos"
            staged_docs.mkdir()
            _copy_member(archive, db_member, staged_db)

            # Extrai somente membros da pasta documental, sem usar ZipFile.extract().
            for info in infos:
                name = info.filename
                if not name.startswith("documentos/") or info.is_dir():
                    continue
                relative = PurePosixPath(name).parts[1:]
                if not relative:
                    continue
                target = staged_docs.joinpath(*relative)
                target.parent.mkdir(parents=True, exist_ok=True)
                with archive.open(info, "r") as src, target.open("wb") as dst:
                    shutil.copyfileobj(src, dst, length=1024 * 1024)

            _check_sqlite(staged_db)

            # Reaponta cada registro documental ao novo diretório definitivo.
            connection = sqlite3.connect(str(staged_db))
            try:
                columns = {
                    row[1] for row in connection.execute("PRAGMA table_info(documentos_cnis)")
                }
                if not {"id", "cliente_id", "caminho_arquivo"}.issubset(columns):
                    raise BackupValidationError("A tabela de documentos não tem os campos esperados.")
                for document in manifest["documentos"]:
                    member = document.get("caminho_no_backup")
                    if not document.get("incluido") or not member:
                        continue
                    relative = PurePosixPath(member).parts[1:]
                    final_path = docs_root.joinpath(*relative)
                    cursor = connection.execute(
                        "UPDATE documentos_cnis SET caminho_arquivo=? WHERE id=? AND cliente_id=?",
                        (str(final_path), document.get("documento_id"), document.get("cliente_id")),
                    )
                    if cursor.rowcount != 1:
                        raise BackupValidationError(
                            f"Não foi possível vincular o documento {document.get('documento_id')} "
                            "ao cadastro correspondente no banco restaurado."
                        )
                connection.commit()
            finally:
                connection.close()

            _check_sqlite(staged_db)

            # Consolida WAL antes da substituição e mantém cópias para rollback.
            if db_path.is_file():
                try:
                    live = sqlite3.connect(str(db_path), timeout=10)
                    try:
                        live.execute("PRAGMA wal_checkpoint(TRUNCATE)")
                    finally:
                        live.close()
                except sqlite3.DatabaseError:
                    pass

            old_db = stage / "previous.sqlite3"
            old_docs = stage / "previous_documentos"
            had_db = db_path.exists()
            had_docs = docs_root.exists()
            installed_db = False
            installed_docs = False
            try:
                for suffix in ("-wal", "-shm"):
                    sidecar = Path(str(db_path) + suffix)
                    if sidecar.exists():
                        sidecar.unlink()
                if had_db:
                    os.replace(db_path, old_db)
                if had_docs:
                    os.replace(docs_root, old_docs)

                os.replace(staged_docs, docs_root)
                installed_docs = True
                os.replace(staged_db, db_path)
                installed_db = True

                database.initialize(seed=True)
                _check_sqlite(db_path)
            except Exception:
                # Remove a instalação parcial e devolve o estado anterior.
                for suffix in ("-wal", "-shm"):
                    sidecar = Path(str(db_path) + suffix)
                    if sidecar.exists():
                        sidecar.unlink()
                if installed_db and db_path.exists():
                    db_path.unlink()
                if had_db and old_db.exists():
                    os.replace(old_db, db_path)
                if installed_docs and docs_root.exists():
                    shutil.rmtree(docs_root)
                if had_docs and old_docs.exists():
                    os.replace(old_docs, docs_root)
                raise

            return {
                "documentos_revinculados": sum(
                    1 for item in manifest["documentos"] if item.get("incluido")
                ),
                "backup_seguranca": security_backup,
                "sqlite_integridade": "ok",
                "restauracao_executada": True,
            }
