import io
import json
import sqlite3
from contextlib import closing
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from urllib.error import HTTPError
from urllib.parse import parse_qs, urlsplit

import pytest
from fastapi.testclient import TestClient

from app.main import create_app
from app.market_data import ecb, eodhd
from app.portfolio import refresh
from app.portfolio.fixtures import DEMO_PORTFOLIO
from app.portfolio.valuation_store import ValuationSnapshotStore


@pytest.mark.parametrize("same_day_fx", [True, False])
def test_live_refresh_uses_exact_nav_listings_and_dated_fx(tmp_path, monkeypatch, same_day_fx):
    path = tmp_path / "market.sqlite3"

    class FixedDatetime(datetime):
        @classmethod
        def now(cls, tz):
            return cls(2026, 11, 23, 12, tzinfo=tz)

    monkeypatch.setattr(ecb, "datetime", FixedDatetime)
    monkeypatch.setattr(eodhd, "datetime", FixedDatetime)
    monkeypatch.setattr(refresh, "datetime", FixedDatetime)
    today = FixedDatetime.now(timezone.utc).date()
    nav_day = today - timedelta(days=3)
    close_day = today - timedelta(days=3)
    bitcoin_day = today - timedelta(days=1)
    calls = []
    # Importes inventados, incluidos cierres ajustados distintos para detectar su uso accidental.
    closes = {
        "IE00B03HD191.EUFUND": (nav_day, "60.1234"),
        "IE00BYX5NX33.EUFUND": (nav_day, "13.4321"),
        "IE00B18GC888.EUFUND": (nav_day, "98.5678"),
        "EUNL.XETRA": (close_day, "122.10"),
        "MSFT.US": (close_day, "440.00"),
        "IBE.MC": (today - timedelta(days=8), "20.50"),
    }

    def market_response(request, timeout):
        url = urlsplit(request.full_url)
        assert url.hostname == "eodhd.com"
        query = parse_qs(url.query)
        assert query["api_token"] == ["fixture-token"]
        assert query["period"] == ["d"]
        assert query["from"] == [(today - timedelta(days=7)).isoformat()]
        symbol = url.path.rsplit("/", 1)[-1]
        calls.append(symbol)
        if symbol == "BTC-EUR.CC":
            assert query["to"] == [bitcoin_day.isoformat()]
            return io.BytesIO(
                f'[{{"date":"{today}","close":99000}},'
                f'{{"date":"{bitcoin_day}","close":80000.00}}]'.encode()
            )
        assert query["to"] == [today.isoformat()]
        if symbol == "ES0156572002.EUFUND":
            raise HTTPError(request.full_url, 403, "Forbidden", {}, io.BytesIO())
        if symbol == "EUNA.XETRA":
            return io.BytesIO(b'{"message":"unexpected payload"}')
        if symbol not in closes:
            return io.BytesIO(b"[]")
        day, close = closes[symbol]
        prior_day = day - timedelta(days=1)
        return io.BytesIO(
            f'[{{"date":"{day}","close":{close},"adjusted_close":1.01}},'
            f'{{"date":"{prior_day}","close":2}}]'.encode()
        )

    def fx_response(request, timeout):
        url = urlsplit(request.full_url)
        assert url.hostname == "data-api.ecb.europa.eu"
        assert parse_qs(url.query)["endPeriod"] == [close_day.isoformat()]
        calls.append(ecb.SERIES_ID)
        date = close_day if same_day_fx else close_day - timedelta(days=1)
        return io.BytesIO(f"KEY,TIME_PERIOD,OBS_VALUE\n{ecb.SERIES_ID},{date},1.1000\n".encode())

    monkeypatch.setenv("ENABLE_LIVE_MARKET_DATA", "1")
    monkeypatch.setenv("EODHD_API_TOKEN", "fixture-token")
    monkeypatch.setattr(eodhd, "urlopen", market_response)
    monkeypatch.setattr(ecb, "urlopen", fx_response)

    with TestClient(create_app(str(path))) as client:
        initial = client.get("/api/portfolio/valuation").json()
        assert initial["valuation"] is None
        assert initial["valuation_mode"] is None
        assert calls == []
        response = client.post("/api/portfolio/refresh-prices")
        assert response.status_code == 201
        assert "fixture-token" not in response.text
        market = response.json()
        assert market["valuation_mode"] == "live"
        assert market["portfolio"] == initial["portfolio"]
        valuation = market["valuation"]
        assert valuation["as_of"] == today.isoformat()
        assert valuation["portfolio_snapshot_id"] == market["portfolio"]["snapshot_id"]
        assert valuation["portfolio_version"] == market["portfolio"]["version"]
        assert valuation["total_value"] is None
        assert valuation["valued_positions"] == (6 if same_day_fx else 5)
        assert valuation["total_positions"] == 11
        assert Decimal(valuation["known_value"]) == Decimal("5208.9626625" if same_day_fx else "3608.9626625")
        assert valuation["is_simulated"]  # Las tenencias son ficticias.
        prices = {item["instrument_id"]: item for item in valuation["price_observations"]}
        nav_symbols = {
            "F01": "IE00B03HD191.EUFUND",
            "F02": "IE00BYX5NX33.EUFUND",
            "F03": "IE00B18GC888.EUFUND",
        }
        for instrument_id, symbol in nav_symbols.items():
            price = prices[instrument_id]
            assert price["price_type"] == "NAV"
            assert price["listing_id"] is None
            assert price["value"] == closes[symbol][1]
            assert price["price_as_of"] == nav_day.isoformat()
            assert price["currency"] == "EUR"
            assert price["source"] == f"https://eodhd.com/api/eod/{symbol}"
        assert prices["E01"]["listing_id"] == "E01-XETR"
        assert prices["E01"]["source"] == "https://eodhd.com/api/eod/EUNL.XETRA"
        assert prices["A02"]["listing_id"] == "A02-XNAS"
        assert prices["A02"]["currency"] == "USD"
        assert prices["A02"]["price_type"] == "EOD_CLOSE"
        assert prices["A02"]["price_as_of"] == close_day.isoformat()
        bitcoin = prices["K01"]
        assert bitcoin["source"] == "https://eodhd.com/api/eod/BTC-EUR.CC"
        assert bitcoin["currency"] == "EUR"
        assert bitcoin["listing_id"] is None
        assert bitcoin["price_type"] == "INDICATIVE"
        assert bitcoin["price_as_of"] == bitcoin_day.isoformat()
        assert bitcoin["value"] == "80000.00"
        assert all(not item["is_simulated"] for item in prices.values())
        rows = {row["position"]["instrument_id"]: row for row in valuation["positions"]}
        assert Decimal(rows["K01"]["base_value"]) == Decimal("1000")
        assert rows["K01"]["fx_observation_id"] is None
        assert Decimal(rows["A02"]["quote_value"]) == Decimal("1760")
        if same_day_fx:
            rate, = valuation["fx_observations"]
            assert not rate["is_simulated"]
            assert rate["as_of"] == close_day.isoformat()
            assert rows["A02"]["fx_observation_id"] == rate["observation_id"]
            assert Decimal(rows["A02"]["base_value"]) == Decimal("1600")
        else:
            assert valuation["fx_observations"] == []
            assert rows["A02"]["issue"] == "MISSING_FX"
        for instrument_id in ("F04", "E02", "E03", "C01", "A01"):
            assert rows[instrument_id]["issue"] == "MISSING_PRICE"
            assert rows[instrument_id]["base_value"] is None
        assert "IWDA.LSE" not in calls
        assert calls.count(ecb.SERIES_ID) == 1
        assert client.get("/api/reports").json() == []

    calls.clear()
    monkeypatch.delenv("ENABLE_LIVE_MARKET_DATA")
    with TestClient(create_app(str(path))) as client:
        assert client.get("/api/portfolio/valuation").json() == market
        assert calls == []
        monkeypatch.setenv("ENABLE_LIVE_MARKET_DATA", "1")
        simulated = client.post("/api/portfolio/refresh-prices?mode=simulated").json()
        assert simulated["valuation_mode"] == "simulated"
        assert simulated["portfolio"] == market["portfolio"]
        assert simulated["valuation"]["valued_positions"] == 10
        assert all(item["is_simulated"] for item in simulated["valuation"]["price_observations"])
        assert calls == []


