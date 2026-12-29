"""Consultas a fuentes gratuitas, con el cuerpo recibido guardado por huella para repetir el cálculo."""

from collections.abc import Callable
from contextlib import closing
from csv import Error as CSVError
from dataclasses import dataclass, replace
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation
from hashlib import sha256
from http.client import HTTPException
import json
import os
from pathlib import Path
import re
import sqlite3
from time import monotonic, sleep
from urllib.error import HTTPError
from urllib.parse import urlencode, urlsplit
from urllib.request import Request
import zlib

from app.market_data.ecb import ECBFXProvider
from app.news.edgar import EdgarClient, EdgarError, _http, configured_edgar
from app.news.identities import SEC_DIRECTORY_URL
from app.portfolio.models import FXObservation

from .facts import end_of_day
from .formulas import Estimate


FIGI_URL = "https://api.openfigi.com/v3/mapping"
GLEIF_URL = "https://api.gleif.org/api/v1/lei-records"
ESEF_URL = "https://filings.xbrl.org"
ALPHA_VANTAGE_URL = "https://www.alphavantage.co/query"
# Separación mínima entre peticiones, según los límites sin coste de cada servicio.
INTERVALS = {"api.openfigi.com": 2.5, "www.alphavantage.co": 1.3}
MAX_BYTES = 60_000_000
CAPTURE_TTL = timedelta(days=1)
# El consenso cambia despacio y la cuota gratuita es pequeña.
ESTIMATES_TTL = timedelta(days=7)
USER_AGENT = "Finance-Intelligence-Automation"


class SourceError(OSError):
    """Mensaje publicable. Nunca incluye la URL, que puede llevar la clave."""

    def __init__(self, message: str, status: str = "source_unavailable"):
        super().__init__(message)
        self.status = status


@dataclass(frozen=True)
class Capture:
    body: bytes
    digest: str
    retrieved_at: datetime

    def json(self):
        try:
            return json.loads(self.body, parse_float=Decimal)
        except ValueError:
            raise SourceError("La fuente devolvió una respuesta inválida") from None


class CaptureStore:
    """Cuerpos comprimidos por huella e índice de peticiones. Una captura vale 24 horas."""

    def __init__(self, path: str | Path):
        self.path = str(path)
        with closing(self._connect()) as conn, conn:
            conn.executescript("""
                CREATE TABLE IF NOT EXISTS fundamental_payloads (
                    digest TEXT PRIMARY KEY,
                    body BLOB NOT NULL
                );
                CREATE TABLE IF NOT EXISTS fundamental_captures (
                    request TEXT NOT NULL,
                    retrieved_at TEXT NOT NULL,
                    digest TEXT NOT NULL REFERENCES fundamental_payloads(digest),
                    PRIMARY KEY (request, retrieved_at)
                );
            """)

    def _connect(self) -> sqlite3.Connection:
        if self.path != ":memory:":
            Path(self.path).parent.mkdir(parents=True, exist_ok=True)
        return sqlite3.connect(self.path, timeout=15)

    def recent(self, request: str, now: datetime, ttl: timedelta | None = CAPTURE_TTL) -> Capture | None:
        with closing(self._connect()) as conn:
            row = conn.execute("""
                SELECT c.retrieved_at, c.digest, p.body FROM fundamental_captures c
                JOIN fundamental_payloads p ON p.digest=c.digest
                WHERE c.request=? ORDER BY c.retrieved_at DESC LIMIT 1
            """, (request,)).fetchone()
        if row is None:
            return None
        retrieved = datetime.fromisoformat(row[0])
        if now < retrieved or (ttl is not None and now - retrieved >= ttl):
            return None
        return Capture(zlib.decompress(row[2]), row[1], retrieved)

    def save(self, request: str, body: bytes, now: datetime) -> Capture:
        digest = sha256(body).hexdigest()
        with closing(self._connect()) as conn, conn:
            conn.execute("INSERT OR IGNORE INTO fundamental_payloads VALUES (?, ?)", (digest, zlib.compress(body)))
            conn.execute("INSERT OR IGNORE INTO fundamental_captures VALUES (?, ?, ?)",
                         (request, now.isoformat(timespec="microseconds"), digest))
        return Capture(body, digest, now)

    def payload(self, digest: str) -> bytes | None:
        with closing(self._connect()) as conn:
            row = conn.execute("SELECT body FROM fundamental_payloads WHERE digest=?", (digest,)).fetchone()
        return zlib.decompress(row[0]) if row else None


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


