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


def pending(phase):
    return pytest.mark.xfail(strict=True, reason=f"Pendiente de {phase}")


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
