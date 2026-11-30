import csv
import re
import unicodedata
from datetime import date, datetime, time
from decimal import Decimal, localcontext
from hashlib import sha256
from io import StringIO
import json
from typing import Annotated, Literal
from uuid import uuid4

from pydantic import AwareDatetime, Field, StringConstraints

from .fixtures import DEMO_INSTRUMENTS, DEMO_LISTINGS
from .models import (
    Account, AssetType, CalendarDate, Currency, DomainModel, ExactDecimal, HoldingReference,
    Instrument, Listing, PortfolioSnapshot, Position,
)


class HoldingsSource(DomainModel):
    provider: Literal["investing.com", "alpaca-paper"]
    reference_date: CalendarDate | None = None
    loaded_at: AwareDatetime
    reference_origin: Literal["csv", "filename"] | None = None


class ImportFile(DomainModel):
    account: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]
    csv: str = Field(min_length=1, max_length=1_000_000, repr=False)
    filename: str | None = Field(default=None, max_length=255)


class ConfirmImport(ImportFile):
    preview_token: str = Field(pattern=r"^[0-9]{1,12}:[0-9a-f]{64}$")


class Money(DomainModel):
    amount: ExactDecimal
    currency: Currency


class ProfitLoss(DomainModel):
    money: Money | None = None
    percentage: ExactDecimal | None = None


class InvestingTotals(DomainModel):
    market_value: Money | None = None
    open_pnl: ProfitLoss | None = None
    daily_pnl: ProfitLoss | None = None
    total_pnl: ProfitLoss | None = None


class HoldingEconomics(DomainModel):
    average_price: Money | None = None
    current_price: Money | None = None
    market_value: Money | None = None
    commission: Money | None = None
    weight_pct: ExactDecimal | None = None
    daily_pnl: ProfitLoss | None = None
    net_pnl: ProfitLoss | None = None
    quote_time: time | None = None


class HoldingLot(DomainModel):
    quantity: ExactDecimal
    opened_on: CalendarDate | None = None
    entry_price: Money | None = None


class HoldingRow(DomainModel):
    line: int
    label: str
    exchange: str
    quantity: ExactDecimal | None
    instrument_id: str | None = None
    listing_id: str | None = None
    reference_date: CalendarDate | None = None
    issue: str | None = None
    name: str = ""
    side: Literal["long"] | None = None
    economics: HoldingEconomics | None = None
    lots: tuple[HoldingLot, ...] | None = None
    warnings: tuple[str, ...] = ()
    reference: HoldingReference | None = None
    lot_references: tuple[HoldingReference, ...] = ()
    # Compatibilidad de lectura con snapshots de la rama de cotizaciones anterior a F8.
    ticker: str | None = Field(default=None, exclude=True)
    isin: str | None = Field(default=None, exclude=True)
    currency: Currency | None = Field(default=None, exclude=True)


class InvestingExport(DomainModel):
    rows: tuple[HoldingRow, ...]
    totals: InvestingTotals = InvestingTotals()
    reference_date: CalendarDate | None = None
    reference_origin: Literal["csv", "filename"] | None = None


def normalize(value: str) -> str:
    text = unicodedata.normalize("NFKD", value.casefold())
    return " ".join("".join(char for char in text if not unicodedata.combining(char)).split())


HEADERS = {
    "symbol": {"symbol", "ticker", "ticker symbol", "simbolo"},
    "name": {"name", "instrument", "instrument name", "nombre", "instrumento"},
    "isin": {"isin"},
    "provider_id": {"provider id", "instrument id", "asset id", "id del instrumento"},
    "asset_class": {"asset class", "asset type", "security type", "clase de activo", "tipo de activo"},
    "exchange": {"exchange", "stock exchange", "market", "bolsa", "mercado"},
    "currency": {"currency", "moneda", "divisa"},
    "quantity": {"quantity", "qty", "amount", "shares", "units", "cantidad", "acciones", "unidades"},
    "reference": {"as of", "as of date", "reference date", "fecha de referencia"},
    "side": {"side", "position", "type", "transaction type", "tipo", "tipo de transaccion", "direccion"},
}

