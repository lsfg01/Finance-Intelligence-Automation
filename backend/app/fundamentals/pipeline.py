"""Resuelve emisores, reúne las capturas y calcula un lote de fundamentales por empresa."""

from collections.abc import Callable
from dataclasses import dataclass, replace
from datetime import date, datetime
from decimal import Decimal
from hashlib import sha256
import re

from app.news.edgar import EdgarError
from app.news.identities import SEC_MARKETS, SecDirectory, market
from app.news.sources import EDGAR_ISSUERS
from app.portfolio.analysis_view import PortfolioAnalysisView
from app.portfolio.models import AssetType, MarketObservation, PriceType

from .contracts import (
    IndicatorBatch, IssuerFundamentals, IssuerIdentity, PortfolioFundamentals, SkippedPosition, SourceRecord,
    TraceInput,
)
from .facts import Accounts, AccountsError, check_age, esef_accounts, sec_accounts
from .levels import level
from .listings import find_isin, venue
from .formulas import DEFINITIONS_VERSION, Inputs, Quote, calculate
from .sources import ESEF_URL, FreeSources, SourceError


EQUITY_TYPES = {"Common Stock", "REIT", "Preference"}
RECEIPT = "Depositary Receipt"
PRICE_TYPES = {PriceType.EOD_CLOSE, PriceType.LAST, PriceType.IMPORTED}
# Acciones por certificado, comprobadas en la portada o las definiciones del 20-F presentado en 2026.
RECEIPT_RATIOS = {
    "0001000184": Decimal(1),   # SAP
    "0001046179": Decimal(5),   # TSMC
    "0001577552": Decimal(8),   # Alibaba
    "0001094517": Decimal(10),  # Toyota
    "0000353278": Decimal(1),   # Novo Nordisk
}
# Emisores que cambiaron de CIK y cuyas cuentas siguen en el anterior.
SUCCESSIONS = {"0002115436": "0000034088"}  # ExxonMobil Holdings
ALPHA_VANTAGE_DOCS = "https://www.alphavantage.co/documentation/"


class NotEquity(ValueError):
    pass


class Unresolved(ValueError):
    pass


@dataclass(frozen=True)
class ShareReference:
    label: str
    isin: str | None = None
    ticker: str | None = None
    exchange: str | None = None
    position_id: str | None = None
    issuer_id: str | None = None
    price: MarketObservation | None = None


@dataclass(frozen=True)
class Issuer:
    identity: IssuerIdentity
    share: ShareReference
    us_symbol: str | None
    accounts_problem: str | None = None
    preference: bool = False
    # Una fuente de identidad no respondió: la ausencia de cuentas no es concluyente.
    unavailable: bool = False


def valid_isin(value: str | None) -> bool:
    """Formato ISO 6166 y dígito de control de Luhn."""
    if not value or not re.fullmatch(r"[A-Z]{2}[A-Z0-9]{9}[0-9]", value):
        return False
    digits = "".join(str(int(char, 36)) for char in value)
    total = sum(sum(divmod(int(char) * (2 if index % 2 else 1), 10)) for index, char in enumerate(reversed(digits)))
    return total % 10 == 0


def _figi_symbol(ticker: str) -> str:
    return re.sub(r"[.\-](?=[A-Z]$)", "/", ticker)


def _sec_symbol(ticker: str) -> str:
    return ticker.replace("/", "-").replace(".", "-")


