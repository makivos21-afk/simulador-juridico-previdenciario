import hashlib
import json
import sqlite3
import zipfile
from pathlib import Path

import pytest

from database import Database
from pacote_bases import PackageValidationError, importar_pacote_bases, validar_pacote_bases


def _package(path: Path, bad_hash: bool = False) -> None:
    csvs = {
        "inpc.csv": b"competencia;numero_indice;variacao_mensal\n2020-01;100.12;0.21\n",
        "minimo.csv": b"competencia;valor_centavos\n2020-01;104500\n",
        "teto.csv": b"competencia;valor_centavos;fundamento_legal\n2020-01;610106;Portaria/AEPS\n",
    }
    sets = [
        {
            "arquivo": "inpc.csv", "tipo": "INPC_MENSAL", "codigo_conjunto": "INPC_TESTE",
            "versao": "snapshot_test", "descricao": "INPC de teste", "orgao": "IBGE",
            "titulo_fonte": "SIDRA", "url_fonte": "https://sidra.ibge.gov.br/tabela/1736",
            "periodo_inicio": "2020-01", "periodo_fim": "2020-01",
            "fundamento_legal": "SIDRA 1736", "sha256": hashlib.sha256(csvs["inpc.csv"]).hexdigest(),
            "registros": 1,
        },
        {
            "arquivo": "minimo.csv", "tipo": "SALARIO_MINIMO", "codigo_conjunto": "MIN_TESTE",
            "versao": "snapshot_test", "descricao": "Salário mínimo de teste", "orgao": "BCB",
            "titulo_fonte": "SGS 1619", "url_fonte": "https://api.bcb.gov.br/dados/serie/1619",
            "periodo_inicio": "2020-01", "periodo_fim": "2020-01",
            "fundamento_legal": "SGS 1619", "sha256": hashlib.sha256(csvs["minimo.csv"]).hexdigest(),
            "registros": 1,
        },
        {
            "arquivo": "teto.csv", "tipo": "TETO_RGPS", "codigo_conjunto": "TETO_TESTE",
            "versao": "snapshot_test", "descricao": "Teto de teste", "orgao": "MPS",
            "titulo_fonte": "AEPS/Portaria", "url_fonte": "https://www.gov.br/previdencia/aeps",
            "periodo_inicio": "2020-01", "periodo_fim": "2020-01",
            "fundamento_legal": "AEPS", "sha256": hashlib.sha256(csvs["teto.csv"]).hexdigest(),
            "registros": 1,
        },
    ]
    if bad_hash:
        sets[0]["sha256"] = "0" * 64
    manifest = {
        "formato": "SIMULADOR_PREVIDENCIARIO_ATUALIZACAO_BASES",
        "versao_formato": 1,
        "gerado_em": "2026-12-01T12:00:00-03:00",
        "conjuntos": sets,
    }
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("manifesto.json", json.dumps(manifest))
        archive.writestr("LEIA-ME.txt", "Teste")
        for name, content in csvs.items():
            archive.writestr("csv/" + name, content)


def test_valida_pacote_e_hashes(tmp_path):
    path = tmp_path / "bases.zip"
    _package(path)
    result = validar_pacote_bases(path)
    assert result["valido"] is True
    assert result["conjuntos"] == 3
    assert result["registros_declarados"] == 3


def test_rejeita_hash_divergente_antes_de_tocar_o_banco(tmp_path):
    path = tmp_path / "bases_invalido.zip"
    _package(path, bad_hash=True)
    with pytest.raises(PackageValidationError, match="SHA-256 divergente"):
        validar_pacote_bases(path)


def test_rejeita_caminho_inseguro(tmp_path):
    path = tmp_path / "bases_path.zip"
    _package(path)
    with zipfile.ZipFile(path, "a") as archive:
        archive.writestr("../outside.csv", "x")
    with pytest.raises(PackageValidationError, match="caminho inseguro"):
        validar_pacote_bases(path)


def test_importa_pacote_em_transacao_com_backup_e_idempotencia(tmp_path):
    database = Database(tmp_path / "data" / "simulador.sqlite3")
    database.initialize(seed=False)
    package = tmp_path / "bases.zip"
    _package(package)

    result = importar_pacote_bases(database, package)
    assert result["importacao_executada"] is True
    assert result["conjuntos_importados"] == 3
    assert result["registros_importados"] == 3
    assert result["backup_seguranca"]

    with database.connection() as conn:
        assert conn.execute("SELECT COUNT(*) FROM inpc_mensal WHERE competencia='2020-01'").fetchone()[0] == 1
        assert conn.execute("SELECT COUNT(*) FROM salario_minimo WHERE competencia='2020-01'").fetchone()[0] == 1
        assert conn.execute("SELECT COUNT(*) FROM teto_rgps WHERE competencia='2020-01'").fetchone()[0] == 1

    repeated = importar_pacote_bases(database, package)
    assert repeated["importacao_executada"] is False
    assert repeated["conjuntos_ja_presentes"] == 3


def test_pacote_invalido_nao_altera_base_existente(tmp_path):
    database = Database(tmp_path / "data" / "simulador.sqlite3")
    database.initialize(seed=False)
    package = tmp_path / "bases.zip"
    _package(package, bad_hash=True)

    with pytest.raises(PackageValidationError):
        importar_pacote_bases(database, package)

    with database.connection() as conn:
        assert conn.execute("SELECT COUNT(*) FROM conjuntos_referencia").fetchone()[0] == 0
