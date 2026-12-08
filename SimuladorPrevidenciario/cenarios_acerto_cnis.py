"""Cenários hipotéticos de acerto do CNIS, isolados da base original.

As operações criam uma cópia transitória de vínculos e remunerações. Nenhuma
função deste módulo grava alterações nas tabelas originais do cadastro.
"""
from __future__ import annotations

from copy import deepcopy
from datetime import date, datetime, timezone
import hashlib
import json
import re
from typing import Any, Mapping
from uuid import uuid4

CENARIO_SCHEMA_VERSION = 1
TIPOS_FILIADO_PERMITIDOS = {
    "EMPREGADO",
    "EMPREGADO_DOMESTICO",
    "CONTRIBUINTE_INDIVIDUAL",
    "FACULTATIVO",
    "TRABALHADOR_AVULSO",
    "SEGURADO_ESPECIAL",
}

CATEGORIAS_PERMITIDAS = {
    "COMUM", "RECOLHIMENTO", "ESPECIAL", "RURAL",
    "BENEFICIO", "PCD", "MAGISTERIO",
}

PLANOS_CONTRIBUICAO_PERMITIDOS = {
    "EMPREGADO",
    "EMPREGADO_DOMESTICO",
    "TRABALHADOR_AVULSO",
    "CONTRIBUINTE_INDIVIDUAL_20",
    "CONTRIBUINTE_INDIVIDUAL_11",
    "CONTRIBUINTE_INDIVIDUAL_PRESTADOR_EMPRESA",
    "CONTRIBUINTE_INDIVIDUAL_PRESTADOR_COOPERATIVA",
    "FACULTATIVO_20",
    "FACULTATIVO_11",
    "FACULTATIVO_BAIXA_RENDA_5",
    "MEI_5",
    "SEGURADO_ESPECIAL",
}

_ACOES = {
    "EXCLUIR_VINCULO_DO_CENARIO": "VINCULO",
    "CORRIGIR_DATA_INICIO_VINCULO": "VINCULO",
    "CORRIGIR_DATA_FIM_VINCULO": "VINCULO",
    "CORRIGIR_CATEGORIA_VINCULO": "VINCULO",
    "CORRIGIR_TIPO_FILIADO": "VINCULO",
    "CORRIGIR_GRAU_ESPECIAL": "VINCULO",
    "REVISAR_VINCULO": "VINCULO",
    "EXCLUIR_REMUNERACAO_DO_CENARIO": "REMUNERACAO",
    "CORRIGIR_VALOR_REMUNERACAO": "REMUNERACAO",
    "CORRIGIR_COMPETENCIA_REMUNERACAO": "REMUNERACAO",
    "REASSOCIAR_REMUNERACAO": "REMUNERACAO",
    "REVISAR_REMUNERACAO": "REMUNERACAO",
    "CONFIRMAR_CARENCIA_REMUNERACAO": "REMUNERACAO",
    "CORRIGIR_PLANO_CONTRIBUICAO": "REMUNERACAO",
    "REMOVER_INDICADOR_CNIS": "QUALQUER",
    "INCLUIR_VINCULO_HIPOTETICO": "NOVO",
    "INCLUIR_REMUNERACAO_HIPOTETICA": "NOVO",
}


def _json_canonico(value: Any) -> str:
    return json.dumps(
        value, ensure_ascii=False, sort_keys=True,
        separators=(",", ":"), default=str,
    )


def _sha256(value: Any) -> str:
    return hashlib.sha256(_json_canonico(value).encode("utf-8")).hexdigest()


def _snapshot_client_id(snapshot: Mapping[str, Any]) -> int | None:
    """Retorna o cliente associado ou None para estudos iniciados diretamente pelo CNIS."""
    raw = snapshot.get("cliente_id")
    if raw in (None, ""):
        return None
    value = int(raw)
    if value <= 0:
        raise ValueError("Identificador de cliente inválido no snapshot.")
    return value


