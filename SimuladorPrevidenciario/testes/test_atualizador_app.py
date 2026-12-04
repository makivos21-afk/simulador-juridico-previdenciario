from __future__ import annotations

import hashlib
import io
import json
from pathlib import Path
from urllib.request import Request

import pytest

from atualizador_app import (
    AtualizadorError,
    ReleaseInfo,
    baixar_instalador,
    carregar_metadados_build,
    verificar_ultima_atualizacao,
)


class FakeResponse(io.BytesIO):
    def __init__(self, payload: bytes, final_url: str):
        super().__init__(payload)
        self._final_url = final_url

    def geturl(self) -> str:
        return self._final_url


def make_release(tag: str, published_at: str, commit: str | None = None) -> dict:
    suffix = commit or tag.rsplit("-", 1)[-1]
    payload = b"MZ-fake-windows-installer"
    return {
        "tag_name": tag,
        "published_at": published_at,
        "draft": False,
        "assets": [
            {
                "name": "SimuladorJuridicoPrevidenciarioSetup.exe",
                "browser_download_url": (
                    "https://github.com/makivos21-afk/simulador-juridico-previdenciario/"
                    f"releases/download/{tag}/SimuladorJuridicoPrevidenciarioSetup.exe"
                ),
                "size": len(payload),
                "digest": "sha256:" + hashlib.sha256(payload).hexdigest(),
            }
        ],
    }


def test_seleciona_release_mais_recente_por_data_publicacao():
    latest_tag = "v0.9.14-dev-aabbccd"
    api_releases = [
        make_release("v0.9.13-dev-1234567", "2026-12-04T20:00:00Z"),
        make_release(latest_tag, "2026-12-05T10:00:00Z"),
    ]
    calls: list[str] = []

    def opener(request: Request, timeout: int = 20):
        url = request.full_url
        calls.append(url)
        if url.endswith("/releases?per_page=30"):
            payload = json.dumps(api_releases).encode("utf-8")
        else:
            raise AssertionError(f"Não deveria baixar metadados: {url}")
        return FakeResponse(payload, url)

    result = verificar_ultima_atualizacao(
        current_build_id="1234567",
        current_version="0.9.13-dev",
        opener=opener,
    )

    assert result.update_available is True
    assert result.release.tag_name == latest_tag
    assert result.release.commit_sha == "aabbccd"
    assert calls == [
        "https://api.github.com/repos/makivos21-afk/simulador-juridico-previdenciario/releases?per_page=30"
    ]


def test_mesmo_commit_nao_indica_atualizacao():
    tag = "v0.9.13-dev-abcdef0"
    api_releases = [make_release(tag, "2026-12-05T10:00:00Z")]

    def opener(request: Request, timeout: int = 20):
        return FakeResponse(json.dumps(api_releases).encode(), request.full_url)

    result = verificar_ultima_atualizacao(
        current_build_id="abcdef0123456789abcdef0123456789abcdef01",
        current_version="0.9.13-dev",
        opener=opener,
    )

    assert result.update_available is False


def test_download_valida_tamanho_formato_e_sha256(tmp_path: Path):
    payload = b"MZ-fake-windows-installer"
    digest = hashlib.sha256(payload).hexdigest()
    release = ReleaseInfo(
        version="0.9.14-dev",
        tag_name="v0.9.14-dev-aabbccd",
        commit_sha="aabbccd",
        published_at="2026-12-05T10:00:00Z",
        download_url=(
            "https://github.com/makivos21-afk/simulador-juridico-previdenciario/"
            "releases/download/v0.9.14-dev-aabbccd/SimuladorJuridicoPrevidenciarioSetup.exe"
        ),
        size=len(payload),
        sha256=digest,
    )

    def opener(request: Request, timeout: int = 20):
        return FakeResponse(payload, request.full_url)

    result_path = baixar_instalador(release, destination_dir=tmp_path, opener=opener)

    assert result_path.is_file()
    assert result_path.read_bytes() == payload
    assert result_path.name.endswith(".exe")
    assert not list(tmp_path.glob("*.part"))


def test_download_rejeita_sha256_incorreto_e_apaga_parcial(tmp_path: Path):
    payload = b"MZ-fake-windows-installer"
    release = ReleaseInfo(
        version="0.9.14-dev",
        tag_name="v0.9.14-dev-aabbccd",
        commit_sha="aabbccd",
        published_at="2026-12-05T10:00:00Z",
        download_url=(
            "https://github.com/makivos21-afk/simulador-juridico-previdenciario/"
            "releases/download/v0.9.14-dev-aabbccd/SimuladorJuridicoPrevidenciarioSetup.exe"
        ),
        size=len(payload),
        sha256="0" * 64,
    )

    def opener(request: Request, timeout: int = 20):
        return FakeResponse(payload, request.full_url)

    with pytest.raises(AtualizadorError, match="SHA-256"):
        baixar_instalador(release, destination_dir=tmp_path, opener=opener)

    assert not list(tmp_path.glob("*.exe"))
    assert not list(tmp_path.glob("*.part"))


def test_rejeita_url_fora_do_repositorio_oficial():
    release = ReleaseInfo(
        version="0.9.14-dev",
        tag_name="v0.9.14-dev-aabbccd",
        commit_sha="aabbccd",
        published_at="2026-12-05T10:00:00Z",
        download_url="https://example.com/installer.exe",
        size=10,
        sha256="0" * 64,
    )

    with pytest.raises(AtualizadorError, match="não é confiável"):
        baixar_instalador(release, destination_dir=".")


def test_metadados_de_build_ausentes_nao_quebram_codigo_fonte(monkeypatch):
    import atualizador_app

    monkeypatch.setattr(atualizador_app, "__file__", str(Path(__file__).parent / "modulo_sem_metadados.py"))
    monkeypatch.setattr(atualizador_app.sys, "_MEIPASS", "", raising=False)
    monkeypatch.setattr(atualizador_app.sys, "frozen", False, raising=False)

    assert carregar_metadados_build() == {}


def test_usa_metadados_da_release_para_versoes_sem_sha_no_tag():
    tag = "v1.0.0"
    commit = "abcdef0123456789abcdef0123456789abcdef01"
    api_release = make_release(tag, "2026-12-05T10:00:00Z", commit=commit)
    api_release["assets"].append(
        {
            "name": "build-info.json",
            "browser_download_url": (
                "https://github.com/makivos21-afk/simulador-juridico-previdenciario/"
                f"releases/download/{tag}/build-info.json"
            ),
            "size": 100,
        }
    )
    metadata = {
        "version": "1.0.0",
        "commit": commit,
        "release_tag": tag,
    }

    def opener(request: Request, timeout: int = 20):
        if request.full_url.endswith("/releases?per_page=30"):
            payload = json.dumps([api_release]).encode("utf-8")
        else:
            payload = json.dumps(metadata).encode("utf-8")
        return FakeResponse(payload, request.full_url)

    result = verificar_ultima_atualizacao(
        current_build_id="1234567",
        current_version="0.9.13-dev",
        opener=opener,
    )

    assert result.release.version == "1.0.0"
    assert result.release.commit_sha == commit
    assert result.update_available is True
