"""Catálogo normativo previdenciário com vigência, versão e homologação.

As regras iniciais são referências estruturadas, não fórmulas autorizadas para
cálculo. Nenhuma regra entra no motor sem homologação documental e ativação
explícita.
"""
from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from typing import Any

from database import Database


NORMS = [
    {
        "codigo": "PLANALTO_EC103_2019", "tipo": "EC", "numero": "103", "ano": 2019,
        "titulo": "Emenda Constitucional nº 103, de 12 de novembro de 2019",
        "orgao": "Presidência da República",
        "url": "https://www.planalto.gov.br/ccivil_03/constituicao/emendas/emc/emc103.htm",
        "publicacao": "2019-11-13", "vigencia": "2019-11-13",
        "versao": "texto_original_com_vigencia_2019-11-13",
        "status": "NORMA_CONSTITUCIONAL_COM_REGRAS_DE_TRANSICAO",
        "obs": "Norma constitucional de reforma da Previdência; verificar emendas, decisões judiciais e legislação regulamentadora aplicável a cada DER.",
    },
    {
        "codigo": "PLANALTO_LEI_8213_1991", "tipo": "LEI", "numero": "8213", "ano": 1991,
        "titulo": "Lei nº 8.213, de 24 de julho de 1991 — texto compilado",
        "orgao": "Presidência da República",
        "url": "https://www.planalto.gov.br/ccivil_03/leis/l8213cons.htm",
        "publicacao": "1991-07-25", "vigencia": "1991-07-25",
        "versao": "texto_compilado_consultado_2026-12-01",
        "status": "TEXTO_COMPILADO_COM_ALTERACOES",
        "obs": "Texto compilado consultado em 01/12/2026; contém referências a alterações legislativas de 2026. Não substitui a conferência de cada alteração e vigência.",
    },
    {
        "codigo": "PLANALTO_LC142_2013", "tipo": "LC", "numero": "142", "ano": 2013,
        "titulo": "Lei Complementar nº 142, de 8 de maio de 2013",
        "orgao": "Presidência da República",
        "url": "https://www.planalto.gov.br/ccivil_03/leis/lcp/lcp142.htm",
        "publicacao": "2013-05-09", "vigencia": "2013-05-09",
        "versao": "texto_compilado_consultado_2026-12-01",
        "status": "NORMA_COMPLEMENTAR",
        "obs": "Regulamenta aposentadoria da pessoa com deficiência no RGPS; avaliação médica e funcional depende de procedimento próprio.",
    },
    {
        "codigo": "PLANALTO_LEI_15371_2026", "tipo": "LEI", "numero": "15371", "ano": 2026,
        "titulo": "Lei nº 15.371, de 31 de março de 2026 — licença-paternidade e salário-paternidade",
        "orgao": "Presidência da República",
        "url": "https://www.planalto.gov.br/ccivil_03/_ato2023-2026/2026/lei/l15371.htm",
        "publicacao": "2026-04-01", "vigencia": "2027-01-01",
        "versao": "publicada_2026-04-01_vigencia_2027-01-01",
        "status": "PUBLICADA_COM_VIGENCIA_FUTURA_EM_2027-01-01",
        "obs": "Altera as Leis 8.212 e 8.213 e institui salário-paternidade; vigência geral a partir de 01/01/2027, nos termos do art. 14.",
    },
    {
        "codigo": "PLANALTO_DEC3048_1999", "tipo": "DECRETO", "numero": "3048", "ano": 1999,
        "titulo": "Decreto nº 3.048, de 6 de maio de 1999 — texto compilado",
        "orgao": "Presidência da República",
        "url": "https://www.planalto.gov.br/ccivil_03/decreto/d3048compilado.htm",
        "publicacao": "1999-05-07", "vigencia": "1999-05-07",
        "versao": "texto_compilado_consultado_2026-12-01",
        "status": "REGULAMENTO_COM_ALTERACOES",
        "obs": "Regulamento da Previdência Social; conferir redação vigente na data dos fatos e na DER.",
    },
]

