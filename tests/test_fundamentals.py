"""Fundamentales deterministas con transportes simulados. Ninguna prueba sale a la red."""

from contextlib import closing
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from io import BytesIO
import json
from pathlib import Path
import sqlite3
from urllib.error import HTTPError
from urllib.parse import parse_qs, urlsplit

from fastapi.testclient import TestClient
import pytest

from app import db
from app.fundamentals.contracts import IndicatorBatch, IncomingIndicator, Metric
from app.fundamentals.facts import AccountsError, esef_accounts, sec_accounts
from app.fundamentals.formulas import CONCEPTS, FORMULAS
from app.fundamentals.pipeline import (
    NotEquity, ShareReference, Unresolved, isin_fundamentals, issuer_fundamentals, resolve, valid_isin,
)
from app.fundamentals.sources import CaptureStore, FreeSources
from app.main import create_app
from app.news.edgar import EdgarError
from app.portfolio.models import FXObservation, MarketObservation


ARTIFACTS = Path(__file__).parents[1] / "artifacts" / "intelligence" / "v1"
NOW = datetime(2026, 7, 20, 10, tzinfo=timezone.utc)
ISIN = "US5949181045"
CIK = "0000000042"
FILING = "0000000042-26-000001"

# Cifras elegidas para reproducir la empresa ficticia del ejemplo del contrato v1.
YEAR = {
    "Revenues": 160_000_000, "GrossProfit": 38_400_000, "OperatingIncomeLoss": 16_000_000,
    "DepreciationDepletionAndAmortization": 4_000_000, "InterestExpense": 8_000_000, "NetIncomeLoss": 7_000_000,
}
BALANCE = {
    "LongTermDebtNoncurrent": 80_000_000, "LongTermDebtCurrent": 15_000_000, "StockholdersEquity": 100_000_000,
    "CashAndCashEquivalentsAtCarryingValue": 15_000_000, "AssetsCurrent": 142_000_000,
    "LiabilitiesCurrent": 100_000_000, "InventoryNet": 68_000_000,
}


def fact(value, *, start="2025-01-01", end="2025-12-31", filing=FILING, form="10-K", filed="2026-03-31"):
    row = {"end": end, "val": value, "accn": filing, "form": form, "filed": filed}
    return {**row, "start": start} if start else row


def company(year=None, balance=None, *, eps=0.7, shares=10_000_000, drop=()):
    concepts = {name: {"units": {"USD": [fact(value)]}} for name, value in {**YEAR, **(year or {})}.items()}
    concepts.update({name: {"units": {"USD": [fact(value, start=None)]}}
                     for name, value in {**BALANCE, **(balance or {})}.items()})
    concepts["Revenues"]["units"]["USD"].insert(0, fact(152_091_254.75, start="2024-01-01", end="2024-12-31"))
    concepts["EarningsPerShareDiluted"] = {"units": {"USD/shares": [fact(eps)]}}
    concepts["WeightedAverageNumberOfDilutedSharesOutstanding"] = {"units": {"shares": [
        fact(10_000_000, start="2024-01-01", end="2024-12-31"), fact(10_100_000)]}}
    dei = {"EntityCommonStockSharesOutstanding": {"units": {"shares": [
        fact(shares, start=None, end="2026-04-30", filing="0000000042-26-000002", form="10-Q", filed="2026-05-05")]}}}
    for name in drop:
        concepts.pop(name, None)
        dei.pop(name, None)
    return {"cik": 42, "entityName": "Vega Corp", "facts": {"us-gaap": concepts, "dei": dei}}


SUBMISSIONS = {
    "cik": "42", "tickers": ["VEGA"], "sicDescription": "Operative Builders",
    "filings": {"recent": {"accessionNumber": [FILING], "acceptanceDateTime": ["2026-03-31T09:00:00.000Z"]}},
}


class FakeEdgar:
    def __init__(self, facts, error=None):
        self.facts, self.error, self.calls = facts, error, 0

    def _call(self, value):
        self.calls += 1
        if self.error:
            raise EdgarError(self.error)
        return value

    def fetch_directory(self):
        return self._call({"fields": ["cik", "name", "ticker", "exchange"],
                           "data": [[42, "Vega Corp", "VEGA", "Nasdaq"]]})

    def fetch(self, cik, filename, *, resolved_cik):
        assert cik == resolved_cik == CIK and filename == f"CIK{CIK}.json"
        return self._call(SUBMISSIONS)

    def fetch_company_facts(self, cik):
        return self._call(json.dumps(self.facts).encode())