NAME_ALIASES = {"microsoft corp": "microsoft", "microsoft corporation": "microsoft"}
INVESTING_EXCHANGES = {("SPY", "nyse"): "NYSE Arca"}
POSITION_SECTIONS = {"resumen de posiciones", "positions summary", "position summary", "open positions summary",
                     "posiciones abiertas", "open positions"}
POSITION_TOTALS = {"val. mercado", "valor de mercado", "market value", "b/p posic. abiertas",
                   "b/p diario", "b/p total", "open positions p/l", "open p/l", "daily p/l", "total p/l"}

TOTAL_KEYS = dict.fromkeys(("val. mercado", "valor de mercado", "market value"), "market_value")
TOTAL_KEYS.update(dict.fromkeys(("b/p posic. abiertas", "open positions p/l", "open p/l"), "open_pnl"))
TOTAL_KEYS.update(dict.fromkeys(("b/p diario", "daily p/l"), "daily_pnl"))
TOTAL_KEYS.update(dict.fromkeys(("b/p total", "total p/l"), "total_pnl"))
LOT_SECTIONS = {"posiciones abiertas", "open positions"}
OTHER_SECTIONS = {"posiciones cerradas", "closed positions", "transacciones", "transactions"}
ECONOMIC_HEADERS = {
    "average_price": {"precio medio", "average price", "avg. price", "avg price"},
    "current_price": {"precio actual", "current price"},
    "market_value": {"val. mercado", "valor de mercado", "market value"},
    "commission": {"comision", "commission"},
    "weight": {"peso relativo", "weight", "weight %"},
    "daily_pnl": {"b/p diario", "daily p/l"},
    "daily_pct": {"% b/p diario", "daily p/l %", "daily p/l%"},
    "net_pnl": {"b/p neto", "net p/l"},
    "net_pct": {"% b/p neto", "net p/l %", "net p/l%"},
    "quote_time": {"fecha/hora", "date/time", "time"},
    "opened_on": {"fecha apertura", "open date", "opening date"},
    "entry_price": {"precio entrada", "entry price", "open price"},
}

EXCHANGES = {
    "nasdaq": "XNAS", "nasdaqgs": "XNAS", "nasdaq global select": "XNAS",
    "nasdaq global select market": "XNAS", "xnas": "XNAS",
    "xetra": "XETR", "xetr": "XETR", "etr": "XETR",
    "london": "XLON", "lse": "XLON", "londres": "XLON", "xlon": "XLON",
    "madrid": "XMAD", "bolsa de madrid": "XMAD", "xmad": "XMAD",
    "nyse arca": "ARCX", "nysearca": "ARCX", "arca": "ARCX", "arcx": "ARCX",
    "new york stock exchange": "XNYS", "nyse": "XNYS", "xnys": "XNYS",
    "nyse american": "XASE", "amex": "XASE", "xase": "XASE",
    "cboe": "BATS", "bats": "BATS", "iex": "IEXG",
}


def investing_reference(fields: dict[str, str]) -> HoldingReference:
    symbol = fields.get("symbol", "")
    exchange = fields.get("exchange", "")
    mic = EXCHANGES.get(normalize(exchange))
    ticker = symbol.upper()
    normalization = None
    if mic == "XNAS" and re.fullmatch(r"[A-Z0-9]+\.O", ticker):
        ticker = ticker.removesuffix(".O")
        normalization = "investing.com: Nasdaq .O"
    return HoldingReference(
        provider="investing.com", name=fields.get("name") or None,
        original_symbol=symbol or None, ticker=ticker or None, exchange=exchange or None, mic=mic,
        isin=fields.get("isin") or None, provider_id=fields.get("provider_id") or None,
        asset_class=fields.get("asset_class") or None, currency=fields.get("currency") or None,
        normalization=normalization,
    )


def historical_investing_reference(row: HoldingRow) -> HoldingReference:
    label = row.label
    label_isin = label if re.fullmatch(r"[A-Z]{2}[A-Z0-9]{9}[0-9]", label.upper()) else ""
    symbol = row.ticker
    if symbol is None:
        symbol = label if not label_isin and (label != row.name or "/" in label or label.startswith(".")) else ""
    return investing_reference({"symbol": symbol, "isin": row.isin or label_isin, "name": row.name,
                                "exchange": row.exchange, "currency": row.currency or ""})