RULES = [
    {
        "codigo": "RGPS_TRANSICAO_PONTOS_ART15", "norma": "PLANALTO_EC103_2019",
        "nome": "Transição por pontos — RGPS", "modalidade": "APOSENTADORIA_PROGRAMADA",
        "dispositivo": "EC 103/2019, art. 15, caput e §§ 1º a 4º",
        "descricao": "Regra de transição para segurado filiado ao RGPS até a entrada em vigor da EC 103/2019; exige tempo mínimo e pontuação anual.",
        "params": {"tempo_minimo_anos": {"F": 30, "M": 35}, "carencia_meses": 180,
                   "pontos_2019": {"F": 86, "M": 96}, "acrescimo_anual": 1,
                   "limite_pontos": {"F": 100, "M": 105}},
    },
    {
        "codigo": "RGPS_TRANSICAO_IDADE_PROGRESSIVA_ART16", "norma": "PLANALTO_EC103_2019",
        "nome": "Transição por idade mínima progressiva — RGPS", "modalidade": "APOSENTADORIA_PROGRAMADA",
        "dispositivo": "EC 103/2019, art. 16, caput e §§ 1º a 3º",
        "descricao": "Regra de transição para segurado filiado até a entrada em vigor da EC 103/2019; combina tempo mínimo com idade progressiva.",
        "params": {"tempo_minimo_anos": {"F": 30, "M": 35}, "carencia_meses": 180,
                   "idade_2019": {"F": 56, "M": 61}, "incremento_anual_anos": 0.5,
                   "idade_final": {"F": 62, "M": 65}},
    },
    {
        "codigo": "RGPS_TRANSICAO_PEDAGIO50_ART17", "norma": "PLANALTO_EC103_2019",
        "nome": "Transição com pedágio de 50% — RGPS", "modalidade": "APOSENTADORIA_PROGRAMADA",
        "dispositivo": "EC 103/2019, art. 17 e parágrafo único",
        "descricao": "Regra restrita a quem, na data de entrada em vigor da EC 103/2019, contava com mais de 28 anos de contribuição (mulher) ou 33 anos (homem).",
        "params": {"tempo_minimo_anos": {"F": 30, "M": 35}, "tempo_minimo_pre_reforma_maior_que": {"F": 28, "M": 33},
                   "pedagio_percentual": 50, "carencia_meses": 180, "calculo": "MEDIA_LEGAL_E_FATOR_PREVIDENCIARIO"},
    },
    {
        "codigo": "RGPS_TRANSICAO_PEDAGIO100_ART20", "norma": "PLANALTO_EC103_2019",
        "nome": "Transição com pedágio de 100% — RGPS", "modalidade": "APOSENTADORIA_PROGRAMADA",
        "dispositivo": "EC 103/2019, art. 20, caput, incisos I, II e IV",
        "descricao": "Regra de transição com idade mínima, tempo mínimo e período adicional equivalente ao tempo faltante na entrada em vigor da EC 103/2019.",
        "params": {"idade_minima": {"F": 57, "M": 60}, "tempo_minimo_anos": {"F": 30, "M": 35},
                   "pedagio_percentual": 100, "carencia_meses": 180},
    },
    {
        "codigo": "RGPS_APOSENTADORIA_PCD_LC142_ART3", "norma": "PLANALTO_LC142_2013",
        "nome": "Aposentadoria da pessoa com deficiência — RGPS", "modalidade": "PCD",
        "dispositivo": "LC 142/2013, arts. 2º a 9º",
        "descricao": "Modalidades por tempo conforme grau de deficiência e por idade; exige comprovação e avaliação médica e funcional nos termos legais.",
        "params": {"tempo_anos": {"grave": {"F": 20, "M": 25}, "moderada": {"F": 24, "M": 29}, "leve": {"F": 28, "M": 33}},
                   "idade": {"F": 55, "M": 60}, "carencia_meses": 180,
                   "tempo_minimo_na_condicao_pcd": True,
                   "regra_idade_exige_deficiencia_no_mesmo_periodo": True,
                   "avaliacao": "MEDICA_E_FUNCIONAL",
                   "calculo": {"tempo": "100% do salario de beneficio", "idade": "70% + 1% por grupo de 12 contribuicoes", "fator": "aplicavel somente se mais vantajoso"}}
    },

    {
        "codigo": "RGPS_PROFESSOR_TRANSICAO_PONTOS_ART15_PAR3", "norma": "PLANALTO_EC103_2019",
        "nome": "Transição de professor por pontos — RGPS", "modalidade": "PROFESSOR",
        "dispositivo": "EC 103/2019, art. 15, § 3º",
        "descricao": "Regra diferenciada para professor com tempo exclusivamente em funções de magistério na educação infantil e nos ensinos fundamental e médio, observados os requisitos constitucionais.",
        "params": {"tempo_minimo_anos": {"F": 25, "M": 30}, "pontos_2019": {"F": 81, "M": 91},
                   "acrescimo_anual": 1, "limite_pontos": {"F": 92, "M": 100},
                   "carencia_meses": 180, "magisterio_exclusivo": True},
    },
    {
        "codigo": "RGPS_PROFESSOR_IDADE_PROGRESSIVA_ART16_PAR2", "norma": "PLANALTO_EC103_2019",
        "nome": "Transição de professor por idade progressiva — RGPS", "modalidade": "PROFESSOR",
        "dispositivo": "EC 103/2019, art. 16, § 2º",
        "descricao": "Regra diferenciada para professor com tempo exclusivamente em funções de magistério; idade mínima progride até os limites constitucionais.",
        "params": {"tempo_minimo_anos": {"F": 25, "M": 30}, "idade_2019": {"F": 51, "M": 56},
                   "incremento_anual_anos": 0.5, "idade_final": {"F": 57, "M": 60},
                   "carencia_meses": 180, "magisterio_exclusivo": True},
    },
    {
        "codigo": "RGPS_PROFESSOR_PEDAGIO100_ART20_PAR1", "norma": "PLANALTO_EC103_2019",
        "nome": "Transição de professor com pedágio de 100% — RGPS", "modalidade": "PROFESSOR",
        "dispositivo": "EC 103/2019, art. 20, § 1º",
        "descricao": "Regra para professor com tempo exclusivamente em funções de magistério, com redução dos requisitos de idade e tempo e pedágio integral do tempo faltante.",
        "params": {"idade_minima": {"F": 52, "M": 55}, "tempo_minimo_anos": {"F": 25, "M": 30},
                   "pedagio_percentual": 100, "carencia_meses": 180, "magisterio_exclusivo": True},
    },
    {
        "codigo": "RGPS_ESPECIAL_TRANSICAO_PONTOS_ART21", "norma": "PLANALTO_EC103_2019",
        "nome": "Transição da aposentadoria especial por pontos — RGPS", "modalidade": "ESPECIAL",
        "dispositivo": "EC 103/2019, art. 21, caput e parágrafo único",
        "descricao": "Regra de transição para segurado filiado ao RGPS até a EC 103/2019, com efetiva exposição a agentes nocivos e pontuação acumulada conforme o tempo mínimo especial.",
        "params": {"tempo_especial_anos": [15, 20, 25], "pontos_minimos": {"15": 66, "20": 76, "25": 86},
                   "exposicao_efetiva_comprovada": True, "carencia_meses": 180,
                   "conversao_especial_pos_reforma": False},
    },
    {
        "codigo": "RGPS_SALARIO_PATERNIDADE_LEI15371", "norma": "PLANALTO_LEI_15371_2026",
        "nome": "Salário-paternidade — regra legal com vigência em 2027", "modalidade": "BENEFICIO_MATERNIDADE_PATERNIDADE",
        "dispositivo": "Lei 15.371/2026, arts. 8º, 11 e 14",
        "descricao": "Institui o salário-paternidade no RGPS, disciplina pagamento por categoria de segurado e estabelece duração escalonada a partir de 2027. A aplicação depende da vigência e dos regulamentos pertinentes.",
        "params": {"vigencia_inicio": "2027-01-01",
                   "duracao_dias": {"2027": 10, "2028": 15, "2029": 20},
                   "duracao_2029_condicionada_meta_fiscal": True,
                   "calculo_por_categoria": {
                       "empregado_avulso": "remuneracao_integral",
                       "domestico": "ultimo_salario_de_contribuicao",
                       "individual_facultativo": "1/12_soma_dos_12_ultimos_salarios_em_periodo_nao_superior_a_15_meses",
                       "especial_sem_contribuicao_facultativa": "salario_minimo"
                   },
                   "exige_afastamento_da_atividade": True,
                   "permite_concorrencia_com_salario_maternidade": True,
                   "requerimento_apos_obito": "responsavel_legal_qualificado_seguro"},
    },
    {
        "codigo": "RGPS_ESPECIAL_PERMANENTE_ART19_PAR1", "norma": "PLANALTO_EC103_2019",
        "nome": "Aposentadoria especial — regra permanente RGPS", "modalidade": "ESPECIAL",
        "dispositivo": "EC 103/2019, art. 19, § 1º",
        "descricao": "Regra permanente originalmente prevista no art. 19, § 1º, I, da EC 103/2019. As alíneas de idade mínima foram declaradas inconstitucionais pelo STF na ADI 6.309; há embargos de declaração pendentes e o alcance temporal ainda exige acompanhamento.",
        "params": {"tempo_especial_anos": [15, 20, 25],
                   "idade_minima_original": {"15": 55, "20": 58, "25": 60},
                   "idade_minima_status": "DECLARADA_INCONSTITUCIONAL_ADI_6309_EMBARGOS_PENDENTES",
                   "precedente": "STF ADI 6.309",
                   "exposicao_efetiva_comprovada": True, "carencia_meses": 180,
                   "vedacao_conversao_pos_reforma": True,
                   "aplicabilidade": "FILIACAO_APOS_EC103_A_VALIDAR_COM_ADI_6309"},
    },

    {
        "codigo": "RGPS_AUXILIO_INCAPACIDADE_INTERCALADO_TEMA1125", "norma": "PLANALTO_LEI_8213_1991",
        "nome": "Benefício por incapacidade intercalado — tempo e carência", "modalidade": "BENEFICIO_INCAPACIDADE",
        "dispositivo": "Lei 8.213/1991, art. 55, II; STF, Tema 1.125 (RE 1.298.832)",
        "descricao": "O período de auxílio-doença intercalado com atividade laborativa pode ser computado para carência, conforme tese de repercussão geral. O art. 55, II, disciplina o tempo intercalado de auxílio-doença ou aposentadoria por invalidez.",
        "params": {"especies_cnis_para_triagem": [31, 32, 91, 92],
                   "carencia": "STF_TEMA_1125: auxilio-doenca intercalado com atividade laborativa",
                   "tempo_contribuicao": "art55_II: auxilio-doenca ou aposentadoria_por_incapacidade_permanente intercalados",
                   "exige_intercalamento": True,
                   "concomitancia_com_facultativo_isolado": "ANALISE_INDIVIDUAL_NAO_AUTOMATIZAR",
                   "evitar_contagem_dupla_de_periodos": True,
                   "precedente_persuasivo_de_cautela": "STJ AgInt no REsp 2.113.564/RS, julgado em 15/08/2024"},
    },
    {
        "codigo": "RGPS_APOSENTADORIA_RURAL_SEGURADO_ESPECIAL_ART39_48", "norma": "PLANALTO_LEI_8213_1991",
        "nome": "Aposentadoria rural por idade — segurado especial", "modalidade": "RURAL",
        "dispositivo": "Lei 8.213/1991, arts. 11, VII, 39, I, e 48, §§ 1º e 2º",
        "descricao": "Regra para trabalhador rural enquadrado nas categorias legais, com idade reduzida e comprovação do exercício de atividade rural pelo número de meses equivalente à carência, ainda que de forma descontínua.",
        "params": {"idade_minima": {"F": 55, "M": 60}, "carencia_meses_referencia": 180,
                   "periodo_rural_equivalente_carencia": True,
                   "atividade_rural_imediatamente_anterior_ao_requerimento": True,
                   "atividade_rural_pode_ser_descontinua": True,
                   "renda_base_segurado_especial_sem_contribuicao_facultativa": "1_salario_minimo",
                   "prova_rural_e_enquadramento": "DOCUMENTAL_E_CADASTRAL_A_VALIDAR"},
    },
    {
        "codigo": "RGPS_APOSENTADORIA_HIBRIDA_ART48_PAR3_4", "norma": "PLANALTO_LEI_8213_1991",
        "nome": "Aposentadoria híbrida — soma de períodos rurais e urbanos", "modalidade": "RURAL_HIBRIDA",
        "dispositivo": "Lei 8.213/1991, art. 48, §§ 3º e 4º",
        "descricao": "Permite considerar períodos de atividade rural em conjunto com períodos de contribuição de outras categorias, observada a idade legal aplicável à DER e o regime intertemporal.",
        "params": {"somar_periodos_rurais_e_outras_categorias": True,
                   "salario_contribuicao_periodo_especial": "limite_minimo_do_salario_de_contribuicao",
                   "idade_minima": "DETERMINAR_PELA_DER_E_NORMA_INTERTEMPORAL",
                   "carencia": "RECALCULAR_COM_TODAS_AS_CATEGORIAS_E_REGRAS_DE_PROVA",
                   "nao_hardcode_idade_historica": True},
    },
]

