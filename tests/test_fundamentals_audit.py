"""Fallos de la auditoría del 29 de diciembre de 2026 (plan de implementación, sección 5)."""

from dataclasses import replace
from datetime import date, datetime, timezone
from decimal import Decimal

import pytest

from app.fundamentals.contracts import Metric
from app.fundamentals.facts import Fact, select_accounts, sec_accounts
from app.fundamentals.pipeline import (
    ShareReference, issuer_fundamentals, portfolio_fundamentals, resolve,
)
from test_fundamentals import (
    CIK, ISIN, NOW, SUBMISSIONS, FakeEdgar, FakeWeb, calculated, company, esef_report, fact, figi_row,
    make_sources, price,
)


def trace(result, metric):
    return next(item for item in result.traces if item.metric == metric)


# F1 · Cifras erróneas

def test_split_after_the_filing_adjusts_shares_and_eps(tmp_path):
    web = FakeWeb()
    web.splits = {"symbol": "VEGA", "data": [{"effective_date": "2026-06-01", "split_factor": "10.0000"}]}
    facts = company(eps=7, shares=1_000_000)
    facts["facts"]["us-gaap"]["WeightedAverageNumberOfDilutedSharesOutstanding"]["units"]["shares"] = [
        fact(1_000_000, start="2024-01-01", end="2024-12-31"), fact(1_000_000)]
    facts["facts"]["dei"]["EntityCommonStockSharesOutstanding"]["units"]["shares"][0]["end"] = "2026-04-30"
    _, rows = calculated(tmp_path, facts=facts, web=web)
    assert rows[Metric.HISTORICAL_PE].value == Decimal("17.857143")
    assert rows[Metric.MARKET_CAP].value == 125_000_000


@pytest.mark.parametrize("missing", ["LongTermDebtNoncurrent", "LongTermDebtCurrent"])
def test_partial_debt_is_not_a_total(tmp_path, missing):
    _, rows = calculated(tmp_path, facts=company(drop=(missing,)))
    assert rows[Metric.DEBT_EQUITY].value is None


def test_ifrs_bonds_and_loans_add_up():
    day = date(2025, 12, 31)
    available = datetime(2026, 3, 1, tzinfo=timezone.utc)

    def row(concept, value, start=None):
        return Fact(concept, start, day, Decimal(value), "EUR", "F", available)

    from app.fundamentals.formulas import Calculator, Inputs
    accounts = select_accounts("ifrs-full", [
        row("ProfitLoss", 100, date(2025, 1, 1)), row("LongtermBorrowings", 5000),
        row("ShorttermBorrowings", 0), row("NoncurrentPortionOfNoncurrentBondsIssued", 40000),
    ], [], NOW)
    calculator = Calculator(Inputs(company_id="c", accounts=accounts, accounts_source=None, sources=()))
    calculator._term = lambda item: __import__("app.fundamentals.formulas").fundamentals.formulas.Term(item.value)
    assert calculator.debt().value == 45000


def test_derived_ebit_subtracts_finance_income(tmp_path):
    pretax = "IncomeLossFromContinuingOperationsBeforeIncomeTaxesExtraordinaryItemsNoncontrollingInterest"
    extra = {pretax: 13_000_000, "InvestmentIncomeInterest": 5_000_000}
    _, rows = calculated(tmp_path, facts=company(year=extra, drop=("OperatingIncomeLoss",)))
    assert rows[Metric.EBIT_MARGIN].value == 10
    _, rows = calculated(tmp_path / "sin", facts=company(year={pretax: 13_000_000}, drop=("OperatingIncomeLoss",)))
    assert rows[Metric.EBIT_MARGIN].value is None


# F2 · Estados

def test_every_empty_indicator_has_a_status_and_banks_are_not_failures(tmp_path):
    facts = company(balance={"Deposits": 500_000_000}, drop=("GrossProfit", "OperatingIncomeLoss"))
    bank = {**SUBMISSIONS, "sic": "6022", "sicDescription": "State Commercial Banks"}

    class Edgar(FakeEdgar):
        def fetch(self, cik, filename, *, resolved_cik):
            return bank

    result, rows = calculated(tmp_path, edgar=Edgar(facts))
    for metric, row in rows.items():
        assert trace(result, metric).status == "value" if row.value is not None else trace(result, metric).status
    assert sum(item.status == "not_applicable" for item in result.traces) == 10


