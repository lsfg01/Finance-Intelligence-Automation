"""Mide el estado de cada indicador en una lista de emisores.

    python -m app.fundamentals.coverage lista.csv --out estados.csv [--assume-price 100]

La lista lleva una columna `isin`, `cik` o `lei`. `--assume-price` sustituye el precio para medir presencia
de datos: los valores de precio de esa salida no son reales.
"""

import argparse
import csv
from collections import Counter
from decimal import Decimal
import sys

from app.news.edgar import EdgarError

from .contracts import IssuerIdentity, Metric
from .levels import RESOLVED
from .pipeline import Issuer, NotEquity, ShareReference, Unresolved, issuer_fundamentals, resolve
from .sources import FreeSources, SourceError, live_sources


CONSENSUS = {Metric.FORWARD_PE, Metric.PEG_RATIO}


def _issuer(row: dict[str, str], sources: FreeSources) -> Issuer:
    if row.get("isin"):
        return resolve(ShareReference(label=row["isin"], isin=row["isin"]), sources)
    cik, lei = row.get("cik") or None, row.get("lei") or None
    if not cik and not lei:
        raise Unresolved("La fila no tiene isin, cik ni lei")
    identity = IssuerIdentity(company_id=f"sec:{cik}" if cik else f"lei:{lei}", name=row.get("name") or cik or lei,
                              method="isin", cik=cik, lei=lei)
    return Issuer(identity, ShareReference(label=identity.name), row.get("ticker") or None)


def measure(rows: list[dict[str, str]], sources: FreeSources, assumed_price: Decimal | None = None,
            progress=None) -> list[dict[str, str]]:
    """Una fila por emisor con el estado de cada indicador, o el error que impidió evaluarlo."""
    result = []
    for number, row in enumerate(rows, 1):
        entry = {key: row.get(key, "") for key in ("name", "isin", "cik", "lei")}
        try:
            found = issuer_fundamentals(_issuer(row, sources), sources, assumed_price=assumed_price)
        except (NotEquity, Unresolved, SourceError, EdgarError) as error:
            result.append({**entry, "error": str(error)})
        else:
            entry["name"] = found.identity.name
            entry["level"] = str(found.level)
            entry["sector"] = found.batch.observations[0].sector or ""
            entry.update({trace.metric.value: trace.status for trace in found.traces})
            entry["resolved"] = str(int(all(trace.status in RESOLVED for trace in found.traces
                                            if trace.metric not in CONSENSUS)))
            result.append(entry)
        if progress:
            progress(number, len(rows))
    return result


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("list")
    parser.add_argument("--out", required=True)
    parser.add_argument("--db", default=".local/fundamentals-coverage.sqlite3")
    parser.add_argument("--assume-price", type=Decimal)
    options = parser.parse_args(argv)
    sources = live_sources(options.db)
    if sources is None:
        print("La consulta está desactivada. Configura ENABLE_LIVE_FUNDAMENTALS=1", file=sys.stderr)
        return 2
    with open(options.list, encoding="utf-8-sig", newline="") as stream:
        rows = list(csv.DictReader(stream))

    def progress(number: int, total: int):
        if number % 25 == 0 or number == total:
            print(f"{number}/{total}", file=sys.stderr, flush=True)

    result = measure(rows, sources, options.assume_price, progress)
    fields = ["name", "isin", "cik", "lei", "sector", "level", "resolved", "error", *(metric.value for metric in Metric)]
    with open(options.out, "w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fields, lineterminator="\n")
        writer.writeheader()
        writer.writerows(result)
    resolved = sum(row.get("resolved") == "1" for row in result)
    print(f"{len(result)} emisores · {resolved} resueltos sin contar el consenso · "
          f"{sum('error' in row for row in result)} con error")
    for name, count in Counter(value for row in result for key, value in row.items()
                               if key in {metric.value for metric in Metric}).most_common():
        print(f"  {name}: {count}")
    print("No aplicables por sector, para revisar las reglas:")
    sectors = Counter((row["sector"] or "sin sector", metric.value) for row in result for metric in Metric
                      if row.get(metric.value) == "not_applicable")
    for (sector, metric), count in sorted(sectors.items()):
        print(f"  {sector} · {metric}: {count}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