SCHEMA = """
CREATE TABLE IF NOT EXISTS normas_previdenciarias (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    tipo_norma TEXT NOT NULL,
    numero TEXT NOT NULL,
    ano INTEGER NOT NULL,
    titulo TEXT NOT NULL,
    orgao TEXT NOT NULL,
    url_oficial TEXT NOT NULL,
    data_publicacao TEXT,
    inicio_vigencia TEXT,
    fim_vigencia TEXT,
    versao_texto TEXT NOT NULL,
    status_vigencia TEXT NOT NULL,
    fonte_id INTEGER NOT NULL,
    checksum_texto TEXT,
    observacoes TEXT,
    UNIQUE(tipo_norma, numero, ano, versao_texto),
    FOREIGN KEY (fonte_id) REFERENCES fontes_dados(id)
);
CREATE TABLE IF NOT EXISTS regras_previdenciarias (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    codigo TEXT NOT NULL,
    versao TEXT NOT NULL,
    nome TEXT NOT NULL,
    modalidade TEXT NOT NULL,
    dispositivo TEXT NOT NULL,
    descricao TEXT NOT NULL,
    vigencia_inicio TEXT,
    vigencia_fim TEXT,
    der_inicio TEXT,
    der_fim TEXT,
    parametros_json TEXT NOT NULL,
    natureza_fonte TEXT NOT NULL,
    nivel_forca TEXT NOT NULL,
    status_validacao TEXT NOT NULL DEFAULT 'PENDENTE_HOMOLOGACAO',
    usar_no_motor INTEGER NOT NULL DEFAULT 0 CHECK (usar_no_motor IN (0, 1)),
    norma_id INTEGER NOT NULL,
    fonte_id INTEGER NOT NULL,
    revisor TEXT,
    revisado_em TEXT,
    observacoes_revisao TEXT,
    checksum TEXT NOT NULL,
    criado_em TEXT NOT NULL,
    UNIQUE(codigo, versao),
    FOREIGN KEY (norma_id) REFERENCES normas_previdenciarias(id),
    FOREIGN KEY (fonte_id) REFERENCES fontes_dados(id)
);
CREATE INDEX IF NOT EXISTS idx_regras_modalidade_vigencia
    ON regras_previdenciarias(modalidade, vigencia_inicio, vigencia_fim);

CREATE TABLE IF NOT EXISTS jurisprudencia_previdenciaria (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    tribunal TEXT NOT NULL,
    tipo_precedente TEXT NOT NULL,
    identificador TEXT NOT NULL,
    processo TEXT,
    tema TEXT,
    tese TEXT NOT NULL,
    data_julgamento TEXT,
    data_publicacao TEXT,
    data_transito TEXT,
    nivel_forca TEXT NOT NULL,
    situacao TEXT NOT NULL,
    url_oficial TEXT NOT NULL,
    fonte_id INTEGER NOT NULL,
    checksum TEXT NOT NULL,
    observacoes TEXT,
    UNIQUE(tribunal, tipo_precedente, identificador, processo),
    FOREIGN KEY (fonte_id) REFERENCES fontes_dados(id)
);
"""