def _hash_base(snapshot: Mapping[str, Any]) -> str:
    return _sha256({
        "cliente_id": _snapshot_client_id(snapshot),
        "vinculos": snapshot["vinculos"],
        "remuneracoes": snapshot["remuneracoes"],
    })


def desvincular_snapshot_cnis(snapshot: Mapping[str, Any]) -> dict[str, Any]:
    """Transforma uma cópia temporária em fotografia avulsa, sem cliente fictício.

    Os IDs internos dos vínculos e remunerações são mantidos para que as hipóteses
    possam apontar exatamente para os registros lidos. O vínculo com qualquer
    cadastro é removido e a impressão digital é recalculada.
    """
    if not isinstance(snapshot, Mapping):
        raise TypeError("O snapshot CNIS deve ser um objeto.")
    result = deepcopy(dict(snapshot))
    if not isinstance(result.get("vinculos"), list) or not isinstance(result.get("remuneracoes"), list):
        raise ValueError("O snapshot CNIS precisa conter listas de vínculos e remunerações.")
    result["cliente_id"] = None
    for record in result["vinculos"] + result["remuneracoes"]:
        if not isinstance(record, dict):
            raise ValueError("O snapshot CNIS contém registro inválido.")
        record["cliente_id"] = None
    result["hash_base"] = _hash_base(result)
    return result


def _validar_data(value: Any, *, permitir_none: bool = False) -> str | None:
    if value is None and permitir_none:
        return None
    raw = str(value or "").strip()
    try:
        parsed = date.fromisoformat(raw)
    except ValueError as exc:
        raise ValueError("Data inválida. Utilize o formato AAAA-MM-DD.") from exc
    if parsed.isoformat() != raw:
        raise ValueError("Data inválida. Utilize o formato AAAA-MM-DD.")
    return raw


def _validar_competencia(value: Any) -> str:
    raw = str(value or "").strip()
    if not re.fullmatch(r"\d{4}-(0[1-9]|1[0-2])", raw):
        raise ValueError("Competência inválida. Utilize o formato AAAA-MM.")
    return raw


def _texto_obrigatorio(value: Any, field: str, minimum: int = 4) -> str:
    raw = str(value or "").strip()
    if len(raw) < minimum:
        raise ValueError(f"Informe {field} de forma suficientemente detalhada.")
    return raw


def capturar_snapshot_cnis(database: Any, client_id: int) -> dict[str, Any]:
    """Lê a base atual sem atualizá-la e calcula uma impressão digital."""
    if not database.get_client(client_id):
        raise LookupError("Cliente não encontrado.")
    with database.connection() as conn:
        links = [
            dict(row) for row in conn.execute(
                "SELECT * FROM vinculos WHERE cliente_id=? ORDER BY id",
                (int(client_id),),
            ).fetchall()
        ]
        salaries = [
            dict(row) for row in conn.execute(
                "SELECT * FROM remuneracoes WHERE cliente_id=? ORDER BY id",
                (int(client_id),),
            ).fetchall()
        ]
    snapshot = {
        "cliente_id": int(client_id),
        "vinculos": links,
        "remuneracoes": salaries,
    }
    snapshot["hash_base"] = _hash_base(snapshot)
    return snapshot