class Response(BytesIO):
    pass


def figi_row(kind="Common Stock", ticker="VEGA", figi="BBG001S5TD05"):
    return {"name": "VEGA CORP", "ticker": ticker, "securityType2": kind, "shareClassFIGI": figi, "exchCode": "US"}


class FakeWeb:
    """Respuestas por servicio. Registra cada petición para comprobar la reutilización de capturas."""

    def __init__(self):
        self.calls = []
        self.figi = [{"data": [figi_row()]}, {"data": [figi_row()]}]
        self.lei = {"data": []}
        self.esef = {"data": []}
        self.report = {"facts": {}}
        self.estimates = {"symbol": "VEGA", "estimates": [
            {"date": "2027-12-31", "horizon": "fiscal year", "eps_estimate_average": "0.88"},
            {"date": "2026-12-31", "horizon": "fiscal year", "eps_estimate_average": "0.80"},
            {"date": "2026-09-30", "horizon": "fiscal quarter", "eps_estimate_average": "0.20"},
            {"date": "2025-12-31", "horizon": "fiscal year", "eps_estimate_average": "0.75"},
        ]}
        self.splits = {"symbol": "VEGA", "data": []}
        self.daily = {"Time Series (Daily)": {"2026-07-20": {"4. close": "99"}, "2026-07-17": {"4. close": "12.50"}}}

    def __call__(self, request, timeout):
        url = urlsplit(request.full_url)
        self.calls.append(request.full_url)
        if url.hostname == "api.openfigi.com":
            jobs = json.loads(request.data)
            return Response(json.dumps(self.figi[:len(jobs)]).encode())
        if url.hostname == "api.gleif.org":
            return Response(json.dumps(self.lei).encode())
        if url.hostname == "filings.xbrl.org":
            return Response(json.dumps(self.esef if url.path == "/api/filings" else self.report).encode())
        assert url.hostname == "www.alphavantage.co"
        function = parse_qs(url.query)["function"][0]
        payload = {"EARNINGS_ESTIMATES": self.estimates, "SPLITS": self.splits}.get(function, self.daily)
        return Response(json.dumps(payload).encode())


def make_sources(path, facts=None, web=None, edgar=None, key="clave-de-prueba", clock=lambda: NOW, fx=None):
    edgar = edgar or FakeEdgar(facts or company())
    return FreeSources(CaptureStore(path), alpha_vantage_key=key, edgar=lambda: edgar, fx=fx,
                       transport=web or FakeWeb(), pause=lambda _: None, clock=clock)


def calculated(tmp_path, **options):
    result = isin_fundamentals(ISIN, make_sources(tmp_path / "f.sqlite3", **options))
    return result, {row.metric: row for row in result.batch.observations}


def price(value="10", currency="USD", provider="investing.com", **changes):
    return MarketObservation(**{
        "observation_id": "P1", "provider": provider, "source": "CSV", "license": "demo", "retrieved_at": NOW,
        "is_simulated": False, "instrument_id": "X", "listing_id": "X", "value": value, "currency": currency,
        "price_type": "IMPORTED", "price_as_of": "2026-07-17", **changes,
    })


# Contrato

def test_batch_matches_the_published_schema():
    schema = json.loads((ARTIFACTS / "input.schema.json").read_text(encoding="utf-8"))["$defs"]
    assert [metric.value for metric in Metric] == schema["Metric"]["enum"] == [metric.value for metric in FORMULAS]
    for model, name in ((IndicatorBatch, "IndicatorBatch"), (IncomingIndicator, "IncomingIndicator")):
        assert set(model.model_fields) == set(schema[name]["properties"])
    example = json.loads((ARTIFACTS / "input.example.json").read_text(encoding="utf-8"))["indicator_batches"][0]
    IndicatorBatch.model_validate_json(json.dumps(example))
    assert CONCEPTS["us-gaap"].keys() == CONCEPTS["ifrs-full"].keys()


