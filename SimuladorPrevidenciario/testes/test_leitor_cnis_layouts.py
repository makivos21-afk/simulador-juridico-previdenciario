from __future__ import annotations

import leitor_cnis


def _next_month(year: int, month: int) -> tuple[int, int]:
    return (year + 1, 1) if month == 12 else (year, month + 1)


def test_tabela_longa_de_contribuicoes_preserva_sequencia_e_nao_inventa_salario() -> None:
    lines = [
        "EXTRATO PREVIDENCIARIO CNIS",
        "DETALHAMENTO DE REMUNERACOES - SEQ. 7",
        "Competência Data Pgto. Valor da Contribuição Salário de Contribuição",
    ]
    year, month = 2010, 1
    for index in range(31):
        competencia = f"{month:02d}/{year}"
        if index < 29:
            pay_year, pay_month = _next_month(year, month)
            lines.append(
                f"{competencia} 15/{pay_month:02d}/{pay_year} 200,00 1.500,00"
            )
        elif index == 29:
            pay_year, pay_month = _next_month(year, month)
            # O texto reconheceu apenas o valor da contribuição paga.
            # Não é seguro reutilizá-lo como salário de contribuição.
            lines.append(f"{competencia} 15/{pay_month:02d}/{pay_year} 250,00")
        else:
            # Competência presente, mas sem quantia legível.
            lines.append(competencia)
        year, month = _next_month(year, month)

    extracted = leitor_cnis._parse_remunerations("\n".join(lines), {7})

    assert len(extracted) == 31
    assert all(item.sequencia_vinculo == 7 for item in extracted)

    complete = extracted[0]
    assert complete.tipo_lancamento == "CONTRIBUICAO"
    assert complete.valor_contribuicao_centavos == 20_000
    assert complete.salario_contribuicao_centavos == 150_000

    single_amount = extracted[29]
    assert single_amount.tipo_lancamento == "CONTRIBUICAO"
    assert single_amount.valor_contribuicao_centavos == 25_000
    assert single_amount.salario_contribuicao_centavos is None
    assert single_amount.confianca == "BAIXA"

    unreadable = extracted[30]
    assert unreadable.competencia == "2012-07"
    assert unreadable.sequencia_vinculo == 7
    assert unreadable.salario_contribuicao_centavos is None
    assert unreadable.valor_contribuicao_centavos is None
    assert unreadable.confianca == "BAIXA"


def test_competencia_fora_de_tabela_nao_vira_salario_automaticamente() -> None:
    text = (
        "EXTRATO PREVIDENCIARIO CNIS\n"
        "DADOS DO SEGURADO\n"
        "Data de referência 01/2020\n"
        "Nenhuma seção de remunerações ou contribuições identificada."
    )

    extracted = leitor_cnis._parse_remunerations(text, set())

    assert extracted == []



def test_validador_preserva_salarios_conflitantes_sem_escolher_um_valor() -> None:
    link = leitor_cnis.Vinculo(
        sequencia=9, data_inicio="2018-01-01", data_fim="2022-12-31",
        natureza_registro="VINCULO",
    )
    first = leitor_cnis.Remuneracao(
        sequencia_vinculo=9, competencia="2020-03",
        salario_contribuicao_centavos=250000,
    )
    second = leitor_cnis.Remuneracao(
        sequencia_vinculo=9, competencia="2020-03",
        salario_contribuicao_centavos=275000,
    )
    findings = leitor_cnis._validate_extracted_records([link], [first, second])
    assert first.salario_contribuicao_centavos == 250000
    assert second.salario_contribuicao_centavos == 275000
    assert first.confianca == second.confianca == "BAIXA"
    assert first.avisos_validacao == second.avisos_validacao
    assert findings[0]["codigo"] == "SALARIOS_CONFLITANTES_NA_COMPETENCIA"
    assert findings[0]["valores_centavos"] == [250000, 275000]


