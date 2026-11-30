"""Referencias fijadas para una selección y correspondencias con el directorio de la SEC."""

from collections import defaultdict
from dataclasses import dataclass
from hashlib import sha256
import json
import re
from typing import Literal

from app.portfolio.holdings import EXCHANGES, normalize
from app.portfolio.models import AssetType, DomainModel, HoldingReference

from .contracts import PortfolioScope
from .sources import EDGAR_ISSUERS


SEC_DIRECTORY_URL = "https://www.sec.gov/files/company_tickers_exchange.json"
SEC_MARKETS = {"XNAS", "XNYS", "ARCX", "XASE", "BATS", "IEXG", "otc", "otc markets"}
LEGAL_SUFFIX = re.compile(r"(?:[, ]+\b(?:incorporated|inc|corporation|corp|limited|ltd|plc|llc|ag)\.?)+$", re.I)
SYMBOL = re.compile(r"[A-Z0-9][A-Z0-9.\-/]{0,31}")
CRYPTO_MARKETS = {"crypto", "cryptocurrency", "investing.com"}


class EditorialAlias(DomainModel):
    text: str
    kind: Literal["name", "ticker"]


class HoldingIdentity(DomainModel):
    position_id: str
    references: tuple[HoldingReference, ...]
    aliases: tuple[EditorialAlias, ...]
    cik: str | None = None
    sec_name: str | None = None
    sec_match: str | None = None


def editorial_aliases(name: str | None, ticker: str | None) -> tuple[EditorialAlias, ...]:
    aliases = []
    if name:
        for value in dict.fromkeys((name, LEGAL_SUFFIX.sub("", name).strip())):
            if value and any(char.isalpha() for char in value):
                aliases.append(EditorialAlias(text=value, kind="name"))
    if ticker and SYMBOL.fullmatch(ticker) and any(char.isalpha() for char in ticker):
        aliases.append(EditorialAlias(text=ticker, kind="ticker"))
    return tuple(aliases)


def merged_aliases(*groups: tuple[EditorialAlias, ...]) -> tuple[EditorialAlias, ...]:
    return tuple({(alias.text, alias.kind): alias for group in groups for alias in group}.values())


def market(value: str) -> str:
    normalized = normalize(value)
    return EXCHANGES.get(normalized, normalized)


def is_bitcoin(reference: HoldingReference) -> bool:
    return (reference.ticker in {"BTC/USD", "BTC-USD"}
            or (reference.ticker == "BTC" and (
                normalize(reference.asset_class or "") in {"crypto", "cryptocurrency"}
                or normalize(reference.exchange or "") in CRYPTO_MARKETS
            )))


def sec_references(identity: HoldingIdentity, asset_type: AssetType | None) -> tuple[HoldingReference, ...]:
    if asset_type not in {None, AssetType.EQUITY}:
        return ()
    allowed_classes = {"", "us_equity", "equity", "stock", "acciones", "accion", "common stock", "adr"}
    return tuple(ref for ref in identity.references if (ref.ticker or ref.name)
                 and not is_bitcoin(ref)
                 and normalize(ref.asset_class or "") in allowed_classes
                 and (not ref.exchange or market(ref.exchange) in SEC_MARKETS))


@dataclass(frozen=True)
class SecListing:
    cik: str
    name: str
    ticker: str
    exchange: str


@dataclass(frozen=True)
class SecDirectory:
    digest: str
    tickers: dict[str, list[SecListing]]
    names: dict[str, list[SecListing]]

    @classmethod
    def parse(cls, payload: dict) -> "SecDirectory":
        fields = payload["fields"]
        indexes = tuple(fields.index(key) for key in ("cik", "name", "ticker", "exchange"))
        tickers, names = defaultdict(list), defaultdict(list)
        if not isinstance(payload["data"], list) or not payload["data"]:
            raise ValueError("Directorio SEC sin datos")
        for row in payload["data"]:
            if not isinstance(row, list) or len(row) != len(fields):
                raise ValueError("Fila inválida en el directorio SEC")
            cik, name, ticker, exchange = (row[index] for index in indexes)
            if type(cik) is not int or not 0 < cik < 10**10 or not isinstance(name, str) or not name.strip():
                raise ValueError("Emisor inválido en el directorio SEC")
            if ticker is None or exchange is None:
                continue
            if not isinstance(ticker, str) or not isinstance(exchange, str):
                raise ValueError("Cotización inválida en el directorio SEC")
            listing = SecListing(f"{cik:010}", name, ticker.upper(), market(exchange))
            tickers[listing.ticker].append(listing)
            names[normalize(name)].append(listing)
        if not tickers:
            raise ValueError("Directorio SEC sin cotizaciones")
        canonical = json.dumps(payload, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
        return cls(sha256(canonical.encode()).hexdigest(), dict(tickers), dict(names))

    def matches(self, reference: HoldingReference) -> tuple[SecListing, ...]:
        venue = market(reference.exchange or "")
        ticker = reference.ticker
        # EDGAR usa guion para clases de acciones como BRK-B. El símbolo original sigue en Cartera.
        alternate = ticker.replace(".", "-") if ticker and re.fullmatch(r"[A-Z0-9]+\.[A-Z]", ticker) else ticker
        if ticker:
            candidates = (row for value in dict.fromkeys((ticker, alternate)) for row in self.tickers.get(value, ()))
        else:
            candidates = self.names.get(normalize(reference.name or ""), ())
        return tuple(row for row in candidates if not venue or row.exchange == venue)


def resolve_edgar(
    scope: PortfolioScope, identities: tuple[HoldingIdentity, ...], directory: SecDirectory | None,
) -> tuple[PortfolioScope, tuple[HoldingIdentity, ...], tuple[str, ...]]:
    positions = {position.position_id: position for position in scope.positions}
    gaps = []
    resolved = []
    for identity in identities:
        position = positions[identity.position_id]
        refs = sec_references(identity, position.asset_type)
        matches = tuple(dict.fromkeys(row for ref in refs for row in directory.matches(ref))) if directory else ()
        ciks = {row.cik for row in matches}
        label = next((ref.original_symbol or ref.name or ref.isin for ref in identity.references
                      if ref.original_symbol or ref.name or ref.isin), position.instrument_id)
        if len(ciks) > 1:
            gaps.append(f"Identidad EDGAR ambigua · {label}")
        elif matches:
            listing = matches[0]
            issuer = EDGAR_ISSUERS.get(listing.cik, f"sec:{listing.cik}")
            positions[position.position_id] = position.model_copy(update={"issuer_id": issuer})
            identity = identity.model_copy(update={
                "cik": listing.cik, "sec_name": listing.name, "sec_match": SEC_DIRECTORY_URL,
                "aliases": merged_aliases(identity.aliases, editorial_aliases(listing.name, listing.ticker)),
            })
        elif refs or (position.asset_type in {None, AssetType.EQUITY} and any(
            ref.isin and not (ref.name or ref.ticker) for ref in identity.references
        )):
            if not identity.cik:
                gaps.append(f"Sin correspondencia EDGAR · {label}")
        if len(ciks) > 1:
            identity = identity.model_copy(update={"cik": None, "sec_name": None, "sec_match": None})
        resolved.append(identity)
    return scope.model_copy(update={"positions": tuple(positions.values())}), tuple(resolved), tuple(gaps)