def test_definitions_reproduce_the_contract_example(tmp_path):
    """Las fórmulas coinciden con las relaciones numéricas del ejemplo acordado, incluido el PEG."""
    result, rows = calculated(tmp_path)
    example = json.loads((ARTIFACTS / "input.example.json").read_text(encoding="utf-8"))["indicator_batches"][0]
    expected = {row["metric"]: row for row in example["observations"]
                if row["company_id"] == example["target_company_id"]}
    assert len(rows) == 20 and all(row.value is not None for row in rows.values())
    for metric, row in rows.items():
        published = expected[metric.value]
        if published["value"] is not None:
            target = Decimal(published["value"])
            assert row.value.quantize(target) == target, metric
            assert row.as_of == date.fromisoformat(published["as_of"]), metric
        assert row.unit.replace("USD", "EUR") == published["unit"]
    assert rows[Metric.DILUTED_SHARES_GROWTH].value == 1
    assert rows[Metric.HISTORICAL_PE].period == "spot/FY2025" and rows[Metric.FORWARD_PE].period == "spot/FY2026E"
    assert result.identity.cik == CIK and result.batch.target_company_id == f"sec:{CIK}"
    assert rows[Metric.GROSS_MARGIN].sector == "Operative Builders"
    assert rows[Metric.GROSS_MARGIN].available_at == datetime(2026, 3, 31, 9, tzinfo=timezone.utc)


def test_every_value_keeps_its_inputs_and_source(tmp_path):
    result, _ = calculated(tmp_path)
    sources = {source.source_id: source for source in result.sources}
    for trace in result.traces:
        assert trace.inputs and all(item.source_id in sources for item in trace.inputs)
    cap = next(trace for trace in result.traces if trace.metric == Metric.MARKET_CAP)
    assert [item.concept for item in cap.inputs] == ["price", "EntityCommonStockSharesOutstanding"]
    assert cap.inputs[1].source_id == "sec:0000000042-26-000002"
    assert all(source.sha256 for source in result.sources)


# Reproducibilidad

def test_same_captures_and_cutoff_repeat_the_batch_without_network(tmp_path):
    path, web, edgar = tmp_path / "f.sqlite3", FakeWeb(), FakeEdgar(company())
    first = isin_fundamentals(ISIN, make_sources(path, web=web, edgar=edgar))
    count = len(web.calls), edgar.calls
    again = isin_fundamentals(ISIN, make_sources(path, web=web, edgar=edgar))
    assert again == first and (len(web.calls), edgar.calls) == count
    body = CaptureStore(path).payload(next(item.sha256 for item in first.sources if item.source_id.startswith("sec:")))
    assert json.loads(body)["cik"] == 42
    later = isin_fundamentals(ISIN, make_sources(path, web=web, edgar=edgar, clock=lambda: NOW + timedelta(days=1)))
    assert len(web.calls) > count[0] and later.batch.batch_id != first.batch.batch_id


def test_api_key_and_limit_messages_are_never_stored(tmp_path):
    web = FakeWeb()
    web.estimates = {"Information": "límite de la clave clave-de-prueba"}
    _, rows = calculated(tmp_path, web=web)
    assert rows[Metric.FORWARD_PE].missing_reason == "Alpha Vantage: límite diario agotado o clave rechazada"
    assert rows[Metric.HISTORICAL_PE].value is not None
    with closing(sqlite3.connect(tmp_path / "f.sqlite3")) as conn:
        requests = [row[0] for row in conn.execute("SELECT request FROM fundamental_captures")]
    assert "alphavantage:TIME_SERIES_DAILY:VEGA" in requests
    assert not any("clave-de-prueba" in item or "EARNINGS_ESTIMATES" in item for item in requests)


# Cuentas

def test_accounts_respect_cutoff_and_prefer_the_latest_complete_amendment():
    facts = company()
    rows = facts["facts"]["us-gaap"]["NetIncomeLoss"]["units"]["USD"]
    rows.append(fact(6_000_000, filing="0000000042-26-000009", form="10-K/A", filed="2026-06-01"))
    rows.append(fact(9_000_000, start="2026-01-01", end="2026-12-31", filing="0000000042-27-000001", filed="2027-02-01"))
    facts["facts"]["us-gaap"]["Revenues"]["units"]["USD"].append(
        fact(150_000_000, filing="0000000042-26-000009", form="10-K/A", filed="2026-06-01"))
    before = sec_accounts(facts, SUBMISSIONS, datetime(2026, 5, 31, tzinfo=timezone.utc))
    assert before.filing == FILING and before.year("NetIncomeLoss", "USD").value == 7_000_000
    after = sec_accounts(facts, SUBMISSIONS, NOW)
    assert after.filing == "0000000042-26-000009" and after.year("Revenues", "USD").value == 150_000_000
    # Sin hora de aceptación, la presentación cuenta desde el final del día.
    assert after.available_at == datetime(2026, 6, 2, 5, tzinfo=timezone.utc)