def test_validador_nao_confunde_contribuicoes_concomitantes_de_sequencias_distintas() -> None:
    first_link = leitor_cnis.Vinculo(
        sequencia=1, data_inicio="2019-01-01", natureza_registro="VINCULO"
    )
    second_link = leitor_cnis.Vinculo(
        sequencia=2, data_inicio="2019-01-01", natureza_registro="VINCULO"
    )
    first = leitor_cnis.Remuneracao(
        sequencia_vinculo=1, competencia="2020-03", salario_contribuicao_centavos=250000
    )
    second = leitor_cnis.Remuneracao(
        sequencia_vinculo=2, competencia="2020-03", salario_contribuicao_centavos=275000
    )
    findings = leitor_cnis._validate_extracted_records([first_link, second_link], [first, second])
    assert findings == []
    assert first.confianca == second.confianca == "MEDIA"


def test_validador_sinaliza_competencia_fora_do_periodo_sem_corrigir_vinculo() -> None:
    link = leitor_cnis.Vinculo(
        sequencia=3, data_inicio="2015-02-01", data_fim="2019-11-30",
        natureza_registro="VINCULO",
    )
    salary = leitor_cnis.Remuneracao(
        sequencia_vinculo=3, competencia="2014-12", salario_contribuicao_centavos=180000
    )
    findings = leitor_cnis._validate_extracted_records([link], [salary])
    assert link.data_inicio == "2015-02-01"
    assert salary.competencia == "2014-12"
    assert findings[0]["codigo"] == "COMPETENCIA_FORA_DO_PERIODO_DO_VINCULO"
    assert salary.avisos_validacao


def test_validador_bloqueia_associacao_automatica_quando_sequencia_se_repete() -> None:
    links = [
        leitor_cnis.Vinculo(sequencia=4, data_inicio="2018-01-01", data_fim="2019-12-31"),
        leitor_cnis.Vinculo(sequencia=4, data_inicio="2020-01-01", data_fim="2021-12-31"),
    ]
    salary = leitor_cnis.Remuneracao(
        sequencia_vinculo=4, competencia="2020-02", salario_contribuicao_centavos=200000
    )
    findings = leitor_cnis._validate_extracted_records(links, [salary])
    assert any(item["codigo"] == "SEQUENCIA_CNIS_REPETIDA" for item in findings)
    assert all(link.confianca == "BAIXA" for link in links)
    assert salary.confianca == "BAIXA"
    assert salary.avisos_validacao



def test_auditoria_registra_data_inicial_impossivel_sem_criar_vinculo() -> None:
    text = "\n".join([
        "EXTRATO PREVIDENCIARIO CNIS",
        "RELACOES PREVIDENCIARIAS",
        "1 EMPRESA TESTE 31/02/2020 31/12/2020 EMPREGADO",
    ])
    links = leitor_cnis._parse_vinculos(text)
    findings = leitor_cnis._validate_relation_date_tokens(text, links)

    assert links == []
    assert len(findings) == 1
    assert findings[0]["codigo"] == "DATA_VINCULO_INVALIDA"
    assert findings[0]["campos"] == ["data_inicio"]
    assert findings[0]["datas_invalidas"] == ["31/02/2020"]


def test_auditoria_registra_data_final_impossivel_e_rebaixa_confianca() -> None:
    text = "\n".join([
        "EXTRATO PREVIDENCIARIO CNIS",
        "RELACOES PREVIDENCIARIAS",
        "2 EMPRESA TESTE 01/01/2020 31/02/2020 EMPREGADO CNPJ 12.345.678/0001-99",
    ])
    links = leitor_cnis._parse_vinculos(text)
    findings = leitor_cnis._validate_relation_date_tokens(text, links)

    assert len(links) == 1
    assert links[0].data_inicio == "2020-01-01"
    assert links[0].data_fim is None
    assert links[0].confianca == "BAIXA"
    assert findings[0]["codigo"] == "DATA_VINCULO_INVALIDA"
    assert findings[0]["campos"] == ["data_fim"]
    assert links[0].avisos_validacao



def test_classificador_nao_confunde_trabalhador_rural_com_segurado_especial() -> None:
    assert leitor_cnis._classify_filiado("TRABALHADOR RURAL") is None
    assert leitor_cnis._classify_filiado("EMPREGADO RURAL") == "EMPREGADO"
    assert leitor_cnis._classify_filiado("SEGURADO ESPECIAL - REGIME DE ECONOMIA FAMILIAR") == "SEGURADO_ESPECIAL"


def test_classificador_reconhece_mei_separadamente_do_contribuinte_individual() -> None:
    assert leitor_cnis._classify_filiado("MICROEMPREENDEDOR INDIVIDUAL - MEI") == "MEI"
    assert leitor_cnis._classify_filiado("MEI") == "MEI"
    assert leitor_cnis._classify_filiado("CONTRIBUINTE INDIVIDUAL") == "CONTRIBUINTE_INDIVIDUAL"