def resolve(share: ShareReference, sources: FreeSources) -> Issuer:
    """ISIN o ticker con plaza → clase de acción → CIK o LEI. Una coincidencia múltiple se rechaza."""
    listed, foreign = None, False
    if not share.isin and share.ticker and share.exchange and market(share.exchange) not in SEC_MARKETS:
        listed = find_isin(share.ticker, share.exchange)
    if listed:
        share = replace(share, isin=listed)
    if valid_isin(share.isin):
        method = "listing_table" if listed else "isin"
        jobs = [{"idType": "ID_ISIN", "idValue": share.isin, "exchCode": "US"},
                {"idType": "ID_ISIN", "idValue": share.isin}]
    elif share.isin:
        raise Unresolved("El ISIN no supera el dígito de control")
    elif share.ticker and share.exchange and market(share.exchange) in SEC_MARKETS:
        method = "ticker_exchange"
        jobs = [{"idType": "TICKER", "idValue": _figi_symbol(share.ticker), "exchCode": "US"}]
    elif share.ticker and share.exchange and (mic := venue(share.exchange)):
        # Plaza extranjera fuera de la tabla: la clase de acción lleva a su símbolo en EE. UU.
        method, foreign = "ticker_exchange", True
        rows = sources.figi([{"idType": "TICKER", "idValue": _figi_symbol(share.ticker), "micCode": mic}])[0]
        found = {row.get("shareClassFIGI") for row in rows.get("data", ()) if isinstance(row, dict)}
        if len(found) != 1 or None in found:
            raise Unresolved("Falta el ISIN y el símbolo y la plaza no identifican un único valor")
        jobs = [{"idType": "ID_BB_GLOBAL_SHARE_CLASS_LEVEL", "idValue": found.pop(), "exchCode": "US"}]
    else:
        raise Unresolved("Falta el ISIN y el símbolo y la plaza no identifican un único valor")
    responses = [[row for row in item.get("data", ()) if isinstance(row, dict)] for item in sources.figi(jobs)]
    rows = responses[0] or responses[-1]
    if not rows:
        raise Unresolved("OpenFIGI no reconoce el identificador")
    kinds = {row.get("securityType2") for row in rows}
    classes = {row.get("shareClassFIGI") for row in rows if row.get("shareClassFIGI")}
    if not kinds & (EQUITY_TYPES | {RECEIPT}):
        raise NotEquity("OpenFIGI no lo clasifica como acción")
    if len(kinds) != 1 or len(classes) > 1:
        raise Unresolved("El identificador corresponde a varias clases de acción")
    receipt = kinds == {RECEIPT}
    symbols = {row["ticker"] for row in responses[0] if row.get("ticker")}
    symbol = _sec_symbol(next(iter(symbols))) if len(symbols) == 1 else None
    identity = IssuerIdentity(
        company_id=share.issuer_id or "pendiente", name=rows[0].get("name") or share.label, method=method,
        isin=share.isin, ticker=symbol or rows[0].get("ticker"), share_class_figi=next(iter(classes), None),
        depositary_receipt=receipt,
    )
    preference = kinds == {"Preference"}
    problem = registered = None
    down = False
    if method != "ticker_exchange":
        try:
            registered = sources.lei(share.isin)
        except SourceError as error:
            problem, down = str(error), True
    if registered:
        identity = identity.model_copy(update={"lei": registered[0]})
    if symbol:
        try:
            directory = SecDirectory.parse(sources.sec_directory())
            found = directory.tickers.get(symbol, ())
            if method == "ticker_exchange" and not foreign:
                found = [row for row in found if row.exchange == market(share.exchange)]
            ciks = {row.cik for row in found}
            if len(ciks) == 1:
                cik = next(iter(ciks))
                # El registro del emisor debe reconocer el mismo símbolo que propone el directorio.
                if symbol in {ticker.upper() for ticker in sources.sec_submissions(cik).get("tickers") or ()}:
                    return Issuer(identity.model_copy(update={
                        "company_id": share.issuer_id or EDGAR_ISSUERS.get(cik, f"sec:{cik}"), "cik": cik,
                        "name": found[0].name,
                    }), share, symbol, problem, preference, down)
                problem = "SEC EDGAR no confirma el símbolo del emisor"
        except (EdgarError, SourceError, ValueError, KeyError, TypeError) as error:
            problem = str(error) if isinstance(error, OSError) else "Directorio de SEC EDGAR inválido"
            down = True
    if method == "ticker_exchange":
        raise Unresolved(problem or "El símbolo no figura en el directorio de SEC EDGAR")
    if registered is None:
        raise Unresolved("; ".join(filter(None, (problem, "GLEIF no asocia el ISIN a un único emisor"))))
    lei, name = registered
    return Issuer(identity.model_copy(update={
        "company_id": share.issuer_id or f"lei:{lei}", "name": name,
    }), share, symbol, problem, preference, down)