def test_stale_accounts_are_rejected():
    with pytest.raises(AccountsError, match="18 meses"):
        sec_accounts(company(), SUBMISSIONS, datetime(2027, 9, 1, tzinfo=timezone.utc))


def test_same_balance_line_with_two_labels_counts_once(tmp_path):
    _, rows = calculated(tmp_path, facts=company(balance={"ShortTermBorrowings": 15_000_000}))
    assert rows[Metric.DEBT_EQUITY].value == Decimal("0.95")
    _, rows = calculated(tmp_path / "otra", facts=company(balance={"CommercialPaper": 5_000_000}))
    assert rows[Metric.DEBT_EQUITY].value == Decimal("1")


@pytest.mark.parametrize(("options", "metric", "reason"), [
    ({"eps": -0.5}, Metric.HISTORICAL_PE, "BPA diluido no es positivo"),
    ({"drop": ("InterestExpense",)}, Metric.INTEREST_COVERAGE, "gasto por intereses"),
    ({"drop": ("LongTermDebtNoncurrent", "LongTermDebtCurrent")}, Metric.ENTERPRISE_VALUE, "deuda financiera"),
    ({"shares": 100_000_000}, Metric.HISTORICAL_PE, "desdoblamiento"),
    ({"drop": ("EntityCommonStockSharesOutstanding", "EarningsPerShareDiluted")}, Metric.MARKET_CAP, "clases"),
    ({"balance": {"StockholdersEquity": -1}}, Metric.PRICE_BOOK, "patrimonio no es positivo"),
])
def test_missing_inputs_leave_a_reason_instead_of_a_number(tmp_path, options, metric, reason):
    _, rows = calculated(tmp_path, facts=company(**options))
    assert rows[metric].value is None and reason in rows[metric].missing_reason
    assert rows[Metric.CURRENT_RATIO].value == Decimal("1.42")


def test_ebit_falls_back_to_pretax_plus_interest(tmp_path):
    pretax = "IncomeLossFromContinuingOperationsBeforeIncomeTaxesExtraordinaryItemsNoncontrollingInterest"
    result, rows = calculated(tmp_path, facts=company(
        year={pretax: 9_000_000, "InvestmentIncomeInterest": 0}, drop=("OperatingIncomeLoss",)))
    assert rows[Metric.EBIT_MARGIN].value == Decimal("10.625")
    trace = next(item for item in result.traces if item.metric == Metric.EBIT_MARGIN)
    assert "antes de impuestos" in trace.notes[0]


def esef_report():
    year, day = "2025-02-01T00:00:00/2026-02-01T00:00:00", "2026-02-01T00:00:00"

    def row(concept, value, period, unit="iso4217:EUR", **extra):
        return {"value": value, "dimensions": {"concept": f"ifrs-full:{concept}", "entity": "scheme:LEI",
                                                "period": period, "unit": unit, **extra}}

    rows = [
        row("Revenue", "1000.0", year), row("ProfitLossAttributableToOwnersOfParent", "100.0", year),
        row("ProfitLossFromOperatingActivities", "150.0", year), row("CurrentAssets", "300.0", day),
        row("CurrentLiabilities", "200.0", day), row("Equity", "500.0", day),
        row("Equity", "20.0", day, **{"ifrs-full:ComponentsOfEquityAxis": "ifrs-full:OtherReservesMember"}),
        row("DilutedEarningsLossPerShare", "2.0", year, "iso4217:EUR/xbrli:shares"),
    ]
    return {"facts": {str(index): item for index, item in enumerate(rows)}}


