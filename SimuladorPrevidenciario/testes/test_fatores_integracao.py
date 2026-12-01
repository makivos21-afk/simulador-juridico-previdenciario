import csv

import pytest

from database import Database
from importador_tabelas import importar_tabela_csv
from integracao_calculos import analisar_cliente


def _client_with_one_salary(tmp_path):
    database = Database(tmp_path / "fatores.sqlite3")
    database.initialize(seed=False)
    client_id = database.add_client(
        nome="Segurado de teste",
        cpf="529.982.247-25",
        data_nascimento="1960-01-01",
        sexo="M",
        der="2026-12-01",
    )
    now = Database._now()
    with database.connection() as conn:
        cursor = conn.execute(
            """INSERT INTO vinculos
               (cliente_id, categoria, empregador, data_inicio, data_fim,
                tipo_filiado, incluir_calculo, status_revisao, criado_em, atualizado_em)
               VALUES (?, 'COMUM', 'Empregador teste', '1980-01-01', '2026-12-01',
                       'EMPREGADO', 1, 'REVISADO', ?, ?)""",
            (client_id, now, now),
        )
        link_id = cursor.lastrowid
        conn.execute(
            """INSERT INTO remuneracoes
               (cliente_id, vinculo_id, competencia, valor_centavos, origem,
                status_validacao, descartar, salario_contribuicao_ausente,
                criado_em, atualizado_em)
               VALUES (?, ?, '1994-07', 100000, 'MANUAL',
                       'REVISADO', 0, 0, ?, ?)""",
            (client_id, link_id, now, now),
        )
    return database, client_id


def _import_factor(database, tmp_path, factor="1,234567", data_referencia="2026-12"):
    csv_path = tmp_path / "fatores.csv"
    with csv_path.open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=["competencia", "fator_correcao"], delimiter=";")
        writer.writeheader()
        writer.writerow({"competencia": "1994-07", "fator_correcao": factor})
    return importar_tabela_csv(
        database,
        csv_path,
        tipo="FATOR_CORRECAO_SALARIOS",
        codigo_conjunto="FATORES_TESTE",
        versao=f"{data_referencia}-v1",
        descricao="Fatores oficiais usados em teste",
        periodo_inicio="1994-07",
        periodo_fim="1994-07",
        data_referencia=data_referencia,
        orgao="Órgão oficial de teste",
        titulo_fonte="Tabela de fatores de teste",
        url_fonte="https://www.gov.br/teste/fatores",
        oficial=True,
    )


def test_analise_cliente_carrega_fator_por_competencia_e_mes_da_dib_provisorio(tmp_path):
    database, client_id = _client_with_one_salary(tmp_path)
    _import_factor(database, tmp_path)

    result = analisar_cliente(database, client_id)

    assert result["mes_referencia_fatores"] == "2026-12"
    assert result["fatores_correcao_disponiveis"] == 1
    assert result["fatores_correcao_ausentes"] == []
    assert result["fim_pbc"] == "2026-11-30"
    assert result["pbc_marco"] == "DER"
    assert result["pbc_data_evento"] == "2026-12-01"
    assert result["pbc_marco_confirmado"] is True


def test_analise_cliente_avisa_quando_fator_historico_nao_existe(tmp_path):
    database, client_id = _client_with_one_salary(tmp_path)

    result = analisar_cliente(database, client_id)

    assert result["mes_referencia_fatores"] == "2026-12"
    assert result["fatores_correcao_disponiveis"] == 0
    assert result["fatores_correcao_ausentes"] == ["1994-07"]
    assert any("Faltam fatores oficiais de atualização" in warning for warning in result["avisos"])


def test_analise_usa_mes_da_dib_para_buscar_fatores(tmp_path):
    database, client_id = _client_with_one_salary(tmp_path)
    database.update_client(client_id, dib="2026-11-15")
    _import_factor(database, tmp_path, data_referencia="2026-11")

    result = analisar_cliente(database, client_id)

    assert result["mes_referencia_fatores"] == "2026-11"
    assert result["fim_pbc"] == "2026-11-30"
    assert result["fatores_correcao_ausentes"] == []
    assert result["pbc_media_habilitada"] is False
    assert any("DER e a DIB estão em meses diferentes" in warning
               for warning in result["avisos"])


def test_analise_avisa_quando_dib_esta_ausente_e_usa_der_provisoriamente(tmp_path):
    database, client_id = _client_with_one_salary(tmp_path)
    _import_factor(database, tmp_path)

    result = analisar_cliente(database, client_id)

    assert result["mes_referencia_fatores"] == "2026-12"
    assert result["fim_pbc"] == "2026-11-30"
    assert any("DIB não cadastrada" in warning for warning in result["avisos"])


