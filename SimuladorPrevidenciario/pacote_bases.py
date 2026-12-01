"""Validação e importação transacional de pacotes de séries oficiais.

A aplicação de um pacote ocorre primeiro em uma cópia temporária do banco.
Somente depois que todas as tabelas passam pela validação e pela integridade
SQLite o arquivo local é substituído. Um backup completo do banco/documentos
atuais é criado antes da troca.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import sqlite3
import tempfile
import zipfile
from datetime import datetime
from pathlib import Path, PurePosixPath
from typing import Any
from urllib.parse import urlparse

from database import Database
from importador_tabelas import importar_tabela_csv

FORMAT = "SIMULADOR_PREVIDENCIARIO_ATUALIZACAO_BASES"
MAX_ARCHIVE_ENTRIES = 100
MAX_UNCOMPRESSED_BYTES = 300 * 1024 * 1024
SUPPORTED_TYPES = {"INPC_MENSAL", "SALARIO_MINIMO", "TETO_RGPS"}


class PackageValidationError(ValueError):
    """Pacote de séries oficiais inválido ou não confiável."""


def _safe_member(name: str) -> bool:
    if not name or "\\" in name or "\x00" in name:
        return False
    path = PurePosixPath(name)
    if path.is_absolute() or (path.parts and ":" in path.parts[0]):
        return False
    return all(part not in ("", ".", "..") for part in path.parts)


def _is_symlink(info: zipfile.ZipInfo) -> bool:
    return ((info.external_attr >> 16) & 0o170000) == 0o120000


def _official_https(url: str) -> bool:
    parsed = urlparse(url)
    host = (parsed.hostname or "").lower()
    return (
        parsed.scheme.lower() == "https"
        and (
            host == "gov.br" or host.endswith(".gov.br")
            or host == "ibge.gov.br" or host.endswith(".ibge.gov.br")
            or host == "bcb.gov.br" or host.endswith(".bcb.gov.br")
        )
    )


def _check_manifest(manifest: Any, archive_names: set[str], archive: zipfile.ZipFile) -> list[dict[str, Any]]:
    if not isinstance(manifest, dict) or manifest.get("formato") != FORMAT:
        raise PackageValidationError("Formato de pacote oficial desconhecido.")
    if manifest.get("versao_formato") != 1:
        raise PackageValidationError("Versão de pacote não suportada.")
    datasets = manifest.get("conjuntos")
    if not isinstance(datasets, list) or not datasets:
        raise PackageValidationError("O manifesto não lista conjuntos de dados.")
    seen_files: set[str] = set()
    prepared: list[dict[str, Any]] = []
    for entry in datasets:
        if not isinstance(entry, dict):
            raise PackageValidationError("O manifesto contém conjunto inválido.")
        filename = entry.get("arquivo")
        dataset_type = str(entry.get("tipo") or "").upper()
        if (
            not isinstance(filename, str)
            or not re.fullmatch(r"[A-Za-z0-9_.-]+\.csv", filename)
            or filename in seen_files
        ):
            raise PackageValidationError("Nome de CSV inválido ou duplicado no manifesto.")
        seen_files.add(filename)
        if dataset_type not in SUPPORTED_TYPES:
            raise PackageValidationError(f"Tipo de base não suportado: {dataset_type}.")
        member = "csv/" + filename
        if member not in archive_names:
            raise PackageValidationError(f"Arquivo declarado não encontrado: {member}.")
        expected_hash = str(entry.get("sha256") or "").lower()
        if not re.fullmatch(r"[0-9a-f]{64}", expected_hash):
            raise PackageValidationError(f"SHA-256 inválido no manifesto para {filename}.")
        actual_hash = hashlib.sha256(archive.read(member)).hexdigest()
        if actual_hash != expected_hash:
            raise PackageValidationError(f"SHA-256 divergente para {filename}.")
        url = entry.get("url_fonte")
        if not isinstance(url, str) or not _official_https(url):
            raise PackageValidationError(f"A fonte de {filename} não é HTTPS em domínio oficial.")
        for field in (
            "codigo_conjunto", "versao", "descricao", "orgao",
            "titulo_fonte", "periodo_inicio", "periodo_fim",
        ):
            if not str(entry.get(field) or "").strip():
                raise PackageValidationError(f"Campo {field} ausente em {filename}.")
        prepared.append(entry)

    allowed = {"manifesto.json", "LEIA-ME.txt"} | {"csv/" + name for name in seen_files}
    if archive_names != allowed:
        raise PackageValidationError("O ZIP contém arquivos extras não declarados no manifesto.")
    return prepared


def validar_pacote_bases(arquivo: str | Path) -> dict[str, Any]:
    """Valida manifesto, fontes oficiais, hashes e estrutura sem modificar o banco."""
    source = Path(arquivo).expanduser().resolve()
    if not source.is_file() or source.suffix.lower() != ".zip":
        raise PackageValidationError("Selecione um pacote ZIP existente.")
    try:
        with zipfile.ZipFile(source, "r") as archive:
            infos = archive.infolist()
            if len(infos) > MAX_ARCHIVE_ENTRIES:
                raise PackageValidationError("O ZIP excede o limite de arquivos.")
            if sum(item.file_size for item in infos) > MAX_UNCOMPRESSED_BYTES:
                raise PackageValidationError("O ZIP excede o limite de tamanho descompactado.")
            names = [item.filename for item in infos]
            if len(names) != len(set(names)):
                raise PackageValidationError("O ZIP contém nomes duplicados.")
            for item in infos:
                if not _safe_member(item.filename) or _is_symlink(item):
                    raise PackageValidationError("O ZIP contém caminho inseguro ou link simbólico.")
            broken = archive.testzip()
            if broken:
                raise PackageValidationError(f"Conteúdo ZIP corrompido: {broken}.")
            if not {"manifesto.json", "LEIA-ME.txt"}.issubset(set(names)):
                raise PackageValidationError("Faltam manifesto.json ou LEIA-ME.txt.")
            try:
                manifest = json.loads(archive.read("manifesto.json").decode("utf-8"))
            except (UnicodeDecodeError, json.JSONDecodeError) as exc:
                raise PackageValidationError("Manifesto JSON inválido.") from exc
            datasets = _check_manifest(manifest, set(names), archive)
            return {
                "valido": True,
                "arquivo": str(source),
                "gerado_em": manifest.get("gerado_em"),
                "conjuntos": len(datasets),
                "registros_declarados": sum(int(item.get("registros") or 0) for item in datasets),
                "periodos": [
                    f"{item['codigo_conjunto']}: {item['periodo_inicio']} a {item['periodo_fim']}"
                    for item in datasets
                ],
                "manifesto": manifest,
            }
    except (zipfile.BadZipFile, OSError) as exc:
        raise PackageValidationError(f"Não foi possível ler o pacote: {exc}") from exc


def _checkpoint_and_close(path: Path) -> None:
    connection = sqlite3.connect(str(path), timeout=30)
    try:
        connection.execute("PRAGMA wal_checkpoint(TRUNCATE)")
        connection.execute("PRAGMA journal_mode=DELETE")
    finally:
        connection.close()
    for suffix in ("-wal", "-shm"):
        sidecar = Path(str(path) + suffix)
        if sidecar.exists():
            sidecar.unlink()


def _check_sqlite(path: Path) -> None:
    connection = sqlite3.connect(f"file:{path.as_posix()}?mode=ro", uri=True)
    try:
        row = connection.execute("PRAGMA integrity_check").fetchone()
        if not row or row[0] != "ok":
            raise RuntimeError("O banco SQLite não passou no integrity_check.")
        tables = {
            item[0] for item in connection.execute(
                "SELECT name FROM sqlite_master WHERE type='table'"
            ).fetchall()
        }
        required = {"fontes_dados", "conjuntos_referencia", "inpc_mensal", "salario_minimo", "teto_rgps"}
        if not required.issubset(tables):
            raise RuntimeError("O banco não contém todas as tabelas de referência.")
    finally:
        connection.close()


def importar_pacote_bases(
    database: Database,
    arquivo: str | Path,
    *,
    criar_backup_seguranca: bool = True,
) -> dict[str, Any]:
    """Aplica o pacote inteiro ou não altera a base original.

    Reimportar o mesmo pacote não duplica fontes: conjuntos com o mesmo código,
    versão e SHA-256 são ignorados; a mesma versão com SHA diferente é recusada.
    """
    validation = validar_pacote_bases(arquivo)
    manifest = validation["manifesto"]
    package_path = Path(validation["arquivo"])
    live_db = Path(database.db_path).expanduser().resolve()
    live_db.parent.mkdir(parents=True, exist_ok=True)

    imported: list[dict[str, Any]] = []
    skipped: list[str] = []
    security_backup: str | None = None

    with tempfile.TemporaryDirectory(prefix="simprev_bases_", dir=str(live_db.parent)) as temp:
        stage_root = Path(temp)
        stage_db_path = stage_root / live_db.name
        stage_csv_dir = stage_root / "csv"
        stage_csv_dir.mkdir()
        database.backup_database(stage_db_path)
        staged_database = Database(db_path=stage_db_path)
        staged_database.initialize(seed=False)

        with zipfile.ZipFile(package_path, "r") as archive:
            entries = _check_manifest(manifest, {item.filename for item in archive.infolist()}, archive)
            for entry in entries:
                code = str(entry["codigo_conjunto"])
                version = str(entry["versao"])
                checksum = str(entry["sha256"]).lower()
                with staged_database.connection() as conn:
                    existing = conn.execute(
                        "SELECT checksum FROM conjuntos_referencia WHERE codigo=? AND versao=?",
                        (code, version),
                    ).fetchone()
                    source_existing = conn.execute(
                        "SELECT COUNT(*) AS total FROM fontes_dados WHERE codigo=?",
                        (f"CSV_{code}_{version}",),
                    ).fetchone()["total"]
                if existing:
                    if str(existing["checksum"]).lower() != checksum:
                        raise PackageValidationError(
                            f"A versão {code}/{version} já existe com outro checksum."
                        )
                    skipped.append(code)
                    continue
                if source_existing:
                    raise PackageValidationError(
                        f"Há uma fonte órfã para {code}/{version}; importação interrompida."
                    )

                filename = str(entry["arquivo"])
                csv_path = stage_csv_dir / filename
                csv_path.write_bytes(archive.read("csv/" + filename))
                result = importar_tabela_csv(
                    staged_database,
                    csv_path,
                    tipo=str(entry["tipo"]),
                    codigo_conjunto=code,
                    versao=version,
                    descricao=str(entry["descricao"]),
                    periodo_inicio=str(entry["periodo_inicio"]),
                    periodo_fim=str(entry["periodo_fim"]),
                    orgao=str(entry["orgao"]),
                    titulo_fonte=str(entry["titulo_fonte"]),
                    url_fonte=str(entry["url_fonte"]),
                    data_publicacao=entry.get("data_publicacao"),
                    fundamento_legal=entry.get("fundamento_legal"),
                    oficial=True,
                    substituir_competencias=True,
                )
                imported.append(result)

        _checkpoint_and_close(stage_db_path)
        _check_sqlite(stage_db_path)

        if not imported:
            return {
                "importacao_executada": False,
                "conjuntos_importados": 0,
                "conjuntos_ja_presentes": len(skipped),
                "registros_importados": 0,
                "backup_seguranca": None,
                "mensagem": "Este pacote já está aplicado nesta base.",
            }

        stamp = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
        if criar_backup_seguranca and live_db.is_file():
            backup_folder = live_db.parent / "backups"
            backup_folder.mkdir(parents=True, exist_ok=True)
            backup_path = backup_folder / f"antes_atualizacao_bases_{stamp}.zip"
            database.backup_complete(backup_path)
            security_backup = str(backup_path)

        previous_db = stage_root / "base_anterior.sqlite3"
        had_live_db = live_db.exists()
        installed = False
        try:
            if had_live_db:
                _checkpoint_and_close(live_db)
                os.replace(live_db, previous_db)
            os.replace(stage_db_path, live_db)
            installed = True
            Database(db_path=live_db).initialize(seed=False)
            _check_sqlite(live_db)
        except Exception:
            if installed and live_db.exists():
                _checkpoint_and_close(live_db)
                live_db.unlink()
            if had_live_db and previous_db.exists():
                os.replace(previous_db, live_db)
                Database(db_path=live_db).initialize(seed=False)
            raise

    return {
        "importacao_executada": True,
        "conjuntos_importados": len(imported),
        "conjuntos_ja_presentes": len(skipped),
        "registros_importados": sum(int(item["registros_importados"]) for item in imported),
        "periodos": [
            f"{item['codigo']}: {item['periodo_inicio']} a {item['periodo_fim']}"
            for item in imported
        ],
        "backup_seguranca": security_backup,
    }