def criar_cenario_acerto(
    snapshot: Mapping[str, Any],
    *,
    nome: str,
    responsavel: str,
    operacoes: list[Mapping[str, Any]],
    descricao: str = "",
) -> dict[str, Any]:
    """Valida e congela um conjunto de hipóteses, com fundamento e prova."""
    if not isinstance(snapshot, Mapping):
        raise TypeError("O snapshot CNIS deve ser um objeto.")
    _validar_texto_nome = _texto_obrigatorio(nome or "Cenário hipotético CNIS", "nome do cenário", 3)
    responsavel = _texto_obrigatorio(responsavel or "Responsável não informado", "responsável pelo cenário", 3)
    scenario_client_id = _snapshot_client_id(snapshot)
    if not isinstance(operacoes, list) or not operacoes:
        raise ValueError("Inclua ao menos uma hipótese de acerto.")
    base_hash = _hash_base(snapshot)
    if snapshot.get("hash_base") and snapshot["hash_base"] != base_hash:
        raise ValueError("O snapshot original foi alterado; capture novamente antes de criar o cenário.")

    normalized_ops: list[dict[str, Any]] = []
    original_link_ids = {int(row["id"]) for row in snapshot.get("vinculos", [])}
    original_salary_ids = {int(row["id"]) for row in snapshot.get("remuneracoes", [])}
    synthetic_targets: dict[int, str] = {}
    next_synthetic_id = -1
    for index, raw in enumerate(operacoes, start=1):
        if not isinstance(raw, Mapping):
            raise TypeError(f"A hipótese {index} deve ser um objeto.")
        action = str(raw.get("acao") or "").strip().upper()
        expected_target = _ACOES.get(action)
        if expected_target is None:
            raise ValueError(f"Ação de acerto não reconhecida: {action or '(vazia)'}.")
        target = str(raw.get("alvo_tipo") or "").strip().upper()
        allowed_targets = {"VINCULO", "REMUNERACAO"} if expected_target == "QUALQUER" else {expected_target}
        if target not in allowed_targets:
            raise ValueError(f"A ação {action} exige alvo_tipo em {sorted(allowed_targets)}.")
        evidence_reference = str(raw.get("documento_prova") or "").strip()
        evidence_status = "REFERENCIA_INFORMADA" if evidence_reference else "SEM_DOCUMENTO_ANEXADO"
        op = {
            "id": f"H{index:03d}",
            "acao": action,
            "alvo_tipo": target,
            "alvo_id": raw.get("alvo_id"),
            "valor": deepcopy(raw.get("valor")),
            "justificativa": _texto_obrigatorio(
                raw.get("justificativa") or "Hipótese preliminar para avaliar o impacto no cálculo.",
                "justificativa", 12,
            ),
            "fundamento_normativo": _texto_obrigatorio(
                raw.get("fundamento_normativo") or "Fundamento jurídico pendente de conferência pelo advogado.",
                "fundamento normativo", 8,
            ),
            "documento_prova": evidence_reference or (
                "Não anexado nesta etapa — hipótese pendente de comprovação documental."
            ),
            "situacao_prova": evidence_status,
        }
        if target in {"VINCULO", "REMUNERACAO", "REGISTRO"}:
            try:
                op["alvo_id"] = int(raw.get("alvo_id"))
            except (TypeError, ValueError) as exc:
                raise ValueError(f"A hipótese {index} precisa de um ID de registro válido.") from exc
            target_id = op["alvo_id"]
            if target_id > 0:
                original_ids = (
                    original_link_ids if target == "VINCULO"
                    else original_salary_ids if target == "REMUNERACAO"
                    else original_link_ids | original_salary_ids
                )
                if target_id not in original_ids:
                    raise ValueError(
                        f"O ID original {target_id} não existe como {target.lower()} nesta fotografia."
                    )
            elif target_id < 0:
                if synthetic_targets.get(target_id) != target:
                    raise ValueError(
                        "Um registro hipotético só pode ser corrigido depois de ser incluído "
                        "no mesmo cenário e precisa ter o mesmo tipo de alvo."
                    )
            else:
                raise ValueError("IDs de origem devem ser positivos; zero não identifica registro.")
        else:
            op["alvo_id"] = None
        _validar_operacao(op)

        if action == "INCLUIR_REMUNERACAO_HIPOTETICA":
            linked_id = op["valor"].get("vinculo_id")
            if linked_id is not None:
                if linked_id > 0 and linked_id not in original_link_ids:
                    raise ValueError(
                        "A remuneração hipotética aponta para um vínculo original inexistente."
                    )
                if linked_id < 0 and synthetic_targets.get(linked_id) != "VINCULO":
                    raise ValueError(
                        "A remuneração só pode ser associada a um vínculo hipotético "
                        "incluído antes no mesmo cenário."
                    )
        if action == "INCLUIR_VINCULO_HIPOTETICO":
            synthetic_targets[next_synthetic_id] = "VINCULO"
            next_synthetic_id -= 1
        elif action == "INCLUIR_REMUNERACAO_HIPOTETICA":
            synthetic_targets[next_synthetic_id] = "REMUNERACAO"
            next_synthetic_id -= 1
        normalized_ops.append(op)

    scenario = {
        "id": uuid4().hex,
        "schema_version": CENARIO_SCHEMA_VERSION,
        "nome": _validar_texto_nome,
        "descricao": str(descricao or "").strip(),
        "responsavel": responsavel,
        "criado_em": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "cliente_id": scenario_client_id,
        "hash_base": base_hash,
        "operacoes": normalized_ops,
    }
    scenario["hash_cenario"] = _sha256(scenario)
    return scenario


