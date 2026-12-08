import pytest

from planejador_ajustes_ec103 import planejar_ajustes_ec103


def _item(
    competence,
    salary,
    minimum=100000,
    categories=None,
    plans=None,
    **extra,
):
    try:
        above_minimum = int(salary) >= int(minimum)
    except (TypeError, ValueError, OverflowError):
        above_minimum = False
    return {
        "competencia": competence,
        "total_salario_centavos": salary,
        "salario_minimo_centavos": minimum,
        "categorias": categories or ["EMPREGADO"],
        "planos_contribuicao": plans or [],
        "quantidade_salarios_sem_valor": 0,
        "quantidade_registros_invalidos": 0,
        "achados_impeditivos": [],
        "status": "ACIMA_DO_MINIMO" if above_minimum else "ESTIMATIVA_POR_CATEGORIA",
        "complementacao_estimada_centavos": None,
        **extra,
    }


def test_utiliza_excedente_de_outro_vinculo_e_preserva_minimo_na_origem():
    result = planejar_ajustes_ec103([
        _item("2020-01", 125000, categories=["EMPREGADO"]),
        _item(
            "2020-02",
            75000,
            categories=["CONTRIBUINTE_INDIVIDUAL_20"],
            plans=["20"],
        ),
    ])

    year = result["anos"][0]
    transfer = year["uso_excedentes"]["transferencias"][0]
    assert transfer == {
        "competencia_origem": "2020-01",
        "competencia_destino": "2020-02",
        "valor_transferido_centavos": 25000,
    }
    assert year["uso_excedentes"]["competencias_totalmente_completadas"] == ["2020-02"]
    assert year["total_excedentes_disponiveis_centavos"] == 25000
    assert year["total_diferencas_abaixo_minimo_centavos"] == 25000


def test_uso_de_excedente_parcial_nao_marca_competencia_como_completada():
    result = planejar_ajustes_ec103([
        _item("2021-01", 110000),
        _item("2021-02", 70000),
    ])

    usage = result["anos"][0]["uso_excedentes"]
    assert usage["competencias_totalmente_completadas"] == []
    assert usage["competencias_parcialmente_completadas"] == [{
        "competencia": "2021-02",
        "valor_transferido_centavos": 10000,
        "valor_ainda_faltante_centavos": 20000,
    }]


def test_agrupamento_exato_forma_grupos_disjuntos_sem_ultrapassar_minimo():
    result = planejar_ajustes_ec103([
        _item("2022-01", 50000),
        _item("2022-02", 50000),
        _item("2022-03", 50000),
        _item("2022-04", 50000),
    ])

    groups = result["anos"][0]["agrupamentos_exatos"]
    assert len(groups) == 2
    used = [competence for group in groups for competence in group["competencias_origem"]]
    assert len(used) == len(set(used)) == 4
    assert all(group["salario_agrupado_centavos"] == 100000 for group in groups)
    assert all(group["salario_agrupado_centavos"] <= group["salario_minimo_centavos"] for group in groups)


def test_agrupamento_nao_e_sugerido_quando_soma_ultrapassa_piso():
    result = planejar_ajustes_ec103([
        _item("2023-01", 60000),
        _item("2023-02", 60000),
    ])

    assert result["anos"][0]["agrupamentos_exatos"] == []


def test_agrupamento_nao_reutiliza_competencia_em_dois_grupos():
    result = planejar_ajustes_ec103([
        _item("2024-01", 50000),
        _item("2024-02", 50000),
        _item("2024-03", 50000),
    ])

    groups = result["anos"][0]["agrupamentos_exatos"]
    used = [competence for group in groups for competence in group["competencias_origem"]]
    assert len(used) == len(set(used))
    assert len(groups) == 1


def test_13_salario_e_excluido_dos_ajustes():
    result = planejar_ajustes_ec103([
        _item("2020-01", 150000),
        _item("2020-02", 50000, decimo_terceiro=True),
    ])

    year = result["anos"][0]
    assert year["uso_excedentes"]["transferencias"] == []
    assert year["agrupamentos_exatos"] == []
    assert any(
        item["competencia"] == "2020-02" and "13º" in item["motivo"]
        for item in year["competencias_bloqueadas"]
    )


def test_categoria_facultativo_e_mei_ficam_bloqueadas():
    result = planejar_ajustes_ec103([
        _item("2020-01", 150000, categories=["FACULTATIVO"]),
        _item("2020-02", 50000, categories=["MEI"]),
    ])

    year = result["anos"][0]
    assert year["total_excedentes_disponiveis_centavos"] == 0
    assert year["total_diferencas_abaixo_minimo_centavos"] == 0
    assert len(year["competencias_bloqueadas"]) == 2


def test_ci_sem_plano_confirmado_e_bloqueado():
    result = planejar_ajustes_ec103([
        _item("2020-01", 150000, categories=["CONTRIBUINTE_INDIVIDUAL"]),
        _item("2020-02", 50000, categories=["CONTRIBUINTE_INDIVIDUAL"]),
    ])

    assert len(result["anos"][0]["competencias_bloqueadas"]) == 2
    assert result["anos"][0]["uso_excedentes"]["transferencias"] == []


