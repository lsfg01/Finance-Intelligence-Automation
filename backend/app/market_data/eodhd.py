import json
import re
from datetime import date, datetime, timezone
from decimal import Decimal
from urllib.parse import quote, urlencode
from urllib.request import Request, urlopen
from uuid import uuid4

from app.portfolio.models import MarketObservation, PriceType


EOD_URL = "https://eodhd.com/api/eod"
API_URL = "https://eodhd.com/api"
LICENSE_URL = "https://eodhd.com/help/commercial"


class EODHDPriceProvider:
    """Lee observaciones diarias de símbolos cuya identidad ya se ha verificado."""

    def __init__(self, token: str, timeout: float = 5.0):
        self.token = token
        self.timeout = timeout
        self._exchanges: list[dict] | None = None

    def _records(self, path: str, **params: str) -> list[dict]:
        query = urlencode({"api_token": self.token, "fmt": "json", **params})
        request = Request(f"{API_URL}/{path}?{query}", headers={"Accept": "application/json"})
        with urlopen(request, timeout=self.timeout) as response:
            payload = json.load(response, parse_float=Decimal)
        if not isinstance(payload, list) or not all(isinstance(row, dict) for row in payload):
            raise ValueError("Catálogo de EODHD inválido")
        return payload

    def exchanges(self) -> list[dict]:
        if self._exchanges is None:
            self._exchanges = self._records("exchanges-list/")
        return self._exchanges

    def us_listings(self, ticker: str) -> list[dict]:
        return self.symbol_records("US", ticker)

    def symbol_records(self, exchange: str, ticker: str) -> list[dict]:
        return self._records(f"exchange-symbol-list/{exchange}", symbols=ticker)

    def search(self, query: str, *, exchange: str | None) -> list[dict]:
        params = {"limit": "500", "exchange": exchange} if exchange else {"limit": "500"}
        return self._records(f"search/{quote(query, safe='')}", **params)

    def get_latest(
        self,
        *,
        symbol: str,
        instrument_id: str,
        listing_id: str | None,
        currency: str,
        price_type: PriceType,
        start: date,
        end: date,
    ) -> MarketObservation | None:
        if not re.fullmatch(r"[A-Z0-9][A-Z0-9._-]*\.[A-Z0-9]+", symbol, re.IGNORECASE | re.ASCII):
            raise ValueError("Símbolo diario de EODHD inválido")
        source = f"{EOD_URL}/{symbol}"
        query = urlencode({
            "api_token": self.token, "fmt": "json", "period": "d",
            "from": start.isoformat(), "to": end.isoformat(),
        })
        request = Request(f"{source}?{query}", headers={"Accept": "application/json"})
        with urlopen(request, timeout=self.timeout) as response:
            payload = json.load(response, parse_float=Decimal)
            retrieved_at = datetime.now(timezone.utc)

        if not isinstance(payload, list):
            raise ValueError("Respuesta diaria de EODHD inválida")
        closes: dict[date, Decimal | int] = {}
        for row in payload:
            if not isinstance(row, dict) or not isinstance(row.get("date"), str):
                raise ValueError("Fecha diaria de EODHD ausente")
            effective_date = date.fromisoformat(row["date"])
            if effective_date.isoformat() != row["date"]:
                raise ValueError("Fecha diaria de EODHD inválida")
            if not start <= effective_date <= end:
                continue
            close = row.get("close")
            if (type(close) not in (int, Decimal) or not Decimal(close).is_finite()
                    or (price_type != PriceType.REFERENCE and close <= 0)):
                raise ValueError("Precio diario de EODHD inválido")
            if closes.setdefault(effective_date, close) != close:
                raise ValueError("Precios diarios contradictorios en EODHD")

        if not closes:
            return None
        effective_date = max(closes)
        return MarketObservation(
            observation_id=f"EODHD:{symbol}:{effective_date}:{uuid4()}",
            instrument_id=instrument_id,
            listing_id=listing_id,
            value=closes[effective_date],
            currency=currency,
            price_type=price_type,
            price_as_of=effective_date,
            retrieved_at=retrieved_at,
            provider="EODHD",
            source=source,
            license=LICENSE_URL,
            is_simulated=False,
        )