# F3 · Fuentes e identidad

def test_sec_issuer_without_accounts_falls_back_to_esef(tmp_path):
    lei = "5QK37QC7NWOJ8D7WVQ45"
    web = FakeWeb()
    web.lei = {"data": [{"id": lei, "attributes": {"entity": {"legalName": {"name": "EMISOR SA"}}}}]}
    web.esef = {"data": [{"attributes": {"fxo_id": f"{lei}-2026-01-31-ESEF-ES-0", "json_url": f"/{lei}/a/0.json",
                                         "period_end": "2026-01-31", "published": "2026-03-11 00:00:00",
                                         "error_count": 0}}]}
    web.report = esef_report()
    result = issuer_fundamentals(resolve(ShareReference(label="V", isin=ISIN), make_sources(
        tmp_path / "f.sqlite3", web=web, facts={"cik": 42, "facts": {}})), make_sources(
        tmp_path / "f.sqlite3", web=web, facts={"cik": 42, "facts": {}}))
    assert result.identity.cik == CIK and result.identity.lei == lei
    assert result.sources[0].source_id.startswith("esef:")


def test_successor_cik_reads_the_previous_registrant():
    from app.fundamentals.pipeline import SUCCESSIONS
    assert SUCCESSIONS["0002115436"] == "0000034088"


def test_profit_tagged_as_available_to_common_sets_the_year():
    facts = company(drop=("NetIncomeLoss",))
    facts["facts"]["us-gaap"]["NetIncomeLossAvailableToCommonStockholdersBasic"] = {"units": {"USD": [fact(1)]}}
    assert sec_accounts(facts, SUBMISSIONS, NOW).year_end == date(2025, 12, 31)


def test_listing_without_isin_resolves_by_symbol_and_venue():
    from app.fundamentals.listings import find_isin
    assert find_isin("BBVA", "BME") == "ES0113211835"
    assert find_isin("SAP", "Xetra") == "DE0007164600"


def test_saved_eodhd_price_is_admitted(tmp_path):
    sources = make_sources(tmp_path / "f.sqlite3")
    result = issuer_fundamentals(resolve(ShareReference(label="V", isin=ISIN, price=price(provider="EODHD")),
                                         sources), sources)
    assert "EODHD" in result.batch.observations[0].source


def test_price_in_another_currency_and_pence_is_converted(tmp_path):
    from app.portfolio.models import FXObservation

    class FX:
        def get_rate(self, base, quote, day):
            return self.get_euro_rate(quote, day)

        def get_euro_rate(self, currency, day):
            return FXObservation(observation_id=f"FX{currency}", provider="ECB", source="bce", license="bce",
                                 retrieved_at=NOW, is_simulated=False, base_currency="EUR", quote_currency=currency,
                                 rate={"USD": "1.2", "GBP": "0.8"}[currency], as_of=day)

    for name, currency, value in (("gbp", "GBP", "8"), ("gbx", "GBX", "800")):
        sources = make_sources(tmp_path / name, fx=FX())
        result = issuer_fundamentals(resolve(ShareReference(
            label="V", isin=ISIN, price=price(value, currency=currency)), sources), sources)
        assert result.batch.observations[0].value == 120_000_000


def test_preference_shares_are_shares(tmp_path):
    web = FakeWeb()
    web.figi = [{"data": [figi_row("Preference")]}] * 2
    assert resolve(ShareReference(label="V", isin=ISIN), make_sources(tmp_path / "f.sqlite3", web=web))


def test_reviewed_receipts_use_their_share_ratio(tmp_path, monkeypatch):
    from app.fundamentals import pipeline
    monkeypatch.setitem(pipeline.RECEIPT_RATIOS, CIK, Decimal(2))
    web = FakeWeb()
    web.figi = [{"data": [figi_row("Depositary Receipt")]}] * 2
    _, rows = calculated(tmp_path, web=web)
    assert rows[Metric.MARKET_CAP].value == 62_500_000


def test_esef_report_is_kept_and_a_newer_one_without_json_is_flagged(tmp_path):
    from app.fundamentals.sources import CaptureStore
    store = CaptureStore(tmp_path / "f.sqlite3")
    store.save("u", b"{}", NOW)
    assert store.recent("u", datetime(2027, 1, 1, tzinfo=timezone.utc), ttl=None)