def initialize_base_juridica(database: Database) -> None:
    now = datetime.now(timezone.utc).replace(microsecond=0).isoformat()
    with database.connection() as conn:
        conn.executescript(SCHEMA)
        for norm in NORMS:
            conn.execute(
                """INSERT OR IGNORE INTO fontes_dados
                   (codigo, orgao, titulo, url, data_publicacao, data_consulta, oficial, observacoes)
                   VALUES (?, ?, ?, ?, ?, ?, 1, ?)""",
                (norm["codigo"], norm["orgao"], norm["titulo"], norm["url"],
                 norm["publicacao"], now[:10], norm["obs"]),
            )
            source = conn.execute("SELECT id FROM fontes_dados WHERE codigo=?", (norm["codigo"],)).fetchone()
            conn.execute(
                """INSERT OR IGNORE INTO normas_previdenciarias
                   (tipo_norma, numero, ano, titulo, orgao, url_oficial, data_publicacao,
                    inicio_vigencia, versao_texto, status_vigencia, fonte_id, observacoes)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (norm["tipo"], norm["numero"], norm["ano"], norm["titulo"], norm["orgao"],
                 norm["url"], norm["publicacao"], norm["vigencia"], norm["versao"],
                 norm["status"], int(source["id"]), norm["obs"]),
            )

        for rule in RULES:
            norm = conn.execute(
                "SELECT id, fonte_id, inicio_vigencia FROM normas_previdenciarias WHERE tipo_norma=? AND numero=? AND ano=? ORDER BY id DESC LIMIT 1",
                next(( (n["tipo"], n["numero"], n["ano"]) for n in NORMS if n["codigo"] == rule["norma"]), (None, None, None)),
            ).fetchone()
            if not norm:
                raise RuntimeError(f"Norma vinculada não encontrada para {rule['codigo']}.")
            params = json.dumps(rule["params"], ensure_ascii=False, sort_keys=True)
            checksum = __import__("hashlib").sha256(
                f"{rule['codigo']}|base-2019-v1|{params}".encode("utf-8")
            ).hexdigest()
            conn.execute(
                """INSERT OR IGNORE INTO regras_previdenciarias
                   (codigo, versao, nome, modalidade, dispositivo, descricao,
                    vigencia_inicio, parametros_json, natureza_fonte, nivel_forca,
                    status_validacao, usar_no_motor, norma_id, fonte_id, checksum, criado_em)
                   VALUES (?, 'base-2019-v1', ?, ?, ?, ?, ?, ?, 'NORMA_LEGAL', ?, 
                           'PENDENTE_HOMOLOGACAO', 0, ?, ?, ?, ?)""",
                (rule["codigo"], rule["nome"], rule["modalidade"], rule["dispositivo"],
                 rule["descricao"], norm["inicio_vigencia"], params,
                 "CONSTITUCIONAL" if rule["norma"] == "PLANALTO_EC103_2019" else ("LEI_COMPLEMENTAR" if rule["norma"] == "PLANALTO_LC142_2013" else "LEI_ORDINARIA"),
                 int(norm["id"]), int(norm["fonte_id"]), checksum, now),
            )



    with database.connection() as conn:
        precedents = [
            {
                "codigo_fonte": "STF_TEMA_1125_RE1298832",
                "tribunal": "STF",
                "tipo_precedente": "TEMA_REPERCUSSAO_GERAL",
                "identificador": "1125",
                "processo": "RE 1.298.832",
                "tema": "Auxílio-doença intercalado e carência",
                "tese": "É constitucional o cômputo, para fins de carência, do período no qual o segurado esteve em gozo do benefício de auxílio-doença, desde que intercalado com atividade laborativa.",
                "data_julgamento": "2021-02-18",
                "data_publicacao": "2021-02-25",
                "data_transito": "2023-09-20",
                "nivel_forca": "VINCULANTE_REPERCUSSAO_GERAL",
                "situacao": "TRANSITO_EM_JULGADO",
                "url": "https://portal.stf.jus.br/jurisprudenciaRepercussao/verAndamentoProcesso.asp?classeProcesso=RE&incidente=6049574&numeroProcesso=1298832&numeroTema=1125",
                "obs": "A tese exige intercalamento com atividade laborativa. Não transformar recolhimento facultativo isolado concomitante em intercalamento automático.",
            },

            {
                "codigo_fonte": "STF_ADI_6309_2026",
                "tribunal": "STF",
                "tipo_precedente": "ADI_CONTROLE_CONCENTRADO",
                "identificador": "ADI 6.309",
                "processo": "ADI 6.309 — 0085758-57.2020.1.00.0000",
                "tema": "Idade mínima na aposentadoria especial do RGPS",
                "tese": "Em 03/06/2026, o Plenário declarou inconstitucionais apenas as alíneas a, b e c do inciso I do § 1º do art. 19 da EC 103/2019, que previam idade mínima de 55, 58 e 60 anos para a aposentadoria especial do RGPS. A vedação à conversão do tempo especial posterior à reforma e a regra de cálculo do art. 26, § 2º, IV, não foram afastadas no julgamento.",
                "data_julgamento": "2026-06-03",
                "data_publicacao": "2026-10-02",
                "data_transito": None,
                "nivel_forca": "CONTROLE_CONCENTRADO_COM_ED_PENDENTES",
                "situacao": "EMBARGOS_DECLARACAO_PENDENTES_ULTIMO_ANDAMENTO_2026-10-09",
                "url": "https://portal.stf.jus.br/processos/listarProcessos.asp?classe=ADI&numeroProcesso=6309",
                "obs": "Ata publicada em 11/06/2026; acórdão publicado no DJe em 02/10/2026; embargos de declaração registrados em 08 e 09/10/2026 e conclusos ao relator em 09/10/2026. A consulta deve ser atualizada antes de definir efeitos temporais; a regra de transição por pontos do art. 21 não foi declarada inconstitucional nesse julgamento. A idade mínima não deve ser apresentada como requisito constitucional vigente sem considerar o acórdão e os embargos pendentes.",
            },
            {
                "codigo_fonte": "STJ_AGINT_RESP_2113564_RS_2024",
                "tribunal": "STJ",
                "tipo_precedente": "ACORDAO_TURMA",
                "identificador": "AgInt no REsp 2.113.564/RS",
                "processo": "REsp 2.113.564/RS (2023/0444219-9)",
                "tema": "Benefício por incapacidade e recolhimento facultativo isolado",
                "tese": "No caso julgado, a Turma manteve a exigência de intercalamento com atividade laborativa e afastou o cômputo diante de recolhimento facultativo isolado sem atividade laborativa no período.",
                "data_julgamento": "2024-08-15",
                "data_publicacao": "2024-08-28",
                "data_transito": None,
                "nivel_forca": "PERSUASIVO_CASO_CONCRETO",
                "situacao": "ACORDAO_PUBLICADO",
                "url": "https://scon.stj.jus.br/SCON/GetInteiroTeorDoAcordao?dt_publicacao=28%2F08%2F2024&num_registro=202304442199#page=1",
                "obs": "Precedente de órgão fracionário; não equiparar a tema repetitivo ou repercussão geral. A aplicação depende da identidade fática.",
            },
            {
                "codigo_fonte": "STJ_RESP_2189707_RJ_2025",
                "tribunal": "STJ",
                "tipo_precedente": "ACORDAO_TURMA",
                "identificador": "REsp 2.189.707/RJ",
                "processo": "REsp 2.189.707/RJ (2024/0325384-7)",
                "tema": "Benefício por incapacidade intercalado e recolhimento facultativo",
                "tese": "Em julgamento publicado em 28/10/2025, a Segunda Turma aplicou o Tema 1.125 do STF e a orientação do Tema 704 do STJ, mantendo a exigência de intercalamento e afastando, no caso concreto, a suficiência de recolhimento isolado como segurado facultativo sem atividade laborativa demonstrada.",
                "data_julgamento": "2025-10-24",
                "data_publicacao": "2025-10-28",
                "data_transito": None,
                "nivel_forca": "PERSUASIVO_CASO_CONCRETO",
                "situacao": "ACORDAO_PUBLICADO",
                "url": "https://scon.stj.jus.br/SCON/GetInteiroTeorDoAcordao?dt_publicacao=28%2F10%2F2025&num_registro=202403253847#page=1",
                "obs": "Decisão de órgão fracionário, não repetitivo. A conclusão é ligada ao quadro fático julgado e não autoriza excluir automaticamente todo recolhimento facultativo concomitante; exige exame do CNIS, atividade e documentos do caso concreto.",
            },
        ]
        for precedent in precedents:
            source_code = precedent["codigo_fonte"]
            conn.execute(
                """INSERT OR IGNORE INTO fontes_dados
                   (codigo, orgao, titulo, url, data_publicacao, data_consulta, oficial, observacoes)
                   VALUES (?, ?, ?, ?, ?, ?, 1, ?)""",
                (source_code, precedent["tribunal"], precedent["tema"], precedent["url"],
                 precedent["data_publicacao"], now[:10], precedent["obs"]),
            )
            source = conn.execute("SELECT id FROM fontes_dados WHERE codigo=?", (source_code,)).fetchone()
            fields = [
                precedent["tribunal"], precedent["tipo_precedente"], precedent["identificador"],
                precedent["processo"], precedent["tema"], precedent["tese"],
                precedent["data_julgamento"], precedent["data_publicacao"], precedent["data_transito"],
                precedent["nivel_forca"], precedent["situacao"], precedent["url"],
                int(source["id"]),
            ]
            checksum = hashlib.sha256(json.dumps(fields, ensure_ascii=False, sort_keys=True).encode("utf-8")).hexdigest()
            conn.execute(
                """INSERT OR IGNORE INTO jurisprudencia_previdenciaria
                   (tribunal, tipo_precedente, identificador, processo, tema, tese,
                    data_julgamento, data_publicacao, data_transito, nivel_forca, situacao,
                    url_oficial, fonte_id, checksum, observacoes)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (*fields, checksum, precedent["obs"]),
            )


