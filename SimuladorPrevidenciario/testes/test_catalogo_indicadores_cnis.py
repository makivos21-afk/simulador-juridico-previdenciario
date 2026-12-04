from __future__ import annotations

from catalogo_indicadores_cnis import (
    CATALOGO_COMPLETO,
    CATALOGO_INDICADORES_CNIS,
    extrair_codigo_e_subindicador,
    localizar_ocorrencia_prec_fbr,
    localizar_ocorrencia_codigo,
    localizar_ocorrencias_codigo,
    listar_ocorrencias_catalogo,
)
from auditoria_cnis import interpretar_indicador_cnis, _indicator_tokens


def test_catalogo_prec_fbr_preserva_ocorrencias_distintas_por_subindicador():
    fbr_items = [
        item for item in CATALOGO_INDICADORES_CNIS
        if item["codigo"] == "PREC-FBR"
    ]
    assert len(fbr_items) == 12
    ids = {item["id"] for item in fbr_items}
    assert len(ids) == 12
    assert {item["classe"] for item in fbr_items} == {"CsPendencia"}
    assert {item["codigo"] for item in fbr_items} == {"PREC-FBR"}
    assert not CATALOGO_COMPLETO


def test_extracao_preserva_subindicador_quando_vem_embutido_no_codigo():
    assert extrair_codigo_e_subindicador(
        "PREC-FBR (FBR-AUT-FACULTCONC)"
    ) == ("PREC-FBR", "FBR-AUT-FACULTCONC")


def test_subindicador_isolado_e_associado_ao_codigo_principal():
    assert extrair_codigo_e_subindicador(
        "FBR-AUT-PENDPROCES"
    ) == ("PREC-FBR", "FBR-AUT-PENDPROCES")


def test_catalogo_nao_substitui_motivo_desconhecido_por_outro():
    assert localizar_ocorrencia_prec_fbr("FBR-AUT-NOVO") is None


def test_interpretacao_distingue_concomitancia_de_pendencia_de_processamento():
    concomitancia = interpretar_indicador_cnis(
        "PREC-FBR (FBR-AUT-FACULTCONC)", "2024-05", "FACULTATIVO"
    )
    processamento = interpretar_indicador_cnis(
        "PREC-FBR (FBR-AUT-PENDPROCES)", "2024-05", "FACULTATIVO"
    )

    assert concomitancia["codigo_oficial"] == "PREC-FBR"
    assert concomitancia["subindicador_oficial"] == "FBR-AUT-FACULTCONC"
    assert "filiação obrigatória" in concomitancia["titulo"].lower()
    assert "data fim" in concomitancia["explicacao"].lower()

    assert processamento["subindicador_oficial"] == "FBR-AUT-PENDPROCES"
    assert "processamento" in processamento["titulo"].lower()
    assert "não consegue obter" in processamento["explicacao"].lower()
    assert concomitancia["ocorrencia_catalogo_id"] != processamento["ocorrencia_catalogo_id"]


def test_prec_fbr_sem_subindicador_continua_com_interpretacao_geral():
    parsed = interpretar_indicador_cnis("PREC-FBR", "2024-05", "FACULTATIVO")
    assert parsed["codigo_oficial"] == "PREC-FBR"
    assert "subindicador_oficial" not in parsed



def test_tokenizacao_mantem_codigo_e_subindicador_na_mesma_ocorrencia():
    raw_tokens = _indicator_tokens({
        "indicador_cnis": "PREC-FBR (FBR-AUT-FACULTCONC)"
    })
    payload_tokens = _indicator_tokens({
        "indicador_cnis": "",
        "observacoes": '{"indicadores":["PREC-FBR","FBR-AUT-FACULTCONC"]}',
    })

    expected = ["PREC-FBR (FBR-AUT-FACULTCONC)"]
    assert raw_tokens == expected
    assert payload_tokens == expected



def test_subindicador_desconhecido_nao_e_associado_por_semelhanca():
    parsed = interpretar_indicador_cnis(
        "PREC-FBR (FBR-AUT-NOVO)", "2024-05", "FACULTATIVO"
    )
    assert parsed["subindicador_oficial"] == "FBR-AUT-NOVO"
    assert parsed["subindicador_catalogado"] is False
    assert parsed["catalogo_ocorrencia_especifica"] is False
    assert "não está reconhecido" in parsed["explicacao"]
    assert "semelhança" in parsed["explicacao"]