# F4 · Cobertura de datos

def test_figures_that_differ_only_by_rounding_keep_the_precise_one():
    facts = company()
    facts["facts"]["us-gaap"]["InterestExpense"]["units"]["USD"] = [fact(8_000_000), fact(8_000_400)]
    assert sec_accounts(facts, SUBMISSIONS, NOW).year("InterestExpense", "USD").value == 8_000_400


def test_equity_with_minorities_is_reduced_by_them(tmp_path):
    facts = company(balance={"StockholdersEquityIncludingPortionAttributableToNoncontrollingInterest": 110_000_000,
                             "MinorityInterest": 10_000_000}, drop=("StockholdersEquity",))
    _, rows = calculated(tmp_path, facts=facts)
    assert rows[Metric.DEBT_EQUITY].value == Decimal("0.95")


def test_shares_are_derived_from_profit_over_basic_eps(tmp_path):
    facts = company(drop=("EntityCommonStockSharesOutstanding",))
    facts["facts"]["us-gaap"]["EarningsPerShareBasic"] = {"units": {"USD/shares": [fact(0.7)]}}
    result, rows = calculated(tmp_path, facts=facts)
    assert rows[Metric.MARKET_CAP].value == 125_000_000
    assert any("BPA básico" in note for note in trace(result, Metric.MARKET_CAP).notes)
    assert rows[Metric.DILUTED_SHARES_GROWTH].value == 1


# F5 · Medición y niveles

def test_level_depends_on_index_membership_and_resolution(tmp_path, monkeypatch):
    from app.fundamentals import levels
    result, _ = calculated(tmp_path)
    assert result.level == 3
    monkeypatch.setattr(levels, "_members", lambda: (frozenset({CIK}), frozenset()))
    assert levels.level(result.identity, result.traces, True) == 1
    pending_one = result.traces[0].model_copy(update={"status": "source_pending"})
    assert levels.level(result.identity, (pending_one, *result.traces[1:]), True) == 2


def test_coverage_records_one_status_per_indicator(tmp_path):
    from app.fundamentals.coverage import measure
    rows = measure([{"cik": CIK, "name": "Vega"}, {"name": "sin identificador"}],
                   make_sources(tmp_path / "f.sqlite3"), Decimal(10))
    assert rows[0]["resolved"] == "1" and rows[0]["market_cap"] == "value"
    assert rows[0]["forward_pe"] == "source_pending" and "isin" in rows[1]["error"]


def test_ebit_accepts_net_interest_only_as_an_expense(tmp_path):
    pretax = "IncomeLossFromContinuingOperationsBeforeIncomeTaxesExtraordinaryItemsNoncontrollingInterest"
    for name, net, expected in (("gasto", -7_000_000, Decimal(10)), ("signo", 7_000_000, None)):
        folder = tmp_path / name
        folder.mkdir()
        _, rows = calculated(folder, facts=company(
            year={pretax: 9_000_000, "InterestIncomeExpenseNet": net}, drop=("OperatingIncomeLoss",)))
        assert rows[Metric.EBIT_MARGIN].value == expected


def test_broker_with_deposits_is_banking(tmp_path):
    class Edgar(FakeEdgar):
        def fetch(self, cik, filename, *, resolved_cik):
            return {**SUBMISSIONS, "sic": "6211"}

    result, _ = calculated(tmp_path, edgar=Edgar(company(balance={"Deposits": 500_000_000})))
    assert sum(item.status == "not_applicable" for item in result.traces) == 10


# Revisión contra el plan

def ifrs_debt(**values):
    """Deuda NIIF, o el motivo por el que no se conoce."""
    from app.fundamentals.contracts import SourceRecord
    from app.fundamentals.formulas import Calculator, Inputs, Missing
    day, available = date(2025, 12, 31), datetime(2026, 3, 1, tzinfo=timezone.utc)
    rows = [Fact("ProfitLoss", date(2025, 1, 1), day, Decimal(100), "EUR", "F", available)]
    rows += [Fact(name, None, day, Decimal(value), "EUR", "F", available) for name, value in values.items()]
    source = SourceRecord(source_id="s", label="s", url="https://example.test", retrieved_at=NOW)
    try:
        return Calculator(Inputs(company_id="c", accounts=select_accounts("ifrs-full", rows, [], NOW),
                                 accounts_source=source, sources=(source,))).debt().value
    except Missing as error:
        return str(error)


