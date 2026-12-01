"""Validação segura de backups ZIP antes de qualquer restauração.

Esta etapa apenas inspeciona e valida o pacote; não sobrescreve o banco local
nem restaura documentos automaticamente.
"""
from __future__ import annotations

import hashlib
import json
import sqlite3
import stat
import tempfile
import zipfile
from pathlib import Path, PurePosixPath
from typing import Any

MAX_ENTRIES = 10000
MAX_UNCOMPRESSED_BYTES = 2 * 1024 * 1024 * 1024


class BackupValidationError(ValueError):
    """Backup inválido, incompleto ou inseguro."""


def _safe_member(name: str) -> bool:
    if not name or "\\" in name:
        return False
    path = PurePosixPath(name)
    return (not path.is_absolute() and not path.parts[0].endswith(":")
            and all(part not in ("", ".", "..") for part in path.parts))


def _sha256_stream(stream: Any) -> str:
    digest = hashlib.sha256()
    for chunk in iter(lambda: stream.read(1024 * 1024), b""):
        digest.update(chunk)
    return digest.hexdigest()


def validar_backup(arquivo: str | Path) -> dict[str, Any]:
    """Valida estrutura, manifesto, hashes dos documentos e integridade SQLite.

    Nenhum conteúdo é extraído para a pasta de dados do aplicativo.
    """
    source = Path(arquivo).expanduser().resolve()
    if not source.is_file() or source.suffix.lower() != ".zip":
        raise BackupValidationError("Selecione um arquivo ZIP de backup existente.")

    try:
        with zipfile.ZipFile(source, "r") as archive:
            infos = archive.infolist()
            if len(infos) > MAX_ENTRIES:
                raise BackupValidationError("O backup excede o limite de arquivos permitido.")
            total = sum(item.file_size for item in infos)
            if total > MAX_UNCOMPRESSED_BYTES:
                raise BackupValidationError("O conteúdo descompactado excede o limite de segurança.")
            names = [item.filename for item in infos]
            if len(names) != len(set(names)):
                raise BackupValidationError("O ZIP contém nomes de arquivos duplicados.")
            if any(not _safe_member(name) for name in names):
                raise BackupValidationError("O ZIP contém caminho absoluto ou tentativa de saída da pasta.")
            if any(stat.S_ISLNK(info.external_attr >> 16) for info in infos):
                raise BackupValidationError("O ZIP contém link simbólico, que não é permitido em backups.")

            required = {"manifesto.json", "LEIA-ME.txt"}
            if not required.issubset(set(names)):
                raise BackupValidationError("O pacote não contém manifesto e instruções.")
            manifest = json.loads(archive.read("manifesto.json").decode("utf-8"))
            if manifest.get("formato") != "SIMULADOR_PREVIDENCIARIO_BACKUP":
                raise BackupValidationError("Formato de backup desconhecido.")
            db_member = manifest.get("arquivo_banco")
            if not isinstance(db_member, str) or db_member not in names or not db_member.startswith("banco/"):
                raise BackupValidationError("O caminho do banco no manifesto é inválido ou está ausente.")

            warnings: list[str] = []
            checked_docs = 0
            missing_docs = 0
            hash_errors = 0
            for document in manifest.get("documentos", []):
                if not document.get("incluido"):
                    missing_docs += 1
                    warnings.append(
                        f"Documento {document.get('documento_id', '?')} não foi incluído no backup."
                    )
                    continue
                member = document.get("caminho_no_backup")
                if not isinstance(member, str) or member not in names:
                    hash_errors += 1
                    warnings.append(
                        f"Documento {document.get('documento_id', '?')} está listado, mas não existe no ZIP."
                    )
                    continue
                expected = (document.get("sha256_copiado") or "").lower()
                with archive.open(member, "r") as payload:
                    actual_hash = _sha256_stream(payload)
                if not expected or actual_hash != expected:
                    hash_errors += 1
                    warnings.append(
                        f"Hash divergente no documento {document.get('documento_id', '?')}."
                    )
                else:
                    checked_docs += 1

            with tempfile.TemporaryDirectory(prefix="simprev_backup_check_") as temp:
                db_path = Path(temp) / "backup.sqlite3"
                with archive.open(db_member, "r") as source, db_path.open("wb") as destination:
                    import shutil
                    shutil.copyfileobj(source, destination, length=1024 * 1024)
                connection = sqlite3.connect(f"file:{db_path.as_posix()}?mode=ro", uri=True)
                try:
                    check = connection.execute("PRAGMA integrity_check").fetchone()
                    if not check or check[0] != "ok":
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

            return {
                "valido": hash_errors == 0 and missing_docs == 0,
                "arquivo": str(source),
                "versao_formato": manifest.get("versao_formato"),
                "gerado_em": manifest.get("gerado_em"),
                "documentos_verificados": checked_docs,
                "documentos_ausentes": missing_docs,
                "documentos_com_erro": hash_errors,
                "avisos": warnings,
                "sqlite_integridade": "ok",
                "restauracao_executada": False,
            }
    except (zipfile.BadZipFile, json.JSONDecodeError, UnicodeDecodeError, OSError) as exc:
        raise BackupValidationError(f"Não foi possível ler o backup: {exc}") from exc