def test_catalogo_preserva_as_tres_classes_oficiais_do_anexo_v():
    items = listar_ocorrencias_catalogo()
    classes = {item["classe"] for item in items}
    assert classes == {"CsPendencia", "CsIndicador", "CsAcerto"}
    assert len({item["id"] for item in items}) == len(items)
    assert not CATALOGO_COMPLETO


def test_pendencia_de_remuneracao_fora_do_vinculo_bloqueia_uso_automatico():
    parsed = interpretar_indicador_cnis("PREM-FVIN", "2020-04", "EMPREGADO")
    assert parsed["classe_anexo_v"] == "CsPendencia"
    assert parsed["severidade"] == "PENDENCIA_OFICIAL"
    assert parsed["bloqueia_previa"] is True
    assert parsed["pagina_anexo_v"] == 33
    assert "data final" in parsed["explicacao"].lower()


def test_alerta_de_concomitancia_rural_nao_vira_pendencia_automatica():
    parsed = interpretar_indicador_cnis("ISE-CVU", "2018-01", "SEGURADO ESPECIAL")
    assert parsed["classe_anexo_v"] == "CsIndicador"
    assert parsed["severidade"] == "CONFERIR"
    assert parsed["bloqueia_previa"] is False
    assert "não seja computado automaticamente" in parsed["explicacao"].lower()


def test_alerta_de_mei_identifica_plano_sem_presumir_complementacao():
    parsed = interpretar_indicador_cnis("IREC-MEI", "2023-05", "MEI")
    assert parsed["classe_anexo_v"] == "CsIndicador"
    assert parsed["severidade"] == "CONFERIR"
    assert parsed["bloqueia_previa"] is False
    assert "complementação para 20%" in parsed["explicacao"].lower()


def test_acerto_positivo_de_segurado_especial_nao_garante_periodo_integral():
    parsed = interpretar_indicador_cnis("ASE-DEF", "2010-01", "SEGURADO ESPECIAL")
    assert parsed["classe_anexo_v"] == "CsAcerto"
    assert parsed["severidade"] == "INFORMATIVO"
    assert parsed["bloqueia_previa"] is False
    assert "menor que" in parsed["explicacao"].lower()


def test_acerto_negativo_de_segurado_especial_nao_e_tratado_como_ratificacao():
    parsed = interpretar_indicador_cnis("ASE-IND", "2010-01", "SEGURADO ESPECIAL")
    assert parsed["classe_anexo_v"] == "CsAcerto"
    assert parsed["severidade"] == "REVISAO_OBRIGATORIA"
    assert parsed["bloqueia_previa"] is False
    assert "não ratificado" in parsed["explicacao"].lower()


def test_acerto_parcial_de_vinculo_exige_conferencia_do_intervalo():
    parsed = interpretar_indicador_cnis("AEXT-VP", "2002-01", "EMPREGADO")
    assert parsed["classe_anexo_v"] == "CsAcerto"
    assert parsed["severidade"] == "CONFERIR"
    assert parsed["bloqueia_previa"] is False
    assert "parcialmente" in parsed["explicacao"].lower()


def test_acerto_negado_de_vinculo_extemporaneo_nao_e_liberado():
    parsed = interpretar_indicador_cnis("AEXT-IND", "2002-01", "EMPREGADO")
    assert parsed["classe_anexo_v"] == "CsAcerto"
    assert parsed["severidade"] == "REVISAO_OBRIGATORIA"
    assert parsed["bloqueia_previa"] is True
    assert "indeferimento" in parsed["explicacao"].lower()


def test_codigo_com_varias_ocorrencias_nao_e_resolvido_por_aproximacao():
    matches = localizar_ocorrencias_codigo("PREC-FBR")
    assert len(matches) == 12
    assert localizar_ocorrencia_codigo("PREC-FBR") is None
    parsed = interpretar_indicador_cnis("PREC-FBR", "2024-05", "FACULTATIVO")
    assert parsed["catalogo_contexto_ambiguo"] is True
    assert parsed["severidade"] == "REVISAO_OBRIGATORIA"
    assert parsed["bloqueia_previa"] is True
    assert "fora da prévia automática" in parsed["explicacao"].lower()


def test_subindicador_fbr_conhecido_resolve_a_ocorrencia_especifica():
    parsed = interpretar_indicador_cnis(
        "PREC-FBR (FBR-AUT-FACULTCONC)", "2024-05", "FACULTATIVO"
    )
    assert parsed["catalogo_contexto_ambiguo"] is False
    assert parsed["classe_anexo_v"] == "CsPendencia"
    assert parsed["pagina_anexo_v"] == 8
    assert parsed["subindicador_catalogado"] is True


