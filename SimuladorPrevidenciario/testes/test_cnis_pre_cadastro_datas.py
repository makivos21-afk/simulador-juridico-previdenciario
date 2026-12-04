from __future__ import annotations

import pytest

import leitor_cnis
from database import Database


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("05/01/2023", "2023-01-05"),
        ("01/05/2023", "2023-05-01"),
        ("5/1/2023", "2023-01-05"),
        ("31/12/2023", "2023-12-31"),
    ],
)
def test_data_cnis_e_estritamente_brasileira_e_iso(raw: str, expected: str) -> None:
    assert leitor_cnis._parse_date_br(raw) == expected


@pytest.mark.parametrize("raw", ["2023-01-05", "01-05-2023", "31/04/2023", "13/13/2023", ""])
def test_data_invalida_ou_nao_brasileira_nao_e_adivinhada(raw: str) -> None:
    assert leitor_cnis._parse_date_br(raw) is None


def test_nascimento_do_segurado_nao_inverte_dia_e_mes() -> None:
    insured = leitor_cnis._extract_insured(
        "DADOS DO SEGURADO\n"
        "Nome: MARIA DE SOUZA\n"
        "CPF: 123.456.789-09\n"
        "NIT: 123.45678.90-1\n"
        "Data de nascimento: 05/01/1980\n"
        "Sexo: Feminino"
    )
    assert insured.data_nascimento == "1980-01-05"
    assert insured.sexo == "F"


def test_datas_inicio_e_fim_do_vinculo_sao_day_first() -> None:
    link = leitor_cnis._parse_relation_block(
        1,
        "1 12.345.678/0001-95 EMPRESA TESTE LTDA "
        "05/01/2023 01/05/2023 EMPREGADO",
    )
    assert link is not None
    assert link.data_inicio == "2023-01-05"
    assert link.data_fim == "2023-05-01"


def test_data_pagamento_e_competencia_sao_normalizadas_sem_inversao() -> None:
    raw = "\n".join([
        "EXTRATO PREVIDENCIARIO CNIS",
        "CONTRIBUICOES - SEQ. 1",
        "Competência Data Pgto. Valor da Contribuição Salário de Contribuição",
        "1/2023 5/1/2023 100,00 1.000,00",
    ])
    rows = leitor_cnis._parse_remunerations(raw, {1})
    assert len(rows) == 1
    assert rows[0].competencia == "2023-01"
    assert rows[0].data_pagamento == "2023-01-05"
    assert rows[0].valor_contribuicao_centavos == 10000
    assert rows[0].salario_contribuicao_centavos == 100000


def test_competencia_mensal_textual_e_normalizada() -> None:
    assert leitor_cnis._parse_competencia("Jan/2023") == "2023-01"
    assert leitor_cnis._parse_competencia("1/2023") == "2023-01"
    assert leitor_cnis._parse_competencia("12/2023") == "2023-12"


def test_json_de_pre_cadastro_separa_dados_cnis_de_dados_de_holerite() -> None:
    result = leitor_cnis.CNISResult(
        arquivo="cnis-teste.pdf",
        sha256="a" * 64,
        paginas=2,
        tipo_extrato=["RELACOES_PREVIDENCIARIAS", "REMUNERACOES_E_CONTRIBUICOES"],
        segurado=leitor_cnis.Segurado(
            nit="123.45678.90-1",
            cpf="123.456.789-09",
            nome="MARIA DE SOUZA",
            data_nascimento="1980-01-05",
            sexo="F",
        ),
        vinculos=[
            leitor_cnis.Vinculo(
                sequencia=1,
                nit="123.45678.90-1",
                codigo_empregador="12.345.678/0001-95",
                empregador="EMPRESA TESTE LTDA",
                tipo_filiado="EMPREGADO",
                data_inicio="2023-01-05",
                data_fim="2023-05-01",
                texto_original="Vínculo sintético",
                confianca="ALTA",
            )
        ],
        remuneracoes=[
            leitor_cnis.Remuneracao(
                sequencia_vinculo=1,
                competencia="2023-01",
                data_pagamento="2023-02-05",
                valor_contribuicao_centavos=10000,
                salario_contribuicao_centavos=100000,
                texto_original="Competência sintética",
                confianca="ALTA",
            )
        ],
    )
    payload = leitor_cnis.montar_dados_pre_cadastro(result)
    assert payload["dados_pessoais"]["nome_completo"] == "MARIA DE SOUZA"
    assert payload["dados_pessoais"]["cpf"] == "12345678909"
    assert payload["dados_pessoais"]["pis_pasep"] == "12345678901"
    assert payload["dados_pessoais"]["data_nascimento"] == "1980-01-05"
    assert payload["empresas_vinculos"][0]["razao_social"] == "EMPRESA TESTE LTDA"
    assert payload["empresas_vinculos"][0]["cnpj"] == "12345678000195"
    assert payload["empresas_vinculos"][0]["data_admissao"] == "2023-01-05"
    assert payload["empresas_vinculos"][0]["cargo_funcao"] is None
    assert payload["empresas_vinculos"][0]["cbo"] is None
    monthly = payload["competencias_remuneracoes"][0]
    assert monthly["competencia"] == "2023-01"
    assert monthly["data_pagamento"] == "2023-02-05"
    assert monthly["salario_contribuicao_centavos"] == 100000
    assert monthly["salario_base_centavos"] is None
    assert monthly["total_proventos_centavos"] is None
    assert monthly["total_descontos_centavos"] is None
    assert monthly["valor_liquido_centavos"] is None
    assert result.to_dict()["dados_pre_cadastro"] == payload


def test_nit_pis_pasep_fica_no_cadastro_local(tmp_path) -> None:
    db = Database(tmp_path / "cadastro-cnis.sqlite3")
    db.initialize(seed=False)
    client_id = db.add_client(
        nome="Maria de Souza",
        cpf="12345678909",
        nit_pis_pasep="123.45678.90-1",
        data_nascimento="1980-01-05",
        sexo="NAO_INFORMADO",
    )
    assert db.get_client(client_id)["nit_pis_pasep"] == "12345678901"


def test_banco_recusa_data_localizada_e_exige_iso(tmp_path) -> None:
    db = Database(tmp_path / "data-iso.sqlite3")
    db.initialize(seed=False)
    with pytest.raises(ValueError, match="formato AAAA-MM-DD"):
        db.add_client(
            nome="Teste",
            cpf="12345678909",
            data_nascimento="05/01/2023",
            sexo="NAO_INFORMADO",
        )