def test_marco_dat_define_fim_pbc_no_mes_anterior(tmp_path):
    database, client_id = _client_with_one_salary(tmp_path)
    database.update_client(client_id, pbc_marco="DAT", pbc_data="2026-10-15")
    _import_factor(database, tmp_path)

    result = analisar_cliente(database, client_id)

    assert result["pbc_marco"] == "DAT"
    assert result["pbc_data_evento"] == "2026-10-15"
    assert result["fim_pbc"] == "2026-09-30"
    assert result["pbc_marco_confirmado"] is True
    assert not any("Marco do PBC usado nesta prévia" in warning for warning in result["avisos"])


def test_marco_dii_sem_data_bloqueia_media_corrigida(tmp_path):
    database, client_id = _client_with_one_salary(tmp_path)
    database.update_client(client_id, pbc_marco="DII", pbc_data=None)
    _import_factor(database, tmp_path)

    result = analisar_cliente(database, client_id)

    assert result["pbc_marco"] == "DII"
    assert result["pbc_data_evento"] is None
    assert result["pbc_marco_confirmado"] is False
    assert any("data não foi informada" in warning for warning in result["avisos"])
    assert all(rule.media_centavos is None for rule in result["regras"])
    assert all(rule.rmi_centavos is None for rule in result["regras"])


def test_direito_adquirido_ec103_usa_data_fixa_e_mantem_dib_na_der(tmp_path):
    database, client_id = _client_with_one_salary(tmp_path)
    database.update_client(client_id, pbc_marco="DIREITO_ADQUIRIDO_EC103")
    _import_factor(database, tmp_path)

    result = analisar_cliente(database, client_id)

    assert result["pbc_data_evento"] == "2019-11-13"
    assert result["fim_pbc"] == "2019-10-31"
    assert result["mes_referencia_fatores"] == "2026-12"
    assert result["pbc_marco_confirmado"] is True


def test_direito_adquirido_dib_divergente_da_der_gera_alerta(tmp_path):
    database, client_id = _client_with_one_salary(tmp_path)
    database.update_client(
        client_id,
        pbc_marco="DIREITO_ADQUIRIDO_EC103",
        dib="2026-11-15",
    )
    _import_factor(database, tmp_path)

    result = analisar_cliente(database, client_id)

    assert result["mes_referencia_fatores"] == "2026-12"
    assert result["pbc_marco_confirmado"] is False
    assert all(rule.media_centavos is None for rule in result["regras"])
    assert all(rule.rmi_centavos is None for rule in result["regras"])
    assert any("DIB na DER" in warning for warning in result["avisos"])


def test_data_direito_adquirido_nao_pode_ser_editada_arbitrariamente(tmp_path):
    database, client_id = _client_with_one_salary(tmp_path)
    with pytest.raises(ValueError, match="data legal do marco"):
        database.update_client(
            client_id,
            pbc_marco="DIREITO_ADQUIRIDO_EC103",
            pbc_data="2019-11-12",
        )

def test_data_de_simulacao_nao_substitui_der_comprovada(tmp_path):
    database, client_id = _client_with_one_salary(tmp_path)
    database.update_client(client_id, der=None)
    _import_factor(database, tmp_path, data_referencia="2026-11")

    result = analisar_cliente(database, client_id, "2026-11-15")

    assert result["pbc_marco"] == "DER"
    assert result["pbc_data_evento"] == "2026-11-15"
    assert result["pbc_marco_confirmado"] is False
    assert result["mes_referencia_fatores"] == "2026-11"
    assert any("mesmo quando informada manualmente" in warning for warning in result["avisos"])
    assert all(rule.media_centavos is None for rule in result["regras"])
    assert all(rule.rmi_centavos is None for rule in result["regras"])


def test_der_cadastrada_define_mes_provisorio_dos_fatores_mesmo_com_data_de_simulacao_diferente(tmp_path):
    database, client_id = _client_with_one_salary(tmp_path)
    database.update_client(client_id, der="2026-10-15", dib=None)
    _import_factor(database, tmp_path, data_referencia="2026-10")

    result = analisar_cliente(database, client_id, "2026-12-01")

    assert result["data_referencia"] == "2026-12-01"
    assert result["pbc_data_evento"] == "2026-10-15"
    assert result["fim_pbc"] == "2026-09-30"
    assert result["mes_referencia_fatores"] == "2026-10"
    assert result["fatores_correcao_ausentes"] == []
    assert any("mês da DER cadastrada" in warning for warning in result["avisos"])

def test_direito_adquirido_sem_der_nao_confirma_pbc(tmp_path):
    database, client_id = _client_with_one_salary(tmp_path)
    database.update_client(client_id, der=None, pbc_marco="DIREITO_ADQUIRIDO_EC103")
    _import_factor(database, tmp_path, data_referencia="2026-12")

    result = analisar_cliente(database, client_id, "2026-12-01")

    assert result["pbc_data_evento"] == "2019-11-13"
    assert result["mes_referencia_fatores"] == "2026-12"
    assert result["pbc_marco_confirmado"] is False
    assert any("DER não está cadastrada" in warning for warning in result["avisos"])
    assert all(rule.media_centavos is None for rule in result["regras"])
    assert all(rule.rmi_centavos is None for rule in result["regras"])