def test_live_refresh_keeps_an_ambiguous_position_without_looking_up_either_listing(tmp_path, monkeypatch):
    monkeypatch.setenv("ENABLE_LIVE_MARKET_DATA", "1")
    monkeypatch.setenv("EODHD_API_TOKEN", "fixture-token")
    path = tmp_path / "ambiguous.sqlite3"
    position = next(item for item in DEMO_PORTFOLIO.positions if item.instrument_id == "E01")
    updated = DEMO_PORTFOLIO.model_copy(update={
        "snapshot_id": "SIM-SNAPSHOT-2",
        "version": 2,
        "positions": (position.model_copy(update={"listing_id": None}),),
    })
    ValuationSnapshotStore(path).save_portfolio(updated)

    def unexpected_market_call(*args, **kwargs):
        pytest.fail("An ambiguous position must never query the market")

    monkeypatch.setattr(eodhd, "urlopen", unexpected_market_call)
    monkeypatch.setattr(ecb, "urlopen", unexpected_market_call)
    with TestClient(create_app(str(path))) as client:
        response = client.post("/api/portfolio/refresh-prices?mode=live")
        assert response.status_code == 201
        valuation = response.json()["valuation"]
        assert response.json()["valuation_mode"] == "live"
        assert valuation["portfolio_version"] == 2
        assert valuation["positions"][0]["issue"] == "AMBIGUOUS_LISTING"
        assert valuation["price_observations"] == []
        assert client.get("/api/portfolio/valuation").json() == response.json()