def resolve_holding(
    *, symbol: str, exchange: str, currency: str = "", isin: str = "", name: str = ""
) -> tuple[Instrument | None, Listing | None, str | None]:
    tickers = tuple(listing for listing in DEMO_LISTINGS if listing.ticker == symbol.upper())
    ticker_ids = {listing.instrument_id for listing in tickers}
    name = normalize(name).rstrip(".")
    name = NAME_ALIASES.get(name, name)
    named_ids = {item.instrument_id for item in DEMO_INSTRUMENTS if name == normalize(item.name)}
    candidates = [
        instrument for instrument in DEMO_INSTRUMENTS
        if (not isin or instrument.isin == isin.upper())
        and (not named_ids or instrument.instrument_id in named_ids)
        and (isin or named_ids or ticker_ids)
        and (not symbol or instrument.instrument_id in ticker_ids)
    ]
    mic = EXCHANGES.get(normalize(exchange))
    if mic:
        ids = {listing.instrument_id for listing in DEMO_LISTINGS if listing.mic == mic}
        candidates = [item for item in candidates if item.instrument_id in ids] or candidates
    if len(candidates) != 1:
        return None, None, "Instrumento desconocido o ambiguo en el catálogo I1"
    instrument = candidates[0]
    listings = [
        listing for listing in DEMO_LISTINGS if listing.instrument_id == instrument.instrument_id
    ]
    if not listings:
        if exchange or (currency and instrument.share_class_currency != currency.upper()):
            return instrument, None, "Plaza o moneda incompatible con el instrumento"
        return instrument, None, None
    matching = [
        listing for listing in listings
        if listing.mic == mic and (not symbol or listing.ticker == symbol.upper())
        and (not currency or listing.currency == currency.upper())
    ]
    if len(matching) != 1:
        return instrument, None, "Plaza ambigua o incompatible. Indica la bolsa del instrumento"
    return instrument, matching[0], None


def _number(value: str, *, quantity: bool = False, english: bool = False) -> Decimal:
    value = value.replace("−", "-").strip()
    if not quantity:
        grouping = "," if english else "."
        pattern = r"[+-]?\d{1,3}(?:,\d{3})+(?:\.\d+)?" if english else r"[+-]?\d{1,3}(?:\.\d{3})+(?:,\d+)?"
        if re.fullmatch(pattern, value):
            value = value.replace(grouping, "")
    if len(value) > 30 or not re.fullmatch(r"[+-]?\d+(?:[.,]\d+)?", value):
        raise ValueError("formato numérico inválido")
    return Decimal(value.replace(",", "."))


_CURRENCIES = {"€": "EUR", "£": "GBP", "US$": "USD", "C$": "CAD", "A$": "AUD"}


def _money(value: str, fallback: str | None = None, *, english: bool = False) -> Money:
    value = value.replace("−", "-")
    sign = value[0] if value.startswith(("+", "-")) else ""
    if sign:
        value = value[1:].lstrip()
    match = re.fullmatch(r"(?:(US\$|C\$|A\$|[$€£]|[A-Z]{3})\s*)?([+−\-\d.,]+)\s*"
                         r"(US\$|C\$|A\$|[$€£]|[A-Z]{3})?", value)
    if not match:
        raise ValueError("importe inválido")
    prefix, amount, suffix = match.groups()
    marker = prefix or suffix
    if marker == "$":
        currency = fallback if fallback in {"USD", "CAD", "AUD", "NZD", "HKD", "SGD", "MXN"} else "USD"
    else:
        currency = _CURRENCIES.get(marker, marker) if marker else fallback
    if not currency or (prefix and suffix and prefix != suffix):
        raise ValueError("divisa no identificada")
    return Money(amount=_number(sign + amount, english=english), currency=currency)


def _pct(value: str) -> Decimal:
    return _number(value.removesuffix("%").strip(), quantity=True)


def _total_pnl(value: str, *, english: bool = False) -> ProfitLoss:
    parts = re.fullmatch(r"(.+?)\s*/\s*([+−\-\d.,]+\s*%)\s*(.*)", value)
    if not parts:
        return ProfitLoss(money=_money(value, english=english))
    amount, percentage, currency = parts.groups()
    return ProfitLoss(money=_money(f"{amount} {currency}".strip(), english=english), percentage=_pct(percentage))