def listar_regras_juridicas(database: Database, modalidade: str | None = None) -> list[dict[str, Any]]:
    with database.connection() as conn:
        if modalidade:
            rows = conn.execute(
                """SELECT r.*, n.titulo AS norma_titulo, n.url_oficial
                   FROM regras_previdenciarias r
                   JOIN normas_previdenciarias n ON n.id=r.norma_id
                   WHERE r.modalidade=? ORDER BY r.codigo, r.versao""", (modalidade,)
            ).fetchall()
        else:
            rows = conn.execute(
                """SELECT r.*, n.titulo AS norma_titulo, n.url_oficial
                   FROM regras_previdenciarias r
                   JOIN normas_previdenciarias n ON n.id=r.norma_id
                   ORDER BY r.modalidade, r.codigo, r.versao"""
            ).fetchall()
        return [dict(row) for row in rows]



def listar_normas_juridicas(database: Database) -> list[dict[str, Any]]:
    with database.connection() as conn:
        rows = conn.execute(
            """SELECT n.*, f.url AS url_fonte
               FROM normas_previdenciarias n
               JOIN fontes_dados f ON f.id=n.fonte_id
               ORDER BY n.tipo_norma, n.ano, n.numero, n.versao_texto"""
        ).fetchall()
        return [dict(row) for row in rows]