def test_classificador_nao_escolhe_entre_marcadores_de_categorias_conflitantes() -> None:
    assert leitor_cnis._classify_filiado("EMPREGADO E FACULTATIVO") is None


def test_validador_sinaliza_enquadramento_rural_ambiguo_sem_presumir_segurado_especial() -> None:
    link = leitor_cnis.Vinculo(
        sequencia=12,
        tipo_filiado=leitor_cnis._classify_filiado("TRABALHADOR RURAL"),
        data_inicio="2010-01-01",
        natureza_registro="VINCULO",
        texto_original="12 TRABALHADOR RURAL 01/01/2010",
        confianca="MEDIA",
    )
    findings = leitor_cnis._validate_extracted_records([link], [])

    assert link.tipo_filiado is None
    assert link.confianca == "BAIXA"
    assert link.avisos_validacao
    assert findings[0]["codigo"] == "CATEGORIA_RURAL_AMBIGUA"
    assert findings[0]["severidade"] == "REVISAO_OBRIGATORIA"


def test_validador_sinaliza_marcadores_de_categoria_conflitantes() -> None:
    link = leitor_cnis.Vinculo(
        sequencia=13,
        tipo_filiado=None,
        data_inicio="2010-01-01",
        natureza_registro="VINCULO",
        texto_original="13 EMPREGADO FACULTATIVO 01/01/2010",
        confianca="MEDIA",
    )
    findings = leitor_cnis._validate_extracted_records([link], [])

    assert link.tipo_filiado is None
    assert link.confianca == "BAIXA"
    assert findings[0]["codigo"] == "CATEGORIAS_FILIADO_CONFLITANTES"
    assert findings[0]["categorias_detectadas"] == ["FACULTATIVO", "EMPREGADO"]



def test_leitor_preserva_integralmente_codigo_cnis_com_sublinhado():
    extracted = leitor_cnis.INDICATOR_RE.findall(
        "PREC-COD1821_FORA_VIG"
    )
    assert extracted == ["PREC-COD1821_FORA_VIG"]



def test_extrator_reconhece_codigos_de_indicador_sem_transformar_palavras_em_codigos() -> None:
    raw = "EMPREGADO ATIVO COMPETENCIA 2020-04 15-04-2020 IREM-INDPEND PEXT IEAN PRPPS PREC-MENOR-MIN PDESFAZ-AJ-EC103 ASE-DEF AEXT-VT PREC-FBR FBR-AUT-PENDPROCES EMPRESA-TESTE"
    assert leitor_cnis._extract_indicators(raw) == [
        "IREM-INDPEND", "PEXT", "IEAN", "PRPPS", "PREC-MENOR-MIN",
        "PDESFAZ-AJ-EC103", "ASE-DEF", "AEXT-VT",
        "PREC-FBR", "FBR-AUT-PENDPROCES"
    ]


def test_leitor_preserva_indicadores_e_valores_de_contribuicao_por_competencia() -> None:
    raw_text = chr(10).join([
        "EXTRATO PREVIDENCIARIO CNIS",
        "RELACOES PREVIDENCIARIAS",
        "1 EMPRESA TESTE 01/01/2019 31/12/2020 EMPREGADO PEXT",
        "DETALHAMENTO DE REMUNERACOES - SEQ. 1",
        "Competência Salário de Contribuição Indicadores",
        "01/2020 1.500,00 IREM-INDPEND",
        "02/2020 1.600,00 IEAN",
        "CONTRIBUICOES - SEQ. 1",
        "Competência Data Pgto. Valor da Contribuição Salário de Contribuição Indicadores",
        "03/2020 15/04/2020 180,00 1.800,00 IREC-LC123",
    ])

    links = leitor_cnis._parse_vinculos(raw_text)
    rows = leitor_cnis._parse_remunerations(raw_text, {1})
    by_month = {item.competencia: item for item in rows}

    assert len(links) == 1
    # IEAN aparece no bloco mensal de 02/2020; no vínculo, o PDF informa PEXT.
    assert links[0].indicadores == ["PEXT"]
    assert by_month["2020-01"].salario_contribuicao_centavos == 150000
    assert by_month["2020-01"].indicadores == ["IREM-INDPEND"]
    assert by_month["2020-02"].salario_contribuicao_centavos == 160000
    assert by_month["2020-02"].indicadores == ["IEAN"]
    contribution = by_month["2020-03"]
    assert contribution.tipo_lancamento == "CONTRIBUICAO"
    assert contribution.data_pagamento == "2020-04-15"
    assert contribution.valor_contribuicao_centavos == 18000
    assert contribution.salario_contribuicao_centavos == 180000
    assert contribution.indicadores == ["IREC-LC123"]