def _values(fields: dict[str, str], key: str, read, warnings: list[str]):
    value = fields.get(key, "")
    if value in {"", "--", "-", "—"}:
        return None
    try:
        return read(value)
    except ValueError:
        warnings.append(f"Dato opcional inválido: {key}")
        return None


def _open_date(value: str, *, english: bool) -> date:
    if "/" in value:
        return datetime.strptime(value, "%m/%d/%Y" if english else "%d/%m/%Y").date()
    return date.fromisoformat(value)


def _read_row(line: int, fields: dict[str, str], *, lot: bool, english: bool) -> tuple[HoldingRow, HoldingLot | None]:
    try:
        quantity = _number(fields["quantity"], quantity=True)
    except ValueError:
        quantity = None
    exchange, symbol, name = (fields.get(key, "") for key in ("exchange", "symbol", "name"))
    identity = investing_reference(fields)
    ticker = identity.ticker or ""
    instrument, listing, unmapped = resolve_holding(
        symbol=ticker, exchange=INVESTING_EXCHANGES.get((ticker.upper(), normalize(exchange)), exchange),
        currency=fields.get("currency", ""), isin=fields.get("isin", ""), name=name,
    )
    label = symbol or fields.get("isin", "") or name or fields.get("provider_id", "")
    instrument_id = instrument.instrument_id if instrument and not unmapped else None
    if instrument_id is None and label:
        key = json.dumps((normalize(label), normalize(exchange)), ensure_ascii=False)
        instrument_id = "investing:" + sha256(key.encode("utf-8")).hexdigest()
    currency = listing.currency if listing else instrument.share_class_currency if instrument and not unmapped else None
    currency = fields.get("currency", "").upper() or currency
    side = normalize(fields.get("side", ""))
    is_long = side in {"long", "buy", "compra", "largo"} or "side" not in fields
    warnings: list[str] = []
    reference = _values(fields, "reference", date.fromisoformat, warnings)
    issues = [
        "Cantidad inválida" if quantity is None or quantity <= 0 else None,
        "Tipo de posición incompatible con tenencias largas" if not is_long else None,
        "Fecha de referencia inválida" if warnings else None,
        "Falta símbolo, nombre, ISIN o identificador del proveedor" if not label else None,
    ]
    def money(key: str, fallback: str | None = None) -> Money | None:
        return _values(fields, key, lambda value: _money(value, fallback, english=english), warnings)

    def pnl(key: str) -> ProfitLoss | None:
        amount = money(f"{key}_pnl")
        percentage = _values(fields, f"{key}_pct", _pct, warnings)
        return ProfitLoss(money=amount, percentage=percentage) if amount is not None or percentage is not None else None

    economics = None
    detail = None
    declared_value = money("market_value", currency)
    currency = currency or (declared_value.currency if declared_value else None)
    if lot and quantity is not None:
        detail = HoldingLot(quantity=quantity, opened_on=_values(
                                fields, "opened_on", lambda value: _open_date(value, english=english), warnings),
                            entry_price=money("entry_price", currency))
    if not lot:
        economics = HoldingEconomics(
            average_price=money("average_price", currency), current_price=money("current_price", currency),
            market_value=declared_value, commission=money("commission", currency),
            weight_pct=_values(fields, "weight", _pct, warnings), daily_pnl=pnl("daily"), net_pnl=pnl("net"),
            quote_time=_values(fields, "quote_time", time.fromisoformat, warnings)
            if "/" not in fields.get("quote_time", "") else None,
        )
        price, value = economics.current_price, economics.market_value
        if (instrument and not unmapped and instrument.asset_type in {AssetType.EQUITY, AssetType.ETF}
                and quantity is not None and price and value and price.currency == value.currency):
            with localcontext() as context:
                context.prec = 38
                if abs(quantity * price.amount - value.amount) > Decimal("0.01"):
                    warnings.append("El valor declarado difiere de cantidad por precio actual")
    return HoldingRow(
        line=line, label=label, name=name, exchange=exchange,
        quantity=quantity, reference_date=reference,
        instrument_id=instrument_id,
        listing_id=listing.listing_id if listing else None, side="long" if is_long else None,
        issue=" · ".join(issue for issue in issues if issue) or None, economics=economics,
        warnings=tuple(warnings), reference=identity,
    ), detail