def test_esef_periods_and_dimensions():
    available = datetime(2026, 3, 12, tzinfo=timezone.utc)
    accounts = esef_accounts(esef_report(), "F", date(2026, 1, 31), available, NOW)
    assert accounts.currency == "EUR" and accounts.year("Revenue", "EUR").start == date(2025, 2, 1)
    assert accounts.instant("Equity", "EUR").value == 500
    assert accounts.year("DilutedEarningsLossPerShare", "EUR/shares").value == 2


def test_european_isin_uses_lei_and_esef(tmp_path):
    lei, isin = "5QK37QC7NWOJ8D7WVQ45", "ES0144580Y14"
    web = FakeWeb()
    web.figi = [{"warning": "No identifier found."}, {"data": [figi_row(ticker="IBE")]}]
    web.lei = {"data": [{"id": lei, "attributes": {"entity": {"legalName": {"name": "EMISOR SA"}}}}]}
    web.esef = {"data": [
        {"attributes": {"fxo_id": f"{lei}-{end}-ESEF-ES-{index}", "json_url": f"/{lei}/{end}/{index}.json",
                        "period_end": end, "published": published, "date_added": "2026-07-19 10:00:00", "error_count": errors}}
        for index, (end, published, errors) in enumerate((
            ("2025-01-31", "2025-03-10 00:00:00", 0), ("2026-01-31", "2026-03-11 00:00:00", 3),
            ("2026-01-31", "2026-03-11 00:00:00", 0), ("2027-01-31", "2027-03-11 00:00:00", 0)))
    ]}
    web.report = esef_report()
    sources = make_sources(tmp_path / "f.sqlite3", web=web)
    issuer = resolve(ShareReference(label="E", isin=isin, price=price("18", "EUR")), sources)
    result = issuer_fundamentals(issuer, sources)
    rows = {row.metric: row for row in result.batch.observations}
    assert result.identity.company_id == f"lei:{lei}" and result.identity.lei == lei
    assert result.sources[0].source_id == f"esef:{lei}-2026-01-31-ESEF-ES-2"
    assert rows[Metric.HISTORICAL_PE].value == 9 and rows[Metric.EBIT_MARGIN].value == 15
    assert "US GAAP" in rows[Metric.FORWARD_PE].missing_reason
    assert not any("alphavantage" in call for call in web.calls)


# Identidad y precio

def test_isin_check_digit():
    assert valid_isin(ISIN) and valid_isin("ES0144580Y14") and valid_isin("DE0007164600")
    assert not valid_isin("US5949181046") and not valid_isin("us5949181045") and not valid_isin(None)


def test_resolution_rejects_funds_ambiguity_and_bad_isins(tmp_path):
    web = FakeWeb()
    sources = make_sources(tmp_path / "a.sqlite3", web=web)
    with pytest.raises(Unresolved, match="dígito de control"):
        resolve(ShareReference(label="X", isin="US5949181046"), sources)
    with pytest.raises(Unresolved, match="Falta el ISIN"):
        resolve(ShareReference(label="X", ticker="DE40", exchange="ETR"), sources)
    assert web.calls == []
    web.figi = [{"data": [figi_row("Mutual Fund")]}] * 2
    with pytest.raises(NotEquity):
        resolve(ShareReference(label="X", isin=ISIN), sources)
    web.figi = [{"data": [figi_row(), figi_row(figi="OTRA")]}] * 2
    with pytest.raises(Unresolved, match="varias clases"):
        resolve(ShareReference(label="X", isin=ISIN), make_sources(tmp_path / "b.sqlite3", web=web))


def test_depositary_receipt_leaves_price_metrics_missing(tmp_path):
    web = FakeWeb()
    web.figi = [{"data": [figi_row("Depositary Receipt")]}] * 2
    _, rows = calculated(tmp_path, web=web)
    assert "Certificado de depósito" in rows[Metric.MARKET_CAP].missing_reason
    assert rows[Metric.NET_MARGIN].value == Decimal("4.375")


def test_snapshot_price_is_used_unless_paid_or_simulated(tmp_path):
    def cap(name, observation):
        sources = make_sources(tmp_path / name)
        result = issuer_fundamentals(resolve(ShareReference(label="V", isin=ISIN, price=observation), sources), sources)
        return result.batch.observations[0]

    assert cap("a", price()).value == 100_000_000 and "investing.com" in cap("a", price()).source
    for name, observation in (("b", price(provider="EODHD")), ("c", price(is_simulated=True))):
        row = cap(name, observation)
        assert row.value == 125_000_000 and "Alpha Vantage" in row.source