@dataclass(frozen=True)
class EsefFiling:
    filing_id: str
    url: str
    year_end: date
    available_at: datetime
    newer_without_json: date | None = None


class FreeSources:
    """OpenFIGI, GLEIF, SEC EDGAR, filings.xbrl.org, Alpha Vantage (clave gratuita) y BCE."""

    def __init__(self, store: CaptureStore, *, alpha_vantage_key: str = "",
                 edgar: Callable[[], EdgarClient] = configured_edgar, fx: ECBFXProvider | None = None,
                 transport: Callable = _http, pause: Callable = sleep, timer: Callable = monotonic,
                 clock: Callable[[], datetime] = _utcnow):
        self.store = store
        self.key = alpha_vantage_key
        self.edgar = edgar
        self.fx = fx or ECBFXProvider(timeout=20.0)
        self.transport = transport
        self.pause = pause
        self.timer = timer
        self.clock = clock
        self.next_request: dict[str, float] = {}

    def _read(self, url: str, name: str, *, body: bytes | None = None, timeout: float = 20.0) -> bytes:
        host = urlsplit(url).hostname or ""
        headers = {"User-Agent": USER_AGENT, "Accept": "application/json"}
        if body is not None:
            headers["Content-Type"] = "application/json"
        for attempt in range(2):
            delay = self.next_request.get(host, 0.0) - self.timer()
            if delay > 0:
                self.pause(delay)
            self.next_request[host] = self.timer() + INTERVALS.get(host, 0.3)
            try:
                with self.transport(Request(url, data=body, headers=headers), timeout=timeout) as response:
                    result = response.read(MAX_BYTES + 1)
                if len(result) > MAX_BYTES:
                    raise SourceError(f"{name}: respuesta demasiado grande")
                return result
            except HTTPError as error:
                error.close()
                if error.code < 500 or attempt:
                    raise SourceError(f"{name}: HTTP {error.code}") from None
            except SourceError:
                raise
            except (OSError, HTTPException):
                if attempt:
                    raise SourceError(f"No se pudo conectar a {name}") from None
        raise AssertionError("Reintento fuera del límite")

    def _capture(self, request: str, load: Callable[[], bytes], check: Callable[[Capture], object],
                 ttl: timedelta | None = CAPTURE_TTL) -> Capture:
        if found := self.store.recent(request, self.clock(), ttl):
            return found
        body = load()
        # Una respuesta de error o de límite agotado se descarta antes de guardarla.
        check(Capture(body, "", self.clock()))
        return self.store.save(request, body, self.clock())

    # Identidad

    def figi(self, jobs: list[dict]) -> list[dict]:
        document = json.dumps(jobs, sort_keys=True).encode()

        def check(capture: Capture):
            rows = capture.json()
            if not isinstance(rows, list) or len(rows) != len(jobs) or not all(isinstance(row, dict) for row in rows):
                raise SourceError("OpenFIGI devolvió una respuesta inválida")
            return rows

        return check(self._capture(f"openfigi:{document.decode()}",
                                   lambda: self._read(FIGI_URL, "OpenFIGI", body=document), check))

    def lei(self, isin: str) -> tuple[str, str] | None:
        """LEI y razón social registrados para el ISIN en el fichero ISIN–LEI de GLEIF."""
        def check(capture: Capture):
            try:
                return [(row["id"], row["attributes"]["entity"]["legalName"]["name"]) for row in capture.json()["data"]]
            except (KeyError, TypeError):
                raise SourceError("GLEIF devolvió una respuesta inválida") from None

        url = f"{GLEIF_URL}?{urlencode({'filter[isin]': isin})}"
        rows = check(self._capture(f"gleif:{isin}", lambda: self._read(url, "GLEIF"), check))
        return rows[0] if len(rows) == 1 else None

    # Cuentas

    def sec_directory(self) -> dict:
        return self._capture(SEC_DIRECTORY_URL, lambda: json.dumps(self.edgar().fetch_directory()).encode(),
                             Capture.json).json()

    def sec_submissions(self, cik: str) -> dict:
        return self._capture(f"sec:submissions:{cik}", lambda: json.dumps(
            self.edgar().fetch(cik, f"CIK{cik}.json", resolved_cik=cik)).encode(), Capture.json).json()

    def sec_facts(self, cik: str) -> Capture:
        def check(capture: Capture):
            payload = capture.json()
            if not isinstance(payload, dict) or int(payload.get("cik", 0)) != int(cik) or "facts" not in payload:
                raise EdgarError("El CIK de los datos XBRL de SEC EDGAR no coincide")

        return self._capture(f"sec:companyfacts:{cik}", lambda: self.edgar().fetch_company_facts(cik), check)

    def esef_filing(self, lei: str, cutoff: datetime) -> EsefFiling | None:
        def check(capture: Capture):
            try:
                rows = [(row["attributes"], row["attributes"]["fxo_id"]) for row in capture.json()["data"]]
                result, unreadable = [], []
                for item, filing_id in rows:
                    path = item["json_url"]
                    if not path:
                        unreadable.append(date.fromisoformat(item["period_end"]))
                    if not path or not re.fullmatch(rf"/{lei}/[A-Za-z0-9._/-]+\.json", path) or ".." in path:
                        continue
                    published = item.get("published")
                    available = (end_of_day(date.fromisoformat(published[:10])) if published else
                                 datetime.fromisoformat(item["date_added"]).replace(tzinfo=timezone.utc))
                    result.append((EsefFiling(filing_id, ESEF_URL + path, date.fromisoformat(item["period_end"]),
                                              available), int(item.get("error_count") or 0)))
                return result, unreadable
            except (KeyError, TypeError, ValueError):
                raise SourceError("filings.xbrl.org devolvió un índice inválido") from None

        query = urlencode({"filter[entity.identifier]": lei, "sort": "-period_end", "page[size]": 20})
        rows, unreadable = check(self._capture(f"esef:index:{lei}", lambda: self._read(
            f"{ESEF_URL}/api/filings?{query}", "filings.xbrl.org", timeout=30.0), check))
        rows = [row for row in rows if row[0].available_at <= cutoff]
        if not rows:
            return None
        # A igual cierre, primero la presentación con menos errores de validación y después el identificador menor.
        latest = max(row[0].year_end for row in rows)
        found = min((row for row in rows if row[0].year_end == latest), key=lambda row: (row[1], row[0].filing_id))[0]
        newer = max((day for day in unreadable if day > latest), default=None)
        return replace(found, newer_without_json=newer)

    def esef_facts(self, filing: EsefFiling) -> Capture:
        def check(capture: Capture):
            payload = capture.json()
            if not isinstance(payload, dict) or not isinstance(payload.get("facts"), dict):
                raise SourceError("filings.xbrl.org devolvió un informe inválido")

        # Un informe presentado no cambia: se conserva sin caducidad.
        return self._capture(filing.url, lambda: self._read(filing.url, "filings.xbrl.org", timeout=60.0), check,
                             ttl=None)

    # Mercado

    def _alpha_vantage(self, function: str, symbol: str, field: str,
                       ttl: timedelta = CAPTURE_TTL) -> Capture:
        if not self.key:
            raise SourceError("Falta ALPHA_VANTAGE_API_KEY, la clave gratuita de Alpha Vantage", "source_pending")

        def check(capture: Capture):
            payload = capture.json()
            if not isinstance(payload, dict) or payload.get(field) is None:
                reason = "límite diario agotado o clave rechazada" if isinstance(payload, dict) and (
                    {"Information", "Note"} & payload.keys()) else "sin datos para el símbolo"
                raise SourceError(f"Alpha Vantage: {reason}")

        # La clave viaja solo en la petición y queda fuera del índice de capturas.
        url = f"{ALPHA_VANTAGE_URL}?{urlencode({'function': function, 'symbol': symbol, 'apikey': self.key})}"
        return self._capture(f"alphavantage:{function}:{symbol}", lambda: self._read(url, "Alpha Vantage"), check, ttl)

    def close(self, symbol: str, before: date) -> tuple[date, Decimal, Capture]:
        """Último cierre sin ajustar de una sesión terminada antes del día indicado."""
        capture = self._alpha_vantage("TIME_SERIES_DAILY", symbol, "Time Series (Daily)")
        try:
            rows = {date.fromisoformat(day): Decimal(row["4. close"])
                    for day, row in capture.json()["Time Series (Daily)"].items()}
        except (KeyError, TypeError, ValueError, InvalidOperation, AttributeError):
            raise SourceError("Alpha Vantage devolvió precios inválidos") from None
        rows = {day: value for day, value in rows.items() if day < before and value.is_finite() and value > 0}
        if not rows or (before - max(rows)).days > 7:
            raise SourceError("Alpha Vantage: sin un cierre de los últimos siete días", "not_found")
        return max(rows), rows[max(rows)], capture

    def estimates(self, symbol: str, source_id: str) -> tuple[tuple[Estimate, ...], Capture]:
        capture = self._alpha_vantage("EARNINGS_ESTIMATES", symbol, "estimates", ESTIMATES_TTL)
        try:
            rows = tuple(
                Estimate(date.fromisoformat(row["date"]), Decimal(row["eps_estimate_average"]), source_id)
                for row in capture.json()["estimates"]
                if row["horizon"] == "fiscal year" and row["eps_estimate_average"] is not None
            )
        except (KeyError, TypeError, ValueError, InvalidOperation):
            raise SourceError("Alpha Vantage devolvió previsiones inválidas") from None
        return tuple(row for row in rows if row.eps.is_finite()), capture

    def splits(self, symbol: str) -> tuple[tuple[tuple[date, Decimal], ...], Capture]:
        capture = self._alpha_vantage("SPLITS", symbol, "data")
        try:
            rows = tuple((date.fromisoformat(row["effective_date"]), Decimal(row["split_factor"]))
                         for row in capture.json()["data"])
        except (KeyError, TypeError, ValueError, InvalidOperation):
            raise SourceError("Alpha Vantage devolvió desdoblamientos inválidos") from None
        if not all(ratio.is_finite() and ratio > 0 for _, ratio in rows):
            raise SourceError("Alpha Vantage devolvió desdoblamientos inválidos")
        return rows, capture

    def euro_rate(self, currency: str, day: date) -> FXObservation:
        """Unidades de la divisa por un euro, con la referencia diaria del BCE."""
        rate = None
        for _ in range(2):
            try:
                rate = (self.fx.get_rate("EUR", "USD", day) if currency == "USD"
                        else self.fx.get_euro_rate(currency, day))
                break
            except HTTPError as error:
                error.close()
            except (OSError, ValueError, HTTPException, CSVError):
                continue
        if rate is None or (day - rate.as_of).days > 7:
            raise SourceError(f"Sin tasa EUR/{currency} del BCE para la fecha del precio")
        return rate


def live_sources(path: str | Path) -> FreeSources | None:
    """Fuentes configuradas en el proceso o None si la consulta en vivo está desactivada."""
    if os.environ.get("ENABLE_LIVE_FUNDAMENTALS") != "1":
        return None
    return FreeSources(CaptureStore(path), alpha_vantage_key=os.environ.get("ALPHA_VANTAGE_API_KEY", "").strip())
