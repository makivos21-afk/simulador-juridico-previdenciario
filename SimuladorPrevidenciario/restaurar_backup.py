"""Restauração assistida e transacional de backups do Simulador.

A rotina valida o ZIP antes de tocar nos dados atuais, gera um backup de
segurança opcional (ligado por padrão), prepara banco/documentos em pasta
temporária e só então substitui os arquivos locais. Em caso de falha, tenta
recolocar os arquivos anteriores.
"""
from __future__ import annotations

import json
import os
import shutil
import sqlite3
import stat
import tempfile
import zipfile
from datetime import datetime
from pathlib import Path, PurePosixPath
from typing import Any

from restauracao_backup import BackupValidationError, validar_backup


def _copy_member(archive: zipfile.ZipFile, member: str, target: Path) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    with archive.open(member, "r") as source, target.open("wb") as destination:
        shutil.copyfileobj(source, destination, length=1024 * 1024)


def restaurar_backup(
    arquivo: str | Path,
    database: Any,
    *,
    criar_backup_seguranca: bool = True,
) -> dict[str, Any]:
    """Restaura o backup validado para o caminho de dados do aplicativo.

    A restauração exige backup íntegro e completo. O ZIP nunca é extraído
    diretamente na pasta de dados. Documentos são revinculados pelos IDs do
    manifesto e seus caminhos passam a apontar para a pasta documental local.
    """
    validation = validar_backup(arquivo)
    if not validation.get("valido"):
        raise BackupValidationError(
            "O backup está incompleto ou contém documentos com hash divergente. "
            "Os dados atuais foram preservados."
        )

    source = Path(arquivo).expanduser().resolve()
    db_path = Path(database.db_path).expanduser().resolve()
    data_root = db_path.parent
    data_root.mkdir(parents=True, exist_ok=True)
    docs_root = data_root / "documentos"
    backup_path: Path | None = None

    with zipfile.ZipFile(source, "r") as archive:
        manifest = json.loads(archive.read("manifesto.json").decode("utf-8"))
        db_member = manifest["arquivo_banco"]
        document_rows = manifest.get("documentos", [])

        with tempfile.TemporaryDirectory(prefix=".simprev_restore_", dir=str(data_root)) as work:
            work_root = Path(work)
            staged_db = work_root / "restored.sqlite3"
            staged_docs = work_root / "documentos"
            staged_docs.mkdir()

            _copy_member(archive, db_member, staged_db)

            # Extrai somente membros da pasta documental. O validador já
            # rejeitou caminhos absolutos, traversal, duplicidades e ZIPs gigantes.
            for info in archive.infolist():
                member = info.filename
                if not member.startswith("documentos/") or info.is_dir():
                    continue
                unix_mode = info.external_attr >> 16
                if stat.S_ISLNK(unix_mode):
                    raise BackupValidationError("O ZIP contém link simbólico dentro da pasta documental.")
                relative = PurePosixPath(member).relative_to("documentos")
                target = staged_docs.joinpath(*relative.parts)
                _copy_member(archive, member, target)

            # Atualiza os caminhos absolutos no banco restaurado, sem alterar IDs.
            connection = sqlite3.connect(str(staged_db))
            try:
                columns = {row[1] for row in connection.execute("PRAGMA table_info(documentos_cnis)")}
                if not {"id", "cliente_id", "caminho_arquivo"}.issubset(columns):
                    raise BackupValidationError("A tabela de documentos do backup não tem a estrutura esperada.")

                for item in document_rows:
                    if not item.get("incluido"):
                        raise BackupValidationError(
                            f"Documento {item.get('documento_id', '?')} está ausente do backup."
                        )
                    member = item.get("caminho_no_backup")
                    if not isinstance(member, str) or not member.startswith("documentos/"):
                        raise BackupValidationError("Caminho documental inválido no manifesto.")
                    relative = PurePosixPath(member).relative_to("documentos")
                    staged_file = staged_docs.joinpath(*relative.parts)
                    final_file = docs_root.joinpath(*relative.parts)
                    if not staged_file.is_file():
                        raise BackupValidationError(
                            f"Arquivo documental não encontrado no pacote: {member}"
                        )
                    row = connection.execute(
                        "SELECT 1 FROM documentos_cnis WHERE id=? AND cliente_id=?",
                        (item.get("documento_id"), item.get("cliente_id")),
                    ).fetchone()
                    if not row:
                        raise BackupValidationError(
                            f"Documento {item.get('documento_id')} não corresponde ao banco do backup."
                        )
                    connection.execute(
                        "UPDATE documentos_cnis SET caminho_arquivo=? WHERE id=? AND cliente_id=?",
                        (str(final_file), item.get("documento_id"), item.get("cliente_id")),
                    )

                integrity = connection.execute("PRAGMA integrity_check").fetchone()
                if not integrity or integrity[0] != "ok":
                    raise BackupValidationError("O banco restaurado não passou na verificação de integridade.")
                connection.commit()
                # Consolida eventuais páginas WAL no arquivo principal antes de movê-lo.
                connection.execute("PRAGMA journal_mode=DELETE")
            finally:
                connection.close()

            if criar_backup_seguranca and db_path.is_file():
                stamp = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
                safety_dir = data_root / "backups"
                safety_dir.mkdir(parents=True, exist_ok=True)
                backup_path = safety_dir / f"antes_restauracao_{stamp}.zip"
                database.backup_complete(backup_path)

            # Solta WAL/SHM do banco atual antes da substituição.
            if db_path.is_file():
                current = sqlite3.connect(str(db_path), timeout=15)
                try:
                    current.execute("PRAGMA wal_checkpoint(TRUNCATE)")
                    current.execute("PRAGMA journal_mode=DELETE")
                finally:
                    current.close()

            old_db = work_root / "banco_anterior.sqlite3"
            old_docs = work_root / "documentos_anteriores"
            had_db = db_path.exists()
            had_docs = docs_root.exists()
            new_db_installed = False
            new_docs_installed = False

            try:
                if had_db:
                    os.replace(db_path, old_db)
                for suffix in ("-wal", "-shm"):
                    sidecar = Path(str(db_path) + suffix)
                    if sidecar.exists():
                        sidecar.unlink()
                if had_docs:
                    os.replace(docs_root, old_docs)

                os.replace(staged_db, db_path)
                new_db_installed = True
                os.replace(staged_docs, docs_root)
                new_docs_installed = True
            except Exception:
                # Rollback local: remove parcialmente instalados e devolve originais.
                if new_docs_installed and docs_root.exists():
                    shutil.rmtree(docs_root, ignore_errors=True)
                elif docs_root.exists() and had_docs and old_docs.exists():
                    shutil.rmtree(docs_root, ignore_errors=True)
                if new_db_installed and db_path.exists():
                    db_path.unlink()
                if had_db and old_db.exists():
                    os.replace(old_db, db_path)
                if had_docs and old_docs.exists():
                    os.replace(old_docs, docs_root)
                raise

    return {
        "restaurado": True,
        "banco": str(db_path),
        "pasta_documentos": str(docs_root),
        "documentos_revinculados": len(document_rows),
        "backup_seguranca": str(backup_path) if backup_path else None,
        "integridade_sqlite": "ok",
    }
