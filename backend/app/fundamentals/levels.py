"""Nivel de cada acción según su índice y el estado de sus indicadores.

`data/indices.csv` se deriva de `docs/fundamentales/fundamentales_datos.xlsx`, con la composición del
29 de diciembre de 2026. Puede ir por detrás de los cambios de cada índice.
"""

import csv
from functools import cache
from pathlib import Path

from .contracts import IssuerIdentity, MetricTrace


DATA = Path(__file__).parent / "data" / "indices.csv"
RESOLVED = {"value", "not_applicable", "not_disclosed"}


@cache
def _members() -> tuple[frozenset[str], frozenset[str]]:
    with DATA.open(encoding="utf-8", newline="") as stream:
        rows = list(csv.DictReader(stream))
    return (frozenset(row["cik"] for row in rows if row["cik"]),
            frozenset(row["lei"] for row in rows if row["lei"]))


def level(identity: IssuerIdentity, traces: tuple[MetricTrace, ...], current_accounts: bool) -> int:
    """1: índice admitido y todo resuelto. 2: índice admitido con cuentas vigentes. 3: el resto."""
    ciks, leis = _members()
    if identity.cik not in ciks and identity.lei not in leis:
        return 3
    if all(trace.status in RESOLVED for trace in traces):
        return 1
    return 2 if current_accounts else 3
