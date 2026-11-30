from csv import Error as CSVError
from datetime import date, datetime, timedelta, timezone
from http.client import HTTPException
from urllib.error import HTTPError
from uuid import uuid4

from app.market_data.ecb import ECBFXProvider
from app.market_data.eodhd import EODHDPriceProvider

from .fixtures import DEMO_AS_OF, DEMO_INSTRUMENTS, DEMO_LISTINGS, FixtureMarketDataProvider
from .holdings import InvestingExport
from .market_resolution import MarketTarget, resolve_investing_price
from .models import AssetType, FXObservation, Instrument, Listing, MarketObservation, PortfolioSnapshot, PriceType
from .valuation import ResolvedMarketPrice, ValuationSnapshot, value_portfolio
from .valuation_store import ValuationSnapshotStore


BITCOIN_EUR_SYMBOL = "BTC-EUR.CC"

DEMO_EXCHANGE_CODES = {"XETR": "XETRA", "XLON": "LSE", "XMAD": "MC", "XNAS": "US", "ARCX": "US"}
LIVE_MAX_PRICE_AGE_DAYS = 7


class MarketCredentialsRejected(Exception):
    """EODHD no acepta la credencial configurada."""


class MarketPricesUnavailable(Exception):
    """El refresco no produjo una cotización utilizable."""


def refresh_demo_prices(store: ValuationSnapshotStore, portfolio: PortfolioSnapshot) -> ValuationSnapshot:
    """Guarda una valoración de la cartera multiactivo con observaciones simuladas."""
    provider = FixtureMarketDataProvider()
    quotes = tuple(
        observation
        for position in portfolio.positions
        if (observation := provider.get_latest(position.instrument_id, position.listing_id)) is not None
    )
    rate = provider.get_rate(portfolio.base_currency, "USD", DEMO_AS_OF)
    # Reuse the dated fixtures for later holdings while retaining their original market dates.
    as_of = max(DEMO_AS_OF, portfolio.as_of)
    snapshot = value_portfolio(
        portfolio,
        quotes,
        (rate,) if rate is not None else (),
        instruments=DEMO_INSTRUMENTS,
        listings=DEMO_LISTINGS,
        snapshot_id=str(uuid4()),
        as_of=as_of,
        calculated_at=datetime.now(timezone.utc),
        max_price_age_days=(as_of - DEMO_AS_OF).days,
    )
    store.save(snapshot, mode="simulated")
    return snapshot


def _demo_market_target(instrument: Instrument | None, listing: Listing | None) -> MarketTarget | None:
    if listing and (exchange := DEMO_EXCHANGE_CODES.get(listing.mic)):
        return MarketTarget(f"{listing.ticker}.{exchange}", listing.currency, PriceType.EOD_CLOSE)
    if instrument and instrument.asset_type == AssetType.MUTUAL_FUND and instrument.isin:
        if instrument.share_class_currency == "EUR":
            return MarketTarget(f"{instrument.isin}.EUFUND", "EUR", PriceType.NAV)
    if instrument and instrument.asset_type == AssetType.CRYPTO and instrument.name == "Bitcoin":
        return MarketTarget(BITCOIN_EUR_SYMBOL, "EUR", PriceType.INDICATIVE)
    return None


def refresh_market_prices(
    store: ValuationSnapshotStore, portfolio: PortfolioSnapshot, token: str, *,
    imported: InvestingExport | None = None,
) -> ValuationSnapshot:
    as_of = datetime.now(timezone.utc).date()
    start = as_of - timedelta(days=LIVE_MAX_PRICE_AGE_DAYS)
    provider = EODHDPriceProvider(token)
    fx_provider = ECBFXProvider()
    instruments = {item.instrument_id: item for item in DEMO_INSTRUMENTS}
    listings = {item.listing_id: item for item in DEMO_LISTINGS}
    rows = {(row.instrument_id, row.listing_id): row for row in imported.rows} if imported else {}
    resolved: dict[tuple[str, str | None], ResolvedMarketPrice] = {}
    quotes: list[MarketObservation] = []
    keys = dict.fromkeys((position.instrument_id, position.listing_id) for position in portfolio.positions)
    for instrument_id, listing_id in keys:
        instrument = instruments.get(instrument_id)
        listing = listings.get(listing_id) if listing_id else None
        try:
            row = rows.get((instrument_id, listing_id))
            target = (
                resolve_investing_price(provider, row, instrument, listing)
                if row and (instrument is None or instrument.asset_type != AssetType.CRYPTO)
                else _demo_market_target(instrument, listing)
            )
            if target is None:
                continue
            quote_listing_id = listing_id
            if quote_listing_id is None and target.price_type == PriceType.EOD_CLOSE:
                quote_listing_id = f"EODHD:{target.symbol}"
            if row:
                resolved[instrument_id, listing_id] = ResolvedMarketPrice(
                    quote_listing_id, target.currency, target.price_type,
                )
            # EODHD incluye una barra todavía abierta para el día UTC en curso.
            end = as_of - timedelta(days=1) if target.price_type == PriceType.INDICATIVE else as_of
            price = provider.get_latest(
                symbol=target.symbol, instrument_id=instrument_id, listing_id=quote_listing_id,
                currency=target.currency, price_type=target.price_type, start=start, end=end,
            )
        except HTTPError as error:
            error.close()
            if error.code == 401:
                raise MarketCredentialsRejected from None
            continue
        except (OSError, ValueError, HTTPException):
            continue
        if price is not None:
            quotes.append(price)

    fx: list[FXObservation] = []
    fx_keys = dict.fromkeys(
        (price.currency, price.price_as_of) for price in quotes
        if price.price_type != PriceType.REFERENCE
        and price.currency != portfolio.base_currency and type(price.price_as_of) is date
    )
    for currency, price_date in fx_keys:
        try:
            rate = fx_provider.get_rate(portfolio.base_currency, currency, price_date)
        except HTTPError as error:
            error.close()
            continue
        except (OSError, ValueError, HTTPException, CSVError):
            continue
        if rate is not None and rate.as_of == price_date:
            fx.append(rate)

    snapshot = value_portfolio(
        portfolio, quotes, fx,
        instruments=instruments.values(),
        listings=listings.values(),
        resolved_prices={
            position.position_id: resolved[position.instrument_id, position.listing_id]
            for position in portfolio.positions
            if (position.instrument_id, position.listing_id) in resolved
        },
        snapshot_id=str(uuid4()),
        as_of=as_of,
        calculated_at=datetime.now(timezone.utc),
        max_price_age_days=LIVE_MAX_PRICE_AGE_DAYS,
    )
    if imported and not snapshot.price_observations:
        raise MarketPricesUnavailable
    store.save(snapshot, mode="live")
    return snapshot