Found = tuple[Accounts | None, str | None, tuple[SourceRecord, ...], str | None]


def _accounts(issuer: Issuer, sources: FreeSources, cutoff: datetime) -> Found:
    """Cuentas, motivo de ausencia, capturas (la primera es la de las cuentas) y sector.

    Cascada: SEC EDGAR, el registro anterior del emisor y, por último, filings.xbrl.org.
    """
    identity = issuer.identity
    if not identity.cik:
        return _esef(issuer, sources, cutoff)
    result = failure = None
    for cik in filter(None, (identity.cik, SUCCESSIONS.get(identity.cik))):
        try:
            found = _sec(cik, sources, cutoff)
        except (EdgarError, SourceError) as error:
            if str(error).endswith("HTTP 404"):  # La SEC responde así cuando el registro no tiene cuentas XBRL.
                url = f"https://data.sec.gov/api/xbrl/companyfacts/CIK{cik}.json"
                result = result or (None, "SEC EDGAR no publica cuentas XBRL de este emisor", (SourceRecord(
                    source_id=f"sec:CIK{cik}", label=f"SEC EDGAR XBRL CIK{cik}", url=url, retrieved_at=cutoff),), None)
            else:
                failure = error
            continue
        if found[0]:
            return found
        result = result or found
    if identity.lei:
        try:
            found = _esef(issuer, sources, cutoff)
            if found[0]:
                return found
        except (EdgarError, SourceError) as error:
            # Sin la segunda fuente no se sabe si el emisor tiene cuentas.
            reason = f"{result[1]}. {error}" if result else str(failure or error)
            raise SourceError(reason) from None
    if failure or not result:
        raise failure
    return result


def _sec(cik: str, sources: FreeSources, cutoff: datetime) -> Found:
    url = f"https://data.sec.gov/api/xbrl/companyfacts/CIK{cik}.json"
    capture = sources.sec_facts(cik)
    submissions = sources.sec_submissions(cik)

    def record(filing: str, available: datetime | None) -> SourceRecord:
        return SourceRecord(source_id=f"sec:{filing}", label=f"SEC EDGAR XBRL {filing}", url=url,
                            sha256=capture.digest, available_at=available, retrieved_at=capture.retrieved_at)

    sector = submissions.get("sicDescription") or None
    try:
        accounts = sec_accounts(capture.json(), submissions, cutoff)
    except AccountsError as error:
        return None, str(error), (record(f"CIK{cik}", None),), sector
    filings = {accounts.filing: accounts.available_at}
    for facts in accounts.share_facts.values():
        filings.update({fact.filing: fact.available_at for fact in facts if fact.end >= accounts.year_end})
    return accounts, None, tuple(record(key, value) for key, value in filings.items()), sector


def _esef(issuer: Issuer, sources: FreeSources, cutoff: datetime) -> Found:
    identity = issuer.identity
    filing = sources.esef_filing(identity.lei, cutoff)
    if filing is None:
        reason = "Sin cuentas anuales XBRL gratuitas en SEC EDGAR ni en filings.xbrl.org"
        if issuer.accounts_problem:
            reason = f"{issuer.accounts_problem}. Sin cuentas en filings.xbrl.org"
        missing = SourceRecord(source_id=f"esef:{identity.lei}", label="filings.xbrl.org",
                               url=f"{ESEF_URL}/entity/{identity.lei}", retrieved_at=cutoff)
        return None, reason, (missing,), None
    try:
        check_age(filing.year_end, cutoff)
    except AccountsError as error:
        # El informe ocupa decenas de MB: una presentación caducada se descarta sin descargarla.
        return None, str(error), (SourceRecord(
            source_id=f"esef:{filing.filing_id}", label=f"ESEF {filing.filing_id}", url=filing.url,
            available_at=filing.available_at, retrieved_at=cutoff),), None
    capture = sources.esef_facts(filing)
    label = f"ESEF {filing.filing_id}"
    if filing.newer_without_json:
        label += f" (hay un cierre posterior, {filing.newer_without_json}, sin datos legibles)"
    record = SourceRecord(source_id=f"esef:{filing.filing_id}", label=label, url=filing.url,
                          sha256=capture.digest, available_at=filing.available_at, retrieved_at=capture.retrieved_at)
    try:
        accounts = esef_accounts(capture.json(), filing.filing_id, filing.year_end, filing.available_at, cutoff)
    except AccountsError as error:
        return None, str(error), (record,), None
    return accounts, None, (record,), None


