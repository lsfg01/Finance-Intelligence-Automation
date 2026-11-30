from datetime import datetime, timezone
from decimal import Context, Decimal, localcontext
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.main import create_app
from app.portfolio.holdings import build_holdings, read_investing
from app.portfolio.import_valuation import declared_base_currency, value_import
from app.portfolio.models import Account


FIXTURES = Path(__file__).parent / "fixtures"
LOADED_AT = datetime(2026, 11, 28, 12, tzinfo=timezone.utc)
CENT = Decimal("0.01")
HEADER = ('"Resumen de posiciones"\n"","Nombre","Símbolo","Mercado","Tipo","Cantidad","Precio actual",'
          '"Val. mercado","Peso relativo"\n')

# Cartera sintética valorada con 1,10 USD y 0,85 GBP por EUR. Los pesos están redondeados a
# centésimas, como en Investing: 6.363,64 € + 823,53 € + 1.500,00 € = 8.687,17 €.
MULTI = HEADER + (
    '"","SPDR S&P 500","SPY","NYSE","Compra","10","700,00","7.000,00 $","73,25%"\n'
    '"","Vodafone","VOD","Londres","Compra","1000","0,70","700,00 £","9,48%"\n'
    '"","Iberdrola","IBE","Madrid","Compra","100","15,00","1.500,00 €","17,27%"\n'
    '\n"Val. mercado","8.687,17 €"\n'
)
# La misma cartera exportada desde una cuenta en USD: 8.687,1658 € × 1,10 = 9.555,88 $.
MULTI_USD = MULTI.replace('"8.687,17 €"', '"9.555,88 $"')
# Cuenta en USD sin ninguna posición en EUR: 7.000 $ + 700 £ × 1,10 / 0,85 = 7.905,88 $.
NO_EUR = HEADER + (
    '"","SPDR S&P 500","SPY","NYSE","Compra","10","700,00","7.000,00 $","88,54%"\n'
    '"","Vodafone","VOD","Londres","Compra","1000","0,70","700,00 £","11,46%"\n'
    '\n"Val. mercado","7.905,88 $"\n'
)


def import_csv(text: str, filename: str = "investing_27112026.csv"):
    """Reproduce la confirmación de la API: la divisa base sale del propio CSV."""
    export = read_investing(text, filename)
    assert not any(row.issue for row in export.rows)
    base = declared_base_currency(export)
    portfolio, _ = build_holdings(Account(account_id="investing:test", name="Prueba"), export.rows,
                                  "investing.com", LOADED_AT, **({"base_currency": base} if base else {}))
    valuation, _ = value_import(portfolio, export, LOADED_AT)
    return valuation


def by_currency(valuation):
    return {rate.quote_currency: rate for rate in valuation.fx_observations}


def assert_close(rate, expected):
    assert abs(rate / expected - 1) < Decimal("0.0002")


@pytest.mark.parametrize("name, total, usd, eur", [
    ("investing_holdings_demo_25112026.csv", "16320.14", "17922.40", "0"),
    ("investing_holdings_demo_11272026.csv", "16015.15", "14778.45", "2534.25"),
])
def test_single_foreign_currency_uses_exact_rate_from_declared_total(name, total, usd, eur):
    valuation = import_csv((FIXTURES / name).read_text(encoding="utf-8"), name)
    assert valuation.status == "COMPLETE" and valuation.base_currency == "EUR"
    assert valuation.total_value.quantize(CENT) == Decimal(total)
    (rate,) = valuation.fx_observations
    assert (rate.base_currency, rate.quote_currency, rate.provider) == ("EUR", "USD", "investing.com")
    assert rate.as_of == valuation.portfolio_as_of and rate.retrieved_at == LOADED_AT
    assert rate.source == "Holdings CSV · FX implícito del total declarado en EUR"
    with localcontext(Context(prec=38)):
        assert rate.rate == Decimal(usd) / (Decimal(total) - Decimal(eur))
    for row in valuation.positions:
        assert row.fx_observation_id == (rate.observation_id if row.quote_currency == "USD" else None)