def _columns(header: list[str]) -> dict[str, int]:
    values = [normalize(value) for value in header]
    indexes = {}
    for key, aliases in (HEADERS | ECONOMIC_HEADERS).items():
        matches = [index for index, value in enumerate(values) if value in aliases]
        if len(matches) > 1:
            raise ValueError(f"El CSV contiene columnas duplicadas para {key}")
        if matches:
            indexes[key] = matches[0]
    return indexes


def _has_holdings_columns(columns: dict[str, int]) -> bool:
    return "quantity" in columns and bool(columns.keys() & {"symbol", "isin", "name", "provider_id"})


def _reference_from_filename(filename: str, *, english: bool) -> date | None:
    match = re.search(r"(?<!\d)(\d{4}-\d{2}-\d{2}|\d{8})(?=\.csv$)", filename, re.I)
    if match:
        try:
            return (date.fromisoformat(match[1]) if "-" in match[1]
                    else datetime.strptime(match[1], "%m%d%Y" if english else "%d%m%Y").date())
        except ValueError:
            pass
    return None


def read_investing(text: str, filename: str = "") -> InvestingExport:
    text = text.removeprefix("\ufeff")
    for delimiter in (",", ";", "\t"):
        reader = csv.reader(StringIO(text, newline=""), delimiter=delimiter, strict=True)
        try:
            header = next((row for row in reader if any(cell.strip() for cell in row)), [])
            if len(header) == 1 and normalize(header[0]) in POSITION_SECTIONS:
                header = next((row for row in reader if any(cell.strip() for cell in row)), [])
        except csv.Error:
            continue
        columns = _columns(header)
        if _has_holdings_columns(columns):
            english = normalize(header[columns["quantity"]]) in {"quantity", "qty", "amount", "shares", "units"}
            break
    else:
        raise ValueError("El CSV Holdings necesita una columna de cantidad y otra de identificación del instrumento")

    summary: list[HoldingRow] = []
    details: list[tuple[HoldingRow, HoldingLot | None]] = []
    totals = {}
    section = "summary"
    section_label = "Resumen de posiciones"
    expect_header = True
    saw_lots = False
    width = 0
    indexes = {}
    reader = csv.reader(StringIO(text, newline=""), delimiter=delimiter, strict=True)
    for cells in reader:
        if not any(value.strip() for value in cells):
            continue
        label = normalize(cells[0])
        if len(cells) == 1 and label in POSITION_SECTIONS | OTHER_SECTIONS:
            section_label = cells[0]
            section = "lots" if label in LOT_SECTIONS else "summary" if label in POSITION_SECTIONS else "other"
            saw_lots |= section == "lots"
            expect_header = True
            continue
        if section == "other":
            continue
        if len(cells) == 2 and label in POSITION_TOTALS:
            if section == "summary" and cells[1].strip() not in {"", "--", "-", "—"}:
                key = TOTAL_KEYS[label]
                try:
                    parse = _money if key == "market_value" else _total_pnl
                    totals[key] = parse(cells[1].strip(), english=english)
                except ValueError:
                    raise ValueError(f"{section_label}, fila {reader.line_num}: total {cells[0]} inválido") from None
            continue
        if expect_header or any(normalize(cell) in HEADERS["quantity"] for cell in cells):
            candidate = _columns(cells)
            if expect_header and not _has_holdings_columns(candidate):
                raise ValueError(f"{section_label}, fila {reader.line_num}: cabecera sin cantidades o instrumentos")
            if _has_holdings_columns(candidate):
                width, indexes, expect_header = len(cells), candidate, False
                continue
        if len(cells) != width:
            raise ValueError(f"{section_label}, fila {reader.line_num}: número de columnas inesperado")
        fields = {key: cells[index].strip() for key, index in indexes.items()}
        row, lot = _read_row(reader.line_num, fields, lot=section == "lots", english=english)
        if section == "lots":
            details.append((row, lot))
        else:
            summary.append(row)
    if not summary:
        raise ValueError("Resumen de posiciones: el archivo no contiene posiciones con cantidades")

    def identity(row: HoldingRow) -> tuple[str | None, str | None]:
        return row.instrument_id, row.listing_id

    keys = {identity(row) for row in summary if row.instrument_id is not None}
    lots_by_key: dict[tuple, list[HoldingLot]] = {}
    lot_references: dict[tuple, list[HoldingReference]] = {}
    for row, lot in details:
        if row.issue or lot is None or identity(row) not in keys:
            issue = row.issue or "Lote sin posición correspondiente en el resumen"
            raise ValueError(f"Posiciones abiertas, fila {row.line}: {issue}")
        lots_by_key.setdefault(identity(row), []).append(lot)
        if row.reference:
            lot_references.setdefault(identity(row), []).append(row.reference)
    seen: set[tuple] = set()
    rows = []
    listed_labels = {normalize(row.label) for row in summary if row.exchange}
    with localcontext() as context:
        context.prec = 38
        for row in summary:
            key = identity(row)
            lots = tuple(lots_by_key.get(key, ())) if saw_lots else None
            issue = row.issue
            if not issue and not row.exchange and normalize(row.label) in listed_labels:
                issue = "Plaza ambigua para un símbolo repetido en el archivo"
            if not issue and key in seen:
                issue = "Posición duplicada en el resumen"
            if not issue and lots is not None and sum(lot.quantity for lot in lots) != row.quantity:
                issue = "Las cantidades de los lotes no coinciden con la posición"
            references = tuple(ref for ref in dict.fromkeys(lot_references.get(key, ())) if ref != row.reference)
            rows.append(row.model_copy(update={"lots": lots, "lot_references": references, "issue": issue}))
            seen.add(key)
    references = {row.reference_date for row in rows if row.reference_date is not None}
    if len(references) > 1:
        raise ValueError("Resumen de posiciones: las fechas de referencia deben coincidir")
    reference = next(iter(references), None)
    origin = "csv" if reference else None
    if not reference and (reference := _reference_from_filename(filename, english=english)) is not None:
        origin = "filename"
    if reference:
        rows = [row.model_copy(update={"reference_date": reference}) for row in rows]
    return InvestingExport(rows=tuple(rows), totals=InvestingTotals(**totals),
                           reference_date=reference, reference_origin=origin)