def _day(value: date | datetime) -> date:
    return value.date() if isinstance(value, datetime) else value


def _usable(price: MarketObservation | None) -> bool:
    return price is not None and not price.is_simulated and price.price_type in PRICE_TYPES


def _quote(issuer: Issuer, currency: str, us_domestic: bool, sources: FreeSources, today: date,
           ) -> tuple[Quote, tuple[SourceRecord, ...]]:
    price = issuer.share.price
    if _usable(price):
        value, unit, day = price.value, price.currency, _day(price.price_as_of)
        record = SourceRecord(source_id=f"price:{price.observation_id}", label=f"{price.provider} · precio",
                              url=price.source, available_at=price.retrieved_at, retrieved_at=price.retrieved_at)
    elif us_domestic and issuer.us_symbol:
        day, value, capture = sources.close(issuer.us_symbol, today)
        unit = "USD"
        record = SourceRecord(source_id=f"alphavantage:close:{issuer.us_symbol}", label="Alpha Vantage · cierre",
                              url=ALPHA_VANTAGE_DOCS, sha256=capture.digest,
                              available_at=capture.retrieved_at, retrieved_at=capture.retrieved_at)
    else:
        raise SourceError("La valoración no aporta un precio de una fuente admitida", "not_found")
    inputs = (TraceInput(concept="price", value=value, unit=f"{unit}/share", end=day, source_id=record.source_id),)
    if unit in {"GBX", "GBp"}:
        unit, value = "GBP", value / 100
        inputs += (TraceInput(concept="peniques por libra", value=Decimal(100), unit="GBX/GBP", end=day,
                              source_id=record.source_id),)
    records = [record]
    # Se cruza por el euro: primero de la divisa del precio a euros y después a la de las cuentas.
    for code, to_euro in ((unit, True), (currency, False)) if unit != currency else ():
        if code == "EUR":
            continue
        rate = sources.euro_rate(code, day)
        fx = SourceRecord(source_id=f"fx:{rate.observation_id}", label=f"BCE · EUR/{code}", url=rate.source,
                          available_at=rate.retrieved_at, retrieved_at=rate.retrieved_at)
        value = value / rate.rate if to_euro else value * rate.rate
        inputs += (TraceInput(concept=f"{code} por EUR", value=rate.rate, unit=f"{code}/EUR", end=rate.as_of,
                              source_id=fx.source_id),)
        records.append(fx)
    return Quote(value, currency, day, inputs), tuple(records)


def _sic(identity: IssuerIdentity, sources: FreeSources) -> str | None:
    if not identity.cik:
        return None
    try:
        return str(sources.sec_submissions(identity.cik).get("sic") or "") or None
    except (EdgarError, SourceError):
        return None