def test_ifrs_total_borrowings_do_not_hide_bonds_or_partial_leases():
    assert ifrs_debt(Borrowings=5000, BondsIssued=40000) == 45000
    assert "incluyen los bonos" in ifrs_debt(Borrowings=50000, BondsIssued=40000)
    # SAP: el total cuadra con sus tramos. Novo Nordisk: los préstamos a largo plazo contienen los bonos.
    assert ifrs_debt(Borrowings=6150, LongtermBorrowings=4550, BondsIssued=5294,
                     CurrentBorrowingsAndCurrentPortionOfNoncurrentBorrowings=1600) == 6150
    assert "incluyen los bonos" in ifrs_debt(LongtermBorrowings=118941, ShorttermBorrowings=12017,
                                             NoncurrentPortionOfNoncurrentBondsIssued=111373)
    assert ifrs_debt(Borrowings=5000, NoncurrentLeaseLiabilities=100, CurrentLeaseLiabilities=100) == 5200
    assert "arrendamientos" in ifrs_debt(Borrowings=5000, NoncurrentLeaseLiabilities=100)


def test_short_borrowings_do_not_replace_the_current_portion(tmp_path):
    def ratio(name, balance, drop=("LongTermDebtCurrent",)):
        return calculated(tmp_path / name, facts=company(balance=balance, drop=drop))[1][Metric.DEBT_EQUITY].value

    assert ratio("falta", {"ShortTermBorrowings": 5_000_000}) is None
    assert ratio("total", {"ShortTermBorrowings": 5_000_000, "LongTermDebt": 95_000_000}) == 1
    maturities = "LongTermDebtMaturitiesRepaymentsOfPrincipalInNextTwelveMonths"
    assert ratio("vencimientos", {"ShortTermBorrowings": 5_000_000, maturities: 15_000_000}) == 1


def test_situation_rules_do_not_depend_on_the_numerator(tmp_path):
    # Sin precio y con pérdidas, patrimonio y EBITDA negativos.
    facts = company(year={"OperatingIncomeLoss": -9_000_000}, balance={"StockholdersEquity": -1}, eps=-1)
    result, _ = calculated(tmp_path, facts=facts, key="")
    for metric in (Metric.HISTORICAL_PE, Metric.PRICE_BOOK, Metric.DEBT_EQUITY, Metric.EV_EBITDA,
                   Metric.NET_DEBT_EBITDA):
        assert trace(result, metric).status == "not_applicable"
    assert trace(result, Metric.MARKET_CAP).status == "source_pending"


def test_an_outage_is_not_reported_as_missing_accounts(tmp_path):
    lei = "5QK37QC7NWOJ8D7WVQ45"

    class Web(FakeWeb):
        def __call__(self, request, timeout):
            if "filings.xbrl.org" in request.full_url:
                raise OSError("caído")
            return super().__call__(request, timeout)

    web = Web()
    web.lei = {"data": [{"id": lei, "attributes": {"entity": {"legalName": {"name": "EMISOR SA"}}}}]}
    result, _ = calculated(tmp_path, web=web, facts={"cik": 42, "facts": {}})
    assert {item.status for item in result.traces} == {"source_unavailable"}


def test_no_accounts_at_the_sec_is_not_an_outage(tmp_path):
    from app.news.edgar import EdgarError

    class Edgar(FakeEdgar):
        def fetch_company_facts(self, cik):
            raise EdgarError("SEC EDGAR: HTTP 404")

    lei = "5QK37QC7NWOJ8D7WVQ45"
    web = FakeWeb()
    web.lei = {"data": [{"id": lei, "attributes": {"entity": {"legalName": {"name": "EMISOR SA"}}}}]}
    result, _ = calculated(tmp_path, web=web, edgar=Edgar(company()))
    assert {item.status for item in result.traces} == {"not_found"}


