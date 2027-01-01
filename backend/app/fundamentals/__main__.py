"""Uso: python -m app.fundamentals US5949181045"""

import argparse
import sys

from app.db import db_path
from app.news.edgar import EdgarError

from .pipeline import NotEquity, Unresolved, isin_fundamentals
from .sources import SourceError, live_sources


def main() -> int:
    parser = argparse.ArgumentParser(description="Calcula los 20 fundamentales del emisor de una acción")
    parser.add_argument("isin")
    parser.add_argument("--json", action="store_true", help="Mostrar el lote, la traza y las capturas en JSON")
    args = parser.parse_args()
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8")
    sources = live_sources(db_path())
    if sources is None:
        print("La consulta está desactivada. Configura ENABLE_LIVE_FUNDAMENTALS=1", file=sys.stderr)
        return 2
    try:
        result = isin_fundamentals(args.isin.strip().upper(), sources)
    except (NotEquity, Unresolved, SourceError, EdgarError) as error:
        print(error, file=sys.stderr)
        return 1
    if args.json:
        print(result.model_dump_json(indent=2))
        return 0
    print(f"{result.identity.name} · {result.batch.target_company_id} · corte {result.batch.cutoff:%Y-%m-%d %H:%M} UTC")
    for row in result.batch.model_dump(mode="json")["observations"]:
        value = f"{row['value']} {row['unit']}" if row["value"] is not None else f"— {row['missing_reason']}"
        print(f"{row['metric']:<22} {row['period'] or '':<16} {value}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