def test_subindicador_fbr_desconhecido_nao_e_marcado_como_ocorrencia_ambigua():
    parsed = interpretar_indicador_cnis(
        "PREC-FBR (FBR-AUT-NOVO)", "2024-05", "FACULTATIVO"
    )
    assert parsed["catalogo_contexto_ambiguo"] is False
    assert parsed["subindicador_catalogado"] is False
    assert parsed["severidade"] == "REVISAO_OBRIGATORIA"
    assert parsed["bloqueia_previa"] is True
    assert "não está reconhecido" in parsed["explicacao"].lower()



def test_catalogo_expandido_preserva_as_tres_classes_e_ids_unicos():
    items = listar_ocorrencias_catalogo()
    assert len(items) == 130
    assert {item["classe"] for item in items} == {
        "CsPendencia", "CsIndicador", "CsAcerto"
    }
    assert len({item["id"] for item in items}) == len(items)
    assert sum(item["classe"] == "CsPendencia" for item in items) == 81
    assert sum(item["classe"] == "CsIndicador" for item in items) == 20
    assert sum(item["classe"] == "CsAcerto" for item in items) == 29


def test_todas_as_ocorrencias_tem_fonte_versao_pagina_e_efeito():
    required = {
        "id", "classe", "grupo", "codigo", "titulo",
        "descricao_oficial", "esclarecimentos", "pagina_anexo_v",
        "severidade_padrao", "bloqueia_previa", "efeito_preliminar",
        "versao_normativa", "data_versao_anexo", "fonte_url",
    }
    for item in listar_ocorrencias_catalogo():
        assert required.issubset(item)
        assert item["pagina_anexo_v"] > 0
        assert item["fonte_url"].startswith("https://")
        assert item["data_versao_anexo"] == "2025-11-26"


def test_alerta_de_agrupamento_ec103_expoe_resultado_sem_bloquear_por_sigla():
    parsed = interpretar_indicador_cnis("IAGRUP-SM-EC103", "2022-04")
    assert parsed["classe_anexo_v"] == "CsIndicador"
    assert parsed["bloqueia_previa"] is False
    assert parsed["pagina_anexo_v"] == 57
    assert parsed["efeito_preliminar"] == "ALERTA DE AGRUPAMENTO CONCLUÍDO"


def test_irec_lc123_nao_presume_complementacao_realizada():
    parsed = interpretar_indicador_cnis("IREC-LC123", "2020-02", "FACULTATIVO")
    assert parsed["classe_anexo_v"] == "CsIndicador"
    assert parsed["bloqueia_previa"] is False
    assert "plano simplificado" in parsed["descricao_oficial_indicador"].lower()
    assert "COMPLEMENTAÇÃO" in parsed["efeito_preliminar"]


def test_codigo_unico_localiza_ocorrencia_de_acerto_com_contexto():
    matches = localizar_ocorrencias_codigo("AVRC-DEF")
    assert len(matches) == 1
    parsed = interpretar_indicador_cnis("AVRC-DEF", "2022-01")
    assert parsed["classe_anexo_v"] == "CsAcerto"
    assert parsed["bloqueia_previa"] is False
    assert parsed["pagina_anexo_v"] == 87



def test_ratificacao_rural_negativa_nao_e_contada_como_segurado_especial():
    parsed = interpretar_indicador_cnis("ASE-RNEG", "2004-02", "SEGURADO ESPECIAL")
    assert parsed["classe_anexo_v"] == "CsAcerto"
    assert parsed["severidade"] == "REVISAO_OBRIGATORIA"
    assert parsed["bloqueia_previa"] is False
    assert parsed["pagina_anexo_v"] == 86
    assert "não contar esse intervalo" in parsed["explicacao"].lower()


def test_ratificacao_rural_positiva_exige_conferencia_do_intervalo():
    parsed = interpretar_indicador_cnis("ASE-RPOS", "2004-02", "SEGURADO ESPECIAL")
    assert parsed["classe_anexo_v"] == "CsAcerto"
    assert parsed["severidade"] == "INFORMATIVO"
    assert parsed["bloqueia_previa"] is False
    assert parsed["pagina_anexo_v"] == 86
    assert "conferir as datas" in parsed["explicacao"].lower()