def test_extracao_pdf_prefere_linhas_mensais_a_colunas_agrupadas() -> None:
    columnar = (
        "01/2020 02/2020 03/2020 04/2020 05/2020 06/2020 "
        "1.500,00 1.600,00 1.700,00 1.800,00 1.900,00 2.000,00"
    )
    rowwise = "\n".join([
        "01/2020 15/02/2020 56,10 510,00 IREC-LC123 02/2020 15/03/2020 56,10 510,00 IREC-LC123",
        "03/2020 15/04/2020 59,95 545,00 IREC-LC123 04/2020 15/05/2020 59,95 545,00 IREC-LC123",
    ])
    assert leitor_cnis._page_text_structure_score(rowwise) > leitor_cnis._page_text_structure_score(columnar)
    assert leitor_cnis._prefer_structured_page_text(columnar, rowwise) == rowwise


def test_indicadores_nao_vazam_entre_competencias_na_mesma_linha() -> None:
    raw_text = "\n".join([
        "EXTRATO PREVIDENCIARIO CNIS",
        "CONTRIBUICOES - SEQ. 1",
        "Competência Data Pgto. Contribuição Salário Contribuição Indicadores",
        "01/2020 15/02/2020 56,10 510,00 PREC-MENOR-MIN, IREC-LC123 "
        "02/2020 15/03/2020 59,95 540,00 IREC-LC123",
    ])
    rows = leitor_cnis._parse_remunerations(raw_text, {1})
    by_month = {row.competencia: row for row in rows}
    assert by_month["2020-01"].valor_contribuicao_centavos == 5610
    assert by_month["2020-01"].salario_contribuicao_centavos == 51000
    assert by_month["2020-01"].indicadores == ["PREC-MENOR-MIN", "IREC-LC123"]
    assert by_month["2020-02"].valor_contribuicao_centavos == 5995
    assert by_month["2020-02"].salario_contribuicao_centavos == 54000
    assert by_month["2020-02"].indicadores == ["IREC-LC123"]


def test_vinculo_reconhece_identificador_cnpj_sem_confundir_com_nome_da_empresa() -> None:
    raw_text = "\n".join([
        "RELACOES PREVIDENCIARIAS",
        "1 123.45678.90-1 12.345.678/0001-95 EMPRESA EXEMPLO LTDA "
        "01/01/2020 31/12/2020 EMPREGADO IEAN PEXT",
    ])
    links = leitor_cnis._parse_vinculos(raw_text)
    assert len(links) == 1
    assert links[0].codigo_empregador == "12.345.678/0001-95"
    assert links[0].empregador == "EMPRESA EXEMPLO LTDA"
    assert links[0].tipo_filiado == "EMPREGADO"
    assert links[0].indicadores == ["IEAN", "PEXT"]



def test_indicador_isolado_e_associado_ao_bloco_mensal_pela_coluna() -> None:
    class FakePage:
        def extract_text_lines(self, **_kwargs):
            return [
                {
                    "text": "01/2020 15/02/2020 56,10 510,00 "
                            "02/2020 15/03/2020 59,95 540,00 IREC-LC123",
                    "top": 103.0,
                },
                {"text": "IREC-LC123", "top": 109.0},
            ]

        def extract_words(self, **_kwargs):
            return [
                {"text": "Competência", "x0": 10.0, "top": 50.0},
                {"text": "Indicadores", "x0": 100.0, "top": 50.0},
                {"text": "Competência", "x0": 300.0, "top": 50.0},
                {"text": "Indicadores", "x0": 400.0, "top": 50.0},
                {"text": "01/2020", "x0": 10.0, "top": 103.0},
                {"text": "02/2020", "x0": 300.0, "top": 103.0},
                {"text": "IREC-LC123", "x0": 105.0, "top": 109.0},
                {"text": "IREC-LC123", "x0": 405.0, "top": 103.0},
            ]

    text, warnings, layout = leitor_cnis._extract_pdfplumber_page_text(FakePage())
    assert warnings == []
    assert layout == {
        "competencia_x": [10.0, 300.0],
        "indicadores_x": [100.0, 400.0],
    }
    row = next(line for line in text.splitlines() if "01/2020" in line)
    first, second = row.split("02/2020", 1)
    assert "IREC-LC123" in first
    assert "IREC-LC123" in second


