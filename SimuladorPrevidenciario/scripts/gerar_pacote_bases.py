"""Gera um ZIP de atualização com séries oficiais do INPC, salário mínimo e teto RGPS."""
from __future__ import annotations

import argparse
from datetime import date
from pathlib import Path
import sys

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))

from bases_oficiais import build_official_update_package
from pacote_bases import validar_pacote_bases


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--saida",
        default="dist/BasesOficiais_SimuladorPrevidenciario.zip",
        help="Destino do pacote ZIP de atualização offline.",
    )
    args = parser.parse_args()
    result = build_official_update_package(Path(args.saida), end_date=date.today())
    validation = validar_pacote_bases(result["arquivo"])
    if not validation.get("valido"):
        raise RuntimeError("O pacote gerado não passou na validação de integridade.")
    print(f"Pacote criado e validado: {result['arquivo']}")
    print(f"Conjuntos validados: {validation['conjuntos']}")
    print(f"Registros declarados no manifesto: {validation['registros_declarados']}")
    print(f"INPC: {result['periodo_inicio']} a {result['periodo_fim_inpc']}")
    print(f"Salário mínimo: {result['periodo_inicio']} a {result['periodo_fim_salario_minimo']}")
    print(f"Teto RGPS: {result['periodo_inicio']} a {result['periodo_fim_teto']}")
    print(f"Conjuntos: {result['conjuntos']}")
    print(f"INPC: {result['registros_inpc']} competências")
    print(f"Salário mínimo: {result['registros_salario_minimo']} competências")
    print(f"Teto RGPS: {result['registros_teto']} competências")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