def test_ase_indr_registra_inclusao_recursal_parcial_e_nao_indefere_definitivamente():
    parsed = interpretar_indicador_cnis("ASE-INDR", "2004-02", "SEGURADO ESPECIAL")
    assert parsed["classe_anexo_v"] == "CsAcerto"
    assert parsed["severidade"] == "CONFERIR"
    assert parsed["bloqueia_previa"] is False
    assert parsed["pagina_anexo_v"] == 85
    assert "incluído no CNIS" in parsed["explicacao"]
    assert "reconhecimento pode ser parcial" in parsed["explicacao"]



def test_psc_menor_minimo_bloqueia_previa_e_e_distinto_do_prem_bloq():
    parsed = interpretar_indicador_cnis("PSC-MEN-SM-EC103", "2023-04")
    assert parsed["classe_anexo_v"] == "CsPendencia"
    assert parsed["severidade"] == "PENDENCIA_OFICIAL"
    assert parsed["bloqueia_previa"] is True
    assert parsed["bloqueia_ajustes_ec103"] is True
    assert parsed["pagina_anexo_v"] == 2
    assert "abaixo do salário mínimo" in parsed["explicacao"].lower()


def test_prem_bloq_ec103_bloqueia_operacao_mas_nao_prova_salario_abaixo_minimo():
    parsed = interpretar_indicador_cnis("PREM-BLOQ-EC103", "2023-04")
    assert parsed["classe_anexo_v"] == "CsPendencia"
    assert parsed["severidade"] == "CONFERIR"
    assert parsed["bloqueia_previa"] is False
    assert parsed["bloqueia_ajustes_ec103"] is True
    assert "não é sinônimo" in parsed["explicacao"].lower()


def test_pendencias_de_movimentacao_ec103_nao_sao_tratadas_como_salario_invalido():
    for code in ("PDESFAZ-AJ-EC103", "PMOV-INCONSIST"):
        parsed = interpretar_indicador_cnis(code, "2023-04")
        assert parsed["classe_anexo_v"] == "CsPendencia"
        assert parsed["severidade"] == "CONFERIR"
        assert parsed["bloqueia_previa"] is False
        assert parsed["bloqueia_ajustes_ec103"] is True
        assert parsed["pagina_anexo_v"] == 1


def test_codigos_de_contribuicao_1821_e_fbr_antigo_preservam_contexto():
    mandate_matches = localizar_ocorrencias_codigo("PREC-COD1821")
    mandate = interpretar_indicador_cnis("PREC-COD1821", "2001-05")
    low_income = interpretar_indicador_cnis("PREC-FBR-ANT", "2010-08")
    assert len(mandate_matches) == 2
    assert {item["grupo"] for item in mandate_matches} == {
        "CONTRIBUIÇÕES", "VÍNCULOS E REMUNERAÇÕES"
    }
    assert {item["pagina_anexo_v"] for item in mandate_matches} == {3, 28}
    assert localizar_ocorrencia_codigo("PREC-COD1821") is None
    assert mandate["catalogo_contexto_ambiguo"] is True
    assert len(mandate["ocorrencias_catalogo"]) == 2
    assert mandate["severidade"] == "REVISAO_OBRIGATORIA"
    assert mandate["bloqueia_previa"] is True
    assert "fora da prévia automática" in mandate["explicacao"].lower()
    assert low_income["classe_anexo_v"] == "CsPendencia"
    assert low_income["pagina_anexo_v"] == 11
    assert low_income["bloqueia_previa"] is True


def test_pext_e_prpps_sao_pendencias_distintas_com_grupos_e_paginas():
    late = interpretar_indicador_cnis("PEXT")
    regime = interpretar_indicador_cnis("PRPPS")
    assert late["classe_anexo_v"] == "CsPendencia"
    assert late["pagina_anexo_v"] == 27
    assert late["bloqueia_previa"] is True
    assert regime["classe_anexo_v"] == "CsPendencia"
    assert regime["codigo_oficial"] == "PRPPS"
    assert regime["pagina_anexo_v"] == 41
    assert regime["bloqueia_previa"] is True


def test_atividade_especial_iean_e_parcela_coletiva_irem_acd_sao_alertas():
    special = interpretar_indicador_cnis("IEAN", "2020-01", "EMPREGADO")
    collective = interpretar_indicador_cnis("IREM-ACD", "2020-01", "EMPREGADO")
    assert special["classe_anexo_v"] == "CsIndicador"
    assert special["bloqueia_previa"] is False
    assert "não reconhece automaticamente a atividade especial" in special["explicacao"].lower()
    assert special["pagina_anexo_v"] == 109
    assert collective["classe_anexo_v"] == "CsIndicador"
    assert collective["severidade"] == "INFORMATIVO"
    assert collective["bloqueia_previa"] is False
    assert collective["pagina_anexo_v"] == 109


