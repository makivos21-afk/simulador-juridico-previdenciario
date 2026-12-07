"""Banco de dados local do Simulador de Cálculo Jurídico Previdenciário.

Etapa 1 — estrutura SQLite, dados oficiais de demonstração e operações básicas.

O arquivo SQLite é criado na pasta de dados do usuário, fora da pasta do programa:
- Windows: %LOCALAPPDATA%\\SimuladorPrevidenciario\\
- macOS: ~/Library/Application Support/SimuladorPrevidenciario/
- Linux: ~/.local/share/SimuladorPrevidenciario/

Para testes ou uso portátil, defina SIMULADOR_PREV_DB_PATH (caminho completo) ou
SIMULADOR_PREV_DB_DIR (pasta de dados) antes de iniciar o programa.

IMPORTANTE: os dados de referência incluídos neste arquivo são amostras oficiais,
mas não formam uma série previdenciária histórica completa. Cada conjunto é marcado
como incompleto para impedir que uma amostra seja confundida com uma base pronta
para cálculos jurídicos reais.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import sqlite3
import sys
import tempfile
import zipfile
from contextlib import contextmanager
from datetime import date, datetime, timezone
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any, Iterator, Optional, Sequence
from dados_historicos_oficiais import seed_historico_oficial

APP_FOLDER = "SimuladorPrevidenciario"
DB_FILENAME = "simulador_previdenciario.sqlite3"
TIPOS_BENEFICIO_CLIENTE = {
    "NAO_INFORMADO",
    "APOSENTADORIA_PROGRAMADA",
    "APOSENTADORIA_POR_IDADE",
    "APOSENTADORIA_POR_TEMPO_CONTRIBUICAO",
    "APOSENTADORIA_ESPECIAL",
    "APOSENTADORIA_RURAL",
    "APOSENTADORIA_INCAPACIDADE_PERMANENTE",
    "OUTRA_APOSENTADORIA",
}
PBC_MARCOS_VALIDOS = {
    "DER", "DAT", "DII", "ACIDENTE",
    "DIREITO_ADQUIRIDO_EC20",
    "DIREITO_ADQUIRIDO_LEI9876",
    "DIREITO_ADQUIRIDO_EC103",
    "DIREITO_ADQUIRIDO_DICB",
}
PBC_DATAS_LEGAIS = {
    "DIREITO_ADQUIRIDO_EC20": "1998-12-16",
    "DIREITO_ADQUIRIDO_LEI9876": "1999-11-29",
    "DIREITO_ADQUIRIDO_EC103": "2019-11-13",
}
SCHEMA_VERSION = 17
DATA_ACESSO = "2026-12-01"


# ---------------------------------------------------------------------------
# Fontes oficiais utilizadas nos dados iniciais
# ---------------------------------------------------------------------------
SOURCES = {
    "IBGE_INPC_2025": {
        "orgao": "IBGE",
        "titulo": "Indicadores IBGE — IPCA e INPC — Dezembro de 2025, série histórica do INPC",
        "url": "https://ftp.ibge.gov.br/Precos_Indices_de_Precos_ao_Consumidor/INPC/Fasciculo_Indicadores_IBGE/2025/ipca-inpc_202512caderno.pdf",
        "data_publicacao": "2026-01-09",
        "observacoes": "Série histórica nacional do INPC; quadro de série histórica na página 24 do PDF. Foram incluídas apenas as competências de 01/2024 a 12/2025 como amostra. Índice da série: dez/1993 = 100.",
    },
    "MPS_SALARIO_MINIMO_AEPS": {
        "orgao": "Ministério da Previdência Social",
        "titulo": "AEPS 2025 — Indicador econômico 47.1: Salário mínimo — 2023/2025",
        "url": "https://www.gov.br/previdencia/pt-br/assuntos/previdencia-social/arquivos/copy_of_aeps-2025/secao-xv-indicadores-economicos/capitulo-47-indicadores-economicos/47-1-salario-minimo-2017-2019",
        "data_publicacao": "2026-10-26",
        "observacoes": "Tabela oficial mensal para 2023, 2024 e 2025. O valor de 2023 muda de R$ 1.302,00 para R$ 1.320,00 em maio.",
    },
    "PLANALTO_MINIMO_2026": {
        "orgao": "Presidência da República — Casa Civil",
        "titulo": "Decreto nº 12.797, de 23 de dezembro de 2025",
        "url": "https://www.planalto.gov.br/ccivil_03/_ato2023-2026/2025/decreto/d12797.htm",
        "data_publicacao": "2025-12-24",
        "observacoes": "Fixa o salário mínimo nacional em R$ 1.621,00 a partir de 01/01/2026.",
    },
    "MINIMO_2019": {
        "orgao": "Presidência da República — Casa Civil",
        "titulo": "Decreto nº 9.661, de 1º de janeiro de 2019",
        "url": "https://www.planalto.gov.br/ccivil_03/_ato2019-2022/2019/decreto/d9661.htm",
        "data_publicacao": "2019-01-01",
        "observacoes": "Fixa o salário mínimo em R$ 998,00 desde 01/01/2019; a série mensal histórica usa o valor até 12/2019.",
    },
    "MINIMO_2020_JAN": {
        "orgao": "Presidência da República — Casa Civil",
        "titulo": "Medida Provisória nº 916, de 31 de dezembro de 2019",
        "url": "https://www.planalto.gov.br/ccivil_03/_ato2019-2022/2019/mpv/mpv916.htm",
        "data_publicacao": "2019-12-31",
        "observacoes": "Fixou R$ 1.039,00 a partir de 01/01/2020; foi posteriormente substituída para vigência a partir de fevereiro de 2020.",
    },
    "MINIMO_2020_FEV": {
        "orgao": "Presidência da República — Casa Civil",
        "titulo": "Medida Provisória nº 919, de 30 de janeiro de 2020, convertida na Lei nº 14.013/2020",
        "url": "https://www.planalto.gov.br/ccivil_03/_ato2019-2022/2020/mpv/mpv919.htm",
        "data_publicacao": "2020-01-31",
        "observacoes": "Fixa o salário mínimo em R$ 1.045,00 a partir de 01/02/2020.",
    },
    "MINIMO_2021": {
        "orgao": "Presidência da República — Casa Civil",
        "titulo": "Lei nº 14.158, de 2 de junho de 2021",
        "url": "https://www.planalto.gov.br/ccivil_03/_ato2019-2022/2021/lei/l14158.htm",
        "data_publicacao": "2021-06-04",
        "observacoes": "Converte a MP nº 1.021/2020 e fixa o salário mínimo em R$ 1.100,00 desde 01/01/2021.",
    },
    "MINIMO_2022": {
        "orgao": "Presidência da República — Casa Civil",
        "titulo": "Lei nº 14.358, de 1º de junho de 2022",
        "url": "https://www.planalto.gov.br/ccivil_03/_ato2019-2022/2022/lei/l14358.htm",
        "data_publicacao": "2022-06-02",
        "observacoes": "Fixa o salário mínimo em R$ 1.212,00 desde 01/01/2022.",
    },
    "MINIMO_2023_JAN": {
        "orgao": "Presidência da República — Casa Civil",
        "titulo": "Medida Provisória nº 1.143, de 12 de dezembro de 2022",
        "url": "https://www.planalto.gov.br/ccivil_03/_ato2019-2022/2022/mpv/mpv1143.htm",
        "data_publicacao": "2022-12-12",
        "observacoes": "Fixou o salário mínimo em R$ 1.302,00 desde 01/01/2023; foi substituída para a vigência iniciada em maio de 2023.",
    },
    "MINIMO_2023_MAI": {
        "orgao": "Presidência da República — Casa Civil",
        "titulo": "Lei nº 14.663, de 28 de agosto de 2023",
        "url": "https://www.planalto.gov.br/ccivil_03/_ato2023-2026/2023/lei/l14663.htm",
        "data_publicacao": "2023-08-28",
        "observacoes": "Define o salário mínimo em R$ 1.320,00 a partir de 01/05/2023.",
    },
    "MINIMO_2024": {
        "orgao": "Presidência da República — Casa Civil",
        "titulo": "Decreto nº 11.864, de 27 de dezembro de 2023",
        "url": "https://www.planalto.gov.br/ccivil_03/_ato2023-2026/2023/decreto/d11864.htm",
        "data_publicacao": "2023-12-27",
        "observacoes": "Fixa o salário mínimo em R$ 1.412,00 desde 01/01/2024.",
    },
    "MINIMO_2025": {
        "orgao": "Presidência da República — Casa Civil",
        "titulo": "Decreto nº 12.342, de 30 de dezembro de 2024",
        "url": "https://www.planalto.gov.br/ccivil_03/_ato2023-2026/2024/decreto/d12342.htm",
        "data_publicacao": "2024-12-30",
        "observacoes": "Fixa o salário mínimo em R$ 1.518,00 desde 01/01/2025.",
    },
    "IBGE_TABUA_2024": {
        "orgao": "IBGE",
        "titulo": "Tábuas completas de mortalidade para o Brasil — 2024",
        "url": "https://biblioteca.ibge.gov.br/visualizacao/periodicos/3097/tcmb_2024.pdf",
        "data_publicacao": "2025",
        "observacoes": "Tábua completa por sexo e idade. Amostra inicial de 55, 60, 65 e 70 anos; não contém todas as idades e não é a tabela unissex exigida pelo art. 29, § 8º.",
    },
    "IBGE_TABUA_RGPS_2025_AMBOS": {
        "orgao": "IBGE",
        "titulo": "Tábuas completas de mortalidade para o Brasil — 2025, ambos os sexos (XLSX)",
        "url": "https://ftp.ibge.gov.br/Tabuas_Completas_de_Mortalidade/Tabuas_Completas_de_Mortalidade_2025/xlsx/ambos_os_sexos.xlsx",
        "data_publicacao": "2026-11-27",
        "observacoes": "Planilha oficial de ambos os sexos, expectativa de vida por idade exata; publicada no diretório FTP do IBGE em 27/11/2026.",
    },
    "MPS_TETO_2025": {
        "orgao": "Ministério da Previdência Social",
        "titulo": "Portaria Interministerial MPS/MF nº 6, de 10 de janeiro de 2025",
        "url": "https://www.gov.br/previdencia/pt-br/assuntos/rpps/legislacao-dos-rpps/2025/PortariaInterministerialMPSMFn6de10jan2025.pdf",
        "data_publicacao": "2025-01-10",
        "observacoes": "Limite máximo do salário de contribuição e do salário de benefício do RGPS em R$ 8.157,41 a partir de janeiro de 2025.",
    },
    "MPS_TETO_2026": {
        "orgao": "Ministério da Previdência Social",
        "titulo": "Portaria Interministerial MPS/MF nº 13, de 9 de janeiro de 2026 — divulgação oficial",
        "url": "https://www.gov.br/previdencia/pt-br/noticias/2026/janeiro/beneficios-com-valor-acima-do-salario-minimo-sao-reajustados-em-3-9",
        "data_publicacao": "2026-01-09",
        "observacoes": "Divulgação oficial do teto do RGPS de R$ 8.475,55 a partir de janeiro de 2026.",
    },
    "EC103_2019": {
        "orgao": "Presidência da República — Casa Civil",
        "titulo": "Emenda Constitucional nº 103, de 12 de novembro de 2019",
        "url": "https://www.planalto.gov.br/ccivil_03/constituicao/emendas/emc/emc103.htm",
        "data_publicacao": "2019-11-13",
        "observacoes": "Fundamento constitucional das regras de transição dos arts. 15 e 16, entre outras disposições.",
    },
    "MPS_REGRAS_2027": {
        "orgao": "Ministério da Previdência Social / INSS",
        "titulo": "INSS 2027 — novas regras de transição para aposentadoria no RGPS",
        "url": "https://www.gov.br/previdencia/pt-br/noticias/2026/novembro/inss-2027-conheca-as-novas-regras-para-se-aposentar/",
        "data_publicacao": "2026-11-26",
        "observacoes": "Cronograma oficial para a progressão anual da pontuação e da idade mínima progressiva, incluindo valores de 2026 a 2033.",
    },
    "MPS_FATORES_ATUALIZACAO_SALARIO_BENEFICIO": {
        "orgao": "Ministério da Previdência Social",
        "titulo": "Índice de atualização das contribuições para cálculo do salário-de-benefício — arquivos mensais",
        "url": "https://www.gov.br/previdencia/pt-br/assuntos/previdencia-social/legislacao/indice-de-atualizacao-das-contribuicoes-para-calculo-do-salario-de-beneficio",
        "data_publicacao": "2025-01-08",
        "observacoes": "Página oficial do MPS, fundamentada no art. 33 do Decreto 3.048/1999. Atualizada em 16/11/2026. Lista arquivos mensais de fatores de atualização; em 2026 estão disponíveis janeiro a novembro. A tabela deve ser importada para cada mês de referência, com conferência do arquivo original e checksum.",
    },
    "IBGE_SIDRA_INPC_1736": {
        "orgao": "IBGE — Sistema IBGE de Recuperação Automática (SIDRA)",
        "titulo": "Tabela SIDRA 1736 — INPC, série histórica com número-índice (base dezembro de 1993 = 100)",
        "url": "https://sidra.ibge.gov.br/tabela/1736",
        "data_publicacao": "Série mensal; consulta do projeto em 2026-12-01",
        "observacoes": "Fonte primária para a série histórica do número-índice INPC. Variável 2289. A extração deve ser feita pela API oficial do SIDRA, armazenando data da consulta, resposta bruta, intervalo efetivamente obtido e checksum. Não usar séries de terceiros como origem do conjunto.",
    },
    "AEPS_HISTORICO_TETO_1960_2017": {
        "orgao": "Ministério da Fazenda / Secretaria de Previdência / INSS / DATAPREV",
        "titulo": "AEPS 2017 — Suplemento Histórico — Tabela 1.1: Limite máximo do salário-de-contribuição e maior valor-teto do salário-de-benefício, 1960/2017",
        "url": "https://www.gov.br/previdencia/pt-br/outros/imagens/2019/04/aeps2017suphist.pdf/@@download/file",
        "data_publicacao": "2019-04",
        "observacoes": "Tabela histórica oficial com valores nominais e equivalentes em reais por mês. As linhas de 1994 a 2017 devem ser transcritas com conferência visual do PDF; não presumir a conversão de períodos monetários anteriores à estabilização do Real.",
    },
    "INSS_TABELA_CONTRIBUICAO_HISTORICO": {
        "orgao": "Instituto Nacional do Seguro Social",
        "titulo": "Tabela de contribuição — histórico (INSS)",
        "url": "https://www.gov.br/inss/pt-br/direitos-e-deveres/inscricao-e-contribuicao/tabela-de-contribuicao-mensal/tabela-de-contribuicao-historico",
        "data_publicacao": "Atualização da página em 2023-03-17",
        "observacoes": "Página oficial histórica com tabelas de contribuição e tetos de 2017 a 2021; usar apenas como fonte auxiliar e confrontar com AEPS/portarias vigentes.",
    },
    "AEPS_2025_TETO_RGPS": {
        "orgao": "Ministério da Previdência Social",
        "titulo": "AEPS 2025 — Apresentação de benefícios: limites históricos do salário de contribuição, 2018 a 2025",
        "url": "https://www.gov.br/previdencia/pt-br/assuntos/previdencia-social/arquivos/copy_of_aeps-2025/secao-i-beneficios/apresentacao-beneficios",
        "data_publicacao": "2026",
        "observacoes": "Publicação oficial informa os limites anuais de 2018 a 2025. Para uso no conjunto mensal, conferir também a vigência da portaria de cada ano.",
    },
    "MPS_TETO_2022_PORTARIA_12": {
        "orgao": "Ministério do Trabalho e Previdência / Ministério da Economia",
        "titulo": "Portaria Interministerial MTP/ME nº 12, de 17 de janeiro de 2022",
        "url": "https://www.gov.br/previdencia/pt-br/assuntos/rpps/legislacao-dos-rpps/2025/PortariaInterministerialMTPMEn12de17jan2022Revogada.pdf",
        "data_publicacao": "2022-01-20",
        "observacoes": "Portaria oficial fixa o teto do RGPS em R$ 7.087,22 a partir de 01/01/2022; cópia atualmente identificada como revogada por portaria posterior.",
    },
    "MPS_TETO_2023_PORTARIA_26": {
        "orgao": "Ministério da Previdência Social / Ministério da Fazenda",
        "titulo": "Portaria Interministerial MPS/MF nº 26, de 10 de janeiro de 2023",
        "url": "https://www.gov.br/previdencia/pt-br/assuntos/rpps/legislacao-dos-rpps/portarias/PortariaInterministerialMPSMFn26de10jan2023.pdf",
        "data_publicacao": "2023-01-11",
        "observacoes": "Portaria oficial fixa o teto do RGPS em R$ 7.507,49 a partir de 01/01/2023.",
    },
    "MPS_TETO_2024_PORTARIA_2": {
        "orgao": "Ministério da Previdência Social / Ministério da Fazenda",
        "titulo": "Portaria Interministerial MPS/MF nº 2, de 11 de janeiro de 2024",
        "url": "https://www.gov.br/previdencia/pt-br/assuntos/rpps/legislacao-dos-rpps/2025/PortariaInterministerialMPSMFn2de11jan2024Revogada.pdf",
        "data_publicacao": "2024-01-12",
        "observacoes": "Portaria oficial fixa o teto do RGPS em R$ 7.786,02 a partir de 01/01/2024; cópia atualmente identificada como revogada por portaria posterior.",
    },
    "MPS_TETO_2025_PORTARIA_6": {
        "orgao": "Ministério da Previdência Social / Ministério da Fazenda",
        "titulo": "Portaria Interministerial MPS/MF nº 6, de 10 de janeiro de 2025",
        "url": "https://www.gov.br/previdencia/pt-br/assuntos/rpps/legislacao-dos-rpps/2025/PortariaInterministerialMPSMFn6de10jan2025.pdf",
        "data_publicacao": "2025-01-13",
        "observacoes": "Portaria oficial fixa o teto do RGPS em R$ 8.157,41 a partir de 01/01/2025.",
    },
    "MPS_TETO_2026_PORTARIA_13": {
        "orgao": "Ministério da Previdência Social / Ministério da Fazenda",
        "titulo": "Portaria Interministerial MPS/MF nº 13, de 9 de janeiro de 2026",
        "url": "https://www.gov.br/previdencia/pt-br/assuntos/rpps/legislacao-dos-rpps/arquivos/2025/PortariaInterministerialMPSMF13de9dejaneirode2026.pdf/@@download/file",
        "data_publicacao": "2026-01-12",
        "observacoes": "Portaria oficial fixa o teto do RGPS em R$ 8.475,55 a partir de 01/01/2026.",
    },
}


# ---------------------------------------------------------------------------
# Amostras oficiais de INPC: competência, número-índice e variação mensal (%)
# Fonte: IBGE, fascículo de dezembro/2025, série histórica nacional.
# ---------------------------------------------------------------------------
INPC_RECORDS = [
    ("2024-01", 6994.38, 0.57),
    ("2024-02", 7051.03, 0.81),
    ("2024-03", 7064.43, 0.19),
    ("2024-04", 7090.57, 0.37),
    ("2024-05", 7123.19, 0.46),
    ("2024-06", 7141.00, 0.25),
    ("2024-07", 7159.57, 0.26),
    ("2024-08", 7149.55, -0.14),
    ("2024-09", 7183.87, 0.48),
    ("2024-10", 7227.69, 0.61),
    ("2024-11", 7251.54, 0.33),
    ("2024-12", 7286.35, 0.48),
    ("2025-01", 7286.35, 0.00),
    ("2025-02", 7394.19, 1.48),
    ("2025-03", 7431.90, 0.51),
    ("2025-04", 7467.57, 0.48),
    ("2025-05", 7493.71, 0.35),
    ("2025-06", 7510.95, 0.23),
    ("2025-07", 7526.72, 0.21),
    ("2025-08", 7510.91, -0.21),
    ("2025-09", 7549.97, 0.52),
    ("2025-10", 7552.23, 0.03),
    ("2025-11", 7554.50, 0.03),
    ("2025-12", 7570.36, 0.21),
]

# Expectativa de vida à idade exata (E(x)), em anos. Valores extraídos das
# tábuas específicas de Homens e Mulheres do IBGE — 2024.
MORTALITY_RECORDS = [
    (2024, "M", 55, 24.6),
    (2024, "M", 60, 20.8),
    (2024, "M", 65, 17.2),
    (2024, "M", 70, 14.0),
    (2024, "F", 55, 28.4),
    (2024, "F", 60, 24.2),
    (2024, "F", 65, 20.1),
    (2024, "F", 70, 16.3),
]


SCHEMA_SQL = r"""
CREATE TABLE IF NOT EXISTS schema_migrations (
    version         INTEGER PRIMARY KEY,
    applied_at      TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS app_meta (
    chave           TEXT PRIMARY KEY,
    valor           TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS fontes_dados (
    id                  INTEGER PRIMARY KEY AUTOINCREMENT,
    codigo              TEXT NOT NULL UNIQUE,
    orgao               TEXT NOT NULL,
    titulo              TEXT NOT NULL,
    url                 TEXT NOT NULL,
    data_publicacao     TEXT,
    data_consulta       TEXT NOT NULL,
    oficial             INTEGER NOT NULL DEFAULT 1 CHECK (oficial IN (0, 1)),
    observacoes         TEXT
);

CREATE TABLE IF NOT EXISTS conjuntos_referencia (
    id                  INTEGER PRIMARY KEY AUTOINCREMENT,
    codigo              TEXT NOT NULL,
    versao              TEXT NOT NULL,
    descricao           TEXT NOT NULL,
    tipo                TEXT NOT NULL,
    periodo_inicio      TEXT,
    periodo_fim         TEXT,
    completo            INTEGER NOT NULL DEFAULT 0 CHECK (completo IN (0, 1)),
    status              TEXT NOT NULL DEFAULT 'AMOSTRA_INCOMPLETA',
    fonte_id            INTEGER NOT NULL,
    importado_em        TEXT NOT NULL,
    checksum            TEXT,
    observacoes         TEXT,
    UNIQUE (codigo, versao),
    FOREIGN KEY (fonte_id) REFERENCES fontes_dados(id)
);

CREATE TABLE IF NOT EXISTS inpc_mensal (
    competencia         TEXT PRIMARY KEY,
    numero_indice       REAL NOT NULL,
    variacao_mensal     REAL NOT NULL,
    base_indice         TEXT NOT NULL DEFAULT '1993-12=100',
    conjunto_id         INTEGER NOT NULL,
    fonte_id            INTEGER NOT NULL,
    observacoes         TEXT,
    FOREIGN KEY (conjunto_id) REFERENCES conjuntos_referencia(id),
    FOREIGN KEY (fonte_id) REFERENCES fontes_dados(id)
);

CREATE TABLE IF NOT EXISTS salario_minimo (
    competencia         TEXT PRIMARY KEY,
    valor_centavos      INTEGER NOT NULL CHECK (valor_centavos > 0),
    conjunto_id         INTEGER NOT NULL,
    fonte_id            INTEGER NOT NULL,
    fundamento_legal    TEXT,
    FOREIGN KEY (conjunto_id) REFERENCES conjuntos_referencia(id),
    FOREIGN KEY (fonte_id) REFERENCES fontes_dados(id)
);

CREATE TABLE IF NOT EXISTS teto_rgps (
    competencia         TEXT PRIMARY KEY,
    valor_centavos      INTEGER NOT NULL CHECK (valor_centavos > 0),
    conjunto_id         INTEGER NOT NULL,
    fonte_id            INTEGER NOT NULL,
    fundamento_legal    TEXT,
    FOREIGN KEY (conjunto_id) REFERENCES conjuntos_referencia(id),
    FOREIGN KEY (fonte_id) REFERENCES fontes_dados(id)
);

CREATE TABLE IF NOT EXISTS tabua_mortalidade (
    id                  INTEGER PRIMARY KEY AUTOINCREMENT,
    ano_tabu            INTEGER NOT NULL,
    sexo                TEXT NOT NULL CHECK (sexo IN ('M', 'F')),
    idade               INTEGER NOT NULL CHECK (idade >= 0),
    expectativa_vida    REAL NOT NULL CHECK (expectativa_vida >= 0),
    prob_morte_por_mil  REAL,
    sobreviventes       INTEGER,
    conjunto_id         INTEGER NOT NULL,
    fonte_id            INTEGER NOT NULL,
    UNIQUE (ano_tabu, sexo, idade, conjunto_id),
    FOREIGN KEY (conjunto_id) REFERENCES conjuntos_referencia(id),
    FOREIGN KEY (fonte_id) REFERENCES fontes_dados(id)
);

CREATE TABLE IF NOT EXISTS tabua_mortalidade_rgps (
    id                      INTEGER PRIMARY KEY AUTOINCREMENT,
    ano_tabu                INTEGER NOT NULL CHECK (ano_tabu >= 1900),
    idade                   INTEGER NOT NULL CHECK (idade >= 0 AND idade <= 80),
    expectativa_sobrevida   TEXT NOT NULL,
    conjunto_id             INTEGER NOT NULL,
    fonte_id                INTEGER NOT NULL,
    UNIQUE (ano_tabu, idade, conjunto_id),
    FOREIGN KEY (conjunto_id) REFERENCES conjuntos_referencia(id),
    FOREIGN KEY (fonte_id) REFERENCES fontes_dados(id)
);

CREATE TABLE IF NOT EXISTS fatores_correcao_salarios (
    id                  INTEGER PRIMARY KEY AUTOINCREMENT,
    competencia         TEXT NOT NULL,
    data_referencia     TEXT NOT NULL,
    fator_correcao      TEXT NOT NULL,
    conjunto_id         INTEGER NOT NULL,
    fonte_id            INTEGER NOT NULL,
    observacoes         TEXT,
    UNIQUE (competencia, data_referencia),
    FOREIGN KEY (conjunto_id) REFERENCES conjuntos_referencia(id),
    FOREIGN KEY (fonte_id) REFERENCES fontes_dados(id)
);
CREATE INDEX IF NOT EXISTS idx_fatores_correcao_referencia
    ON fatores_correcao_salarios(data_referencia, competencia);

CREATE TABLE IF NOT EXISTS clientes (
    id                  INTEGER PRIMARY KEY AUTOINCREMENT,
    nome                TEXT NOT NULL,
    cpf                 TEXT NOT NULL UNIQUE,
    nit_pis_pasep       TEXT,
    data_nascimento     TEXT NOT NULL,
    sexo                TEXT NOT NULL CHECK (sexo IN ('M', 'F', 'NAO_INFORMADO')),
    der                 TEXT,
    dib                 TEXT,
    pbc_marco           TEXT NOT NULL DEFAULT 'DER',
    pbc_data            TEXT,
    tipo_beneficio      TEXT NOT NULL DEFAULT 'NAO_INFORMADO',
    data_fato_gerador   TEXT,
    observacoes         TEXT,
    criado_em           TEXT NOT NULL,
    atualizado_em       TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS vinculos (
    id                  INTEGER PRIMARY KEY AUTOINCREMENT,
    cliente_id          INTEGER NOT NULL,
    categoria           TEXT NOT NULL DEFAULT 'COMUM',
    empregador          TEXT,
    cnpj                TEXT,
    nit_pis_pasep       TEXT,
    cargo_funcao        TEXT,
    cbo                 TEXT,
    data_inicio         TEXT NOT NULL,
    data_fim            TEXT,
    tipo_filiado        TEXT,
    especie_beneficio   TEXT,
    situacao_beneficio  TEXT,
    sequencia_cnis      INTEGER,
    confianca_extracao  TEXT,
    indicador_cnis      TEXT,
    descricao_indicador TEXT,
    especial_grau       INTEGER CHECK (especial_grau IN (15, 20, 25) OR especial_grau IS NULL),
    especial_conversao_confirmada INTEGER NOT NULL DEFAULT 0 CHECK (especial_conversao_confirmada IN (0, 1)),
    especial_reconhecimento_confirmado INTEGER NOT NULL DEFAULT 0 CHECK (especial_reconhecimento_confirmado IN (0, 1)),
    rural               INTEGER NOT NULL DEFAULT 0 CHECK (rural IN (0, 1)),
    magisterio          INTEGER NOT NULL DEFAULT 0 CHECK (magisterio IN (0, 1)),
    pcd                 INTEGER NOT NULL DEFAULT 0 CHECK (pcd IN (0, 1)),
    incluir_calculo     INTEGER NOT NULL DEFAULT 1 CHECK (incluir_calculo IN (0, 1)),
    status_revisao      TEXT NOT NULL DEFAULT 'NAO_REVISADO',
    observacoes         TEXT,
    criado_em           TEXT NOT NULL,
    atualizado_em       TEXT NOT NULL,
    FOREIGN KEY (cliente_id) REFERENCES clientes(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS regras_transicao_anuais (
    ano                 INTEGER NOT NULL,
    sexo                TEXT NOT NULL CHECK (sexo IN ('M', 'F')),
    pontos_minimos      TEXT NOT NULL,
    idade_progressiva   TEXT NOT NULL,
    tempo_minimo_anos   INTEGER NOT NULL,
    vigencia_inicio     TEXT NOT NULL,
    vigencia_fim        TEXT NOT NULL,
    fundamento_legal    TEXT NOT NULL,
    conjunto_id         INTEGER NOT NULL,
    fonte_id            INTEGER NOT NULL,
    fonte_legal_id      INTEGER NOT NULL,
    observacoes         TEXT,
    PRIMARY KEY (ano, sexo),
    FOREIGN KEY (conjunto_id) REFERENCES conjuntos_referencia(id),
    FOREIGN KEY (fonte_id) REFERENCES fontes_dados(id),
    FOREIGN KEY (fonte_legal_id) REFERENCES fontes_dados(id)
);

CREATE TABLE IF NOT EXISTS remuneracoes (
    id                  INTEGER PRIMARY KEY AUTOINCREMENT,
    cliente_id          INTEGER NOT NULL,
    vinculo_id          INTEGER,
    sequencia_cnis      INTEGER,
    competencia         TEXT NOT NULL,
    valor_centavos      INTEGER NOT NULL CHECK (valor_centavos >= 0),
    indicador_cnis      TEXT,
    origem              TEXT NOT NULL DEFAULT 'MANUAL',
    status_validacao    TEXT NOT NULL DEFAULT 'PENDENTE',
    descartar           INTEGER NOT NULL DEFAULT 0 CHECK (descartar IN (0, 1)),
    salario_contribuicao_ausente INTEGER NOT NULL DEFAULT 0 CHECK (salario_contribuicao_ausente IN (0, 1)),
    carencia_confirmada INTEGER NOT NULL DEFAULT 0 CHECK (carencia_confirmada IN (0, 1)),
    observacoes         TEXT,
    criado_em           TEXT NOT NULL,
    atualizado_em       TEXT NOT NULL,
    FOREIGN KEY (cliente_id) REFERENCES clientes(id) ON DELETE CASCADE,
    FOREIGN KEY (vinculo_id) REFERENCES vinculos(id) ON DELETE SET NULL
);

CREATE TABLE IF NOT EXISTS documentos_cnis (
    id                  INTEGER PRIMARY KEY AUTOINCREMENT,
    cliente_id          INTEGER NOT NULL,
    nome_arquivo        TEXT NOT NULL,
    caminho_arquivo     TEXT NOT NULL,
    sha256              TEXT NOT NULL,
    importado_em        TEXT NOT NULL,
    status_leitura      TEXT NOT NULL DEFAULT 'AGUARDANDO',
    mensagem_leitura    TEXT,
    dados_extraidos_json TEXT,
    FOREIGN KEY (cliente_id) REFERENCES clientes(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS calculos (
    id                  INTEGER PRIMARY KEY AUTOINCREMENT,
    cliente_id          INTEGER NOT NULL,
    nome_calculo        TEXT NOT NULL,
    der                 TEXT,
    data_referencia     TEXT NOT NULL,
    versao_motor        TEXT NOT NULL,
    resultado_json      TEXT NOT NULL,
    criado_em           TEXT NOT NULL,
    FOREIGN KEY (cliente_id) REFERENCES clientes(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS estudos_calculo (
    id                  INTEGER PRIMARY KEY AUTOINCREMENT,
    cliente_id          INTEGER,
    titulo              TEXT NOT NULL,
    tipo_calculo        TEXT NOT NULL DEFAULT 'CONCESSAO_RGPS'
                        CHECK (tipo_calculo IN ('CONCESSAO_RGPS', 'PLANEJAMENTO', 'REVISAO', 'ESTUDO_AVULSO')),
    status              TEXT NOT NULL DEFAULT 'RASCUNHO'
                        CHECK (status IN ('RASCUNHO', 'EM_ANALISE', 'CONCLUIDO', 'ARQUIVADO')),
    data_referencia     TEXT NOT NULL,
    der                 TEXT,
    versao_motor        TEXT NOT NULL,
    parametros_json     TEXT NOT NULL,
    snapshot_json       TEXT NOT NULL,
    resultado_json      TEXT,
    snapshot_sha256     TEXT NOT NULL,
    criado_em           TEXT NOT NULL,
    atualizado_em       TEXT NOT NULL,
    FOREIGN KEY (cliente_id) REFERENCES clientes(id) ON DELETE SET NULL
);
CREATE INDEX IF NOT EXISTS idx_estudos_calculo_cliente
    ON estudos_calculo(cliente_id, atualizado_em DESC);
CREATE INDEX IF NOT EXISTS idx_estudos_calculo_status
    ON estudos_calculo(status, atualizado_em DESC);

CREATE TABLE IF NOT EXISTS estudos_calculo_versoes (
    id                  INTEGER PRIMARY KEY AUTOINCREMENT,
    estudo_id           INTEGER NOT NULL,
    numero_versao       INTEGER NOT NULL,
    motivo              TEXT NOT NULL,
    parametros_json     TEXT NOT NULL,
    snapshot_json       TEXT NOT NULL,
    snapshot_sha256     TEXT NOT NULL,
    criado_em           TEXT NOT NULL,
    UNIQUE (estudo_id, numero_versao),
    FOREIGN KEY (estudo_id) REFERENCES estudos_calculo(id) ON DELETE CASCADE
);
CREATE INDEX IF NOT EXISTS idx_estudos_calculo_versoes_estudo
    ON estudos_calculo_versoes(estudo_id, numero_versao DESC);

CREATE TABLE IF NOT EXISTS configuracoes (
    chave               TEXT PRIMARY KEY,
    valor               TEXT NOT NULL,
    atualizado_em       TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS historico_alteracoes (
    id                  INTEGER PRIMARY KEY AUTOINCREMENT,
    tabela              TEXT NOT NULL,
    registro_id         INTEGER NOT NULL,
    acao                TEXT NOT NULL,
    antes_json          TEXT,
    depois_json         TEXT,
    alterado_em         TEXT NOT NULL,
    usuario             TEXT
);


CREATE TABLE IF NOT EXISTS documentos_atividade_especial (
    id                  INTEGER PRIMARY KEY AUTOINCREMENT,
    vinculo_id          INTEGER NOT NULL,
    tipo_documento      TEXT NOT NULL CHECK (tipo_documento IN ('PPP', 'LTCAT', 'FORMULARIO_ANTIGO', 'LAUDO_JUDICIAL', 'PGR', 'PPRA', 'OUTRO')),
    identificacao       TEXT NOT NULL,
    emissor             TEXT,
    data_emissao        TEXT,
    periodo_inicio      TEXT,
    periodo_fim         TEXT,
    agente_nocivo       TEXT,
    criterio_avaliacao  TEXT NOT NULL DEFAULT 'NAO_INFORMADO' CHECK (criterio_avaliacao IN ('NAO_INFORMADO', 'QUANTITATIVO', 'QUALITATIVO')),
    intensidade_concentracao TEXT,
    unidade_medida      TEXT,
    metodologia         TEXT,
    exposicao_habitual_permanente TEXT NOT NULL DEFAULT 'NAO_INFORMADO' CHECK (exposicao_habitual_permanente IN ('NAO_INFORMADO', 'SIM', 'NAO')),
    epi_epc_resumo      TEXT,
    responsavel_tecnico TEXT,
    registro_profissional TEXT,
    status_conferencia  TEXT NOT NULL DEFAULT 'PENDENTE' CHECK (status_conferencia IN ('PENDENTE', 'METADADOS_CONFERIDOS', 'DIVERGENCIA')),
    observacoes         TEXT,
    criado_em           TEXT NOT NULL,
    atualizado_em       TEXT NOT NULL,
    FOREIGN KEY (vinculo_id) REFERENCES vinculos(id) ON DELETE CASCADE,
    CHECK (periodo_inicio IS NULL OR periodo_fim IS NULL OR periodo_fim >= periodo_inicio)
);

CREATE INDEX IF NOT EXISTS idx_documentos_especial_vinculo
    ON documentos_atividade_especial (vinculo_id, periodo_inicio, id);

CREATE INDEX IF NOT EXISTS idx_vinculos_cliente_datas
    ON vinculos (cliente_id, data_inicio, data_fim);
CREATE INDEX IF NOT EXISTS idx_remuneracoes_cliente_competencia
    ON remuneracoes (cliente_id, competencia);
CREATE INDEX IF NOT EXISTS idx_calculos_cliente_data
    ON calculos (cliente_id, criado_em DESC);
CREATE INDEX IF NOT EXISTS idx_tabua_ano_sexo_idade
    ON tabua_mortalidade (ano_tabu, sexo, idade);
"""


class Database:
    """Camada de acesso ao SQLite, com caminhos e transações controlados."""

    def __init__(self, db_path: Optional[str | Path] = None) -> None:
        self.db_path = Path(db_path).expanduser().resolve() if db_path else self.default_db_path()

    @staticmethod
    def default_db_path() -> Path:
        explicit_path = os.getenv("SIMULADOR_PREV_DB_PATH")
        if explicit_path:
            return Path(explicit_path).expanduser().resolve()

        explicit_dir = os.getenv("SIMULADOR_PREV_DB_DIR")
        if explicit_dir:
            base_dir = Path(explicit_dir).expanduser()
        elif sys.platform == "win32":
            base_dir = Path(os.getenv("LOCALAPPDATA", Path.home() / "AppData" / "Local"))
            base_dir = base_dir / APP_FOLDER
        elif sys.platform == "darwin":
            base_dir = Path.home() / "Library" / "Application Support" / APP_FOLDER
        else:
            base_dir = Path.home() / ".local" / "share" / APP_FOLDER
        return (base_dir / DB_FILENAME).resolve()

    def _connect(self) -> sqlite3.Connection:
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(str(self.db_path), timeout=15.0)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        conn.execute("PRAGMA busy_timeout = 15000")
        conn.execute("PRAGMA journal_mode = WAL")
        conn.execute("PRAGMA synchronous = NORMAL")
        return conn

    @contextmanager
    def connection(self) -> Iterator[sqlite3.Connection]:
        """Abre uma conexão, confirma a transação ou desfaz em caso de erro."""
        conn = self._connect()
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    @staticmethod
    def _ensure_optional_columns(conn: sqlite3.Connection) -> None:
        """Migrações aditivas para campos introduzidos após a primeira versão.

        Não remove nem sobrescreve dados do usuário.
        """
        additions = {
            "remuneracoes": {
                "sequencia_cnis": "INTEGER",
                "data_pagamento": "TEXT",
                "valor_contribuicao_centavos": "INTEGER",
                "tipo_lancamento": "TEXT NOT NULL DEFAULT 'REMUNERACAO'",
                "salario_contribuicao_ausente": "INTEGER NOT NULL DEFAULT 0 CHECK (salario_contribuicao_ausente IN (0, 1))",
                "carencia_confirmada": "INTEGER NOT NULL DEFAULT 0 CHECK (carencia_confirmada IN (0, 1))",
                "aliquota_bps": "INTEGER",
                "categoria_contribuicao": "TEXT",
                "plano_contribuicao": "TEXT",
            },
            "clientes": {
                "nit_pis_pasep": "TEXT",
                "pbc_marco": "TEXT NOT NULL DEFAULT 'DER'",
                "pbc_data": "TEXT",
                "tipo_beneficio": "TEXT NOT NULL DEFAULT 'NAO_INFORMADO'",
                "data_fato_gerador": "TEXT",
            },
            "vinculos": {
                "cargo_funcao": "TEXT",
                "cbo": "TEXT",
                "especie_beneficio": "TEXT",
                "situacao_beneficio": "TEXT",
                "sequencia_cnis": "INTEGER",
                "confianca_extracao": "TEXT",
                "especial_conversao_confirmada": "INTEGER NOT NULL DEFAULT 0 CHECK (especial_conversao_confirmada IN (0, 1))",
                "especial_reconhecimento_confirmado": "INTEGER NOT NULL DEFAULT 0 CHECK (especial_reconhecimento_confirmado IN (0, 1))",
            }
        }
        for table, columns in additions.items():
            existing = {row[1] for row in conn.execute(f"PRAGMA table_info({table})").fetchall()}
            for name, sql_type in columns.items():
                if name not in existing:
                    conn.execute(f"ALTER TABLE {table} ADD COLUMN {name} {sql_type}")

    def initialize(self, seed: bool = True) -> Path:
        """Cria o esquema, aplica migrações aditivas e insere amostras idempotentes."""
        with self.connection() as conn:
            conn.executescript(SCHEMA_SQL)
            self._ensure_optional_columns(conn)
            # Migração aditiva: preserva os estudos da versão 13 como versão 1.
            # O hash é recalculado sobre os bytes JSON já armazenados, sem reescrever
            # a fotografia nem alterar o cadastro do segurado.
            legacy_studies = conn.execute(
                """SELECT s.id, s.parametros_json, s.snapshot_json
                   FROM estudos_calculo s
                   LEFT JOIN estudos_calculo_versoes v ON v.estudo_id=s.id
                   WHERE v.id IS NULL"""
            ).fetchall()
            for legacy in legacy_studies:
                parameters_raw = str(legacy["parametros_json"])
                snapshot_raw = str(legacy["snapshot_json"])
                fingerprint = hashlib.sha256(
                    (parameters_raw + "\n" + snapshot_raw).encode("utf-8")
                ).hexdigest()
                conn.execute(
                    """INSERT INTO estudos_calculo_versoes
                       (estudo_id, numero_versao, motivo, parametros_json,
                        snapshot_json, snapshot_sha256, criado_em)
                       SELECT id, 1, 'MIGRACAO_SCHEMA_14', parametros_json,
                              snapshot_json, ?, criado_em
                       FROM estudos_calculo WHERE id=?""",
                    (fingerprint, int(legacy["id"])),
                )
            conn.execute(
                "INSERT OR IGNORE INTO schema_migrations (version, applied_at) VALUES (?, ?)",
                (SCHEMA_VERSION, self._now()),
            )
            conn.execute(
                "INSERT OR REPLACE INTO app_meta (chave, valor) VALUES (?, ?)",
                ("schema_version", str(SCHEMA_VERSION)),
            )
            conn.execute(
                "INSERT OR IGNORE INTO configuracoes (chave, valor, atualizado_em) VALUES (?, ?, ?)",
                ("escritorio_nome", json.dumps("Meu Escritório", ensure_ascii=False), self._now()),
            )
            conn.execute(
                "INSERT OR IGNORE INTO configuracoes (chave, valor, atualizado_em) VALUES (?, ?, ?)",
                ("moeda", json.dumps("BRL"), self._now()),
            )
            if seed:
                self._seed_reference_data(conn)
        return self.db_path

    @staticmethod
    def _now() -> str:
        return datetime.now(timezone.utc).replace(microsecond=0).isoformat()

    @staticmethod
    def _month_date(competencia: str) -> date:
        if not re.fullmatch(r"\d{4}-\d{2}", competencia):
            raise ValueError("Competência inválida. Use o formato AAAA-MM.")
        year, month = map(int, competencia.split("-"))
        return date(year, month, 1)

    @staticmethod
    def _date_iso(value: str, field_name: str) -> str:
        raw = str(value or "").strip()
        if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", raw):
            raise ValueError(f"{field_name} deve estar no formato AAAA-MM-DD (ISO estrito).")
        try:
            return date.fromisoformat(raw).isoformat()
        except (TypeError, ValueError) as exc:
            raise ValueError(f"{field_name} contém uma data inválida no formato AAAA-MM-DD.") from exc

    @staticmethod
    def _cpf_digits(cpf: str) -> str:
        digits = re.sub(r"\D", "", cpf or "")
        if len(digits) != 11:
            raise ValueError("CPF deve conter 11 dígitos.")
        return digits

    @staticmethod
    def money_to_cents(value: int | float | str) -> int:
        """Converte valor em reais para centavos, evitando guardar dinheiro em float."""
        from decimal import Decimal, InvalidOperation, ROUND_HALF_UP

        raw = str(value).strip().replace("R$", "").replace(" ", "")
        if "," in raw:
            raw = raw.replace(".", "").replace(",", ".")
        try:
            amount = Decimal(raw)
        except InvalidOperation as exc:
            raise ValueError("Valor monetário inválido.") from exc
        if amount < 0:
            raise ValueError("Valor monetário não pode ser negativo.")
        return int((amount * 100).quantize(Decimal("1"), rounding=ROUND_HALF_UP))

    @staticmethod
    def cents_to_reais(value: int) -> str:
        from decimal import Decimal

        amount = Decimal(int(value)) / Decimal(100)
        return f"R$ {amount:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")

    def _insert_source(self, conn: sqlite3.Connection, code: str) -> int:
        source = SOURCES[code]
        conn.execute(
            """INSERT OR IGNORE INTO fontes_dados
               (codigo, orgao, titulo, url, data_publicacao, data_consulta, oficial, observacoes)
               VALUES (?, ?, ?, ?, ?, ?, 1, ?)""",
            (
                code,
                source["orgao"],
                source["titulo"],
                source["url"],
                source.get("data_publicacao"),
                DATA_ACESSO,
                source.get("observacoes"),
            ),
        )
        row = conn.execute("SELECT id FROM fontes_dados WHERE codigo = ?", (code,)).fetchone()
        if row is None:
            raise RuntimeError(f"Não foi possível registrar a fonte {code}.")
        return int(row["id"])

    def _insert_dataset(
        self,
        conn: sqlite3.Connection,
        *,
        code: str,
        version: str,
        description: str,
        data_type: str,
        period_start: str,
        period_end: str,
        source_id: int,
        notes: str,
    ) -> int:
        checksum = hashlib.sha256(f"{code}|{version}|{description}".encode("utf-8")).hexdigest()
        conn.execute(
            """INSERT OR IGNORE INTO conjuntos_referencia
               (codigo, versao, descricao, tipo, periodo_inicio, periodo_fim,
                completo, status, fonte_id, importado_em, checksum, observacoes)
               VALUES (?, ?, ?, ?, ?, ?, 0, 'AMOSTRA_OFICIAL_INCOMPLETA', ?, ?, ?, ?)""",
            (
                code,
                version,
                description,
                data_type,
                period_start,
                period_end,
                source_id,
                self._now(),
                checksum,
                notes,
            ),
        )
        row = conn.execute(
            "SELECT id FROM conjuntos_referencia WHERE codigo = ? AND versao = ?",
            (code, version),
        ).fetchone()
        if row is None:
            raise RuntimeError(f"Não foi possível registrar o conjunto {code}.")
        return int(row["id"])

    def _seed_reference_data(self, conn: sqlite3.Connection) -> None:
        source_ids = {code: self._insert_source(conn, code) for code in SOURCES}

        inpc_set = self._insert_dataset(
            conn,
            code="INPC_BR_MENSAL",
            version="2024-2025_amostra_v1",
            description="INPC Brasil — número-índice e variação mensal, amostra 2024-2025",
            data_type="INPC_MENSAL",
            period_start="2024-01",
            period_end="2025-12",
            source_id=source_ids["IBGE_INPC_2025"],
            notes="Amostra oficial limitada a 24 competências. Não cobre 07/1994 até a DER e não deve ser usada isoladamente para RMI.",
        )
        for competencia, numero_indice, variacao in INPC_RECORDS:
            conn.execute(
                """INSERT OR IGNORE INTO inpc_mensal
                   (competencia, numero_indice, variacao_mensal, base_indice,
                    conjunto_id, fonte_id, observacoes)
                   VALUES (?, ?, ?, '1993-12=100', ?, ?, ?)""",
                (
                    competencia,
                    numero_indice,
                    variacao,
                    inpc_set,
                    source_ids["IBGE_INPC_2025"],
                    "Amostra de série oficial IBGE; não representa a série completa.",
                ),
            )

        min_set = self._insert_dataset(
            conn,
            code="SALARIO_MINIMO_BR",
            version="2023-2026_amostra_v1",
            description="Salário mínimo nacional — valores mensais de 2023 a 2026",
            data_type="SALARIO_MINIMO",
            period_start="2023-01",
            period_end="2026-12",
            source_id=source_ids["MPS_SALARIO_MINIMO_AEPS"],
            notes="Valores oficiais para 2023-2025 (AEPS/MPS) e 2026 (Decreto 12.797/2025). A série histórica anterior a 2023 não está incluída.",
        )
        for year in range(2023, 2027):
            for month in range(1, 13):
                if year == 2023:
                    reais = 1302.00 if month <= 4 else 1320.00
                    source_code = "MPS_SALARIO_MINIMO_AEPS"
                    legal_basis = "AEPS 2025, indicador 47.1; valores de 2023"
                elif year == 2024:
                    reais = 1412.00
                    source_code = "MPS_SALARIO_MINIMO_AEPS"
                    legal_basis = "Decreto nº 11.864/2023; tabela AEPS 2025, indicador 47.1"
                elif year == 2025:
                    reais = 1518.00
                    source_code = "MPS_SALARIO_MINIMO_AEPS"
                    legal_basis = "Decreto nº 12.342/2024; tabela AEPS 2025, indicador 47.1"
                else:
                    reais = 1621.00
                    source_code = "PLANALTO_MINIMO_2026"
                    legal_basis = "Decreto nº 12.797/2025, vigente desde 01/01/2026"

                conn.execute(
                    """INSERT OR IGNORE INTO salario_minimo
                       (competencia, valor_centavos, conjunto_id, fonte_id, fundamento_legal)
                       VALUES (?, ?, ?, ?, ?)""",
                    (
                        f"{year:04d}-{month:02d}",
                        int(round(reais * 100)),
                        min_set,
                        source_ids[source_code],
                        legal_basis,
                    ),
                )

        teto_set = self._insert_dataset(
            conn,
            code="TETO_RGPS",
            version="2025-2026_amostra_v1",
            description="Teto mensal do RGPS — valores vigentes em 2025 e 2026",
            data_type="TETO_RGPS",
            period_start="2025-01",
            period_end="2026-12",
            source_id=source_ids["MPS_TETO_2026"],
            notes="Somente competências de 2025 e 2026; série de tetos anteriores não incluída.",
        )
        for year, reais, source_code, basis in [
            (2025, 8157.41, "MPS_TETO_2025", "Portaria Interministerial MPS/MF nº 6/2025"),
            (2026, 8475.55, "MPS_TETO_2026", "Portaria Interministerial MPS/MF nº 13/2026"),
        ]:
            for month in range(1, 13):
                conn.execute(
                    """INSERT OR IGNORE INTO teto_rgps
                       (competencia, valor_centavos, conjunto_id, fonte_id, fundamento_legal)
                       VALUES (?, ?, ?, ?, ?)""",
                    (
                        f"{year:04d}-{month:02d}",
                        int(round(reais * 100)),
                        teto_set,
                        source_ids[source_code],
                        basis,
                    ),
                )

        mortality_set = self._insert_dataset(
            conn,
            code="TABUA_IBGE_MORTALIDADE",
            version="2024_amostra_v1",
            description="Tábua completa de mortalidade IBGE 2024 — amostra de E(x) por sexo",
            data_type="TABUA_MORTALIDADE",
            period_start="2024",
            period_end="2024",
            source_id=source_ids["IBGE_TABUA_2024"],
            notes="Amostra de 8 pontos (idades 55, 60, 65 e 70 para cada sexo). Para fator previdenciário, importar a tábua integral da idade exata antes de calcular.",
        )
        for year_tab, sex, age, expectation in MORTALITY_RECORDS:
            conn.execute(
                """INSERT OR IGNORE INTO tabua_mortalidade
                   (ano_tabu, sexo, idade, expectativa_vida, conjunto_id, fonte_id)
                   VALUES (?, ?, ?, ?, ?, ?)""",
                (year_tab, sex, age, expectation, mortality_set, source_ids["IBGE_TABUA_2024"]),
            )

        transition_set = self._insert_dataset(
            conn,
            code="TRANSICAO_RGPS_ANUAL",
            version="2026-2033_v1",
            description="Progressão anual das regras de pontos e idade mínima progressiva do RGPS",
            data_type="REGRAS_TRANSICAO_ANUAL",
            period_start="2026",
            period_end="2033",
            source_id=source_ids["MPS_REGRAS_2027"],
            notes="Cronograma oficial de requisitos anuais, com fundamento nos arts. 15 e 16 da EC 103/2019. Não substitui o exame das demais condições de cada benefício.",
        )
        conn.execute(
            "UPDATE conjuntos_referencia SET completo=1, status='CRONOGRAMA_OFICIAL_2026_2033' WHERE id=?",
            (transition_set,),
        )
        for year in range(2026, 2034):
            points_f = min(100, 93 + (year - 2026))
            points_m = min(105, 103 + (year - 2026))
            age_f = min(62, Decimal("59.5") + Decimal("0.5") * Decimal(year - 2026))
            age_m = min(65, Decimal("64.5") + Decimal("0.5") * Decimal(year - 2026))
            for sex, points, age, min_years in [
                ("F", points_f, age_f, 30),
                ("M", points_m, age_m, 35),
            ]:
                conn.execute(
                    """INSERT OR IGNORE INTO regras_transicao_anuais
                       (ano, sexo, pontos_minimos, idade_progressiva, tempo_minimo_anos,
                        vigencia_inicio, vigencia_fim, fundamento_legal, conjunto_id, fonte_id, fonte_legal_id, observacoes)
                       VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                    (
                        year, sex, str(points), str(age), min_years,
                        f"{year:04d}-01-01", f"{year:04d}-12-31",
                        "Emenda Constitucional nº 103/2019, arts. 15 e 16; escalonamento anual do RGPS.",
                        transition_set, source_ids["MPS_REGRAS_2027"], source_ids["EC103_2019"],
                        "Requisito anual registrado para uso na prévia. Verificar os demais requisitos e a situação individual.",
                    ),
                )
        # Atualiza as bases mensais necessárias a carência e à aplicação do teto.
        # Os conjuntos são versionados e substituem as amostras antigas, sem apagar o histórico.
        seed_historico_oficial(
            conn,
            source_ids=source_ids,
            insert_dataset=self._insert_dataset,
        )

    # ------------------------------------------------------------------
    # Operações de clientes
    # ------------------------------------------------------------------
    def add_client(
        self,
        *,
        nome: str,
        cpf: str,
        data_nascimento: str,
        sexo: str,
        nit_pis_pasep: Optional[str] = None,
        der: Optional[str] = None,
        dib: Optional[str] = None,
        pbc_marco: str = "DER",
        pbc_data: Optional[str] = None,
        tipo_beneficio: str = "NAO_INFORMADO",
        data_fato_gerador: Optional[str] = None,
        observacoes: Optional[str] = None,
    ) -> int:
        nome = (nome or "").strip()
        if not nome:
            raise ValueError("Nome do cliente é obrigatório.")
        cpf_digits = self._cpf_digits(cpf)
        nit_digits = re.sub(r"\D", "", str(nit_pis_pasep or "")) or None
        if nit_digits is not None and len(nit_digits) not in {10, 11}:
            raise ValueError("PIS/PASEP/NIT deve conter 10 ou 11 dígitos, quando informado.")
        nascimento = self._date_iso(data_nascimento, "Data de nascimento")
        if sexo not in {"M", "F", "NAO_INFORMADO"}:
            raise ValueError("Sexo deve ser M, F ou NAO_INFORMADO.")
        der_iso = self._date_iso(der, "DER") if der else None
        dib_iso = self._date_iso(dib, "DIB") if dib else None
        pbc_marco_clean = str(pbc_marco or "DER").strip().upper()
        if pbc_marco_clean not in PBC_MARCOS_VALIDOS:
            raise ValueError("Marco do PBC inválido.")
        pbc_data_iso = self._date_iso(pbc_data, "Data do marco do PBC") if pbc_data else None
        tipo_beneficio_clean = str(tipo_beneficio or "NAO_INFORMADO").strip().upper()
        if tipo_beneficio_clean not in TIPOS_BENEFICIO_CLIENTE:
            raise ValueError("Tipo de benefício inválido.")
        data_fato_gerador_iso = (
            self._date_iso(data_fato_gerador, "Data do fato gerador")
            if data_fato_gerador else None
        )
        if pbc_marco_clean in PBC_DATAS_LEGAIS:
            expected_date = PBC_DATAS_LEGAIS[pbc_marco_clean]
            if pbc_data_iso and pbc_data_iso != expected_date:
                raise ValueError("A data do direito adquirido deve corresponder à data legal do marco selecionado.")
            pbc_data_iso = expected_date
        if pbc_marco_clean == "DER":
            pbc_data_iso = None
        now = self._now()
        with self.connection() as conn:
            cursor = conn.execute(
                """INSERT INTO clientes
                   (nome, cpf, nit_pis_pasep, data_nascimento, sexo, der, dib, pbc_marco, pbc_data,
                    tipo_beneficio, data_fato_gerador, observacoes, criado_em, atualizado_em)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (nome, cpf_digits, nit_digits, nascimento, sexo, der_iso, dib_iso,
                 pbc_marco_clean, pbc_data_iso, tipo_beneficio_clean,
                 data_fato_gerador_iso, observacoes, now, now),
            )
            return int(cursor.lastrowid)

    def update_client(self, client_id: int, **fields: Any) -> None:
        allowed = {
            "nome", "cpf", "nit_pis_pasep", "data_nascimento", "sexo", "der", "dib",
            "pbc_marco", "pbc_data", "tipo_beneficio", "data_fato_gerador",
            "observacoes",
        }
        unknown = set(fields) - allowed
        if unknown:
            raise ValueError(f"Campos não permitidos: {', '.join(sorted(unknown))}")
        if not fields:
            return
        cleaned = dict(fields)
        if "nome" in cleaned:
            cleaned["nome"] = (cleaned["nome"] or "").strip()
            if not cleaned["nome"]:
                raise ValueError("Nome do cliente não pode ficar vazio.")
        if "cpf" in cleaned:
            cleaned["cpf"] = self._cpf_digits(cleaned["cpf"])
        if "nit_pis_pasep" in cleaned:
            nit_digits = re.sub(r"\D", "", str(cleaned["nit_pis_pasep"] or ""))
            if nit_digits and len(nit_digits) not in {10, 11}:
                raise ValueError("PIS/PASEP/NIT deve conter 10 ou 11 dígitos, quando informado.")
            cleaned["nit_pis_pasep"] = nit_digits or None
        if "data_nascimento" in cleaned:
            cleaned["data_nascimento"] = self._date_iso(cleaned["data_nascimento"], "Data de nascimento")
        if "sexo" in cleaned and cleaned["sexo"] not in {"M", "F", "NAO_INFORMADO"}:
            raise ValueError("Sexo deve ser M, F ou NAO_INFORMADO.")
        for field in ("der", "dib", "pbc_data", "data_fato_gerador"):
            if field in cleaned and cleaned[field]:
                label = "Data do marco do PBC" if field == "pbc_data" else field.upper()
                cleaned[field] = self._date_iso(cleaned[field], label)
        if "tipo_beneficio" in cleaned:
            cleaned["tipo_beneficio"] = str(cleaned["tipo_beneficio"] or "NAO_INFORMADO").strip().upper()
            if cleaned["tipo_beneficio"] not in TIPOS_BENEFICIO_CLIENTE:
                raise ValueError("Tipo de benefício inválido.")
        if "pbc_marco" in cleaned:
            cleaned["pbc_marco"] = str(cleaned["pbc_marco"] or "DER").strip().upper()
            if cleaned["pbc_marco"] not in PBC_MARCOS_VALIDOS:
                raise ValueError("Marco do PBC inválido.")
            if cleaned["pbc_marco"] in PBC_DATAS_LEGAIS:
                expected_date = PBC_DATAS_LEGAIS[cleaned["pbc_marco"]]
                if cleaned.get("pbc_data") and cleaned["pbc_data"] != expected_date:
                    raise ValueError("A data do direito adquirido deve corresponder à data legal do marco selecionado.")
                cleaned["pbc_data"] = expected_date
            elif cleaned["pbc_marco"] == "DER":
                cleaned["pbc_data"] = None
        elif "pbc_data" in cleaned:
            existing = self.get_client(client_id) or {}
            marco = existing.get("pbc_marco") or "DER"
            if marco in PBC_DATAS_LEGAIS and cleaned["pbc_data"] != PBC_DATAS_LEGAIS[marco]:
                raise ValueError("A data do direito adquirido deve corresponder à data legal do marco selecionado.")
            if marco == "DER":
                cleaned["pbc_data"] = None
        cleaned["atualizado_em"] = self._now()
        assignments = ", ".join(f"{key} = ?" for key in cleaned)
        values = list(cleaned.values()) + [int(client_id)]
        with self.connection() as conn:
            cursor = conn.execute(f"UPDATE clientes SET {assignments} WHERE id = ?", values)
            if cursor.rowcount == 0:
                raise LookupError("Cliente não encontrado.")

    def get_client(self, client_id: int) -> Optional[dict[str, Any]]:
        with self.connection() as conn:
            row = conn.execute("SELECT * FROM clientes WHERE id = ?", (int(client_id),)).fetchone()
            return dict(row) if row else None

    def list_clients(self, search: str = "") -> list[dict[str, Any]]:
        search = (search or "").strip()
        with self.connection() as conn:
            if search:
                digits = re.sub(r"\D", "", search)
                rows = conn.execute(
                    """SELECT * FROM clientes
                       WHERE nome LIKE ? OR cpf LIKE ? OR nit_pis_pasep LIKE ?
                       ORDER BY nome COLLATE NOCASE""",
                    (f"%{search}%", f"%{digits}%", f"%{digits}%"),
                ).fetchall()
            else:
                rows = conn.execute("SELECT * FROM clientes ORDER BY nome COLLATE NOCASE").fetchall()
            return [dict(row) for row in rows]

    def delete_client(self, client_id: int) -> None:
        with self.connection() as conn:
            cursor = conn.execute("DELETE FROM clientes WHERE id = ?", (int(client_id),))
            if cursor.rowcount == 0:
                raise LookupError("Cliente não encontrado.")

    def validate_client_vinculo(self, client_id: int, vinculo_id: Optional[int]) -> Optional[int]:
        """Confere que o vínculo escolhido pertence ao cliente antes de associar remuneração."""
        if vinculo_id is None or str(vinculo_id).strip() == "":
            return None
        try:
            link_id = int(vinculo_id)
            owner_id = int(client_id)
        except (TypeError, ValueError) as exc:
            raise ValueError("Identificador de cliente ou vínculo inválido.") from exc
        if link_id <= 0 or owner_id <= 0:
            raise ValueError("Identificador de cliente ou vínculo inválido.")
        with self.connection() as conn:
            row = conn.execute(
                "SELECT 1 FROM vinculos WHERE id=? AND cliente_id=?",
                (link_id, owner_id),
            ).fetchone()
        if row is None:
            raise ValueError("O vínculo selecionado não pertence ao cliente atual ou não existe. Escolha um vínculo deste cliente ou deixe sem associação.")
        return link_id

    def update_remuneration_review_status(
        self,
        client_id: int,
        remuneration_ids: list[int] | tuple[int, ...],
        status: str,
        *,
        updated_at: Optional[str] = None,
    ) -> dict[str, Any]:
        """Atualiza o estado de revisão de várias competências em uma única transação auditada.

        A operação é limitada ao cliente informado. Ao marcar como REVISADO, registros
        sem salário de contribuição legível são preservados como pendentes.
        """
        if isinstance(client_id, bool):
            raise ValueError("Identificador de cliente inválido.")
        try:
            owner_id = int(client_id)
        except (TypeError, ValueError) as exc:
            raise ValueError("Identificador de cliente inválido.") from exc
        if owner_id <= 0:
            raise ValueError("Identificador de cliente inválido.")

        target_status = str(status or "").strip().upper()
        if target_status not in {"REVISADO", "PENDENTE_CONFERENCIA"}:
            raise ValueError("Situação de revisão inválida.")

        if not isinstance(remuneration_ids, (list, tuple)):
            raise ValueError("Informe uma lista de competências para revisão.")
        normalized_ids: list[int] = []
        for value in remuneration_ids:
            if isinstance(value, bool):
                raise ValueError("Identificador de competência inválido.")
            try:
                record_id = int(value)
            except (TypeError, ValueError) as exc:
                raise ValueError("Identificador de competência inválido.") from exc
            if record_id <= 0:
                raise ValueError("Identificador de competência inválido.")
            if record_id not in normalized_ids:
                normalized_ids.append(record_id)
        if not normalized_ids:
            raise ValueError("Selecione ao menos uma competência.")

        timestamp = str(updated_at or self._now()).strip()
        if not timestamp:
            raise ValueError("Data e hora da revisão são obrigatórias.")

        placeholders = ",".join("?" for _ in normalized_ids)
        updated_ids: list[int] = []
        unchanged = 0
        missing_salary = 0
        with self.connection() as conn:
            rows = conn.execute(
                f"SELECT * FROM remuneracoes WHERE cliente_id=? AND id IN ({placeholders})",
                [owner_id, *normalized_ids],
            ).fetchall()
            by_id = {int(row["id"]): dict(row) for row in rows}
            if set(by_id) != set(normalized_ids):
                raise ValueError(
                    "Uma ou mais competências não pertencem ao cliente atual ou não existem. "
                    "Nenhuma alteração foi aplicada."
                )

            for record_id in normalized_ids:
                before = by_id[record_id]
                if target_status == "REVISADO" and bool(before.get("salario_contribuicao_ausente")):
                    missing_salary += 1
                    continue
                if str(before.get("status_validacao") or "PENDENTE") == target_status:
                    unchanged += 1
                    continue

                conn.execute(
                    "UPDATE remuneracoes SET status_validacao=?, atualizado_em=? WHERE id=? AND cliente_id=?",
                    (target_status, timestamp, record_id, owner_id),
                )
                after = dict(before)
                after["status_validacao"] = target_status
                after["atualizado_em"] = timestamp
                conn.execute(
                    """INSERT INTO historico_alteracoes
                       (tabela, registro_id, acao, antes_json, depois_json, alterado_em, usuario)
                       VALUES ('remuneracoes', ?, 'REVISAO_MANUAL', ?, ?, ?, 'USUARIO_INTERFACE')""",
                    (
                        record_id,
                        json.dumps(before, ensure_ascii=False, sort_keys=True),
                        json.dumps(after, ensure_ascii=False, sort_keys=True),
                        timestamp,
                    ),
                )
                updated_ids.append(record_id)

        return {
            "solicitadas": len(normalized_ids),
            "atualizadas": len(updated_ids),
            "sem_alteracao": unchanged,
            "ignoradas_salario_ausente": missing_salary,
            "ids_atualizados": updated_ids,
        }

    # ------------------------------------------------------------------
    # Documentação técnica de atividade especial (registro, não enquadramento)
    # ------------------------------------------------------------------
    @staticmethod
    def _normalize_special_document_fields(fields: dict[str, Any]) -> dict[str, Any]:
        allowed = {
            "tipo_documento", "identificacao", "emissor", "data_emissao",
            "periodo_inicio", "periodo_fim", "agente_nocivo", "criterio_avaliacao",
            "intensidade_concentracao", "unidade_medida", "metodologia",
            "exposicao_habitual_permanente", "epi_epc_resumo", "responsavel_tecnico",
            "registro_profissional", "status_conferencia", "observacoes",
        }
        unknown = set(fields) - allowed
        if unknown:
            raise ValueError(f"Campos de documento especial não permitidos: {', '.join(sorted(unknown))}")

        defaults: dict[str, Any] = {
            "tipo_documento": "PPP",
            "identificacao": "",
            "emissor": None,
            "data_emissao": None,
            "periodo_inicio": None,
            "periodo_fim": None,
            "agente_nocivo": None,
            "criterio_avaliacao": "NAO_INFORMADO",
            "intensidade_concentracao": None,
            "unidade_medida": None,
            "metodologia": None,
            "exposicao_habitual_permanente": "NAO_INFORMADO",
            "epi_epc_resumo": None,
            "responsavel_tecnico": None,
            "registro_profissional": None,
            "status_conferencia": "PENDENTE",
            "observacoes": None,
        }
        defaults.update(fields)
        text_fields = allowed - {"data_emissao", "periodo_inicio", "periodo_fim"}
        clean: dict[str, Any] = {}
        for key in text_fields:
            value = defaults.get(key)
            clean[key] = str(value).strip() if value is not None and str(value).strip() else None

        clean["tipo_documento"] = str(clean["tipo_documento"] or "").upper()
        clean["identificacao"] = str(clean["identificacao"] or "").strip()
        clean["criterio_avaliacao"] = str(clean["criterio_avaliacao"] or "NAO_INFORMADO").upper()
        clean["exposicao_habitual_permanente"] = str(
            clean["exposicao_habitual_permanente"] or "NAO_INFORMADO"
        ).upper()
        clean["status_conferencia"] = str(clean["status_conferencia"] or "PENDENTE").upper()

        allowed_types = {"PPP", "LTCAT", "FORMULARIO_ANTIGO", "LAUDO_JUDICIAL", "PGR", "PPRA", "OUTRO"}
        if clean["tipo_documento"] not in allowed_types:
            raise ValueError("Tipo de documento técnico inválido.")
        if not clean["identificacao"]:
            raise ValueError("Informe a identificação do documento (nome, número ou referência).")
        if clean["criterio_avaliacao"] not in {"NAO_INFORMADO", "QUANTITATIVO", "QUALITATIVO"}:
            raise ValueError("Critério de avaliação inválido.")
        if clean["exposicao_habitual_permanente"] not in {"NAO_INFORMADO", "SIM", "NAO"}:
            raise ValueError("Informação de habitualidade/permanência inválida.")
        if clean["status_conferencia"] not in {"PENDENTE", "METADADOS_CONFERIDOS", "DIVERGENCIA"}:
            raise ValueError("Status de conferência documental inválido.")

        for key, label in (
            ("data_emissao", "Data de emissão"),
            ("periodo_inicio", "Início do período analisado"),
            ("periodo_fim", "Fim do período analisado"),
        ):
            value = defaults.get(key)
            clean[key] = Database._date_iso(str(value), label) if value else None
        if clean["periodo_inicio"] and clean["periodo_fim"]:
            if clean["periodo_fim"] < clean["periodo_inicio"]:
                raise ValueError("O fim do período analisado não pode anteceder o início.")
        return clean

    def add_special_document(self, client_id: int, vinculo_id: int, **fields: Any) -> int:
        """Registra metadados de documento técnico sem reconhecer exposição ou tempo."""
        clean = self._normalize_special_document_fields(fields)
        with self.connection() as conn:
            link = conn.execute(
                "SELECT id FROM vinculos WHERE id=? AND cliente_id=?",
                (int(vinculo_id), int(client_id)),
            ).fetchone()
            if link is None:
                raise LookupError("Vínculo não encontrado para o cliente selecionado.")
            now = self._now()
            clean["criado_em"] = now
            clean["atualizado_em"] = now
            columns = list(clean)
            cursor = conn.execute(
                f"INSERT INTO documentos_atividade_especial (vinculo_id, {', '.join(columns)}) "
                f"VALUES (?, {', '.join('?' for _ in range(len(columns)))})",
                [int(vinculo_id), *[clean[key] for key in columns]],
            )
            document_id = int(cursor.lastrowid)
            after_row = conn.execute(
                "SELECT * FROM documentos_atividade_especial WHERE id=?",
                (document_id,),
            ).fetchone()
            conn.execute(
                """INSERT INTO historico_alteracoes
                   (tabela, registro_id, acao, antes_json, depois_json, alterado_em, usuario)
                   VALUES ('documentos_atividade_especial', ?, 'REGISTRO_DOCUMENTAL', NULL, ?, ?, 'USUARIO_INTERFACE')""",
                (document_id, json.dumps(dict(after_row), ensure_ascii=False, sort_keys=True), now),
            )
            return document_id

    def list_special_documents(self, client_id: int, vinculo_id: int) -> list[dict[str, Any]]:
        """Lista documentos técnicos apenas quando o vínculo pertence ao cliente."""
        with self.connection() as conn:
            link = conn.execute(
                "SELECT id FROM vinculos WHERE id=? AND cliente_id=?",
                (int(vinculo_id), int(client_id)),
            ).fetchone()
            if link is None:
                raise LookupError("Vínculo não encontrado para o cliente selecionado.")
            rows = conn.execute(
                """SELECT * FROM documentos_atividade_especial
                   WHERE vinculo_id=? ORDER BY COALESCE(periodo_inicio, data_emissao, criado_em), id""",
                (int(vinculo_id),),
            ).fetchall()
            return [dict(row) for row in rows]

    def list_special_documents_for_client(self, client_id: int) -> list[dict[str, Any]]:
        """Lista registros técnicos dos vínculos pertencentes ao cliente informado."""
        with self.connection() as conn:
            rows = conn.execute(
                """SELECT d.*, v.id AS link_id
                   FROM documentos_atividade_especial d
                   JOIN vinculos v ON v.id=d.vinculo_id
                   WHERE v.cliente_id=?
                   ORDER BY v.data_inicio, v.id, d.periodo_inicio, d.id""",
                (int(client_id),),
            ).fetchall()
            return [dict(row) for row in rows]

    def update_special_document(
        self, client_id: int, vinculo_id: int, document_id: int, **fields: Any,
    ) -> None:
        """Atualiza metadados e registra antes/depois, sem efeito sobre cálculos."""
        if not fields:
            return
        with self.connection() as conn:
            row = conn.execute(
                """SELECT d.* FROM documentos_atividade_especial d
                   JOIN vinculos v ON v.id=d.vinculo_id
                   WHERE d.id=? AND d.vinculo_id=? AND v.cliente_id=?""",
                (int(document_id), int(vinculo_id), int(client_id)),
            ).fetchone()
            if row is None:
                raise LookupError("Documento técnico não encontrado para este vínculo.")
            before = dict(row)
            current = {
                key: before[key] for key in (
                    "tipo_documento", "identificacao", "emissor", "data_emissao",
                    "periodo_inicio", "periodo_fim", "agente_nocivo", "criterio_avaliacao",
                    "intensidade_concentracao", "unidade_medida", "metodologia",
                    "exposicao_habitual_permanente", "epi_epc_resumo", "responsavel_tecnico",
                    "registro_profissional", "status_conferencia", "observacoes",
                )
            }
            current.update(fields)
            clean = self._normalize_special_document_fields(current)
            clean["atualizado_em"] = self._now()
            assignments = ", ".join(f"{key}=?" for key in clean)
            conn.execute(
                f"UPDATE documentos_atividade_especial SET {assignments} WHERE id=?",
                [*clean.values(), int(document_id)],
            )
            after_row = conn.execute(
                "SELECT * FROM documentos_atividade_especial WHERE id=?",
                (int(document_id),),
            ).fetchone()
            conn.execute(
                """INSERT INTO historico_alteracoes
                   (tabela, registro_id, acao, antes_json, depois_json, alterado_em, usuario)
                   VALUES ('documentos_atividade_especial', ?, 'ATUALIZACAO_DOCUMENTAL', ?, ?, ?, 'USUARIO_INTERFACE')""",
                (
                    int(document_id),
                    json.dumps(before, ensure_ascii=False, sort_keys=True),
                    json.dumps(dict(after_row), ensure_ascii=False, sort_keys=True),
                    self._now(),
                ),
            )

    def delete_special_document(self, client_id: int, vinculo_id: int, document_id: int) -> None:
        """Exclui um documento técnico do vínculo, preservando trilha de auditoria."""
        with self.connection() as conn:
            row = conn.execute(
                """SELECT d.* FROM documentos_atividade_especial d
                   JOIN vinculos v ON v.id=d.vinculo_id
                   WHERE d.id=? AND d.vinculo_id=? AND v.cliente_id=?""",
                (int(document_id), int(vinculo_id), int(client_id)),
            ).fetchone()
            if row is None:
                raise LookupError("Documento técnico não encontrado para este vínculo.")
            before = dict(row)
            now = self._now()
            conn.execute(
                "DELETE FROM documentos_atividade_especial WHERE id=?",
                (int(document_id),),
            )
            conn.execute(
                """INSERT INTO historico_alteracoes
                   (tabela, registro_id, acao, antes_json, depois_json, alterado_em, usuario)
                   VALUES ('documentos_atividade_especial', ?, 'EXCLUSAO_DOCUMENTAL', ?, NULL, ?, 'USUARIO_INTERFACE')""",
                (int(document_id), json.dumps(before, ensure_ascii=False, sort_keys=True), now),
            )

    def save_calculation(
        self,
        client_id: int,
        nome_calculo: str,
        der: Optional[str],
        data_referencia: str,
        versao_motor: str,
        resultado: dict[str, Any],
    ) -> int:
        """Guarda uma fotografia JSON imutável da prévia do cliente informado."""
        name = str(nome_calculo or "").strip()
        version = str(versao_motor or "").strip()
        if not name:
            raise ValueError("Informe um nome para o planejamento.")
        if not version:
            raise ValueError("A versão do motor de cálculo é obrigatória.")
        reference = self._date_iso(data_referencia, "Data de referência")
        der_iso = self._date_iso(der, "DER") if der else None
        if not isinstance(resultado, dict):
            raise ValueError("O resultado do planejamento deve ser um objeto JSON.")

        try:
            payload = json.dumps(
                resultado,
                ensure_ascii=False,
                sort_keys=True,
                separators=(",", ":"),
                allow_nan=False,
            )
        except (TypeError, ValueError) as exc:
            raise ValueError("O resultado contém informações que não podem ser armazenadas em JSON.") from exc

        with self.connection() as conn:
            cursor = conn.execute(
                """INSERT INTO calculos
                   (cliente_id, nome_calculo, der, data_referencia, versao_motor, resultado_json, criado_em)
                   VALUES (?, ?, ?, ?, ?, ?, ?)""",
                (int(client_id), name, der_iso, reference, version, payload, self._now()),
            )
            return int(cursor.lastrowid)

    def list_calculations(self, client_id: int) -> list[dict[str, Any]]:
        """Lista fotografias do planejamento mais recentes primeiro."""
        with self.connection() as conn:
            rows = conn.execute(
                """SELECT id, cliente_id, nome_calculo, der, data_referencia,
                          versao_motor, resultado_json, criado_em
                   FROM calculos
                   WHERE cliente_id = ?
                   ORDER BY criado_em DESC, id DESC""",
                (int(client_id),),
            ).fetchall()

        records: list[dict[str, Any]] = []
        for row in rows:
            item = dict(row)
            item["resultado"] = json.loads(item.pop("resultado_json"))
            records.append(item)
        return records

    def delete_calculation(self, client_id: int, calculation_id: int) -> None:
        """Exclui somente uma fotografia do histórico pertencente ao cliente informado."""
        with self.connection() as conn:
            cursor = conn.execute(
                "DELETE FROM calculos WHERE id = ? AND cliente_id = ?",
                (int(calculation_id), int(client_id)),
            )
            if cursor.rowcount == 0:
                raise LookupError("Planejamento não encontrado para este cliente.")

    @staticmethod
    def _encode_json_object(value: Any, label: str) -> str:
        if not isinstance(value, dict):
            raise ValueError(f"{label} deve ser um objeto.")
        try:
            return json.dumps(
                value,
                ensure_ascii=False,
                sort_keys=True,
                separators=(",", ":"),
                allow_nan=False,
            )
        except (TypeError, ValueError) as exc:
            raise ValueError(f"{label} contém valores não serializáveis em JSON.") from exc

    @staticmethod
    def _decode_calculation_study(row: sqlite3.Row | dict[str, Any]) -> dict[str, Any]:
        item = dict(row)
        parameters_raw = str(item.pop("parametros_json"))
        snapshot_raw = str(item.pop("snapshot_json"))
        result_raw = item.pop("resultado_json")
        item["parametros"] = json.loads(parameters_raw)
        item["snapshot"] = json.loads(snapshot_raw)
        item["resultado"] = json.loads(result_raw) if result_raw else None
        expected = hashlib.sha256(
            (parameters_raw + "\n" + snapshot_raw).encode("utf-8")
        ).hexdigest()
        item["snapshot_integrity_ok"] = expected == str(item.get("snapshot_sha256") or "")
        return item

    def capture_calculation_snapshot(self, client_id: int) -> dict[str, Any]:
        """Captura perfil previdenciário, vínculos, salários e documentos sem CPF.

        A fotografia é independente dos registros de origem: edições posteriores
        no cadastro não reescrevem o estudo salvo.
        """
        with self.connection() as conn:
            client = conn.execute(
                """SELECT id, data_nascimento, sexo, der, dib, pbc_marco, pbc_data,
                          tipo_beneficio, data_fato_gerador
                   FROM clientes WHERE id=?""",
                (int(client_id),),
            ).fetchone()
            if not client:
                raise LookupError("Cliente não encontrado para capturar a fotografia do cálculo.")
            links = [dict(row) for row in conn.execute(
                "SELECT * FROM vinculos WHERE cliente_id=? ORDER BY data_inicio, id",
                (int(client_id),),
            ).fetchall()]
            remunerations = [dict(row) for row in conn.execute(
                "SELECT * FROM remuneracoes WHERE cliente_id=? ORDER BY competencia, id",
                (int(client_id),),
            ).fetchall()]
            special_documents = [dict(row) for row in conn.execute(
                """SELECT d.*, v.id AS link_id, v.id AS vinculo_id_origem
                   FROM documentos_atividade_especial d
                   JOIN vinculos v ON v.id=d.vinculo_id
                   WHERE v.cliente_id=?
                   ORDER BY v.data_inicio, v.id, d.periodo_inicio, d.id""",
                (int(client_id),),
            ).fetchall()]
        return {
            "formato_snapshot": 1,
            "origem": "CADASTRO_LOCAL",
            "cliente_id": int(client_id),
            "capturado_em": self._now(),
            "segurado": {
                "data_nascimento": client["data_nascimento"],
                "sexo": client["sexo"],
                "der": client["der"],
                "dib": client["dib"],
                "pbc_marco": client["pbc_marco"],
                "pbc_data": client["pbc_data"],
                "tipo_beneficio": client["tipo_beneficio"],
                "data_fato_gerador": client["data_fato_gerador"],
            },
            "vinculos": links,
            "remuneracoes": remunerations,
            "documentos_atividade_especial": special_documents,
        }

    def create_calculation_study(
        self,
        *,
        titulo: str,
        data_referencia: str,
        versao_motor: str,
        parametros: dict[str, Any],
        snapshot: dict[str, Any],
        cliente_id: Optional[int] = None,
        der: Optional[str] = None,
        tipo_calculo: str = "CONCESSAO_RGPS",
    ) -> int:
        """Cria um estudo com fotografia própria, associado ou não a um cliente."""
        title = str(titulo or "").strip()
        version = str(versao_motor or "").strip()
        kind = str(tipo_calculo or "CONCESSAO_RGPS").strip().upper()
        if not title:
            raise ValueError("Informe o título do estudo.")
        if len(title) > 160:
            raise ValueError("O título do estudo deve ter no máximo 160 caracteres.")
        if not version:
            raise ValueError("A versão do motor de cálculo é obrigatória.")
        if kind not in {"CONCESSAO_RGPS", "PLANEJAMENTO", "REVISAO", "ESTUDO_AVULSO"}:
            raise ValueError("Tipo de estudo inválido.")
        if int(cliente_id or 0) < 0:
            raise ValueError("Identificador de cliente inválido.")
        client_id = int(cliente_id) if cliente_id is not None else None
        reference = self._date_iso(data_referencia, "Data de referência")
        der_iso = self._date_iso(der, "DER") if der else None
        parameters_payload = self._encode_json_object(parametros, "Parâmetros do estudo")
        snapshot_payload = self._encode_json_object(snapshot, "Fotografia de dados")
        if int(snapshot.get("formato_snapshot") or 0) != 1:
            raise ValueError("Formato de fotografia não suportado.")
        if not isinstance(snapshot.get("segurado"), dict):
            raise ValueError("A fotografia precisa conter os dados previdenciários do segurado.")
        if not isinstance(snapshot.get("vinculos"), list) or not isinstance(snapshot.get("remuneracoes"), list):
            raise ValueError("A fotografia precisa conter listas de vínculos e remunerações.")
        snapshot_client_id = snapshot.get("cliente_id")
        if client_id is None and snapshot_client_id is not None:
            raise ValueError("Estudo avulso não pode conter identificador de cliente.")
        if client_id is not None:
            if snapshot_client_id is not None and int(snapshot_client_id) != client_id:
                raise ValueError("A fotografia pertence a outro cliente.")
        if client_id is not None:
            with self.connection() as conn:
                exists = conn.execute(
                    "SELECT 1 FROM clientes WHERE id=?", (client_id,)
                ).fetchone()
                if not exists:
                    raise LookupError("Cliente não encontrado para associar ao estudo.")

        fingerprint = hashlib.sha256(
            (parameters_payload + "\n" + snapshot_payload).encode("utf-8")
        ).hexdigest()
        now = self._now()
        with self.connection() as conn:
            cursor = conn.execute(
                """INSERT INTO estudos_calculo
                   (cliente_id, titulo, tipo_calculo, status, data_referencia, der,
                    versao_motor, parametros_json, snapshot_json, resultado_json,
                    snapshot_sha256, criado_em, atualizado_em)
                   VALUES (?, ?, ?, 'RASCUNHO', ?, ?, ?, ?, ?, NULL, ?, ?, ?)""",
                (
                    client_id, title, kind, reference, der_iso, version,
                    parameters_payload, snapshot_payload, fingerprint, now, now,
                ),
            )
            study_id = int(cursor.lastrowid)
            conn.execute(
                """INSERT INTO estudos_calculo_versoes
                   (estudo_id, numero_versao, motivo, parametros_json,
                    snapshot_json, snapshot_sha256, criado_em)
                   VALUES (?, 1, 'CRIACAO_ESTUDO', ?, ?, ?, ?)""",
                (study_id, parameters_payload, snapshot_payload, fingerprint, now),
            )
            conn.execute(
                """INSERT INTO historico_alteracoes
                   (tabela, registro_id, acao, antes_json, depois_json, alterado_em, usuario)
                   VALUES ('estudos_calculo', ?, 'CRIACAO_ESTUDO', NULL, ?, ?, 'USUARIO_INTERFACE')""",
                (
                    study_id,
                    json.dumps({
                        "cliente_id": client_id,
                        "titulo": title,
                        "tipo_calculo": kind,
                        "snapshot_sha256": fingerprint,
                        "versao": 1,
                    }, ensure_ascii=False, sort_keys=True),
                    now,
                ),
            )
            return study_id

    def get_calculation_study(self, study_id: int) -> dict[str, Any]:
        with self.connection() as conn:
            row = conn.execute(
                "SELECT * FROM estudos_calculo WHERE id=?", (int(study_id),)
            ).fetchone()
        if not row:
            raise LookupError("Estudo de cálculo não encontrado.")
        return self._decode_calculation_study(row)

    def list_calculation_study_versions(self, study_id: int) -> list[dict[str, Any]]:
        """Retorna versões anteriores do estudo, sem expor ou alterar o cadastro original."""
        with self.connection() as conn:
            exists = conn.execute(
                "SELECT 1 FROM estudos_calculo WHERE id=?", (int(study_id),)
            ).fetchone()
            if not exists:
                raise LookupError("Estudo de cálculo não encontrado.")
            rows = conn.execute(
                """SELECT numero_versao, motivo, parametros_json, snapshot_json,
                          snapshot_sha256, criado_em
                   FROM estudos_calculo_versoes
                   WHERE estudo_id=? ORDER BY numero_versao DESC""",
                (int(study_id),),
            ).fetchall()
        versions: list[dict[str, Any]] = []
        for row in rows:
            parameters_raw = str(row["parametros_json"])
            snapshot_raw = str(row["snapshot_json"])
            calculated_hash = hashlib.sha256(
                (parameters_raw + "\n" + snapshot_raw).encode("utf-8")
            ).hexdigest()
            versions.append({
                "numero_versao": int(row["numero_versao"]),
                "motivo": str(row["motivo"]),
                "parametros": json.loads(parameters_raw),
                "snapshot": json.loads(snapshot_raw),
                "snapshot_sha256": str(row["snapshot_sha256"]),
                "integridade_ok": calculated_hash == str(row["snapshot_sha256"]),
                "criado_em": str(row["criado_em"]),
            })
        return versions

    def update_calculation_study_inputs(
        self,
        study_id: int,
        snapshot: dict[str, Any],
        *,
        expected_sha256: str,
        motivo: str = "Edição dos vínculos e remunerações",
    ) -> str:
        """Salva nova fotografia versionada com controle de concorrência e validação estrutural.

        A alteração atinge apenas estudos_calculo. As tabelas clientes, vinculos,
        remuneracoes e documentos do cadastro nunca são atualizadas por este método.
        """
        if not isinstance(snapshot, dict) or int(snapshot.get("formato_snapshot") or 0) != 1:
            raise ValueError("Formato de fotografia não suportado.")
        if not isinstance(snapshot.get("segurado"), dict):
            raise ValueError("A fotografia precisa conter os dados previdenciários do segurado.")
        links = snapshot.get("vinculos")
        remunerations = snapshot.get("remuneracoes")
        documents = snapshot.get("documentos_atividade_especial") or []
        if not isinstance(links, list) or not isinstance(remunerations, list):
            raise ValueError("A fotografia precisa conter listas de vínculos e remunerações.")
        if not isinstance(documents, list):
            raise ValueError("A lista de documentos técnicos da fotografia é inválida.")

        reason = str(motivo or "").strip()
        if not reason or len(reason) > 240:
            raise ValueError("Informe o motivo da alteração (até 240 caracteres).")

        # Valida IDs e datas de vínculos sem restringir indicadores/categorias
        # desconhecidos extraídos do CNIS: a informação original deve ser preservada.
        link_ids: set[int] = set()
        for index, link in enumerate(links, start=1):
            if not isinstance(link, dict):
                raise ValueError(f"Vínculo {index}: registro inválido.")
            try:
                link_id = int(link.get("id"))
            except (TypeError, ValueError) as exc:
                raise ValueError(f"Vínculo {index}: identificador inválido.") from exc
            if link_id == 0 or link_id in link_ids:
                raise ValueError(f"Vínculo {index}: identificador repetido ou inválido.")
            link_ids.add(link_id)
            start = self._date_iso(str(link.get("data_inicio") or ""), f"Vínculo {index} — data inicial")
            end = self._date_iso(str(link.get("data_fim") or ""), f"Vínculo {index} — data final") if link.get("data_fim") else None
            if end and end < start:
                raise ValueError(f"Vínculo {index}: a data final antecede a data inicial.")
            link["data_inicio"] = start
            link["data_fim"] = end
            category = str(link.get("categoria") or "").strip().upper()
            if not category or len(category) > 50:
                raise ValueError(f"Vínculo {index}: informe uma categoria válida.")
            link["categoria"] = category
            if link.get("incluir_calculo") not in (0, 1, False, True):
                raise ValueError(f"Vínculo {index}: indicador de inclusão inválido.")
            conversion_selected = link.get("especial_conversao_confirmada", 0)
            if conversion_selected not in (0, 1, False, True):
                raise ValueError(f"Vínculo {index}: opção de conversão especial inválida.")
            conversion_selected = int(bool(conversion_selected))
            if conversion_selected:
                if category != "ESPECIAL":
                    raise ValueError(
                        f"Vínculo {index}: a conversão só pode ser selecionada em categoria ESPECIAL."
                    )
                if link.get("especial_grau") not in (15, 20, 25, "15", "20", "25"):
                    raise ValueError(
                        f"Vínculo {index}: informe o grau especial de 15, 20 ou 25 anos antes de converter."
                    )
            link["especial_conversao_confirmada"] = conversion_selected
            recognition_selected = link.get("especial_reconhecimento_confirmado", 0)
            if recognition_selected not in (0, 1, False, True):
                raise ValueError(f"Vínculo {index}: opção de reconhecimento especial inválida.")
            recognition_selected = int(bool(recognition_selected))
            if recognition_selected:
                if category != "ESPECIAL":
                    raise ValueError(
                        f"Vínculo {index}: o reconhecimento especial só pode ser selecionado em categoria ESPECIAL."
                    )
                if link.get("especial_grau") not in (15, 20, 25, "15", "20", "25"):
                    raise ValueError(
                        f"Vínculo {index}: informe o grau especial de 15, 20 ou 25 anos antes de confirmar o reconhecimento."
                    )
            link["especial_reconhecimento_confirmado"] = recognition_selected

        salary_ids: set[int] = set()
        for index, salary in enumerate(remunerations, start=1):
            if not isinstance(salary, dict):
                raise ValueError(f"Remuneração {index}: registro inválido.")
            try:
                salary_id = int(salary.get("id"))
            except (TypeError, ValueError) as exc:
                raise ValueError(f"Remuneração {index}: identificador inválido.") from exc
            if salary_id == 0 or salary_id in salary_ids:
                raise ValueError(f"Remuneração {index}: identificador repetido ou inválido.")
            salary_ids.add(salary_id)
            competency = str(salary.get("competencia") or "")
            self._month_date(competency)
            amount = salary.get("valor_centavos")
            if isinstance(amount, bool) or not isinstance(amount, int) or amount < 0:
                raise ValueError(f"Remuneração {index}: valor em centavos inválido.")
            salary_link_id = salary.get("vinculo_id")
            if salary_link_id is not None:
                try:
                    salary_link_id = int(salary_link_id)
                except (TypeError, ValueError) as exc:
                    raise ValueError(f"Remuneração {index}: vínculo associado inválido.") from exc
                if salary_link_id not in link_ids:
                    raise ValueError(
                        f"Remuneração {index}: o vínculo associado não existe nesta fotografia."
                    )
                salary["vinculo_id"] = salary_link_id
            if salary.get("descartar") not in (0, 1, False, True):
                raise ValueError(f"Remuneração {index}: marcação de descarte inválida.")
            if salary.get("salario_contribuicao_ausente") not in (0, 1, False, True):
                raise ValueError(f"Remuneração {index}: marcação de salário ausente inválida.")
            carencia_confirmada = salary.get("carencia_confirmada", 0)
            if carencia_confirmada not in (0, 1, False, True):
                raise ValueError(f"Remuneração {index}: confirmação específica de carência inválida.")
            salary["carencia_confirmada"] = int(bool(carencia_confirmada))

        for index, document in enumerate(documents, start=1):
            if not isinstance(document, dict):
                raise ValueError(f"Documento técnico {index}: registro inválido.")
            document_link_id = document.get("link_id") or document.get("vinculo_id")
            if document_link_id is None or int(document_link_id) not in link_ids:
                raise ValueError(
                    f"Documento técnico {index}: o vínculo associado não existe nesta fotografia."
                )

        snapshot_payload = self._encode_json_object(snapshot, "Fotografia de dados")
        now = self._now()
        with self.connection() as conn:
            row = conn.execute(
                "SELECT * FROM estudos_calculo WHERE id=?", (int(study_id),)
            ).fetchone()
            if not row:
                raise LookupError("Estudo de cálculo não encontrado.")
            old_parameters = str(row["parametros_json"])
            old_snapshot = str(row["snapshot_json"])
            current_hash = hashlib.sha256(
                (old_parameters + "\n" + old_snapshot).encode("utf-8")
            ).hexdigest()
            if current_hash != str(row["snapshot_sha256"] or ""):
                raise ValueError("A fotografia atual está divergente. Edição bloqueada por segurança.")
            if not expected_sha256 or str(expected_sha256) != current_hash:
                raise RuntimeError(
                    "O estudo foi alterado em outra operação. Recarregue a fotografia antes de salvar."
                )
            old_snapshot_object = json.loads(old_snapshot)
            if snapshot.get("cliente_id") != old_snapshot_object.get("cliente_id"):
                raise ValueError("A edição não pode trocar a associação original do estudo.")
            if snapshot.get("origem") != old_snapshot_object.get("origem"):
                raise ValueError("A edição não pode trocar a origem da fotografia.")
            current_version = conn.execute(
                "SELECT COALESCE(MAX(numero_versao), 0) AS versao FROM estudos_calculo_versoes WHERE estudo_id=?",
                (int(study_id),),
            ).fetchone()
            next_version = int(current_version["versao"] or 0) + 1
            new_hash = hashlib.sha256(
                (old_parameters + "\n" + snapshot_payload).encode("utf-8")
            ).hexdigest()
            conn.execute(
                """INSERT INTO estudos_calculo_versoes
                   (estudo_id, numero_versao, motivo, parametros_json,
                    snapshot_json, snapshot_sha256, criado_em)
                   VALUES (?, ?, ?, ?, ?, ?, ?)""",
                (
                    int(study_id), next_version, reason, old_parameters,
                    snapshot_payload, new_hash, now,
                ),
            )
            conn.execute(
                """UPDATE estudos_calculo
                   SET snapshot_json=?, snapshot_sha256=?, resultado_json=NULL,
                       status='RASCUNHO', atualizado_em=?
                   WHERE id=?""",
                (snapshot_payload, new_hash, now, int(study_id)),
            )
            after_row = conn.execute(
                "SELECT * FROM estudos_calculo WHERE id=?", (int(study_id),)
            ).fetchone()
            conn.execute(
                """INSERT INTO historico_alteracoes
                   (tabela, registro_id, acao, antes_json, depois_json, alterado_em, usuario)
                   VALUES ('estudos_calculo', ?, 'NOVA_VERSAO_ENTRADAS', ?, ?, ?, 'USUARIO_INTERFACE')""",
                (
                    int(study_id),
                    json.dumps({
                        "snapshot_sha256": current_hash,
                        "versao_anterior": next_version - 1,
                    }, ensure_ascii=False, sort_keys=True),
                    json.dumps({
                        "snapshot_sha256": new_hash,
                        "versao": next_version,
                        "motivo": reason,
                        "resultado_anterior_invalidado": True,
                    }, ensure_ascii=False, sort_keys=True),
                    now,
                ),
            )
        return new_hash

    def list_calculation_studies(
        self,
        cliente_id: Optional[int] = None,
        *,
        incluir_arquivados: bool = True,
    ) -> list[dict[str, Any]]:
        clauses: list[str] = []
        parameters: list[Any] = []
        if cliente_id is not None:
            clauses.append("cliente_id=?")
            parameters.append(int(cliente_id))
        if not incluir_arquivados:
            clauses.append("status <> 'ARQUIVADO'")
        where = " WHERE " + " AND ".join(clauses) if clauses else ""
        with self.connection() as conn:
            rows = conn.execute(
                f"""SELECT * FROM estudos_calculo{where}
                    ORDER BY atualizado_em DESC, id DESC""",
                parameters,
            ).fetchall()
        return [self._decode_calculation_study(row) for row in rows]

    def update_calculation_study(
        self,
        study_id: int,
        *,
        titulo: Optional[str] = None,
        status: Optional[str] = None,
    ) -> None:
        """Atualiza metadados sem permitir sobrescrever a fotografia original."""
        updates: dict[str, Any] = {}
        if titulo is not None:
            value = str(titulo).strip()
            if not value or len(value) > 160:
                raise ValueError("O título deve conter de 1 a 160 caracteres.")
            updates["titulo"] = value
        allowed_statuses = {"RASCUNHO", "EM_ANALISE", "CONCLUIDO", "ARQUIVADO"}
        if status is not None:
            value = str(status).strip().upper()
            if value not in allowed_statuses:
                raise ValueError("Situação do estudo inválida.")
            updates["status"] = value
        if not updates:
            return
        updates["atualizado_em"] = self._now()
        with self.connection() as conn:
            before_row = conn.execute(
                "SELECT * FROM estudos_calculo WHERE id=?", (int(study_id),)
            ).fetchone()
            if not before_row:
                raise LookupError("Estudo de cálculo não encontrado.")
            before = dict(before_row)
            assignments = ", ".join(f"{field}=?" for field in updates)
            conn.execute(
                f"UPDATE estudos_calculo SET {assignments} WHERE id=?",
                (*updates.values(), int(study_id)),
            )
            after_row = conn.execute(
                "SELECT * FROM estudos_calculo WHERE id=?", (int(study_id),)
            ).fetchone()
            conn.execute(
                """INSERT INTO historico_alteracoes
                   (tabela, registro_id, acao, antes_json, depois_json, alterado_em, usuario)
                   VALUES ('estudos_calculo', ?, 'ATUALIZACAO_METADADOS', ?, ?, ?, 'USUARIO_INTERFACE')""",
                (
                    int(study_id),
                    json.dumps(before, ensure_ascii=False, sort_keys=True),
                    json.dumps(dict(after_row), ensure_ascii=False, sort_keys=True),
                    updates["atualizado_em"],
                ),
            )

    def save_calculation_study_result(
        self,
        study_id: int,
        resultado: dict[str, Any],
        *,
        status: str = "CONCLUIDO",
    ) -> None:
        """Registra o resultado de uma execução sem alterar os dados de entrada congelados."""
        if status not in {"EM_ANALISE", "CONCLUIDO"}:
            raise ValueError("Status de resultado inválido.")
        result_payload = self._encode_json_object(resultado, "Resultado do estudo")
        now = self._now()
        with self.connection() as conn:
            row = conn.execute(
                "SELECT id FROM estudos_calculo WHERE id=?", (int(study_id),)
            ).fetchone()
            if not row:
                raise LookupError("Estudo de cálculo não encontrado.")
            conn.execute(
                """UPDATE estudos_calculo
                   SET resultado_json=?, status=?, atualizado_em=? WHERE id=?""",
                (result_payload, status, now, int(study_id)),
            )

    def delete_calculation_study(self, study_id: int) -> None:
        """Exclui apenas o estudo selecionado; nunca exclui cadastro ou documentos."""
        with self.connection() as conn:
            row = conn.execute(
                "SELECT * FROM estudos_calculo WHERE id=?", (int(study_id),)
            ).fetchone()
            if not row:
                raise LookupError("Estudo de cálculo não encontrado.")
            now = self._now()
            conn.execute(
                """INSERT INTO historico_alteracoes
                   (tabela, registro_id, acao, antes_json, depois_json, alterado_em, usuario)
                   VALUES ('estudos_calculo', ?, 'EXCLUSAO_ESTUDO', ?, NULL, ?, 'USUARIO_INTERFACE')""",
                (
                    int(study_id),
                    json.dumps(dict(row), ensure_ascii=False, sort_keys=True),
                    now,
                ),
            )
            conn.execute("DELETE FROM estudos_calculo WHERE id=?", (int(study_id),))


    # ------------------------------------------------------------------
    # Consultas às tabelas oficiais/amostrais
    # ------------------------------------------------------------------
    def get_inpc(self, competencia: str) -> Optional[dict[str, Any]]:
        self._month_date(competencia)
        with self.connection() as conn:
            row = conn.execute(
                "SELECT * FROM inpc_mensal WHERE competencia = ?", (competencia,)
            ).fetchone()
            return dict(row) if row else None

    def list_inpc(self, inicio: Optional[str] = None, fim: Optional[str] = None) -> list[dict[str, Any]]:
        clauses: list[str] = []
        params: list[Any] = []
        if inicio:
            self._month_date(inicio)
            clauses.append("competencia >= ?")
            params.append(inicio)
        if fim:
            self._month_date(fim)
            clauses.append("competencia <= ?")
            params.append(fim)
        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        with self.connection() as conn:
            rows = conn.execute(
                f"SELECT * FROM inpc_mensal {where} ORDER BY competencia", params
            ).fetchall()
            return [dict(row) for row in rows]

    @staticmethod
    def _validar_centavos_oficiais(value: Any, tabela: str, competencia: str) -> int:
        """Lê valor oficial sem truncar frações ou aceitar base monetária inválida."""
        if value is None or isinstance(value, bool):
            raise ValueError(
                f"Valor de {tabela} inválido na competência {competencia}: "
                "esperado inteiro positivo em centavos."
            )
        try:
            parsed = Decimal(str(value).strip())
        except (InvalidOperation, TypeError, ValueError) as exc:
            raise ValueError(
                f"Valor de {tabela} inválido na competência {competencia}: "
                "esperado inteiro positivo em centavos."
            ) from exc
        if (
            not parsed.is_finite()
            or parsed <= 0
            or parsed != parsed.to_integral_value()
        ):
            raise ValueError(
                f"Valor de {tabela} inválido na competência {competencia}: "
                "esperado inteiro positivo em centavos."
            )
        return int(parsed)

    def get_salario_minimo(self, competencia: str) -> Optional[int]:
        self._month_date(competencia)
        with self.connection() as conn:
            row = conn.execute(
                "SELECT valor_centavos FROM salario_minimo WHERE competencia = ?",
                (competencia,),
            ).fetchone()
            if row is None:
                return None
            return self._validar_centavos_oficiais(
                row["valor_centavos"], "salário mínimo", competencia
            )

    def get_teto_rgps(self, competencia: str) -> Optional[int]:
        self._month_date(competencia)
        with self.connection() as conn:
            row = conn.execute(
                "SELECT valor_centavos FROM teto_rgps WHERE competencia = ?",
                (competencia,),
            ).fetchone()
            if row is None:
                return None
            return self._validar_centavos_oficiais(
                row["valor_centavos"], "teto RGPS", competencia
            )

    def get_expectativa_vida(self, ano_tabu: int, sexo: str, idade: int) -> Optional[float]:
        if sexo not in {"M", "F"}:
            raise ValueError("Sexo deve ser M ou F para consulta da tábua.")
        with self.connection() as conn:
            row = conn.execute(
                """SELECT expectativa_vida FROM tabua_mortalidade
                   WHERE ano_tabu = ? AND sexo = ? AND idade = ?
                   ORDER BY id DESC LIMIT 1""",
                (int(ano_tabu), sexo, int(idade)),
            ).fetchone()
            return float(row["expectativa_vida"]) if row else None

    def get_expectativa_sobrevida_rgps(self, ano_tabu: int, idade: int) -> Optional[Decimal]:
        """Obtém E(x) da tábua nacional unissex, sem escolher sexo do segurado."""
        try:
            year_value = Decimal(str(ano_tabu))
            age_value = Decimal(str(idade))
        except Exception as exc:
            raise ValueError("Ano da tábua e idade devem ser números inteiros.") from exc
        if (
            isinstance(ano_tabu, bool) or not year_value.is_finite()
            or year_value != year_value.to_integral_value() or year_value < 1900
        ):
            raise ValueError("Ano da tábua inválido.")
        if (
            isinstance(idade, bool) or not age_value.is_finite()
            or age_value != age_value.to_integral_value()
            or age_value < 0 or age_value > 80
        ):
            raise ValueError("Idade deve ser um número inteiro entre 0 e 80 anos exatos.")
        with self.connection() as conn:
            row = conn.execute(
                """SELECT t.expectativa_sobrevida
                   FROM tabua_mortalidade_rgps t
                   JOIN conjuntos_referencia c ON c.id=t.conjunto_id
                   WHERE t.ano_tabu=? AND t.idade=?
                     AND c.status='COMPLETO_NO_PERIODO_DECLARADO'
                   ORDER BY t.id DESC LIMIT 1""",
                (int(year_value), int(age_value)),
            ).fetchone()
        return Decimal(str(row["expectativa_sobrevida"])) if row else None

    def get_transition_rule(self, ano: int, sexo: str) -> Optional[dict[str, Any]]:
        """Obtém o requisito anual de pontos/idade com sua fonte registrada."""
        if sexo not in {"M", "F"}:
            raise ValueError("Sexo deve ser M ou F para consultar a regra anual.")
        with self.connection() as conn:
            row = conn.execute(
                """SELECT r.*, f.titulo AS fonte_titulo, f.url AS fonte_url,
                          lei.titulo AS fonte_legal_titulo, lei.url AS fonte_legal_url,
                          c.versao AS conjunto_versao, c.status AS conjunto_status
                   FROM regras_transicao_anuais r
                   JOIN fontes_dados f ON f.id = r.fonte_id
                   JOIN fontes_dados lei ON lei.id = r.fonte_legal_id
                   JOIN conjuntos_referencia c ON c.id = r.conjunto_id
                   WHERE r.ano=? AND r.sexo=?""",
                (int(ano), sexo),
            ).fetchone()
            return dict(row) if row else None

    def reference_data_status(self) -> list[dict[str, Any]]:
        """Mostra quais bases são amostras e o período efetivamente coberto."""
        with self.connection() as conn:
            rows = conn.execute(
                """SELECT c.codigo, c.versao, c.descricao, c.tipo, c.periodo_inicio, c.periodo_fim,
                          c.completo, c.status, c.observacoes, f.titulo AS fonte_titulo,
                          f.url AS fonte_url, f.orgao AS fonte_orgao
                   FROM conjuntos_referencia c
                   JOIN fontes_dados f ON f.id = c.fonte_id
                   ORDER BY c.tipo, c.codigo"""
            ).fetchall()
            return [dict(row) for row in rows]

    def add_inpc_record(
        self,
        *,
        competencia: str,
        numero_indice: float,
        variacao_mensal: float,
        conjunto_id: int,
        fonte_id: int,
        observacoes: Optional[str] = None,
    ) -> None:
        """Insere/atualiza um mês importado; fonte e conjunto precisam existir."""
        self._month_date(competencia)
        with self.connection() as conn:
            conn.execute(
                """INSERT INTO inpc_mensal
                   (competencia, numero_indice, variacao_mensal, base_indice,
                    conjunto_id, fonte_id, observacoes)
                   VALUES (?, ?, ?, '1993-12=100', ?, ?, ?)
                   ON CONFLICT(competencia) DO UPDATE SET
                       numero_indice = excluded.numero_indice,
                       variacao_mensal = excluded.variacao_mensal,
                       conjunto_id = excluded.conjunto_id,
                       fonte_id = excluded.fonte_id,
                       observacoes = excluded.observacoes""",
                (competencia, float(numero_indice), float(variacao_mensal), conjunto_id, fonte_id, observacoes),
            )

    def backup_database(self, destination: str | Path) -> Path:
        """Cria backup consistente usando a API de backup do SQLite."""
        target = Path(destination).expanduser().resolve()
        target.parent.mkdir(parents=True, exist_ok=True)
        with self.connection() as source_conn:
            backup_conn = sqlite3.connect(str(target))
            try:
                source_conn.backup(backup_conn)
            finally:
                backup_conn.close()
        return target

    def backup_complete(self, destination: str | Path) -> Path:
        """Cria pacote ZIP com cópia consistente do banco e PDFs CNIS vinculados.

        O manifesto registra a correspondência entre IDs de documentos, hash,
        caminho original e caminho interno no ZIP para permitir restauração/revinculação.
        """
        import hashlib

        target = Path(destination).expanduser().resolve()
        if target.suffix.lower() != ".zip":
            target = target.with_suffix(".zip")
        target.parent.mkdir(parents=True, exist_ok=True)
        data_root = self.db_path.parent
        docs_root = data_root / "documentos"
        with tempfile.TemporaryDirectory(prefix="simprev_backup_", dir=str(target.parent)) as temp_dir:
            temp_root = Path(temp_dir)
            staged_db = temp_root / DB_FILENAME
            self.backup_database(staged_db)
            manifest: dict[str, Any] = {
                "formato": "SIMULADOR_PREVIDENCIARIO_BACKUP",
                "versao_formato": 1,
                "gerado_em": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                "arquivo_banco": f"banco/{DB_FILENAME}",
                "diretorio_dados_origem": str(data_root),
                "documentos": [],
            }
            archived_paths: set[str] = set()
            with self.connection() as conn:
                document_rows = [dict(row) for row in conn.execute(
                    "SELECT id, cliente_id, nome_arquivo, caminho_arquivo, sha256 FROM documentos_cnis ORDER BY cliente_id, id"
                ).fetchall()]

            staged_zip = temp_root / "backup_completo.zip"
            with zipfile.ZipFile(staged_zip, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as archive:
                archive.write(staged_db, f"banco/{DB_FILENAME}")
                for row in document_rows:
                    source = Path(row.get("caminho_arquivo") or "").expanduser()
                    exists = source.is_file()
                    archive_name = None
                    digest = None
                    if exists:
                        try:
                            digest_obj = hashlib.sha256()
                            with source.open("rb") as stream:
                                for chunk in iter(lambda: stream.read(1024 * 1024), b""):
                                    digest_obj.update(chunk)
                            digest = digest_obj.hexdigest()
                            expected_hash = (row.get("sha256") or "").lower()
                            if expected_hash and digest.lower() != expected_hash:
                                exists = False
                                archive_name = None
                            else:
                                try:
                                    relative = source.resolve().relative_to(docs_root.resolve())
                                    archive_name = (Path("documentos") / relative).as_posix()
                                except (ValueError, OSError):
                                    safe_name = re.sub(r"[^A-Za-z0-9._-]+", "_", source.name) or f"documento_{row['id']}.pdf"
                                    archive_name = (Path("documentos") / f"cliente_{row['cliente_id']}" / f"legado_{row['id']}_{safe_name}").as_posix()
                                if archive_name not in archived_paths:
                                    archive.write(source, archive_name)
                                    archived_paths.add(archive_name)
                        except OSError:
                            exists = False
                    manifest["documentos"].append({
                        "documento_id": row["id"],
                        "cliente_id": row["cliente_id"],
                        "nome_arquivo": row["nome_arquivo"],
                        "caminho_original": row.get("caminho_arquivo"),
                        "caminho_no_backup": archive_name,
                        "sha256_registrado": row.get("sha256"),
                        "sha256_copiado": digest,
                        "incluido": bool(exists and archive_name),
                        "validacao_integridade": "OK" if exists and archive_name else ("HASH_DIVERGENTE" if digest else "ARQUIVO_AUSENTE"),
                    })

                # Guarda também arquivos presentes na pasta documental sem referência
                # atual no banco (podem resultar de uma importação interrompida).
                if docs_root.exists():
                    for source in docs_root.rglob("*"):
                        if not source.is_file():
                            continue
                        try:
                            relative = source.resolve().relative_to(docs_root.resolve())
                        except ValueError:
                            continue
                        archive_name = (Path("documentos") / relative).as_posix()
                        if archive_name not in archived_paths:
                            archive.write(source, archive_name)
                            archived_paths.add(archive_name)

                archive.writestr(
                    "manifesto.json",
                    json.dumps(manifest, ensure_ascii=False, indent=2),
                )
                archive.writestr(
                    "LEIA-ME.txt",
                    "Backup do Simulador Jurídico Previdenciário.\n"
                    "Contém uma cópia consistente do banco SQLite e os PDFs CNIS encontrados.\n"
                    "O manifesto.json relaciona os documentos aos IDs e hashes originais.\n"
                    "Guarde este arquivo em local seguro; ele contém dados pessoais e previdenciários.\n",
                )
            staged_zip.replace(target)
        return target

    def summary(self) -> dict[str, Any]:
        """Retorna contagens úteis para conferir a inicialização do banco."""
        tables = [
            "fontes_dados",
            "conjuntos_referencia",
            "inpc_mensal",
            "salario_minimo",
            "teto_rgps",
            "tabua_mortalidade",
            "clientes",
        ]
        result: dict[str, Any] = {"caminho": str(self.db_path)}
        with self.connection() as conn:
            for table in tables:
                row = conn.execute(f"SELECT COUNT(*) AS total FROM {table}").fetchone()
                result[table] = int(row["total"])
        return result


def initialize_database(db_path: Optional[str | Path] = None, seed: bool = True) -> Database:
    """Atalho para a aplicação: cria e inicializa o banco e retorna o objeto."""
    database = Database(db_path=db_path)
    database.initialize(seed=seed)
    return database


if __name__ == "__main__":
    db = initialize_database()
    print("Banco de dados inicializado com sucesso.")
    for key, value in db.summary().items():
        print(f"{key}: {value}")
    print("\nAtenção: os conjuntos de referência iniciais são amostras incompletas.")
