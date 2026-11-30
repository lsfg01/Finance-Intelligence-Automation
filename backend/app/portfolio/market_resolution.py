import re
from dataclasses import dataclass

from app.market_data.eodhd import EODHDPriceProvider

from .holdings import EXCHANGES, HoldingRow, investing_ticker, normalize
from .models import AssetType, Instrument, Listing, PriceType


ISIN_PATTERN = re.compile(r"[A-Z]{2}[A-Z0-9]{9}[0-9]")
TICKER_PATTERN = re.compile(r"[A-Z0-9][A-Z0-9._-]*")
CRYPTO_PAIR_PATTERN = re.compile(r"([A-Z0-9]+)[/-]([A-Z]{3})")
LISTED_TYPES = {"common stock", "preferred stock", "etf", "etc", "etn"}
FUND_TYPES = {"fund", "mutual fund"}
US_VENUES = {**EXCHANGES, "nyse american": "XASE", "nyse mkt": "XASE", "bats": "BATS", "cboe": "XCBO"}
US_MICS = {"XNAS", "XNYS", "ARCX", "XASE", "BATS", "XCBO", "OTCM"}
VIRTUAL_EXCHANGES = {"FOREX", "CC", "INDX", "COMM", "GBOND", "BOND", "EUBOND", "MONEY"}
VIRTUAL_ALIASES = {"FX": "FOREX", "CRYPTO": "CC", "CRYPTOCURRENCIES": "CC"}
GENERIC_INVESTING_MARKET = "INVESTING.COM"


@dataclass(frozen=True)
class MarketTarget:
    symbol: str
    currency: str
    price_type: PriceType


def _text(record: dict, field: str) -> str:
    value = record.get(field)
    return value.strip() if isinstance(value, str) else ""


def _mics(exchange: dict) -> set[str]:
    return {
        mic for part in _text(exchange, "OperatingMIC").split(",")
        if re.fullmatch(r"[A-Z0-9]{4}", mic := part.strip().upper())
    }


def _markets(provider: EODHDPriceProvider, market: str) -> tuple[set[str], str | None]:
    name = normalize(market)
    mic = US_VENUES.get(name, market.upper())
    exchanges = provider.exchanges()
    known_mics = set().union(*(_mics(exchange) for exchange in exchanges))
    codes = {
        code for exchange in exchanges
        if (code := _text(exchange, "Code").upper())
        and (name in {normalize(code), normalize(_text(exchange, "Name"))} or mic in _mics(exchange))
    }
    # El catálogo agregado US puede omitir MIC de plazas incluidas, entre ellas NYSE Arca.
    if mic in US_MICS and any(_text(exchange, "Code").upper() == "US" for exchange in exchanges):
        codes.add("US")
    return codes, mic if mic in known_mics or mic in US_MICS else None


def _listing_mic(
    provider: EODHDPriceProvider, code: str, ticker: str, currency: str, market_mic: str | None,
) -> str | None:
    if code == "US":
        mics = {
            US_VENUES.get(normalize(_text(row, "Exchange")), _text(row, "Exchange").upper())
            for row in provider.us_listings(ticker)
            if _text(row, "Code").upper() == ticker and _text(row, "Currency") == currency
        }
        mics &= US_MICS
    else:
        mics = {
            mic for exchange in provider.exchanges()
            if _text(exchange, "Code").upper() == code
            for mic in _mics(exchange)
        }
    if market_mic:
        return market_mic if market_mic in mics else None
    mic = next(iter(mics)) if len(mics) == 1 else ""
    return mic if re.fullmatch(r"[A-Z0-9]{4}", mic) else None


def _virtual_price(
    provider: EODHDPriceProvider, ticker: str, venue: str, currency: str | None,
) -> MarketTarget | None:
    if venue in {"FOREX", "CC"}:
        if venue == "FOREX":
            pair = re.fullmatch(r"([A-Z]{3})/?([A-Z]{3})", ticker)
            code = "".join(pair.groups()) if pair else ""
        else:
            pair = CRYPTO_PAIR_PATTERN.fullmatch(ticker)
            code = "-".join(pair.groups()) if pair else ""
        if pair:
            if currency and currency != pair[2]:
                return None
            return MarketTarget(f"{code}.{venue}", pair[2], PriceType.INDICATIVE)

    if not TICKER_PATTERN.fullmatch(ticker):
        return None
    if not currency:
        currencies = {
            unit for candidate in provider.symbol_records(venue, ticker)
            if _text(candidate, "Code").upper() == ticker
            and re.fullmatch(r"[A-Z]{3}", unit := _text(candidate, "Currency"))
        }
        if len(currencies) != 1:
            return None
        currency = next(iter(currencies))
    return MarketTarget(f"{ticker}.{venue}", currency, PriceType.REFERENCE)


def _index_name(name: str) -> str:
    words = normalize(name).split()
    return " ".join(word for word in words if word not in {"index", "indice"})