def test_prem_empr_tem_duas_ocorrencias_e_nao_adivinha_qual_data_empresa_diverge():
    matches = localizar_ocorrencias_codigo("PREM-EMPR")
    parsed = interpretar_indicador_cnis("PREM-EMPR", "2008-03", "EMPREGADO")
    assert len(matches) == 2
    assert {item["pagina_anexo_v"] for item in matches} == {29}
    assert {item["descricao_oficial"] for item in matches} == {
        "Remunerações após a data de encerramento da atividade do empregador",
        "Remunerações antes da data de início de atividade do empregador",
    }
    assert localizar_ocorrencia_codigo("PREM-EMPR") is None
    assert parsed["catalogo_contexto_ambiguo"] is True
    assert len(parsed["ocorrencias_catalogo"]) == 2
    assert parsed["severidade"] == "REVISAO_OBRIGATORIA"
    assert parsed["bloqueia_previa"] is True



def test_prec_cse_exige_ratificacao_de_atividade_de_segurado_especial():
    parsed = interpretar_indicador_cnis("PREC-CSE", "2017-06", "SEGURADO ESPECIAL")
    assert parsed["classe_anexo_v"] == "CsPendencia"
    assert parsed["severidade"] == "PENDENCIA_OFICIAL"
    assert parsed["bloqueia_previa"] is True
    assert parsed["pagina_anexo_v"] == 3
    assert "ratificada" in parsed["explicacao"].lower()


def test_prec_cdconc_sinaliza_concomitancia_sem_soma_automatica():
    parsed = interpretar_indicador_cnis("PREC-CDCONC", "2015-06", "CONTRIBUINTE INDIVIDUAL")
    assert parsed["classe_anexo_v"] == "CsPendencia"
    assert parsed["severidade"] == "CONFERIR"
    assert parsed["bloqueia_previa"] is False
    assert parsed["pagina_anexo_v"] == 3
    assert "concomitantes" in parsed["explicacao"].lower()


def test_prec_cod1821_fora_vigencia_fica_separado_do_codigo_regular():
    parsed = interpretar_indicador_cnis("PREC-COD1821_FORA_VIG", "2005-01")
    assert parsed["classe_anexo_v"] == "CsPendencia"
    assert parsed["severidade"] == "PENDENCIA_OFICIAL"
    assert parsed["pagina_anexo_v"] == 28
    assert parsed["bloqueia_previa"] is True



def test_tokenizador_preserva_codigo_oficial_prec_cod1821_fora_vig():
    parsed = _indicator_tokens({
        "indicador_cnis": "PREC-COD1821_FORA_VIG"
    })
    assert parsed == ["PREC-COD1821_FORA_VIG"]
    metadata = interpretar_indicador_cnis(parsed[0], "2005-01")
    assert metadata["codigo_oficial"] == "PREC-COD1821_FORA_VIG"
    assert metadata["pagina_anexo_v"] == 28
    assert metadata["bloqueia_previa"] is True



def test_ocorrencias_unicas_herdam_gravidade_da_classe_catalogada():
    for code in ("PREM-FVIN", "ASE-DEF", "AEXT-IND", "AVRC-DEF", "IREC-MEI"):
        parsed = interpretar_indicador_cnis(code, "2022-01")
        occurrence = localizar_ocorrencia_codigo(code)
        assert occurrence is not None
        assert parsed["severidade"] == occurrence["severidade_padrao"]
        assert parsed["bloqueia_previa"] is occurrence["bloqueia_previa"]


def test_novas_pendencias_de_contribuicao_preservam_regras_temporais_e_obito():
    facultativo = interpretar_indicador_cnis("PREC-FACULTCONC", "2024-05", "FACULTATIVO")
    minimo = interpretar_indicador_cnis("PREC-MENOR-MIN", "2014-05", "EMPREGADO DOMÉSTICO")
    obito = interpretar_indicador_cnis("PREC-OBITO", "2024-05", "CONTRIBUINTE INDIVIDUAL")
    assert facultativo["pagina_anexo_v"] == 4
    assert facultativo["bloqueia_previa"] is False
    assert minimo["pagina_anexo_v"] == 12
    assert minimo["severidade"] == "CONFERIR"
    assert "09/2015" in minimo["explicacao"]
    assert obito["pagina_anexo_v"] == 14
    assert obito["bloqueia_previa"] is True