def test_ci_com_plano_normal_20_pode_ser_considerado_no_planejamento():
    result = planejar_ajustes_ec103([
        _item(
            "2020-01", 150000,
            categories=["CONTRIBUINTE_INDIVIDUAL"],
            plans=["PLANO_NORMAL_20"],
        ),
        _item(
            "2020-02", 50000,
            categories=["CONTRIBUINTE_INDIVIDUAL"],
            plans=["20"],
        ),
    ])

    transfer = result["anos"][0]["uso_excedentes"]["transferencias"][0]
    assert transfer["valor_transferido_centavos"] == 50000


def test_nao_agrupa_competencias_de_anos_civis_diferentes():
    result = planejar_ajustes_ec103([
        _item("2020-12", 50000),
        _item("2021-01", 50000),
    ])

    assert [year["ano"] for year in result["anos"]] == ["2020", "2021"]
    assert all(year["agrupamentos_exatos"] == [] for year in result["anos"])


def test_base_oficial_ou_valor_invalido_bloqueiam_sem_truncamento():
    result = planejar_ajustes_ec103([
        _item("2020-01", 150000, minimum=100000.5),
        _item("2020-02", 50000, minimum="inválido"),
    ])

    year = result["anos"][0]
    assert year["total_excedentes_disponiveis_centavos"] == 0
    assert year["total_diferencas_abaixo_minimo_centavos"] == 0
    assert len(year["competencias_bloqueadas"]) == 2


def test_valores_dos_cenarios_de_complementacao_sao_agregados_separadamente():
    result = planejar_ajustes_ec103([
        _item("2020-01", 90000, complementacao_estimada_centavos=750),
        _item("2020-02", 80000, complementacao_estimada_centavos=1500),
    ])

    year = result["anos"][0]
    assert year["complementacao_individual_estimada_centavos"] == 2250
    assert year["quantidade_complementacoes_individuais_estimadas"] == 2
    assert "cenários separados" in year["observacao"]


@pytest.mark.parametrize(
    "indicator",
    [
        "ICOMPL-VR-SM-EC103",
        "IVLR-DARF-LIMITADO",
        "IAGRUP-ZER-EC103",
        "IAGRUP-VR-EC103",
        "IAGRUP-SM-EC103",
        "IAGRUP-MN-SM-EC103",
        "IUTILIZ-EXC-EC103",
    ],
)
def test_nao_reutiliza_competencia_com_ajuste_ec103_ja_processado(indicator):
    result = planejar_ajustes_ec103([
        _item("2020-01", 150000, indicadores_cnis=[indicator]),
        _item("2020-02", 50000),
    ])

    year = result["anos"][0]
    assert year["total_excedentes_disponiveis_centavos"] == 0
    assert len(year["competencias_bloqueadas"]) == 1
    assert year["competencias_bloqueadas"][0]["competencia"] == "2020-01"
    assert "ajuste processado" in year["competencias_bloqueadas"][0]["motivo"]


def test_bloqueia_entradas_duplicadas_da_mesma_competencia_antes_de_agrupar():
    competencies = [
        _item(f"2020-{month:02d}", 50000)
        for month in range(1, 4)
    ]
    competencies.append(_item("2020-01", 50000))

    result = planejar_ajustes_ec103(competencies)
    year = result["anos"][0]

    assert any(
        item["competencia"] == "2020-01" and "mais de um resumo" in item["motivo"]
        for item in year["competencias_bloqueadas"]
    )
    assert all(
        "2020-01" not in group["competencias_origem"]
        for group in year["agrupamentos_exatos"]
    )

def test_planejador_aceita_ci_prestador_quando_categoria_e_plano_estao_confirmados():
    profile = "CONTRIBUINTE_INDIVIDUAL_PRESTADOR_EMPRESA"
    result = planejar_ajustes_ec103([
        _item("2021-01", 120000, categories=[profile], plans=[profile]),
        _item("2021-02", 50000, categories=[profile], plans=[profile]),
    ])

    year = result["anos"][0]
    assert year["total_excedentes_disponiveis_centavos"] == 20000
    assert len(year["uso_excedentes"]["transferencias"]) == 1
    assert year["uso_excedentes"]["transferencias"][0]["valor_transferido_centavos"] == 20000
    assert year["competencias_bloqueadas"] == []


def test_planejador_bloqueia_ci_prestador_sem_confirmacao_do_plano():
    profile = "CONTRIBUINTE_INDIVIDUAL_PRESTADOR_EMPRESA"
    result = planejar_ajustes_ec103([
        _item("2021-01", 120000, categories=[profile]),
        _item("2021-02", 50000, categories=[profile]),
    ])

    year = result["anos"][0]
    assert year["uso_excedentes"]["transferencias"] == []
    assert len(year["competencias_bloqueadas"]) == 2
    assert all(
        "sem confirmação do plano normal de 20%" in item["motivo"]
        for item in year["competencias_bloqueadas"]
    )