def test_rejected_market_credentials_keep_the_previous_valuation(tmp_path, monkeypatch):
    path = tmp_path / "credentials.sqlite3"
    calls = []

    def unauthorized(request, timeout):
        calls.append(request.full_url)
        raise HTTPError(request.full_url, 401, "Unauthorized", {}, io.BytesIO())

    monkeypatch.setenv("ENABLE_LIVE_MARKET_DATA", "1")
    monkeypatch.setenv("EODHD_API_TOKEN", "fixture-token")
    monkeypatch.setattr(eodhd, "urlopen", unauthorized)
    with TestClient(create_app(str(path))) as client:
        original = client.post("/api/portfolio/refresh-prices?mode=simulated").json()
        rejected = client.post("/api/portfolio/refresh-prices")
        assert rejected.status_code == 502
        assert len(calls) == 1
        assert "fixture-token" not in rejected.text
        assert client.get("/api/portfolio/valuation").json() == original


def test_investing_resolves_new_assets_by_market_and_isin(tmp_path, monkeypatch):
    path = tmp_path / "investing-market.sqlite3"
    calls = []

    def result(code, exchange, currency="EUR", asset_type="Common Stock", isin=None):
        return {"Code": code, "Exchange": exchange, "Currency": currency, "Type": asset_type, "ISIN": isin}

    def response(request, timeout):
        url = urlsplit(request.full_url)
        operation, symbol = url.path.split("/")[2:4]
        params = parse_qs(url.query)
        calls.append((operation, symbol))
        if operation == "exchanges-list":
            return io.BytesIO(json.dumps([
                {"Code": "XETRA", "OperatingMIC": "XETR"},
                {"Code": "PA", "Name": "Euronext Paris", "OperatingMIC": "XPAR"},
                {"Code": "US", "OperatingMIC": "XNYS, XNAS"},
            ]).encode())
        if operation == "search":
            choices = {
                "SAP": [result("SAPE", "XETRA"), result("SAP", "PA"), result("SAP", "XETRA")],
                "OLD": [],
                "FR0000120271": [result("TTE", "PA", isin=symbol)],
                "IE00B03HCZ61": [result("FUND", "EUFUND", asset_type="Fund", isin=symbol)],
                "IE00B53SZB19": [result("ETF1", "PA", isin=symbol), result("ETF2", "XETRA", isin=symbol)],
                "EURONLY": [result("EURONLY", "PA", currency="USD")],
                "AAPL": [result("AAPL", "US", currency="USD")],
            }
            assert params.get("exchange") == ({"SAP": ["XETRA"], "OLD": ["PA"], "FR0000120271": ["PA"],
                                              "EURONLY": ["PA"], "AAPL": ["US"]}.get(symbol))
            return io.BytesIO(json.dumps(choices[symbol]).encode())
        if operation == "exchange-symbol-list":
            assert symbol == "US" and params["symbols"] == ["AAPL"]
            return io.BytesIO(json.dumps([result("AAPL", "NASDAQ", currency="USD")]).encode())
        assert operation == "eod" and symbol in {"SAP.XETRA", "TTE.PA", "FUND.EUFUND"}
        return io.BytesIO(json.dumps([{"date": params["to"][0], "close": 10}]).encode())

    monkeypatch.setenv("ENABLE_LIVE_MARKET_DATA", "1")
    monkeypatch.setenv("EODHD_API_TOKEN", "fixture-token")
    monkeypatch.setattr(eodhd, "urlopen", response)
    csv = ("Symbol,Exchange,ISIN,Currency,Quantity\n"
           "SAP,Xetra,,EUR,2\n"
           "OLD,Euronext Paris,FR0000120271,EUR,3\n"
           ",,IE00B03HCZ61,EUR,4\n"
           ",,IE00B53SZB19,EUR,5\n"
           "EURONLY,Euronext Paris,,EUR,6\n"
           "AAPL,NYSE,,USD,7\n")
    with TestClient(create_app(str(path))) as client:
        payload = {"account": "Cobertura", "csv": csv}
        preview = client.post("/api/portfolio/investing/preview", json=payload).raise_for_status().json()
        saved = client.post("/api/portfolio/investing/confirm", json={
            **payload, "preview_token": preview["preview_token"],
        }).raise_for_status().json()
        params = {"portfolio_id": saved["portfolio_id"]}
        original = client.get("/api/portfolio/valuation", params=params).raise_for_status().json()
        assert calls == []

        # SAP usa el formato inicial. OLD conserva los campos del primer fix de cotizaciones.
        with closing(sqlite3.connect(path)) as connection, connection:
            connection.execute("""
                UPDATE investing_imports SET payload = json_set(
                    json_remove(payload, '$.export.rows[0].reference', '$.export.rows[1].reference'),
                    '$.export.rows[1].ticker', 'OLD', '$.export.rows[1].isin', 'FR0000120271',
                    '$.export.rows[1].currency', 'EUR'
                )
            """)

        market = client.post("/api/portfolio/refresh-prices", params=params).raise_for_status().json()
        valuation = market["valuation"]
        assert market["portfolio"] == original["portfolio"]
        assert [row["position"] for row in valuation["positions"]] == market["portfolio"]["positions"]
        assert valuation["valued_positions"] == 3
        assert Decimal(valuation["known_value"]) == Decimal("90")
        assert valuation["total_value"] is None
        assert [row["issue"] for row in valuation["positions"]] == [None] * 3 + ["UNKNOWN_INSTRUMENT"] * 3
        observations = {row["source"].rsplit("/", 1)[-1]: row for row in valuation["price_observations"]}
        assert observations["SAP.XETRA"]["listing_id"] == "EODHD:SAP.XETRA"
        assert observations["FUND.EUFUND"]["price_type"] == "NAV"
        assert calls.count(("exchanges-list", "")) == 1
        assert calls.index(("search", "OLD")) < calls.index(("search", "FR0000120271"))
        assert client.get("/api/portfolio/valuation", params={**params, "view": "imported"}).json()[
            "valuation"] == original["valuation"]