def build_holdings(
    account: Account, rows: tuple[HoldingRow, ...], provider: Literal["investing.com", "alpaca-paper"],
    loaded_at: datetime, *, base_currency: str = "EUR",
) -> tuple[PortfolioSnapshot, HoldingsSource]:
    quantities: dict[tuple[str, str | None, date], Decimal] = {}
    identities: dict[tuple[str, str | None, date], list[HoldingReference]] = {}
    references = [row.reference_date for row in rows if row.reference_date is not None]
    if any(reference > loaded_at.date() for reference in references):
        raise ValueError("La fecha de referencia es posterior a la carga")
    reference = max(references) if rows and len(references) == len(rows) else None
    as_of = reference or loaded_at.date()
    with localcontext() as context:
        context.prec = 38
        for row in rows:
            if row.issue or row.instrument_id is None or row.quantity is None:
                raise ValueError("La carga contiene posiciones sin resolver")
            key = (row.instrument_id, row.listing_id, row.reference_date or as_of)
            quantities[key] = quantities.get(key, Decimal(0)) + row.quantity
            for identity in (row.reference, *row.lot_references):
                if identity is not None:
                    identities.setdefault(key, []).append(identity)
    return PortfolioSnapshot(
        snapshot_id=str(uuid4()), portfolio_id=account.account_id, version=1,
        base_currency=base_currency, accounts=(account,), as_of=as_of, is_simulated=True,
        positions=tuple(
            Position(position_id=f"{account.account_id}:{listing or instrument}:{day}", account_id=account.account_id,
                     instrument_id=instrument, listing_id=listing, quantity=quantity, as_of=day,
                     references=tuple(dict.fromkeys(identities.get((instrument, listing, day), ()))))
            for (instrument, listing, day), quantity in quantities.items()
        ),
    ), HoldingsSource(provider=provider, reference_date=reference, loaded_at=loaded_at)