def test_pdiv_pres_empr_e_prpse_tem_efeitos_distintos_de_prpps():
    divergencia = interpretar_indicador_cnis("PDIV-DADOS-GFIP", "2008-01", "EMPREGADO")
    rescisao = interpretar_indicador_cnis("PRES-EMPR", "1980-01", "EMPREGADO")
    exterior = interpretar_indicador_cnis("PRPSE", "2010-01", "EMPREGADO")
    rpps = interpretar_indicador_cnis("PRPPS", "2010-01", "SERVIDOR PÚBLICO")
    assert divergencia["pagina_anexo_v"] == 25 and divergencia["bloqueia_previa"] is True
    assert rescisao["catalogo_contexto_ambiguo"] is True
    assert {item["pagina_anexo_v"] for item in rescisao["ocorrencias_catalogo"]} == {39, 40}
    assert rescisao["severidade"] == "REVISAO_OBRIGATORIA"
    assert rescisao["bloqueia_previa"] is True
    assert exterior["pagina_anexo_v"] == 42 and exterior["bloqueia_previa"] is True
    assert rpps["pagina_anexo_v"] == 41
    assert rpps["codigo_oficial"] != exterior["codigo_oficial"]


def test_pendencias_de_admissao_trabalhista_ficam_separadas():
    dupla = interpretar_indicador_cnis("PVIN-ADMISSAO-DESLIG-PROC-TRAB", "2024-01", "EMPREGADO")
    admissao = interpretar_indicador_cnis("PVIN-ADMISSAO-PROC-TRAB", "2024-01", "EMPREGADO")
    assert dupla["pagina_anexo_v"] == 43 and dupla["bloqueia_previa"] is True
    assert admissao["pagina_anexo_v"] == 44 and admissao["bloqueia_previa"] is True


def test_pendencias_de_obito_e_agrupamento_nao_sao_confundidas():
    admissao = interpretar_indicador_cnis("PVIN-ADM-OBITO", "2024-01", "EMPREGADO")
    desligamento = interpretar_indicador_cnis("PVIN-DESLIG-OBITO", "2024-01", "EMPREGADO")
    agrupamento = interpretar_indicador_cnis("PVIN-AGRUP-INC", "2024-01", "EMPREGADO")
    assert admissao["pagina_anexo_v"] == 45
    assert desligamento["pagina_anexo_v"] == 48
    assert agrupamento["pagina_anexo_v"] == 45
    assert all(x["bloqueia_previa"] for x in (admissao, desligamento, agrupamento))


def test_pendencias_de_caged_e_desligamento_judicial_exigem_prova():
    caged = interpretar_indicador_cnis("PVIN-CAGED", "2000-01", "EMPREGADO")
    desligamento = interpretar_indicador_cnis("PVIN-DESLIG-JUSTICA-TRAB", "2020-01", "EMPREGADO")
    assert caged["pagina_anexo_v"] == 46 and caged["bloqueia_previa"] is True
    assert desligamento["pagina_anexo_v"] == 47 and desligamento["bloqueia_previa"] is True
    assert "última remuneração" in desligamento["explicacao"].lower()


def test_pendencias_trabalhistas_irregularidade_e_mandato_exigem_revisao():
    proc = interpretar_indicador_cnis("PVIN-DESLIG-PROC-TRAB", "2024-01", "EMPREGADO")
    irregular = interpretar_indicador_cnis("PVIN-IRREG", "2024-01", "EMPREGADO")
    mandato = interpretar_indicador_cnis("PVIN-MAND-ELETIVO-TOTAL", "2000-01", "EMPREGADO")
    reconhecimento = interpretar_indicador_cnis("PVIN-REC-PROC-TRAB", "2024-01", "EMPREGADO")
    assert proc["pagina_anexo_v"] == 49
    assert irregular["pagina_anexo_v"] == 50
    assert mandato["pagina_anexo_v"] == 50
    assert reconhecimento["pagina_anexo_v"] == 53
    assert all(x["bloqueia_previa"] for x in (proc, irregular, mandato, reconhecimento))


