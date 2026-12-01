"""Gera um ZIP de atualização com séries oficiais do INPC, salário mínimo e teto RGPS."""
from __future__ import annotations

import argparse
from datetime import date
from pathlib import Path

from bases_oficiais import build_official_update_package


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--saida",
        default="dist/BasesOficiais_SimuladorPrevidenciario.zip",
        help="Destino do pacote ZIP de atualização offline.",
    )
    args = parser.parse_args()
    result = build_official_update_package(Path(args.saida), end_date=date.today())
    print(f"Pacote criado: {result['arquivo']}")
    print(f"Cobertura comum: {result['periodo_inicio']} a {result['periodo_fim']}")
    print(f"Conjuntos: {result['conjuntos']}")
    print(f"INPC: {result['registros_inpc']} competências")
    print(f"Salário mínimo: {result['registros_salario_minimo']} competências")
    print(f"Teto RGPS: {result['registros_teto']} competências")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
