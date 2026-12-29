"""Símbolo y plaza → ISIN, para posiciones importadas sin ISIN.

La tabla `data/listings.csv.gz` se deriva de la hoja «Acciones» de `docs/fundamentales/fundamentales_datos.xlsx`
(FinanceDatabase). Tiene huecos y errores puntuales: una coincidencia múltiple se rechaza.
"""

import csv
import gzip
from functools import cache
from pathlib import Path

from app.portfolio.holdings import EXCHANGES, normalize


DATA = Path(__file__).parent / "data" / "listings.csv.gz"
VENUES = {
    "bme": "XMAD", "bolsas y mercados espanoles": "XMAD", "mercado continuo": "XMAD",
    "paris": "XPAR", "euronext paris": "XPAR", "xpar": "XPAR",
    "amsterdam": "XAMS", "euronext amsterdam": "XAMS", "xams": "XAMS",
    "brussels": "XBRU", "euronext brussels": "XBRU", "xbru": "XBRU",
    "lisbon": "XLIS", "euronext lisbon": "XLIS", "xlis": "XLIS",
    "milan": "XMIL", "borsa italiana": "XMIL", "xmil": "XMIL",
    "swiss": "XSWX", "six": "XSWX", "six swiss exchange": "XSWX", "zurich": "XSWX", "xswx": "XSWX",
    "stockholm": "XSTO", "xsto": "XSTO", "helsinki": "XHEL", "xhel": "XHEL",
    "copenhagen": "XCSE", "xcse": "XCSE", "oslo": "XOSL", "xosl": "XOSL",
    "vienna": "XWBO", "xwbo": "XWBO", "dublin": "XDUB", "xdub": "XDUB",
}


def venue(exchange: str) -> str | None:
    name = normalize(exchange)
    return VENUES.get(name) or EXCHANGES.get(name)


@cache
def _table() -> dict[tuple[str, str], tuple[str, ...]]:
    result: dict[tuple[str, str], tuple[str, ...]] = {}
    with gzip.open(DATA, "rt", encoding="utf-8", newline="") as stream:
        for row in csv.DictReader(stream):
            key = row["mic"], row["ticker"]
            result[key] = (*result.get(key, ()), row["isin"])
    return result


def find_isin(ticker: str | None, exchange: str | None) -> str | None:
    if not ticker or not exchange or not (mic := venue(exchange)):
        return None
    found = _table().get((mic, ticker.upper()), ())
    return found[0] if len(found) == 1 else None