def test_reintegracao_e_trabalho_intermitente_sao_codigos_distintos():
    anistia = interpretar_indicador_cnis("PREM-FORA-REINTEG-ANISTIA", "2024-01", "EMPREGADO")
    outros = interpretar_indicador_cnis("PREM-FORA-REINTEG-OUTROSTIPOS", "2024-01", "EMPREGADO")
    judicial = interpretar_indicador_cnis("PREM-FORA-REINTEG-PROC-TRAB", "2024-01", "EMPREGADO")
    fora_atividade = interpretar_indicador_cnis("PREM-FORA-ATIV-INTERM", "2024-01", "EMPREGADO")
    vinculo_intermitente = interpretar_indicador_cnis("PVIN-TRAB-INTERM", "2024-01", "EMPREGADO")
    assert anistia["pagina_anexo_v"] == 31 and outros["pagina_anexo_v"] == 31
    assert judicial["pagina_anexo_v"] == 32
    assert fora_atividade["pagina_anexo_v"] == 30
    assert vinculo_intermitente["pagina_anexo_v"] == 55
    assert all(x["bloqueia_previa"] for x in (anistia, outros, judicial, fora_atividade, vinculo_intermitente))
    assert localizar_ocorrencia_codigo("PREM-FORA-CONVOC") is None


def test_pendencias_de_responsabilidade_substituicao_e_unicidade():
    indireto = interpretar_indicador_cnis("PVIN-RESP-INDIRETO-PROC-TRAB", "2024-01", "EMPREGADO")
    substituto = interpretar_indicador_cnis("PVIN-SUBSTIT-INC", "2024-01", "EMPREGADO")
    unicidade = interpretar_indicador_cnis("PVIN-UNIC-CONTR-PROC-TRAB", "2024-01", "EMPREGADO")
    tsve = interpretar_indicador_cnis("PVIN-UNIC-CONTR-TSVE-PROC-TRAB", "2024-01", "CONTRIBUINTE INDIVIDUAL")
    assert indireto["pagina_anexo_v"] == 54 and substituto["pagina_anexo_v"] == 54
    assert unicidade["pagina_anexo_v"] == 56 and tsve["pagina_anexo_v"] == 56
    assert all(x["bloqueia_previa"] for x in (indireto, substituto, unicidade, tsve))


def test_codigos_substituidos_ou_retrospectivos_nao_sao_catalogados_como_atuais():
    assert localizar_ocorrencia_codigo("PSUC-DIVERG-DT-ADM") is None
    assert localizar_ocorrencia_codigo("PVIN-OBITO") is None
    assert localizar_ocorrencia_codigo("PVIN-ME") is None
    assert localizar_ocorrencia_codigo("PREM-FORA-CONVOC") is None


def test_prec_lc150_dom_e_prec_pmig_dom_sao_pendencias_diferentes():
    gps = interpretar_indicador_cnis("PREC-LC150-DOM", "2016-01", "EMPREGADO DOMÉSTICO")
    sem_vinculo = interpretar_indicador_cnis("PREC-PMIG-DOM", "2010-01", "EMPREGADO DOMÉSTICO")
    assert gps["pagina_anexo_v"] == 11
    assert gps["bloqueia_previa"] is True
    assert "gps" in gps["descricao_oficial_indicador"].lower()
    assert sem_vinculo["pagina_anexo_v"] == 14
    assert sem_vinculo["bloqueia_previa"] is True
    assert "vínculo" in sem_vinculo["descricao_oficial_indicador"].lower()
    assert gps["codigo_oficial"] != sem_vinculo["codigo_oficial"]


def test_padm_empr_e_pcei_eqp_inv_tem_efeitos_distintos():
    admissao = interpretar_indicador_cnis("PADM-EMPR", "1975-01", "EMPREGADO")
    cei = interpretar_indicador_cnis("PCEI-EQP-INV", "1975-01", "EMPREGADO")
    assert admissao["pagina_anexo_v"] == 23
    assert admissao["bloqueia_previa"] is False
    assert admissao["severidade"] == "CONFERIR"
    assert cei["pagina_anexo_v"] == 24
    assert cei["bloqueia_previa"] is True
    assert cei["severidade"] == "REVISAO_OBRIGATORIA"


def test_pres_empr_com_duas_ocorrencias_nao_e_resolvido_sem_contexto():
    matches = localizar_ocorrencias_codigo("PRES-EMPR")
    assert len(matches) == 2
    assert {item["pagina_anexo_v"] for item in matches} == {39, 40}
    assert localizar_ocorrencia_codigo("PRES-EMPR") is None
    parsed = interpretar_indicador_cnis("PRES-EMPR", "1980-01", "EMPREGADO")
    assert parsed["catalogo_contexto_ambiguo"] is True
    assert parsed["severidade"] == "REVISAO_OBRIGATORIA"
    assert parsed["bloqueia_previa"] is True