def _catalog_price(
    provider: EODHDPriceProvider, ticker: str, venue: str, currency: str | None,
    *, index_name: str = "",
) -> MarketTarget | None:
    matches = [
        unit for candidate in provider.symbol_records(venue, ticker)
        if _text(candidate, "Code").upper() == ticker
        and _text(candidate, "Exchange").upper() == venue
        and re.fullmatch(r"[A-Z]{3}", unit := _text(candidate, "Currency"))
        and (not currency or currency == unit)
        and (venue != "INDX" or (
            _text(candidate, "Type").casefold() == "index"
            and index_name == _index_name(_text(candidate, "Name"))
        ))
    ]
    if len(matches) != 1:
        return None
    price_type = PriceType.REFERENCE if venue == "INDX" else PriceType.INDICATIVE
    return MarketTarget(f"{ticker}.{venue}", matches[0], price_type)


def resolve_investing_price(
    provider: EODHDPriceProvider, row: HoldingRow, instrument: Instrument | None, listing: Listing | None,
) -> MarketTarget | None:
    # Los snapshots anteriores guardaban el símbolo o ISIN en label.
    label = row.label.upper()
    legacy_isin = label if row.ticker is None and ISIN_PATTERN.fullmatch(label) else None
    market_code = row.exchange.upper()
    market_code = VIRTUAL_ALIASES.get(market_code, market_code)
    legacy_ticker = label if row.exchange and not legacy_isin and (
        label != row.name.upper() or market_code in {"FOREX", "CC", GENERIC_INVESTING_MARKET}
    ) else ""
    symbol = row.ticker if row.ticker is not None else legacy_ticker
    isin = row.isin or legacy_isin or (symbol.upper() if ISIN_PATTERN.fullmatch(symbol.upper()) else None)
    if isin and not ISIN_PATTERN.fullmatch(isin):
        isin = None
    fallback_isin = isin or (instrument.isin if instrument else None)
    market = listing.mic if listing else row.exchange
    ticker = investing_ticker(symbol, row.exchange)
    currency = row.currency
    if not currency and row.economics and row.economics.current_price:
        currency = row.economics.current_price.currency
    if not currency and listing:
        currency = listing.currency
    if not currency and instrument and instrument.asset_type == AssetType.MUTUAL_FUND:
        currency = instrument.share_class_currency
    if market_code == GENERIC_INVESTING_MARKET and (pair := CRYPTO_PAIR_PATTERN.fullmatch(ticker)):
        if currency and currency != pair[2]:
            return None
        return _catalog_price(provider, "-".join(pair.groups()), "CC", pair[2])
    if ticker.startswith(".") and TICKER_PATTERN.fullmatch(ticker[1:]) and (index_name := _index_name(row.name)):
        return _catalog_price(provider, ticker[1:], "INDX", currency, index_name=index_name)
    bare_ticker, _, suffix = ticker.rpartition(".")
    if suffix in VIRTUAL_EXCHANGES:
        if market_code and market_code != suffix:
            return None
        return _virtual_price(provider, bare_ticker, suffix, currency)
    if market_code in VIRTUAL_EXCHANGES:
        return _virtual_price(provider, ticker, market_code, currency)
    if not market and bare_ticker and suffix:
        codes, _ = _markets(provider, suffix)
        if suffix in codes:
            market = suffix
    if not (market and TICKER_PATTERN.fullmatch(ticker)) and not fallback_isin:
        return None
    codes, market_mic = _markets(provider, market) if market else (set(), None)
    if market and not codes:
        return None
    exchange = next(iter(codes)) if len(codes) == 1 else None
    if suffix in codes:
        ticker = bare_ticker

    def match(query: str, *, by_isin: bool) -> MarketTarget | None:
        matches: set[tuple[MarketTarget, str]] = set()
        for candidate in provider.search(query, exchange=exchange):
            code = _text(candidate, "Code").upper()
            venue = _text(candidate, "Exchange").upper()
            quote_currency = _text(candidate, "Currency")
            asset_type = normalize(_text(candidate, "Type"))
            candidate_isin = _text(candidate, "ISIN").upper()
            if (not TICKER_PATTERN.fullmatch(code) or not re.fullmatch(r"[A-Z0-9]+", venue)
                    or (codes and venue not in codes) or (not by_isin and code != query)
                    or (by_isin and candidate_isin != query)
                    or (isin and candidate_isin and candidate_isin != isin)
                    or not re.fullmatch(r"[A-Z]{3}", quote_currency)
                    or (currency and quote_currency != currency)):
                continue
            if not listing and venue == "EUFUND" and asset_type in FUND_TYPES:
                matches.add((MarketTarget(f"{code}.{venue}", quote_currency, PriceType.NAV), candidate_isin))
            elif asset_type and (not instrument or instrument.asset_type != AssetType.MUTUAL_FUND):
                if _listing_mic(provider, venue, code, quote_currency, market_mic):
                    price_type = PriceType.EOD_CLOSE if asset_type in LISTED_TYPES else PriceType.REFERENCE
                    matches.add((MarketTarget(f"{code}.{venue}", quote_currency, price_type), candidate_isin))
        return next(iter(matches))[0] if len(matches) == 1 else None

    if codes and TICKER_PATTERN.fullmatch(ticker):
        target = match(ticker, by_isin=False)
        if target:
            return target
    if fallback_isin and ISIN_PATTERN.fullmatch(fallback_isin):
        return match(fallback_isin, by_isin=True)
    return None