def test_indicador_isolado_sem_cabecalho_nao_e_atribuido_por_acao() -> None:
    class FakePage:
        def extract_text_lines(self, **_kwargs):
            return [
                {"text": "01/2020 15/02/2020 56,10 510,00", "top": 100.0},
                {"text": "PREC-MENOR-MIN", "top": 106.0},
            ]

        def extract_words(self, **_kwargs):
            return [
                {"text": "01/2020", "x0": 10.0, "top": 100.0},
                {"text": "PREC-MENOR-MIN", "x0": 105.0, "top": 106.0},
            ]

    text, warnings, _layout = leitor_cnis._extract_pdfplumber_page_text(FakePage())
    assert warnings == ["PREC-MENOR-MIN"]
    assert "PREC-MENOR-MIN" not in text



def test_extracao_reconhece_tres_grupos_de_competencias_no_mesmo_linha() -> None:
    class FakePage:
        def extract_text_lines(self, **_kwargs):
            return [
                {
                    "text": "Competência Remuneração Indicadores "
                            "Competência Remuneração Indicadores "
                            "Competência Remuneração Indicadores",
                    "top": 50.0,
                },
                {
                    "text": "01/2020 1.500,00 02/2020 1.600,00 03/2020 1.700,00",
                    "top": 103.0,
                },
                {"text": "PREM-EXT", "top": 109.0},
            ]

        def extract_words(self, **_kwargs):
            return [
                {"text": "Competência", "x0": 10.0, "top": 50.0},
                {"text": "Indicadores", "x0": 100.0, "top": 50.0},
                {"text": "Competência", "x0": 300.0, "top": 50.0},
                {"text": "Indicadores", "x0": 400.0, "top": 50.0},
                {"text": "Competência", "x0": 590.0, "top": 50.0},
                {"text": "Indicadores", "x0": 700.0, "top": 50.0},
                {"text": "01/2020", "x0": 10.0, "top": 103.0},
                {"text": "02/2020", "x0": 300.0, "top": 103.0},
                {"text": "03/2020", "x0": 590.0, "top": 103.0},
                {"text": "PREM-EXT", "x0": 705.0, "top": 109.0},
            ]

    text, warnings, layout = leitor_cnis._extract_pdfplumber_page_text(FakePage())
    assert warnings == []
    assert len(layout["competencia_x"]) == 3
    row = next(line for line in text.splitlines() if "01/2020" in line)
    first, rest = row.split("02/2020", 1)
    second, third = rest.split("03/2020", 1)
    assert "PREM-EXT" not in first
    assert "PREM-EXT" not in second
    assert "PREM-EXT" in third



def test_indicador_repetido_em_duas_colunas_e_preservado_duas_vezes() -> None:
    class FakePage:
        def extract_text_lines(self, **_kwargs):
            return [
                {
                    "text": "Competência Data Pgto Contribuição Salário Indicadores "
                            "Competência Data Pgto Contribuição Salário Indicadores",
                    "top": 50.0,
                },
                {
                    "text": "01/2020 15/02/2020 56,10 510,00 "
                            "02/2020 15/03/2020 59,95 540,00",
                    "top": 103.0,
                },
                {"text": "IREC-LC123 IREC-LC123", "top": 109.0},
            ]

        def extract_words(self, **_kwargs):
            return [
                {"text": "Competência", "x0": 10.0, "top": 50.0},
                {"text": "Indicadores", "x0": 100.0, "top": 50.0},
                {"text": "Competência", "x0": 300.0, "top": 50.0},
                {"text": "Indicadores", "x0": 400.0, "top": 50.0},
                {"text": "01/2020", "x0": 10.0, "top": 103.0},
                {"text": "02/2020", "x0": 300.0, "top": 103.0},
                {"text": "IREC-LC123", "x0": 105.0, "top": 109.0},
                {"text": "IREC-LC123", "x0": 405.0, "top": 109.0},
            ]

    text, warnings, _layout = leitor_cnis._extract_pdfplumber_page_text(FakePage())
    assert warnings == []
    row = next(line for line in text.splitlines() if "01/2020" in line)
    first, second = row.split("02/2020", 1)
    assert "IREC-LC123" in first
    assert "IREC-LC123" in second