def issuer_fundamentals(issuer: Issuer, sources: FreeSources, position_ids: tuple[str, ...] = (),
                        *, assumed_price: Decimal | None = None) -> IssuerFundamentals:
    identity = issuer.identity
    # El primer corte elige las cuentas. El definitivo se fija tras la última captura.
    started = sources.clock()
    sector, accounts_status = None, "not_found"
    try:
        accounts, problem, records, sector = _accounts(issuer, sources, started)
    except (EdgarError, SourceError) as error:
        accounts, problem, accounts_status = None, str(error), "source_unavailable"
        records = (SourceRecord(source_id=f"accounts:{identity.company_id}", label="Cuentas anuales sin capturar",
                                url=ESEF_URL if identity.lei else "https://data.sec.gov", retrieved_at=started),)
    except (KeyError, TypeError, ValueError, AttributeError):
        accounts, problem = None, "La fuente devolvió cuentas con un formato inesperado"
        accounts_status = "source_unavailable"
        records = (SourceRecord(source_id=f"accounts:{identity.company_id}", label="Cuentas anuales ilegibles",
                                url=ESEF_URL if identity.lei else "https://data.sec.gov", retrieved_at=started),)
    if accounts is None and issuer.unavailable:
        accounts_status = "source_unavailable"
        if issuer.accounts_problem not in problem:
            problem = f"{problem}. {issuer.accounts_problem}"
    inputs = Inputs(company_id=identity.company_id, accounts=accounts, accounts_source=records[0], sources=records,
                    sector=sector, accounts_problem=problem, accounts_status=accounts_status,
                    cik=identity.cik, sic=_sic(identity, sources) if accounts else None)
    ratio = RECEIPT_RATIOS.get(identity.cik) if identity.depositary_receipt else None
    if issuer.preference:
        inputs = replace(inputs, share_note="Precio de la preferente aplicado a todas las acciones")
    if ratio:
        inputs = replace(inputs, receipt_ratio=ratio)
    if accounts and assumed_price is not None:
        # Solo para medir presencia de datos (`coverage`). Nunca se usa en un análisis.
        assumed = TraceInput(concept="precio supuesto", value=assumed_price, unit=f"{accounts.currency}/share",
                             end=started.date(), source_id=records[0].source_id)
        inputs = replace(inputs, quote=Quote(assumed_price, accounts.currency, started.date(), (assumed,)),
                         splits=(), estimates_problem="Consenso sin medir")
    elif accounts and identity.depositary_receipt and not ratio:
        reason = "Certificado de depósito: las fuentes gratuitas no publican cuántas acciones representa"
        inputs = replace(inputs, quote_problem=reason, estimates_problem=reason)
    elif accounts:
        domestic = accounts.taxonomy == "us-gaap" and accounts.currency == "USD"
        try:
            quote, extra = _quote(issuer, accounts.currency, domestic, sources, started.date())
            inputs = replace(inputs, quote=quote, sources=inputs.sources + extra)
        except SourceError as error:
            inputs = replace(inputs, quote_problem=str(error), quote_status=error.status)
        if inputs.quote and issuer.us_symbol:
            source_id = f"alphavantage:splits:{issuer.us_symbol}"
            try:
                splits, capture = sources.splits(issuer.us_symbol)
                record = SourceRecord(source_id=source_id, label="Alpha Vantage · desdoblamientos",
                                      url=ALPHA_VANTAGE_DOCS, sha256=capture.digest,
                                      available_at=capture.retrieved_at, retrieved_at=capture.retrieved_at)
                inputs = replace(inputs, splits=splits, splits_source_id=source_id,
                                 sources=inputs.sources + (record,))
            except SourceError:
                pass  # La nota «desdoblamientos sin comprobar» acompaña a los indicadores afectados.
        if domestic and issuer.us_symbol and not ratio:
            source_id = f"alphavantage:estimates:{issuer.us_symbol}"
            try:
                estimates, capture = sources.estimates(issuer.us_symbol, source_id)
                record = SourceRecord(source_id=source_id, label="Alpha Vantage · consenso", url=ALPHA_VANTAGE_DOCS,
                                      sha256=capture.digest, available_at=capture.retrieved_at,
                                      retrieved_at=capture.retrieved_at)
                inputs = replace(inputs, estimates=estimates, sources=inputs.sources + (record,))
            except SourceError as error:
                inputs = replace(inputs, estimates_problem=str(error), estimates_status=error.status
                                 if error.status == "source_unavailable" else "source_pending")
        else:
            inputs = replace(inputs, estimates_problem="Sin consenso gratuito para emisores que no presentan "
                                                       "cuentas US GAAP en dólares")
    return _sealed(identity, inputs, sources.clock(), position_ids)