def _validar_operacao(op: Mapping[str, Any]) -> None:
    action, value = op["acao"], op.get("valor")
    if action == "CORRIGIR_DATA_INICIO_VINCULO":
        _validar_data(value)
    elif action == "CORRIGIR_DATA_FIM_VINCULO":
        _validar_data(value, permitir_none=True)
    elif action == "CORRIGIR_CATEGORIA_VINCULO":
        category = str(value or "").strip().upper()
        if category not in CATEGORIAS_PERMITIDAS:
            raise ValueError(f"Categoria de vínculo não reconhecida: {value!r}.")
    elif action == "CORRIGIR_TIPO_FILIADO":
        affiliate_type = str(value or "").strip().upper()
        if affiliate_type not in TIPOS_FILIADO_PERMITIDOS:
            raise ValueError(
                "Tipo de filiado inválido. Use uma categoria previdenciária reconhecida."
            )
    elif action == "CORRIGIR_GRAU_ESPECIAL":
        if value not in (15, 20, 25):
            raise ValueError("Grau de atividade especial deve ser 15, 20 ou 25 anos.")
    elif action == "CORRIGIR_VALOR_REMUNERACAO":
        if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
            raise ValueError("Salário corrigido deve ser um inteiro positivo em centavos.")
    elif action == "CORRIGIR_COMPETENCIA_REMUNERACAO":
        _validar_competencia(value)
    elif action == "REASSOCIAR_REMUNERACAO":
        if isinstance(value, bool) or not isinstance(value, int):
            raise ValueError("Informe o ID numérico do vínculo de destino.")
    elif action == "CONFIRMAR_CARENCIA_REMUNERACAO":
        if value not in (True, False, 0, 1):
            raise ValueError("A confirmação de carência deve ser booleana.")
    elif action == "CORRIGIR_PLANO_CONTRIBUICAO":
        plan = str(value or "").strip().upper()
        if plan not in PLANOS_CONTRIBUICAO_PERMITIDOS:
            raise ValueError("Plano/categoria de contribuição não reconhecido para a hipótese.")
    elif action == "REMOVER_INDICADOR_CNIS":
        _texto_obrigatorio(value, "código exato do indicador", 2)
    elif action == "INCLUIR_VINCULO_HIPOTETICO":
        if not isinstance(value, Mapping):
            raise ValueError("Informe os dados do vínculo hipotético.")
        category = str(value.get("categoria") or "").strip().upper()
        if category not in CATEGORIAS_PERMITIDAS - {"BENEFICIO"}:
            raise ValueError("Categoria do vínculo hipotético não reconhecida ou não contributiva.")
        affiliate_type = str(value.get("tipo_filiado") or "").strip().upper()
        if affiliate_type and affiliate_type not in TIPOS_FILIADO_PERMITIDOS:
            raise ValueError(
                "Tipo de filiado do vínculo hipotético não reconhecido."
            )
        start = _validar_data(value.get("data_inicio"))
        end = _validar_data(value.get("data_fim"), permitir_none=True)
        if end and end < start:
            raise ValueError("A data final do vínculo hipotético antecede a inicial.")
        grade = value.get("especial_grau")
        if grade is not None and grade not in (15, 20, 25):
            raise ValueError("Grau especial deve ser 15, 20 ou 25 anos.")
        if category == "ESPECIAL" and grade not in (15, 20, 25):
            raise ValueError("Vínculo especial exige grau de 15, 20 ou 25 anos.")
        if category != "ESPECIAL" and grade is not None:
            raise ValueError("Informe grau especial somente para vínculo da categoria ESPECIAL.")
    elif action == "INCLUIR_REMUNERACAO_HIPOTETICA":
        if not isinstance(value, Mapping):
            raise ValueError("Informe os dados da remuneração hipotética.")
        _validar_competencia(value.get("competencia"))
        amount = value.get("valor_centavos")
        if isinstance(amount, bool) or not isinstance(amount, int) or amount <= 0:
            raise ValueError("Salário hipotético deve ser um inteiro positivo em centavos.")
        link_id = value.get("vinculo_id")
        if link_id is not None and (isinstance(link_id, bool) or not isinstance(link_id, int)):
            raise ValueError("vinculo_id da remuneração deve ser um ID inteiro ou nulo.")