@pytest.mark.parametrize("text, base, total, expected", [
    (MULTI, "EUR", "8687.17", {"USD": Decimal("1.10"), "GBP": Decimal("0.85")}),
    (MULTI_USD, "USD", "9555.88", {"EUR": 1 / Decimal("1.10"), "GBP": Decimal("0.85") / Decimal("1.10")}),
    (NO_EUR, "USD", "7905.88", {"GBP": Decimal("0.85") / Decimal("1.10")}),
])
def test_any_total_currency_becomes_the_base_and_values_every_position(text, base, total, expected):
    valuation = import_csv(text)
    assert valuation.status == "COMPLETE" and valuation.base_currency == base
    assert valuation.total_value.quantize(CENT) == Decimal(total)
    rates = by_currency(valuation)
    assert set(rates) == set(expected)
    assert all(rate.base_currency == base for rate in rates.values())
    for currency, true_rate in expected.items():
        assert_close(rates[currency].rate, true_rate)
    source = rates[next(iter(expected))].source
    assert source.startswith(f"Holdings CSV · FX implícito del total declarado en {base}")
    assert source.endswith("del peso relativo por divisa") == (len(expected) > 1)


def test_per_position_values_deviate_only_by_weight_rounding():
    valuation = import_csv(MULTI)
    true_values = {"USD": Decimal("7000") / Decimal("1.10"), "GBP": Decimal("700") / Decimal("0.85"),
                   "EUR": Decimal("1500")}
    for row in valuation.positions:
        assert abs(row.base_value - true_values[row.quote_currency]) < Decimal("0.10")


@pytest.mark.parametrize("change", [
    # Sin pesos no se puede repartir el total entre varias divisas.
    lambda text: text.replace('"73,25%"', '"--"'),
    # Un peso que no cuadra con su importe invalida el reparto.
    lambda text: text.replace('"9,48%"', '"12,48%"').replace('"17,27%"', '"14,27%"'),
    # Un total que no cuadra con los importes y pesos de las filas.
    lambda text: text.replace('"8.687,17 €"', '"8.687,17 $"'),
])
def test_rates_are_withheld_when_the_csv_does_not_support_them(change):
    valuation = import_csv(change(MULTI))
    assert valuation.status == "PARTIAL" and valuation.total_value is None
    assert not valuation.fx_observations
    foreign = {row.issue for row in valuation.positions if row.quote_currency != valuation.base_currency}
    assert foreign == {"MISSING_FX"}


def test_without_declared_total_the_base_is_the_shared_position_currency():
    single = HEADER + '"","SPDR S&P 500","SPY","NYSE","Compra","10","700,00","7.000,00 $","100,00%"\n'
    valuation = import_csv(single)
    assert valuation.base_currency == "USD" and valuation.total_value == Decimal("7000.00")
    # Con varias divisas y sin total no hay base implícita ni tasas: se conserva la base por defecto.
    mixed = import_csv(MULTI.replace('\n"Val. mercado","8.687,17 €"\n', "\n"))
    assert mixed.base_currency == "EUR" and mixed.status == "PARTIAL" and not mixed.fx_observations


def test_position_inconsistent_with_its_weight_withholds_the_rate():
    # MSFT pasa a 2,5 acciones sin valor declarado, pero total y peso siguen siendo los originales.
    name = "investing_holdings_demo_25112026.csv"
    text = (FIXTURES / name).read_text(encoding="utf-8").replace("5.00000000", "2.50000000")
    valuation = import_csv(text.replace('"2.416,10 $"', '"--"'), name)
    assert valuation.status == "MISSING" and not valuation.fx_observations


def test_api_import_adopts_the_declared_total_currency(tmp_path):
    document = {"account": "Cuenta en USD", "csv": MULTI_USD, "filename": "cartera.csv"}
    with TestClient(create_app(str(tmp_path / "fx.sqlite3"))) as client:
        preview = client.post("/api/portfolio/investing/preview", json=document).raise_for_status().json()
        saved = client.post("/api/portfolio/investing/confirm",
                            json={**document, "preview_token": preview["preview_token"]}).raise_for_status().json()
        result = client.get("/api/portfolio/valuation", params={"portfolio_id": saved["portfolio_id"]}).json()
    assert result["portfolio"]["base_currency"] == "USD" and result["valuation_mode"] == "imported"
    valuation = result["valuation"]
    assert valuation["status"] == "COMPLETE" and valuation["base_currency"] == "USD"
    assert Decimal(valuation["total_value"]).quantize(CENT) == Decimal("9555.88")
    assert {rate["quote_currency"] for rate in valuation["fx_observations"]} == {"EUR", "GBP"}
