"""Verificação e instalação segura de atualizações do aplicativo Windows.

A consulta ao GitHub envia somente metadados públicos de versão. Nenhum dado de
cliente, CNIS ou banco local é lido ou transmitido por este módulo.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable
from urllib.parse import urlparse
from urllib.request import Request, urlopen

REPOSITORY = "makivos21-afk/simulador-juridico-previdenciario"
RELEASES_API_URL = f"https://api.github.com/repos/{REPOSITORY}/releases?per_page=30"
INSTALLER_NAME = "SimuladorJuridicoPrevidenciarioSetup.exe"
BUILD_INFO_NAME = "build-info.json"
HTTP_TIMEOUT_SECONDS = 20
MAX_JSON_BYTES = 256 * 1024
MAX_INSTALLER_BYTES = 512 * 1024 * 1024
CHUNK_BYTES = 1024 * 1024
USER_AGENT = "SimuladorJuridicoPrevidenciario-Updater"

_ALLOWED_REDIRECT_HOSTS = {
    "api.github.com",
    "github.com",
    "objects.githubusercontent.com",
    "release-assets.githubusercontent.com",
}


class AtualizadorError(RuntimeError):
    """Erro seguro e apresentável na verificação ou instalação de atualização."""


@dataclass(frozen=True)
class ReleaseInfo:
    version: str
    tag_name: str
    commit_sha: str
    published_at: str
    download_url: str
    size: int
    sha256: str


@dataclass(frozen=True)
class UpdateCheckResult:
    release: ReleaseInfo
    update_available: bool


def carregar_metadados_build() -> dict[str, str]:
    """Lê os metadados incluídos no pacote PyInstaller; retorna vazio no código-fonte."""
    candidates: list[Path] = []
    bundle_dir = getattr(sys, "_MEIPASS", None)
    if bundle_dir:
        candidates.append(Path(bundle_dir) / BUILD_INFO_NAME)
    candidates.append(Path(__file__).resolve().with_name(BUILD_INFO_NAME))
    if getattr(sys, "frozen", False):
        candidates.append(Path(sys.executable).resolve().parent / BUILD_INFO_NAME)

    for path in candidates:
        try:
            payload = json.loads(path.read_text(encoding="utf-8-sig"))
            if not isinstance(payload, dict):
                continue
            return {
                "version": str(payload.get("version") or ""),
                "commit": str(payload.get("commit") or ""),
                "commit_short": str(payload.get("commit_short") or ""),
                "release_tag": str(payload.get("release_tag") or ""),
            }
        except (OSError, UnicodeError, json.JSONDecodeError, TypeError):
            continue
    return {}


def _validar_url_asset(url: str) -> None:
    parsed = urlparse(str(url or ""))
    expected_path = f"/{REPOSITORY}/releases/download/"
    if parsed.scheme != "https" or parsed.netloc.lower() != "github.com":
        raise AtualizadorError("O endereço do arquivo de atualização não é confiável.")
    if not parsed.path.startswith(expected_path):
        raise AtualizadorError("O arquivo não pertence à página oficial de Releases do projeto.")


def _abrir(request: Request, opener: Callable[..., Any]) -> Any:
    try:
        response = opener(request, timeout=HTTP_TIMEOUT_SECONDS)
    except Exception as exc:
        raise AtualizadorError(f"Não foi possível acessar o servidor de atualizações: {exc}") from exc
    final_url = response.geturl() if hasattr(response, "geturl") else request.full_url
    final_host = urlparse(final_url).netloc.lower()
    if urlparse(final_url).scheme != "https" or final_host not in _ALLOWED_REDIRECT_HOSTS:
        try:
            response.close()
        except Exception:
            pass
        raise AtualizadorError("O servidor redirecionou para um endereço não permitido.")
    return response


def _ler_url(url: str, limite: int, opener: Callable[..., Any]) -> bytes:
    request = Request(
        url,
        headers={
            "User-Agent": USER_AGENT,
            "Accept": "application/vnd.github+json, application/json",
        },
    )
    with _abrir(request, opener) as response:
        data = response.read(limite + 1)
    if len(data) > limite:
        raise AtualizadorError("A resposta do servidor de atualização excedeu o tamanho permitido.")
    return data


def _commit_da_tag(tag_name: str) -> str:
    match = re.fullmatch(r"v(.+)-([0-9a-fA-F]{7,40})", str(tag_name or ""))
    return match.group(2).lower() if match else ""


def _montar_release(
    release_data: dict[str, Any],
    opener: Callable[..., Any],
) -> ReleaseInfo | None:
    if release_data.get("draft"):
        return None
    assets = release_data.get("assets")
    if not isinstance(assets, list):
        return None

    installer = next(
        (item for item in assets if isinstance(item, dict) and item.get("name") == INSTALLER_NAME),
        None,
    )
    if not installer:
        return None

    download_url = str(installer.get("browser_download_url") or "")
    _validar_url_asset(download_url)
    try:
        size = int(installer.get("size") or 0)
    except (TypeError, ValueError):
        raise AtualizadorError("O tamanho informado para o instalador é inválido.")
    if size <= 0 or size > MAX_INSTALLER_BYTES:
        raise AtualizadorError("O tamanho do instalador está fora do limite permitido.")

    digest = str(installer.get("digest") or "").strip().lower()
    if digest.startswith("sha256:"):
        digest = digest[7:]
    if not re.fullmatch(r"[0-9a-f]{64}", digest):
        raise AtualizadorError("A Release não informa um SHA-256 válido para o instalador.")

    tag_name = str(release_data.get("tag_name") or "")
    version = tag_name[1:] if tag_name.startswith("v") else tag_name
    commit_sha = _commit_da_tag(tag_name)

    info_asset = next(
        (item for item in assets if isinstance(item, dict) and item.get("name") == BUILD_INFO_NAME),
        None,
    )
    if info_asset:
        info_url = str(info_asset.get("browser_download_url") or "")
        _validar_url_asset(info_url)
        try:
            info = json.loads(_ler_url(info_url, MAX_JSON_BYTES, opener).decode("utf-8-sig"))
        except (UnicodeError, json.JSONDecodeError) as exc:
            raise AtualizadorError("Os metadados da Release estão inválidos.") from exc
        if not isinstance(info, dict):
            raise AtualizadorError("Os metadados da Release têm formato inválido.")
        metadata_tag = str(info.get("release_tag") or "")
        if metadata_tag and metadata_tag != tag_name:
            raise AtualizadorError("Os metadados não correspondem à Release consultada.")
        version = str(info.get("version") or version)
        commit_sha = str(info.get("commit") or info.get("commit_short") or "").lower()

    if not commit_sha or not re.fullmatch(r"[0-9a-f]{7,40}", commit_sha):
        return None

    return ReleaseInfo(
        version=version,
        tag_name=tag_name,
        commit_sha=commit_sha,
        published_at=str(release_data.get("published_at") or release_data.get("created_at") or ""),
        download_url=download_url,
        size=size,
        sha256=digest,
    )


def verificar_ultima_atualizacao(
    current_build_id: str = "",
    current_version: str = "",
    opener: Callable[..., Any] = urlopen,
) -> UpdateCheckResult:
    """Consulta a Release pública mais nova e compara o commit com o pacote instalado."""
    try:
        releases = json.loads(_ler_url(RELEASES_API_URL, MAX_JSON_BYTES, opener).decode("utf-8-sig"))
    except (UnicodeError, json.JSONDecodeError) as exc:
        raise AtualizadorError("O servidor retornou uma lista de versões inválida.") from exc
    if not isinstance(releases, list):
        raise AtualizadorError("O servidor retornou uma lista de versões em formato inválido.")

    releases = sorted(
        (item for item in releases if isinstance(item, dict) and not item.get("draft")),
        key=lambda item: str(item.get("published_at") or item.get("created_at") or ""),
        reverse=True,
    )
    latest: ReleaseInfo | None = None
    for item in releases:
        latest = _montar_release(item, opener)
        if latest:
            break
    if latest is None:
        raise AtualizadorError("Não foi encontrada uma versão compatível e verificável para Windows.")

    current = str(current_build_id or "").strip().lower()
    same_commit = bool(current) and (
        latest.commit_sha.startswith(current) or current.startswith(latest.commit_sha)
    )
    return UpdateCheckResult(release=latest, update_available=not same_commit)


def baixar_instalador(
    release: ReleaseInfo,
    destination_dir: str | os.PathLike[str] | None = None,
    opener: Callable[..., Any] = urlopen,
) -> Path:
    """Baixa o EXE, valida tamanho, assinatura PE e SHA-256 antes de disponibilizá-lo."""
    _validar_url_asset(release.download_url)
    if not re.fullmatch(r"[0-9a-f]{64}", str(release.sha256 or "").lower()):
        raise AtualizadorError("Não há SHA-256 válido para verificar o instalador.")
    if release.size <= 0 or release.size > MAX_INSTALLER_BYTES:
        raise AtualizadorError("O tamanho do instalador está fora do limite permitido.")

    root = Path(destination_dir) if destination_dir is not None else (
        Path(tempfile.gettempdir()) / "SimuladorPrevidenciario" / "atualizacoes"
    )
    try:
        root.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        raise AtualizadorError(f"Não foi possível preparar a pasta temporária da atualização: {exc}") from exc

    safe_tag = re.sub(r"[^A-Za-z0-9._-]", "_", release.tag_name)[:80] or "ultima"
    final_path = root / f"SimuladorJuridicoPrevidenciarioSetup-{safe_tag}.exe"
    partial_path = final_path.with_suffix(final_path.suffix + ".part")
    request = Request(
        release.download_url,
        headers={"User-Agent": USER_AGENT, "Accept": "application/octet-stream"},
    )
    digest = hashlib.sha256()
    total = 0
    first_bytes = b""

    try:
        with _abrir(request, opener) as response, partial_path.open("wb") as output:
            while True:
                chunk = response.read(CHUNK_BYTES)
                if not chunk:
                    break
                total += len(chunk)
                if total > MAX_INSTALLER_BYTES:
                    raise AtualizadorError("O download excedeu o tamanho máximo permitido.")
                if len(first_bytes) < 2:
                    first_bytes += chunk[: 2 - len(first_bytes)]
                digest.update(chunk)
                output.write(chunk)

        if total != release.size:
            raise AtualizadorError(
                f"O tamanho do instalador não confere. Esperado: {release.size} bytes; recebido: {total} bytes."
            )
        if first_bytes != b"MZ":
            raise AtualizadorError("O arquivo baixado não tem o formato esperado de um executável Windows.")
        if digest.hexdigest().lower() != release.sha256.lower():
            raise AtualizadorError("A verificação SHA-256 falhou. O instalador foi descartado.")
        os.replace(partial_path, final_path)
        return final_path
    except AtualizadorError:
        try:
            partial_path.unlink(missing_ok=True)
        except OSError:
            pass
        raise
    except Exception as exc:
        try:
            partial_path.unlink(missing_ok=True)
        except OSError:
            pass
        raise AtualizadorError(f"Não foi possível baixar a atualização: {exc}") from exc