def aplicar_cenario_acerto(
    snapshot: Mapping[str, Any],
    scenario: Mapping[str, Any],
) -> dict[str, Any]:
    """Produz snapshot hipotético isolado; não salva dados no banco."""
    if not isinstance(snapshot, Mapping) or not isinstance(scenario, Mapping):
        raise TypeError("Snapshot e cenário devem ser objetos.")
    current_hash = _hash_base(snapshot)
    if scenario.get("hash_base") != current_hash:
        raise ValueError(
            "O CNIS original mudou desde a criação do cenário. "
            "Atualize a base e revise as hipóteses antes de aplicar."
        )
    if _snapshot_client_id(scenario) != _snapshot_client_id(snapshot):
        raise ValueError("O cenário pertence a outra fotografia ou cadastro.")
    scenario_client_id = _snapshot_client_id(snapshot)
    if scenario.get("hash_cenario") != _sha256({
        key: value for key, value in scenario.items() if key != "hash_cenario"
    }):
        raise ValueError("A integridade do cenário foi alterada após sua criação.")

    links = deepcopy(snapshot["vinculos"])
    salaries = deepcopy(snapshot["remuneracoes"])
    link_map = {int(row["id"]): row for row in links}
    salary_map = {int(row["id"]): row for row in salaries}
    if len(link_map) != len(links) or len(salary_map) != len(salaries):
        raise ValueError("A base original contém IDs de registro duplicados.")
    excluded_link_ids: set[int] = set()
    alterations: list[dict[str, Any]] = []
    next_synthetic_id = -1

    for op in scenario["operacoes"]:
        _validar_operacao(op)
        action = op["acao"]
        target_id = op.get("alvo_id")
        before: Any = None
        after: Any = None
        if action == "INCLUIR_VINCULO_HIPOTETICO":
            value = op["valor"]
            start = _validar_data(value["data_inicio"])
            end = _validar_data(value.get("data_fim"), permitir_none=True)
            row = {
                "id": next_synthetic_id,
                "cliente_id": scenario_client_id,
                "categoria": str(value["categoria"]).upper(),
                "empregador": value.get("descricao") or "Vínculo hipotético do advogado",
                "data_inicio": start,
                "data_fim": end,
                "tipo_filiado": value.get("tipo_filiado"),
                "sequencia_cnis": None,
                "confianca_extracao": "MANUAL_CENARIO",
                "indicador_cnis": None,
                "indicadores_cenario": [],
                "especial_grau": value.get("especial_grau"),
                "incluir_calculo": 1,
                "status_revisao": "REVISADO",
                "observacoes": f"HIPÓTESE — {op['documento_prova']}",
                "origem_cenario": True,
            }
            links.append(row)
            link_map[next_synthetic_id] = row
            after = deepcopy(row)
            next_synthetic_id -= 1
        elif action == "INCLUIR_REMUNERACAO_HIPOTETICA":
            value = op["valor"]
            link_id = value.get("vinculo_id")
            if link_id is not None and int(link_id) not in link_map:
                raise ValueError("O vínculo informado para a remuneração hipotética não existe no cenário.")
            row = {
                "id": next_synthetic_id,
                "cliente_id": scenario_client_id,
                "vinculo_id": int(link_id) if link_id is not None else None,
                "sequencia_cnis": None,
                "competencia": _validar_competencia(value["competencia"]),
                "valor_centavos": int(value["valor_centavos"]),
                "indicador_cnis": None,
                "indicadores_cenario": [],
                "origem": "HIPOTESE_ADVOGADO",
                "status_validacao": "REVISADO",
                "descartar": 0,
                "salario_contribuicao_ausente": 0,
                "observacoes": f"HIPÓTESE — {op['documento_prova']}",
                "origem_cenario": True,
            }
            salaries.append(row)
            salary_map[next_synthetic_id] = row
            after = deepcopy(row)
            next_synthetic_id -= 1
        elif action in {
            "EXCLUIR_VINCULO_DO_CENARIO", "CORRIGIR_DATA_INICIO_VINCULO",
            "CORRIGIR_DATA_FIM_VINCULO", "CORRIGIR_CATEGORIA_VINCULO",
            "CORRIGIR_TIPO_FILIADO", "CORRIGIR_GRAU_ESPECIAL", "REVISAR_VINCULO",
        }:
            row = link_map.get(int(target_id))
            if row is None:
                raise ValueError(f"Vínculo {target_id} não encontrado no snapshot.")
            before = deepcopy(row)
            if action == "EXCLUIR_VINCULO_DO_CENARIO":
                excluded_link_ids.add(int(target_id))
            elif action == "CORRIGIR_DATA_INICIO_VINCULO":
                row["data_inicio"] = _validar_data(op["valor"])
            elif action == "CORRIGIR_DATA_FIM_VINCULO":
                row["data_fim"] = _validar_data(op["valor"], permitir_none=True)
            elif action == "CORRIGIR_CATEGORIA_VINCULO":
                row["categoria"] = str(op["valor"]).upper()
            elif action == "CORRIGIR_TIPO_FILIADO":
                row["tipo_filiado"] = str(op["valor"]).upper()
            elif action == "CORRIGIR_GRAU_ESPECIAL":
                if str(row.get("categoria") or "").upper() != "ESPECIAL":
                    raise ValueError(
                        "O grau de 15, 20 ou 25 anos só pode ser corrigido em vínculo classificado como ESPECIAL."
                    )
                row["especial_grau"] = int(op["valor"])
            elif action == "REVISAR_VINCULO":
                row["status_revisao"] = "REVISADO"
                row["incluir_calculo"] = 1
            after = (
                {"excluido_do_cenario": True}
                if action == "EXCLUIR_VINCULO_DO_CENARIO"
                else deepcopy(row)
            )
        elif action in {
            "EXCLUIR_REMUNERACAO_DO_CENARIO", "CORRIGIR_VALOR_REMUNERACAO",
            "CORRIGIR_COMPETENCIA_REMUNERACAO", "REASSOCIAR_REMUNERACAO",
            "REVISAR_REMUNERACAO", "CONFIRMAR_CARENCIA_REMUNERACAO",
            "CORRIGIR_PLANO_CONTRIBUICAO",
        }:
            row = salary_map.get(int(target_id))
            if row is None:
                raise ValueError(f"Remuneração {target_id} não encontrada no snapshot.")
            before = deepcopy(row)
            if action == "EXCLUIR_REMUNERACAO_DO_CENARIO":
                row["descartar"] = 1
            elif action == "CORRIGIR_VALOR_REMUNERACAO":
                row["valor_centavos"] = int(op["valor"])
                row["salario_contribuicao_ausente"] = 0
                row["status_validacao"] = "REVISADO"
                row["descartar"] = 0
            elif action == "CORRIGIR_COMPETENCIA_REMUNERACAO":
                row["competencia"] = _validar_competencia(op["valor"])
            elif action == "REASSOCIAR_REMUNERACAO":
                destination_id = int(op["valor"])
                if destination_id not in link_map or destination_id in excluded_link_ids:
                    raise ValueError("O vínculo de destino não existe ou foi excluído do cenário.")
                row["vinculo_id"] = destination_id
            elif action == "REVISAR_REMUNERACAO":
                row["status_validacao"] = "REVISADO"
                row["salario_contribuicao_ausente"] = 0 if int(row.get("valor_centavos") or 0) > 0 else 1
            elif action == "CONFIRMAR_CARENCIA_REMUNERACAO":
                row["carencia_confirmada"] = int(bool(op["valor"]))
                row["status_validacao"] = "REVISADO"
            elif action == "CORRIGIR_PLANO_CONTRIBUICAO":
                selected_plan = str(op["valor"]).strip().upper()
                row["categoria_contribuicao"] = selected_plan
                row["plano_contribuicao"] = selected_plan
                row["enquadramento_cenario_confirmado"] = True
            after = deepcopy(row)
        elif action == "REMOVER_INDICADOR_CNIS":
            target_map = link_map if op["alvo_tipo"] == "VINCULO" else salary_map
            row = target_map.get(int(target_id))
            if row is None:
                raise ValueError(f"Registro {target_id} não encontrado no snapshot.")
            before = deepcopy(row.get("indicadores_cenario"))
            if "indicadores_cenario" not in row:
                from auditoria_cnis import _indicator_tokens
                effective = _indicator_tokens(row)
            else:
                effective = list(row.get("indicadores_cenario") or [])
            code = str(op["valor"]).strip().upper()
            if code not in effective:
                raise ValueError(
                    f"O indicador {code} não aparece como ocorrência individual no registro {target_id}."
                )
            effective.remove(code)
            row["indicadores_cenario"] = effective
            row["indicador_cnis"] = ", ".join(effective) if effective else None
            after = deepcopy(row.get("indicadores_cenario"))
        else:
            raise ValueError(f"Ação de acerto não implementada: {action}.")

        if action != "INCLUIR_VINCULO_HIPOTETICO" and action != "INCLUIR_REMUNERACAO_HIPOTETICA":
            if before is None:
                before = {}
            if after is None:
                after = {}
        alterations.append({
            "operacao_id": op["id"],
            "acao": action,
            "alvo_tipo": op["alvo_tipo"],
            "alvo_id": target_id,
            "antes": before,
            "depois": after,
            "justificativa": op["justificativa"],
            "fundamento_normativo": op["fundamento_normativo"],
            "documento_prova": op["documento_prova"],
            "situacao_prova": op.get("situacao_prova") or "REFERENCIA_INFORMADA",
            "responsavel": scenario["responsavel"],
            "hipotetico": True,
        })

    for row in links:
        start = _validar_data(row.get("data_inicio"))
        end = _validar_data(row.get("data_fim"), permitir_none=True)
        if end and end < start:
            raise ValueError(f"O vínculo {row.get('id')} ficou com período invertido no cenário.")
    if excluded_link_ids:
        links = [row for row in links if int(row["id"]) not in excluded_link_ids]
        salaries = [
            row for row in salaries
            if row.get("vinculo_id") is None or int(row["vinculo_id"]) not in excluded_link_ids
        ]

    return {
        "cliente_id": scenario_client_id,
        "vinculos": links,
        "remuneracoes": salaries,
        "cenario": {
            "id": scenario["id"],
            "nome": scenario["nome"],
            "responsavel": scenario["responsavel"],
            "hash_cenario": scenario["hash_cenario"],
            "hash_base": scenario["hash_base"],
            "quantidade_hipoteses": len(scenario["operacoes"]),
            "criado_em": scenario["criado_em"],
        },
        "alteracoes": alterations,
        "vinculos_excluidos": sorted(excluded_link_ids),
        "dados_gravados": False,
        "base_original_preservada": True,
    }