def _sealed(identity: IssuerIdentity, inputs: Inputs, cutoff: datetime,
            position_ids: tuple[str, ...]) -> IssuerFundamentals:
    observations, traces = calculate(inputs)
    used = {item.source_id for trace in traces for item in trace.inputs} | {inputs.accounts_source.source_id}
    # Mismas entradas, definiciones y corte producen el mismo identificador.
    content = "\n".join((DEFINITIONS_VERSION, cutoff.isoformat(), *(row.model_dump_json() for row in observations)))
    batch = IndicatorBatch(
        batch_id=f"FUND-{sha256(content.encode()).hexdigest()[:32]}", classification="EXTERNAL_UNVERIFIED",
        cutoff=cutoff, target_company_id=identity.company_id, observations=observations,
    )
    return IssuerFundamentals(
        level=level(identity, traces, inputs.accounts is not None),
        identity=identity, position_ids=position_ids, batch=batch, traces=traces,
        sources=tuple(source for source in inputs.sources if source.source_id in used),
    )


def _shares(view: PortfolioAnalysisView) -> tuple[list[ShareReference], list[SkippedPosition]]:
    instruments = {item.instrument_id: item for item in view.instruments}
    listings = {item.listing_id: item for item in view.listings}
    prices = {item.observation_id: item for item in view.valuation.price_observations}
    shares, skipped = [], []
    for row in view.valuation.positions:
        position = row.position
        instrument, listing = instruments.get(position.instrument_id), listings.get(position.listing_id)
        references = position.references

        def first(field: str) -> str | None:
            return next((value.strip() for ref in references if (value := getattr(ref, field))), None)

        label = (instrument.name if instrument else None) or first("name") or first("ticker") or position.instrument_id
        if instrument and instrument.asset_type != AssetType.EQUITY:
            skipped.append(SkippedPosition(position_id=position.position_id, label=label, kind="not_equity",
                                           reason="El catálogo no lo clasifica como acción"))
            continue
        shares.append(ShareReference(
            label=label, position_id=position.position_id,
            isin=((instrument.isin if instrument else None) or first("isin") or "").upper() or None,
            ticker=((listing.ticker if listing else None) or first("ticker") or "").upper() or None,
            exchange=(listing.mic if listing else None) or first("exchange") or first("mic"),
            issuer_id=instrument.issuer_id if instrument else None,
            price=prices.get(row.price_observation_id),
        ))
    return shares, skipped


def portfolio_fundamentals(
    view: PortfolioAnalysisView, sources: FreeSources | None,
    clock: Callable[[], datetime] | None = None,
) -> PortfolioFundamentals:
    """Un lote por emisor con posición directa en acciones. Los fondos y ETF quedan fuera."""
    if sources is None:
        return PortfolioFundamentals(definitions_version=DEFINITIONS_VERSION, status="disabled")
    shares, skipped = _shares(view)
    issuers: dict[str, list[Issuer]] = {}
    for share in shares:
        try:
            issuer = resolve(share, sources)
        except (NotEquity, Unresolved, SourceError, EdgarError) as error:
            skipped.append(SkippedPosition(
                position_id=share.position_id, label=share.label, reason=str(error),
                kind="not_equity" if isinstance(error, NotEquity) else "unresolved",
            ))
            continue
        issuers.setdefault(issuer.identity.company_id, []).append(issuer)
    results = []
    for group in issuers.values():
        # Una empresa tiene un solo lote. El precio sale de la acción ordinaria; después, preferente y certificado.
        chosen = min(group, key=lambda issuer: (issuer.identity.depositary_receipt, issuer.preference))
        results.append(issuer_fundamentals(chosen, sources, tuple(item.share.position_id for item in group)))
    return PortfolioFundamentals(
        definitions_version=DEFINITIONS_VERSION, status="calculated", captured_at=(clock or sources.clock)(),
        issuers=tuple(results), skipped=tuple(skipped),
    )


def isin_fundamentals(isin: str, sources: FreeSources) -> IssuerFundamentals:
    """Fundamentales a partir de un ISIN, con el último cierre gratuito disponible."""
    return issuer_fundamentals(resolve(ShareReference(label=isin, isin=isin), sources), sources)