def listar_jurisprudencia(database: Database) -> list[dict[str, Any]]:
    with database.connection() as conn:
        rows = conn.execute(
            """SELECT j.*, f.titulo AS fonte_titulo
               FROM jurisprudencia_previdenciaria j
               JOIN fontes_dados f ON f.id=j.fonte_id
               ORDER BY j.tribunal, j.identificador"""
        ).fetchall()
        return [dict(row) for row in rows]


def homologar_regra(
    database: Database,
    regra_id: int,
    *,
    revisor: str,
    observacoes: str,
    aprovada: bool,
) -> None:
    if not revisor.strip() or not observacoes.strip():
        raise ValueError("Informe o revisor e a justificativa documental da homologação.")
    now = datetime.now(timezone.utc).replace(microsecond=0).isoformat()
    with database.connection() as conn:
        cursor = conn.execute(
            """UPDATE regras_previdenciarias
               SET status_validacao=?, revisor=?, revisado_em=?, observacoes_revisao=?, usar_no_motor=0
               WHERE id=?""",
            ("HOMOLOGADA" if aprovada else "REPROVADA", revisor.strip(), now, observacoes.strip(), int(regra_id)),
        )
        if cursor.rowcount != 1:
            raise LookupError("Regra jurídica não encontrada.")


def ativar_regra_no_motor(database: Database, regra_id: int, *, justificativa: str) -> None:
    if not justificativa.strip():
        raise ValueError("A ativação exige justificativa.")
    with database.connection() as conn:
        row = conn.execute(
            "SELECT status_validacao FROM regras_previdenciarias WHERE id=?", (int(regra_id),)
        ).fetchone()
        if not row:
            raise LookupError("Regra jurídica não encontrada.")
        if row["status_validacao"] != "HOMOLOGADA":
            raise ValueError("Somente regra homologada pode ser ativada no motor.")
        conn.execute(
            "UPDATE regras_previdenciarias SET usar_no_motor=1, observacoes_revisao=observacoes_revisao || ? WHERE id=?",
            ("\nAtivada no motor: " + justificativa.strip(), int(regra_id)),
        )