def test_price_in_euros_is_converted_with_the_ecb_rate(tmp_path):
    class FX:
        def get_rate(self, base, quote, day):
            return FXObservation(observation_id="FX", provider="ECB", source="bce", license="bce", retrieved_at=NOW,
                                 is_simulated=False, base_currency=base, quote_currency=quote, rate="1.25", as_of=day)

    sources = make_sources(tmp_path / "f.sqlite3", fx=FX())
    result = issuer_fundamentals(resolve(ShareReference(label="V", isin=ISIN, price=price(currency="EUR")), sources), sources)
    assert result.batch.observations[0].value == 125_000_000
    assert [item.concept for item in result.traces[0].inputs][:2] == ["price", "USD por EUR"]


def test_http_errors_become_public_reasons(tmp_path):
    def broken(request, timeout):
        raise HTTPError(request.full_url, 403, "no", None, None)

    with pytest.raises(OSError, match="^OpenFIGI: HTTP 403$"):
        isin_fundamentals(ISIN, make_sources(tmp_path / "f.sqlite3", web=broken))


# Recorrido de análisis

CSV = """Symbol,Name,Exchange,ISIN,Asset Class,Currency,Quantity,Current Price,Market Value,As Of
VEGA,Vega Corp,Nasdaq,US5949181045,EQUITY,USD,2,12.50,25,2026-07-17
SPY,SPDR S&P 500,NYSE,,ETF,USD,1,600,600,2026-07-17
GC,Gold,ICE,,,USD,1,3000,3000,2026-07-17
"""


def imported_run(client):
    document = {"account": "Fundamentales", "csv": CSV, "filename": "vega.csv"}
    token = client.post("/api/portfolio/investing/preview", json=document).json()["preview_token"]
    saved = client.post("/api/portfolio/investing/confirm", json={**document, "preview_token": token}).json()
    run = client.post("/api/analyses", json={key: saved[key] for key in
                                             ("portfolio_id", "portfolio_version", "valuation_id")})
    assert run.status_code == 202, run.text
    return run.json()["id"]


def report(client, run_id):
    run = client.get(f"/api/analyses/{run_id}").json()
    assert run["status"] == "completed", run
    return client.get(f"/api/reports/{run['report_id']}").json()["result"]


def test_worker_adds_one_batch_per_equity_issuer(tmp_path):
    path = str(tmp_path / "demo.sqlite3")
    with TestClient(create_app(path)) as client:
        run_id = imported_run(client)
        web = FakeWeb()
        sources = make_sources(path, web=web, clock=lambda: datetime.now(timezone.utc))
        sources.edgar = lambda: FakeEdgar(company())
        assert web.calls == []
        assert db.process_one(path, fundamentals=sources) == run_id
        section = report(client, run_id)["fundamentals"]
    assert section["status"] == "calculated" and len(section["issuers"]) == 1
    issuer = section["issuers"][0]
    batch = IndicatorBatch.model_validate_json(json.dumps(issuer["batch"]))
    assert batch.target_company_id == f"sec:{CIK}" and len(batch.observations) == 20
    assert all(isinstance(row["value"], (str, type(None))) for row in issuer["batch"]["observations"])
    assert {(row["label"], row["kind"]) for row in section["skipped"]} == {
        ("SPDR S&P 500 ETF Trust", "not_equity"), ("Gold", "unresolved")}


def test_disabled_or_failed_ingestion_keeps_the_report(tmp_path, monkeypatch):
    path = str(tmp_path / "demo.sqlite3")
    monkeypatch.delenv("ENABLE_LIVE_FUNDAMENTALS", raising=False)
    with TestClient(create_app(path)) as client:
        run_id = imported_run(client)
        db.process_one(path)
        section = report(client, run_id)["fundamentals"]
        assert section["status"] == "disabled" and section["issuers"] == []
        second = client.post("/api/analyses", json={key: client.get(f"/api/analyses/{run_id}").json()[key] for key in
                                                    ("portfolio_id", "portfolio_version", "valuation_id")}).json()["id"]
        db.process_one(path, fundamentals=object())
        assert report(client, second)["fundamentals"]["status"] == "failed"
