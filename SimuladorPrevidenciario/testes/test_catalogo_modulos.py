from __future__ import annotations

import pytest

from catalogo_modulos import (
    MODULES,
    MODULES_BY_KEY,
    MODULE_GROUPS,
    ROUTE_KEYS,
    get_module,
)


def test_module_keys_are_unique_and_index_is_complete() -> None:
    keys = [module.key for module in MODULES]
    assert len(keys) == len(set(keys))
    assert set(keys) == set(MODULES_BY_KEY)


def test_all_groups_contain_only_registered_modules() -> None:
    grouped = [module.key for _group, modules in MODULE_GROUPS for module in modules]
    assert len(grouped) == len(set(grouped))
    assert set(grouped) == set(MODULES_BY_KEY)


def test_routes_are_known_application_views() -> None:
    for module in MODULES:
        if module.route is not None:
            assert module.route in ROUTE_KEYS
            assert module.is_implemented
        else:
            assert module.is_planned
            assert not module.is_implemented


def test_main_workflows_are_registered() -> None:
    expected = {
        "clients", "cnis", "salarios", "concessao_rgps", "planejamento",
        "revisao_rgps", "carta_concessao", "bpc", "especial", "rural",
        "professor", "pcd", "incapacidade", "pensao_morte", "valor_causa",
        "atrasados", "contribuicoes",
    }
    assert expected <= set(MODULES_BY_KEY)


def test_get_module_returns_registered_definition() -> None:
    assert get_module("cnis").title == "Análise do CNIS"
    with pytest.raises(KeyError, match="Módulo não cadastrado"):
        get_module("nao_existe")


def test_planned_modules_have_deliverables_and_acceptance_criteria() -> None:
    planned = [module for module in MODULES if module.is_planned]
    assert planned
    for module in planned:
        assert module.deliverables
        assert module.acceptance_criteria


def test_atividade_especial_reflete_o_motor_preliminar_ja_integrado() -> None:
    module = get_module("especial")
    assert module.status == "PARCIAL"
    assert module.route == "calculos"
    assert module.is_implemented
    assert any("Motor preliminar" in item for item in module.deliverables)
    assert any("RMI" in item for item in module.acceptance_criteria)
