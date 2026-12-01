import csv
import pytest

from database import Database
from importador_tabelas import importar_tabela_csv


def _write_csv(path, rows, headers):
    with path.open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=headers, delimiter=";")
        writer.writeheader()
        writer.writerows(rows)


def _meta(**overrides):
    values = {
        "tipo": "INPC_MENSAL", "codigo_conjunto": "TESTE_INPC", "versao": "2026-v1",
        "descricao": "Série de teste mensal", "periodo_inicio": "2024-01", "periodo_fim": "2024-02",
        "orgao": "Órgão oficial de teste", "titulo_fonte": "Publicação de teste",
        "url_fonte": "https://www.gov.br/teste", "oficial": True,
    }
    values.update(overrides)
    return values


def _db(tmp_path):
    db = Database(tmp_path / "db.sqlite3")
    db.initialize(seed=False)
    return db


def _inpc_csv(path, rows=None):
    rows = rows or [
        {"competencia": "2024-01", "numero_indice": "6500,00", "variacao_mensal": "0,50"},
        {"competencia": "2024-02", "numero_indice": "6532,50", "variacao_mensal": "0,50"},
    ]
    _write_csv(path, rows, ["competencia", "numero_indice", "variacao_mensal"])


def test_importa_inpc_continuo_com_checksum(tmp_path):
    db, path = _db(tmp_path), tmp_path / "inpc.csv"
    _inpc_csv(path)
    result = importar_tabela_csv(db, path, **_meta())
    assert result["registros_importados"] == 2
    assert result["completo_no_periodo_declarado"]
    assert len(result["sha256"]) == 64
    with db.connection() as conn:
        assert conn.execute("SELECT COUNT(*) FROM inpc_mensal").fetchone()[0] == 2
        status = conn.execute("SELECT status FROM conjuntos_referencia WHERE id=?", (result["conjunto_id"],)).fetchone()[0]
    assert status == "COMPLETO_NO_PERIODO_DECLARADO"


def test_rejeita_competencia_ausente_sem_importacao_parcial(tmp_path):
    db, path = _db(tmp_path), tmp_path / "inpc.csv"
    _inpc_csv(path, [{"competencia": "2024-01", "numero_indice": "6500", "variacao_mensal": "0,5"}])
    with pytest.raises(ValueError, match="cobertura mensal"):
        importar_tabela_csv(db, path, **_meta())
    with db.connection() as conn:
        assert conn.execute("SELECT COUNT(*) FROM inpc_mensal").fetchone()[0] == 0
        assert conn.execute("SELECT COUNT(*) FROM conjuntos_referencia").fetchone()[0] == 0


def test_nao_substitui_competencias_sem_autorizacao(tmp_path):
    db, path = _db(tmp_path), tmp_path / "inpc.csv"
    _inpc_csv(path)
    importar_tabela_csv(db, path, **_meta())
    with pytest.raises(ValueError, match="já existem"):
        importar_tabela_csv(db, path, **_meta(versao="2026-v2"))


def test_exige_fonte_oficial_https(tmp_path):
    db, path = _db(tmp_path), tmp_path / "inpc.csv"
    _inpc_csv(path)
    with pytest.raises(ValueError, match="explicitamente identificada"):
        importar_tabela_csv(db, path, **_meta(oficial=False))


def test_importa_salario_minimo_em_centavos(tmp_path):
    db, path = _db(tmp_path), tmp_path / "minimo.csv"
    _write_csv(path, [
        {"competencia": "2024-01", "valor_reais": "1.412,00", "fundamento_legal": "Decreto teste"},
        {"competencia": "2024-02", "valor_reais": "1.412,00", "fundamento_legal": "Decreto teste"},
    ], ["competencia", "valor_reais", "fundamento_legal"])
    meta = _meta(tipo="SALARIO_MINIMO", codigo_conjunto="TESTE_MINIMO")
    result = importar_tabela_csv(db, path, **meta)
    with db.connection() as conn:
        value = conn.execute("SELECT valor_centavos FROM salario_minimo WHERE competencia='2024-01'").fetchone()[0]
    assert result["registros_importados"] == 2
    assert value == 141200



def test_importa_tabua_continua_para_ambos_os_sexos(tmp_path):
    db, path = _db(tmp_path), tmp_path / "tabua.csv"
    rows = [
        {"ano_tabu": "2024", "sexo": "M", "idade": "0", "expectativa_vida": "73.2"},
        {"ano_tabu": "2024", "sexo": "M", "idade": "1", "expectativa_vida": "72.5"},
        {"ano_tabu": "2024", "sexo": "F", "idade": "0", "expectativa_vida": "79.1"},
        {"ano_tabu": "2024", "sexo": "F", "idade": "1", "expectativa_vida": "78.3"},
    ]
    _write_csv(path, rows, ["ano_tabu", "sexo", "idade", "expectativa_vida"])
    meta = _meta(
        tipo="TABUA_MORTALIDADE", codigo_conjunto="TESTE_TABUA",
        periodo_inicio="2024", periodo_fim="2024",
    )
    result = importar_tabela_csv(db, path, **meta)
    assert result["registros_importados"] == 4
    assert result["completo_no_periodo_declarado"] is True