def test_investing_refreshes_spot_pairs_and_keeps_reference_series_out_of_totals(tmp_path, monkeypatch):
    path = tmp_path / "series.sqlite3"
    calls = []

    class FixedDatetime(datetime):
        @classmethod
        def now(cls, tz):
            return cls(2026, 11, 30, 12, tzinfo=tz)

    def response(request, timeout):
        url = urlsplit(request.full_url)
        operation, symbol = url.path.split("/")[2:4]
        params = parse_qs(url.query)
        calls.append((operation, symbol))
        if operation == "exchanges-list":
            return io.BytesIO(b'[{"Code":"XETRA","OperatingMIC":"XETR"}]')
        if operation == "search":
            assert params["exchange"] == ["XETRA"]
            if symbol == "GDAXIEX.DE":
                return io.BytesIO(b"[]")
            assert symbol == "DE40"
            return io.BytesIO(b'[{"Code":"GDAXI","Exchange":"INDX","Currency":"EUR","Type":"Index"}]')
        if operation == "exchange-symbol-list":
            if symbol == "CC":
                assert params["symbols"] == ["BTC-USD"]
                return io.BytesIO(b'[{"Code":"BTC-USD","Name":"Bitcoin","Exchange":"CC","Currency":"USD"}]')
            if symbol == "INDX":
                assert params["symbols"] in (["IBEX"], ["OTHER"])
                return io.BytesIO(json.dumps([{
                    "Code": params["symbols"][0], "Name": "IBEX 35 Index",
                    "Currency": "EUR", "Exchange": "INDX", "Type": "INDEX",
                }]).encode())
            assert symbol == "MONEY" and params["symbols"] == ["RATE"]
            return io.BytesIO(b'[{"Code":"RATE","Currency":"USD"}]')
        assert operation == "eod"
        if symbol in {"XAUUSD.FOREX", "BTC-USD.CC"}:
            assert params["to"] == ["2026-11-29"]
            close = 3600 if symbol == "XAUUSD.FOREX" else 80000
            return io.BytesIO(json.dumps([{"date": "2026-11-29", "close": close}]).encode())
        if symbol in {"GDAXI.INDX", "IBEX.INDX"}:
            return io.BytesIO(b'[{"date":"2026-11-27","close":25400}]')
        assert symbol == "RATE.MONEY"
        return io.BytesIO(b'[{"date":"2026-11-27","close":-0.1}]')

    def fx_response(request, timeout):
        assert parse_qs(urlsplit(request.full_url).query)["endPeriod"] == ["2026-11-29"]
        return io.BytesIO(f"KEY,TIME_PERIOD,OBS_VALUE\n{ecb.SERIES_ID},2026-11-29,1.20\n".encode())

    monkeypatch.setenv("ENABLE_LIVE_MARKET_DATA", "1")
    monkeypatch.setenv("EODHD_API_TOKEN", "fixture-token")
    monkeypatch.setattr(eodhd, "datetime", FixedDatetime)
    monkeypatch.setattr(ecb, "datetime", FixedDatetime)
    monkeypatch.setattr(refresh, "datetime", FixedDatetime)
    monkeypatch.setattr(eodhd, "urlopen", response)
    monkeypatch.setattr(ecb, "urlopen", fx_response)
    payload = {"account": "Series", "csv": (
        "Name,Symbol,Exchange,Currency,Quantity\n"
        "XAU/USD,XAU/USD,FX,USD,2\n"
        "Bitcoin,BTC/USD,Investing.com,USD,0.01\n"
        "DAX,DE40,ETR,EUR,0.1\n"
        "DAX Index,GDAXI.INDX,,EUR,0.1\n"
        "Rate,RATE,MONEY,,30\n"
        "IBEX 35,.IBEX,BME,EUR,0.25\n"
        "Índice de prueba,.OTHER,BME,EUR,1\n"
        "iShares Core DAX UCITS,GDAXIEX.DE,ETR,EUR,10\n"
    )}
    with TestClient(create_app(str(path))) as client:
        preview = client.post("/api/portfolio/investing/preview", json=payload).raise_for_status().json()
        saved = client.post("/api/portfolio/investing/confirm", json={
            **payload, "preview_token": preview["preview_token"],
        }).raise_for_status().json()
        assert calls == []
        result = client.post("/api/portfolio/refresh-prices", params={
            "portfolio_id": saved["portfolio_id"],
        }).raise_for_status().json()

    valuation = result["valuation"]
    gold, bitcoin, de40, gdaxi, rate, ibex, wrong_name, dax_etf = valuation["positions"]
    assert Decimal(gold["quote_value"]) == Decimal("7200")
    assert Decimal(gold["base_value"]) == Decimal("6000")
    assert Decimal(bitcoin["quote_value"]) == Decimal("800")
    assert de40["price_observation_id"] is None
    assert gdaxi["issue"] == rate["issue"] == "REFERENCE_PRICE_ONLY"
    assert ibex["issue"] == "REFERENCE_PRICE_ONLY"
    assert wrong_name["price_observation_id"] is dax_etf["price_observation_id"] is None
    assert gdaxi["quote_value"] is rate["base_value"] is None
    assert valuation["valued_positions"] == 2
    assert valuation["total_value"] is None
    assert len(valuation["fx_observations"]) == 1
    observations = {item["source"].rsplit("/", 1)[-1]: item for item in valuation["price_observations"]}
    assert observations["XAUUSD.FOREX"]["price_type"] == "INDICATIVE"
    assert observations["GDAXI.INDX"]["price_type"] == "REFERENCE"
    assert observations["IBEX.INDX"]["price_type"] == "REFERENCE"
    assert Decimal(observations["RATE.MONEY"]["value"]) == Decimal("-0.1")
    assert calls[:3] == [("eod", "XAUUSD.FOREX"), ("exchange-symbol-list", "CC"), ("eod", "BTC-USD.CC")]
