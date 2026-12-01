from database import Database
from integracao_calculos import analisar_cliente


def _create_db(tmp_path, der, dib):
    database = Database(tmp_path / "data" / "simulador.sqlite3")
    database.initialize(seed=False)
    client_id = database.add_client(
        nome="Pessoa Teste",
        cpf="11144477735",
        data_nascimento="1960-01-01",
        sexo="M",
        der=der,
        dib=dib,
    )
    return database, client_id


def test_fator_reference_usa_mes_da_dib_e_sinaliza_dib_em_mes_diferente(tmp_path):
    database, client_id = _create_db(tmp_path, "2026-10-20", "2026-11-01")
    result = analisar_cliente(database, client_id)

    assert result["mes_referencia_fatores"] == "2026-11"
    assert result["divergencia_mes_der_dib"] is True
    assert any("estão em meses diferentes" in warning for warning in result["avisos"])


def test_der_e_dib_no_mesmo_mes_nao_geram_alerta_de_divergencia(tmp_path):
    database, client_id = _create_db(tmp_path, "2026-11-05", "2026-11-20")
    result = analisar_cliente(database, client_id)

    assert result["mes_referencia_fatores"] == "2026-11"
    assert result["divergencia_mes_der_dib"] is False