def test_rejeita_tabua_com_lacuna_de_idade(tmp_path):
    db, path = _db(tmp_path), tmp_path / "tabua_incompleta.csv"
    rows = [
        {"ano_tabu": "2024", "sexo": "M", "idade": "0", "expectativa_vida": "73.2"},
        {"ano_tabu": "2024", "sexo": "M", "idade": "2", "expectativa_vida": "71.5"},
        {"ano_tabu": "2024", "sexo": "F", "idade": "0", "expectativa_vida": "79.1"},
        {"ano_tabu": "2024", "sexo": "F", "idade": "2", "expectativa_vida": "77.3"},
    ]
    _write_csv(path, rows, ["ano_tabu", "sexo", "idade", "expectativa_vida"])
    meta = _meta(
        tipo="TABUA_MORTALIDADE", codigo_conjunto="TESTE_TABUA_LACUNA",
        periodo_inicio="2024", periodo_fim="2024",
    )
    with pytest.raises(ValueError, match="idades contínuas"):
        importar_tabela_csv(db, path, **meta)



def test_importa_fatores_de_correcao_por_competencia_e_referencia(tmp_path):
    db, path = _db(tmp_path), tmp_path / "fatores.csv"
    _write_csv(path, [
        {"competencia": "1994-07", "fator_correcao": "1,234567"},
        {"competencia": "1994-08", "fator_correcao": "1,220000"},
    ], ["competencia", "fator_correcao"])
    meta = _meta(
        tipo="FATOR_CORRECAO_SALARIOS",
        codigo_conjunto="TESTE_FATORES_2026_12",
        periodo_inicio="1994-07",
        periodo_fim="1994-08",
        data_referencia="2026-12",
    )
    result = importar_tabela_csv(db, path, **meta)
    assert result["registros_importados"] == 2
    assert result["data_referencia"] == "2026-12"
    with db.connection() as conn:
        factor = conn.execute(
            "SELECT fator_correcao FROM fatores_correcao_salarios "
            "WHERE competencia='1994-07' AND data_referencia='2026-12'"
        ).fetchone()[0]
    assert factor == "1.234567"


def test_rejeita_fatores_de_correcao_com_lacuna_no_periodo(tmp_path):
    db, path = _db(tmp_path), tmp_path / "fatores_incompletos.csv"
    _write_csv(path, [
        {"competencia": "1994-07", "fator_correcao": "1.23"},
        {"competencia": "1994-09", "fator_correcao": "1.20"},
    ], ["competencia", "fator_correcao"])
    meta = _meta(
        tipo="FATOR_CORRECAO_SALARIOS",
        codigo_conjunto="TESTE_FATORES_LACUNA",
        periodo_inicio="1994-07",
        periodo_fim="1994-09",
        data_referencia="2026-12",
    )
    with pytest.raises(ValueError, match="cobertura mensal dos fatores"):
        importar_tabela_csv(db, path, **meta)
    with db.connection() as conn:
        assert conn.execute("SELECT COUNT(*) FROM fatores_correcao_salarios").fetchone()[0] == 0
        assert conn.execute("SELECT COUNT(*) FROM conjuntos_referencia").fetchone()[0] == 0


def test_nao_substitui_fatores_existentes_sem_confirmacao(tmp_path):
    db, path = _db(tmp_path), tmp_path / "fatores.csv"
    _write_csv(path, [
        {"competencia": "1994-07", "fator_correcao": "1.23"},
        {"competencia": "1994-08", "fator_correcao": "1.20"},
    ], ["competencia", "fator_correcao"])
    meta = _meta(
        tipo="FATOR_CORRECAO_SALARIOS",
        codigo_conjunto="TESTE_FATORES_REVISAO",
        periodo_inicio="1994-07",
        periodo_fim="1994-08",
        data_referencia="2026-12",
    )
    importar_tabela_csv(db, path, **meta)
    with pytest.raises(ValueError, match=r"fator\(es\) já existem"):
        importar_tabela_csv(db, path, **_meta(
            tipo="FATOR_CORRECAO_SALARIOS",
            codigo_conjunto="TESTE_FATORES_REVISAO_V2",
            versao="2026-v2",
            periodo_inicio="1994-07",
            periodo_fim="1994-08",
            data_referencia="2026-12",
        ))



def test_aceita_fonte_oficial_do_banco_central(tmp_path):
    db, path = _db(tmp_path), tmp_path / "teto.csv"
    _write_csv(path, [
        {"competencia": "2024-01", "valor_reais": "7.507,49", "fundamento_legal": "Portaria teste"},
        {"competencia": "2024-02", "valor_reais": "7.507,49", "fundamento_legal": "Portaria teste"},
    ], ["competencia", "valor_reais", "fundamento_legal"])
    meta = _meta(
        tipo="TETO_RGPS",
        codigo_conjunto="TESTE_TETO_BCB",
        url_fonte="https://api.bcb.gov.br/dados/serie/bcdata.sgs.1619/dados",
        orgao="Banco Central do Brasil",
        titulo_fonte="Série oficial de teste",
    )
    result = importar_tabela_csv(db, path, **meta)
    assert result["registros_importados"] == 2