def test_remuneracoes_tsve_tem_janelas_temporais_distintas():
    quarentena = interpretar_indicador_cnis("PREM-TSVE-PER-QUARENTENA", "2025-01", "CONTRIBUINTE INDIVIDUAL")
    judicial_per = interpretar_indicador_cnis("PREM-TSVE-PER-TERM-JUD", "2025-01", "CONTRIBUINTE INDIVIDUAL")
    quarentena_pos = interpretar_indicador_cnis("PREM-TSVE-POS-QUARENTENA", "2025-01", "CONTRIBUINTE INDIVIDUAL")
    judicial_pos = interpretar_indicador_cnis("PREM-TSVE-POS-TERM-JUD", "2025-01", "CONTRIBUINTE INDIVIDUAL")
    assert quarentena["pagina_anexo_v"] == 16
    assert judicial_per["pagina_anexo_v"] == 16
    assert quarentena_pos["pagina_anexo_v"] == 17
    assert judicial_pos["pagina_anexo_v"] == 17
    assert all(x["bloqueia_previa"] for x in (quarentena, judicial_per, quarentena_pos, judicial_pos))
    assert "não serão computadas" in quarentena_pos["explicacao"].lower()


def test_tsve_de_reclamatoria_exige_prova_e_nao_cria_vinculo_automatico():
    parsed = interpretar_indicador_cnis("PREM-TSVE-PROC-TRAB", "2024-01", "CONTRIBUINTE INDIVIDUAL")
    assert parsed["pagina_anexo_v"] == 18
    assert parsed["classe_anexo_v"] == "CsPendencia"
    assert parsed["bloqueia_previa"] is True
    assert "trabalhador sem vínculo" in parsed["descricao_oficial_indicador"].lower()
    assert "não transformar automaticamente a remuneração em vínculo de emprego" in parsed["explicacao"].lower()


def test_idade_minima_e_remuneracao_antes_do_nascimento_bloqueiam_uso():
    idade = interpretar_indicador_cnis("PDT-NASC-FIL-INV", "1980-01", "EMPREGADO")
    aprendiz = interpretar_indicador_cnis("PDT-NASC-FIL-MENOR-INV", "1980-01", "EMPREGADO")
    nascimento = interpretar_indicador_cnis("PREM-NASC", "1980-01", "EMPREGADO")
    assert idade["pagina_anexo_v"] == 18
    assert aprendiz["pagina_anexo_v"] == 19
    assert nascimento["pagina_anexo_v"] == 19
    assert all(x["bloqueia_previa"] for x in (idade, aprendiz, nascimento))


def test_nit_sem_titularidade_unica_nao_associa_contribuicoes_automaticamente():
    crit = interpretar_indicador_cnis("PNIT-CRIT", "2000-01")
    ind = interpretar_indicador_cnis("PNIT-IND", "2000-01")
    inexistente = interpretar_indicador_cnis("PNIT-SC", "2000-01")
    sobreposto = interpretar_indicador_cnis("PNIT-SUP", "2000-01")
    of094 = interpretar_indicador_cnis("PNIT-O094", "2000-01")
    assert crit["pagina_anexo_v"] == 20
    assert ind["pagina_anexo_v"] == 20
    assert inexistente["pagina_anexo_v"] == 21
    assert sobreposto["pagina_anexo_v"] == 21
    assert of094["pagina_anexo_v"] == 21
    assert all(x["bloqueia_previa"] for x in (crit, ind, inexistente, sobreposto, of094))


def test_periodos_rurais_pse_positivos_negativos_e_pendentes_nao_sao_contados_automaticamente():
    negative = interpretar_indicador_cnis("PSE-NEG", "2000-01", "SEGURADO ESPECIAL")
    pending = interpretar_indicador_cnis("PSE-PEN", "2000-01", "SEGURADO ESPECIAL")
    positive = interpretar_indicador_cnis("PSE-POS", "2000-01", "SEGURADO ESPECIAL")
    assert negative["pagina_anexo_v"] == 21
    assert pending["pagina_anexo_v"] == 22
    assert positive["pagina_anexo_v"] == 22
    assert all(x["bloqueia_previa"] for x in (negative, pending, positive))
    assert "continua pendente" in positive["explicacao"].lower()


def test_ndet_nao_transformar_dia_estimado_em_data_exata_automaticamente():
    parsed = interpretar_indicador_cnis("NDET", "1984-07", "EMPREGADO")
    assert parsed["pagina_anexo_v"] == 22
    assert parsed["bloqueia_previa"] is True
    assert "último dia do mês" in parsed["explicacao"].lower()
