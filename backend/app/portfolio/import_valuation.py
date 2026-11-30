from collections import defaultdict
from datetime import datetime
from decimal import ROUND_HALF_EVEN, Context, Decimal, localcontext
from uuid import uuid4

from .fixtures import DEMO_INSTRUMENTS, DEMO_LISTINGS
from .holdings import HoldingRow, InvestingExport
from .models import DomainModel, FXObservation, MarketObservation, PortfolioSnapshot, PriceType
from .valuation import ValuationSnapshot, value_portfolio


# Investing redondea el peso relativo a centésimas de punto. Se admite el doble por fila para
# absorber el reparto entre divisas, que también parte de pesos redondeados.
WEIGHT_TOLERANCE_PCT = Decimal("0.02")
_CONTEXT = Context(prec=38, rounding=ROUND_HALF_EVEN)


class ImportedValuation(DomainModel):
    """Datos declarados por Investing, ligados a una valoración concreta de I1."""

    valuation_id: str
    export: InvestingExport


def _row_value(row: HoldingRow) -> tuple[Decimal, str] | None:
    """Importe de la fila en su divisa: el declarado o, si falta, cantidad por precio actual."""
    economics = row.economics
    if economics is None:
        return None
    value, price = economics.market_value, economics.current_price
    if value is not None and value.amount >= 0:
        return value.amount, value.currency
    if price is not None and price.amount > 0 and row.quantity is not None:
        return row.quantity * price.amount, price.currency
    return None


def declared_base_currency(export: InvestingExport) -> str | None:
    """Divisa base de una cartera importada: la del total declarado, la que eligió el usuario en
    Investing. Sin total, la de las posiciones si todas comparten divisa. Si no, queda sin decidir."""
    if export.totals.market_value is not None:
        return export.totals.market_value.currency
    currencies = {value[1] for row in export.rows if (value := _row_value(row)) is not None}
    return currencies.pop() if len(currencies) == 1 else None


def implied_rates(
    portfolio: PortfolioSnapshot, export: InvestingExport, loaded_at: datetime,
) -> tuple[FXObservation, ...]:
    """Deduce las tasas que Investing usó para convertir la cartera a la divisa del total.

    Las tasas se calculan primero respecto a la divisa del total declarado. Con una sola divisa
    distinta, la tasa es exacta: importe en esa divisa entre la parte del total no cubierta por las
    posiciones en la divisa del total. Con varias, esa parte se reparte según el peso relativo
    declarado de cada divisa. Después se expresan respecto a la divisa base de la cartera, que debe
    ser la del total o la de alguna posición. Las conversiones reproducen el total declarado.
    Si falta un dato o alguna fila no cuadra con su peso, no se deduce ninguna tasa.
    """
    total = export.totals.market_value
    base = portfolio.base_currency
    if total is None or total.amount <= 0:
        return ()
    anchor = total.currency
    rows = {(row.instrument_id, row.listing_id): row for row in export.rows}
    with localcontext(_CONTEXT):
        lines: list[tuple[Decimal, str, Decimal | None]] = []
        for position in portfolio.positions:
            row = rows.get((position.instrument_id, position.listing_id))
            value = _row_value(row) if row is not None else None
            if value is None:
                return ()
            lines.append((*value, row.economics.weight_pct))

        amounts: dict[str, Decimal] = defaultdict(Decimal)
        weights: dict[str, Decimal] = defaultdict(Decimal)
        for amount, currency, weight in lines:
            amounts[currency] += amount
            weights[currency] += weight or 0
        others = sorted(currency for currency in amounts if currency != anchor)
        weighted = all(weight is not None for *_, weight in lines)
        residual = total.amount - amounts.get(anchor, Decimal(0))
        if not others or residual <= 0:
            return ()
        if len(others) == 1:
            shares = {others[0]: residual}
        else:
            others_weight = sum(weights[currency] for currency in others)
            if not weighted or others_weight <= 0:
                return ()
            shares = {currency: residual * weights[currency] / others_weight for currency in others}
        if any(amounts[currency] <= 0 or shares[currency] <= 0 for currency in others):
            return ()
        # Unidades de cada divisa por una unidad de la divisa del total.
        per_anchor = {currency: amounts[currency] / shares[currency] for currency in others}
        if weighted:
            for amount, currency, weight in lines:
                in_anchor = amount if currency == anchor else amount / per_anchor[currency]
                if abs(in_anchor / total.amount * 100 - weight) > WEIGHT_TOLERANCE_PCT:
                    return ()
        per_anchor[anchor] = Decimal(1)
        if base not in per_anchor:
            return ()
        rates = {currency: per_anchor[currency] / per_anchor[base]
                 for currency in sorted(amounts) if currency != base}

    source = f"Holdings CSV · FX implícito del total declarado en {anchor}"
    if len(others) > 1:
        source += " y del peso relativo por divisa"
    return tuple(
        FXObservation(
            observation_id=f"investing.com:fx-implicito:{base}{currency}:{uuid4()}",
            provider="investing.com", source=source, license="user_supplied_demo",
            retrieved_at=loaded_at, is_simulated=False,
            base_currency=base, quote_currency=currency, rate=rate, as_of=portfolio.as_of,
        )
        for currency, rate in rates.items()
    )


def value_import(
    portfolio: PortfolioSnapshot, export: InvestingExport, loaded_at: datetime,
) -> tuple[ValuationSnapshot, ImportedValuation]:
    rows = {(row.instrument_id, row.listing_id): row for row in export.rows}
    quotes = []
    declared = {}
    for position in portfolio.positions:
        economics = rows[position.instrument_id, position.listing_id].economics
        if economics is None:
            continue
        price = economics.current_price
        value = economics.market_value
        if value is not None and value.amount >= 0:
            declared[position.position_id] = (value.amount, value.currency)
        if price is not None and price.amount > 0:
            quotes.append(MarketObservation(
                observation_id=str(uuid4()), provider="investing.com", source="Holdings CSV · Precio actual",
                license="user_supplied_demo", retrieved_at=loaded_at, is_simulated=False,
                instrument_id=position.instrument_id, listing_id=position.listing_id,
                value=price.amount, currency=price.currency, price_type=PriceType.IMPORTED,
                price_as_of=portfolio.as_of,
            ))
    valuation = value_portfolio(
        portfolio, quotes, implied_rates(portfolio, export, loaded_at),
        instruments=DEMO_INSTRUMENTS, listings=DEMO_LISTINGS,
        snapshot_id=str(uuid4()), as_of=portfolio.as_of, calculated_at=loaded_at,
        listed_price_type=PriceType.IMPORTED, declared_values=declared,
    )
    return valuation, ImportedValuation(valuation_id=valuation.snapshot_id, export=export)