def test_codigo_quebrado_na_virada_de_linha_e_reconstruido() -> None:
    assert leitor_cnis._extract_indicators(
        "03/2019 10/04/2019 99,80 998,00 IREC-LC123, IREC-\nMEI, IREC-LIM-SM"
    ) == ["IREC-LC123", "IREC-MEI", "IREC-LIM-SM"]


def test_vinculo_reconhece_cei_de_doze_digitos() -> None:
    raw_text = "\n".join([
        "RELACOES PREVIDENCIARIAS",
        "1 123.45678.90-1 123456789012 EMPRESA EXEMPLO "
        "01/01/2020 31/12/2020 EMPREGADO",
    ])
    links = leitor_cnis._parse_vinculos(raw_text)
    assert len(links) == 1
    assert links[0].codigo_empregador == "123456789012"
    assert links[0].empregador == "EMPRESA EXEMPLO"



def test_indicador_geral_do_vinculo_seguinte_nao_vaza_para_ultima_competencia() -> None:
    text = "\n".join([
        "CONTRIBUICOES - SEQ. 1",
        "Competência Data Pgto. Valor da Contribuição Salário de Contribuição Indicadores",
        "01/2020 15/02/2020 56,10 510,00 IREC-LC123",
        "Seq. NIT Origem do Vínculo Tipo Filiado Data Início Data Fim Indicadores",
        "2 123.45678.90-1 RECOLHIMENTO Facultativo 01/02/2020 29/02/2020 IREC-INDPEND",
        "CONTRIBUICOES - SEQ. 2",
        "Competência Data Pgto. Valor da Contribuição Salário de Contribuição Indicadores",
        "02/2020 15/03/2020 56,10 510,00 IREC-LC123",
    ])
    rows = leitor_cnis._parse_remunerations(text, {1, 2})
    by_month = {row.competencia: row for row in rows}
    assert by_month["2020-01"].indicadores == ["IREC-LC123"]
    assert by_month["2020-02"].indicadores == ["IREC-LC123"]
    assert by_month["2020-01"].sequencia_vinculo == 1
    assert by_month["2020-02"].sequencia_vinculo == 2



def test_layout_real_duas_colunas_reassocia_irec_mei_quebrado_e_lim_sm() -> None:
    raw_text = "\n".join([
        "EXTRATO PREVIDENCIARIO CNIS",
        "CONTRIBUICOES - SEQ. 1",
        "Competência Data Pgto. Contribuição Salário Contribuição Indicadores "
        "Competência Data Pgto. Contribuição Salário Contribuição Indicadores",
        "02/2019 20/03/2019 49,90 998,00 IREC-LC123, IREC-MEI "
        "03/2019 10/04/2019 99,80 998,00 IREC-LC123, IREC-",
        "MEI, IREC-LIM-SM",
        "04/2019 14/05/2019 49,90 998,00 IREC-LC123, IREC-MEI",
    ])

    rows = leitor_cnis._parse_remunerations(raw_text, {1})
    by_month = {row.competencia: row for row in rows}

    assert by_month["2019-02"].valor_contribuicao_centavos == 4990
    assert by_month["2019-02"].salario_contribuicao_centavos == 99800
    assert by_month["2019-02"].indicadores == ["IREC-LC123", "IREC-MEI"]

    assert by_month["2019-03"].valor_contribuicao_centavos == 9980
    assert by_month["2019-03"].salario_contribuicao_centavos == 99800
    assert by_month["2019-03"].indicadores == [
        "IREC-LC123", "IREC-MEI", "IREC-LIM-SM"
    ]

    assert by_month["2019-04"].valor_contribuicao_centavos == 4990
    assert by_month["2019-04"].salario_contribuicao_centavos == 99800
    assert by_month["2019-04"].indicadores == ["IREC-LC123", "IREC-MEI"]