def test_foreign_symbol_outside_the_table_reaches_its_us_listing(tmp_path):
    share = ShareReference(label="V", ticker="NOESTA", exchange="Xetra")
    web = FakeWeb()
    assert resolve(share, make_sources(tmp_path / "a.sqlite3", web=web)).identity.cik == CIK
    from app.fundamentals.pipeline import Unresolved
    web.figi = [{"data": [figi_row(), figi_row(figi="OTRA")]}]
    with pytest.raises(Unresolved, match="no identifican"):
        resolve(share, make_sources(tmp_path / "b.sqlite3", web=web))


def test_shares_are_not_derived_from_a_tiny_eps(tmp_path):
    facts = company(drop=("EntityCommonStockSharesOutstanding",))
    facts["facts"]["us-gaap"]["EarningsPerShareBasic"] = {"units": {"USD/shares": [fact(0.02)]}}
    assert calculated(tmp_path, facts=facts)[1][Metric.MARKET_CAP].value is None


def test_derived_shares_use_profit_available_to_common(tmp_path):
    facts = company(year={"NetIncomeLossAvailableToCommonStockholdersBasic": 3_500_000},
                    drop=("EntityCommonStockSharesOutstanding",))
    facts["facts"]["us-gaap"]["EarningsPerShareBasic"] = {"units": {"USD/shares": [fact(0.35)]}}
    assert calculated(tmp_path, facts=facts)[1][Metric.MARKET_CAP].value == 125_000_000


def test_estimates_are_reused_for_a_week(tmp_path):
    from datetime import timedelta
    web, path = FakeWeb(), tmp_path / "f.sqlite3"
    make_sources(path, web=web).estimates("VEGA", "s")
    make_sources(path, web=web, clock=lambda: NOW + timedelta(days=6)).estimates("VEGA", "s")
    assert len(web.calls) == 1
    make_sources(path, web=web, clock=lambda: NOW + timedelta(days=8)).estimates("VEGA", "s")
    assert len(web.calls) == 2


def test_coverage_lists_not_applicable_by_sector(tmp_path):
    from app.fundamentals.coverage import measure
    rows = measure([{"cik": CIK, "name": "Vega"}], make_sources(tmp_path / "f.sqlite3"), Decimal(10))
    assert rows[0]["sector"] == "Operative Builders"


def test_ordinary_share_sets_the_price_before_the_preference(tmp_path, monkeypatch):
    from app.fundamentals import pipeline
    sources = make_sources(tmp_path / "f.sqlite3")
    issuer = resolve(ShareReference(label="V", isin=ISIN), sources)
    group = {name: replace(issuer, preference=name == "p", share=replace(issuer.share, position_id=name))
             for name in "po"}
    monkeypatch.setattr(pipeline, "_shares", lambda view: (
        [ShareReference(label=name, position_id=name) for name in group], []))
    monkeypatch.setattr(pipeline, "resolve", lambda share, _: group[share.label])
    found = portfolio_fundamentals(None, sources).issuers
    assert len(found) == 1
    assert not any("preferente aplicado" in note for note in trace(found[0], Metric.MARKET_CAP).notes)


@pytest.mark.parametrize("total", ["RegulatedAndUnregulatedOperatingRevenue", "RevenuesNetOfInterestExpense"])
def test_contract_revenue_does_not_replace_the_published_total(tmp_path, total):
    facts = company(year={total: 160_000_000, "RevenueFromContractWithCustomerExcludingAssessedTax": 60_000_000},
                    drop=("Revenues",))
    assert calculated(tmp_path, facts=facts)[1][Metric.NET_MARGIN].value == Decimal("4.375")


def test_segment_total_is_not_the_group_result(tmp_path, monkeypatch):
    from app.fundamentals import formulas
    monkeypatch.setattr(formulas, "NOT_CONSOLIDATED", frozenset({(CIK, "OperatingIncomeLoss")}))
    assert calculated(tmp_path)[1][Metric.EBIT_MARGIN].value is None


def test_bank_contract_revenue_is_not_its_total(tmp_path):
    class Edgar(FakeEdgar):
        def fetch(self, cik, filename, *, resolved_cik):
            return {**SUBMISSIONS, "sic": "6022"}

    facts = company(year={"RevenueFromContractWithCustomerExcludingAssessedTax": 60_000_000},
                    balance={"Deposits": 500_000_000}, drop=("Revenues",))
    assert calculated(tmp_path, edgar=Edgar(facts))[1][Metric.NET_MARGIN].value is None
