"""Metadatos de presentaciones SEC EDGAR por CIK."""

from collections.abc import Callable
from datetime import date, datetime, time, timedelta, timezone
from email.utils import parsedate_to_datetime
from functools import lru_cache
import json
import os
import re
from threading import Lock
from time import monotonic, sleep
from urllib.error import HTTPError
from urllib.request import HTTPRedirectHandler, Request, build_opener

from pydantic import HttpUrl

from .contracts import DocumentField, PortfolioScope, Window
from .identities import SEC_DIRECTORY_URL
from .sources import EDGAR_ISSUERS, Page, Publication, Section


BASE = "https://data.sec.gov/submissions/"
NAMES = {"MICROSOFT": "Microsoft", "NVIDIA": "NVIDIA"}
MAX_RESPONSE_BYTES = 4_000_000
MAX_RETRY_WAIT = 2.0
REQUEST_INTERVAL = 0.25


class EdgarError(OSError):
    """Mensaje seguro para la cobertura de la selección."""


def portfolio_ciks(portfolio: PortfolioScope) -> tuple[str, ...]:
    issuers = {position.issuer_id for position in portfolio.positions}
    issuers.update(item.issuer_id for item in portfolio.components)
    return tuple(cik for cik, issuer in EDGAR_ISSUERS.items() if issuer in issuers)


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def _http(request: Request, timeout: float):
    return build_opener(NoRedirect()).open(request, timeout=timeout)


class EdgarClient:
    def __init__(self, contact: str, transport: Callable = _http, *,
                 pause: Callable = sleep, timer: Callable = monotonic,
                 clock: Callable = lambda: datetime.now(timezone.utc)):
        if (not contact or not contact.isascii() or any(char in contact for char in "\r\n")
                or not re.search(r"[^\s@]+@[^\s@]+\.[^\s@]+", contact)):
            raise EdgarError("SEC EDGAR requiere un contacto autorizado")
        self.user_agent = f"Finance-Intelligence-Automation {contact.strip()}"
        self.transport = transport
        self.pause = pause
        self.timer = timer
        self.clock = clock
        self.next_request = 0.0
        self.lock = Lock()

    def _wait(self):
        with self.lock:
            delay = self.next_request - self.timer()
            if delay > MAX_RETRY_WAIT:
                raise EdgarError("SEC EDGAR pidió aplazar la consulta")
            if delay > 0:
                self.pause(delay)
            self.next_request = max(self.next_request, self.timer()) + REQUEST_INTERVAL

    def fetch(self, cik: str, filename: str, *, resolved_cik: str | None = None) -> dict:
        prefix = f"CIK{cik}"
        if (not re.fullmatch(r"[0-9]{10}", cik) or (resolved_cik != cik and cik not in EDGAR_ISSUERS)
                or not re.fullmatch(rf"{prefix}(?:-submissions-[0-9]+)?\.json", filename)):
            raise EdgarError("Destino SEC EDGAR no permitido")
        return self._json(BASE + filename)

    def fetch_directory(self) -> dict:
        return self._json(SEC_DIRECTORY_URL)

    def _json(self, url: str) -> dict:
        request = Request(url, headers={"User-Agent": self.user_agent, "Accept": "application/json"})
        for attempt in range(2):
            self._wait()
            try:
                with self.transport(request, timeout=3.0) as response:
                    if response.geturl() != request.full_url:
                        raise EdgarError("Redirección SEC EDGAR rechazada")
                    body = response.read(MAX_RESPONSE_BYTES + 1)
                if len(body) > MAX_RESPONSE_BYTES:
                    raise EdgarError("Respuesta SEC EDGAR demasiado grande")
                data = json.loads(body)
                if not isinstance(data, dict):
                    raise EdgarError("Respuesta SEC EDGAR inválida")
                return data
            except HTTPError as error:
                with error:
                    if error.code != 429:
                        category = "Redirección rechazada" if 300 <= error.code < 400 else f"HTTP {error.code}"
                        raise EdgarError(f"SEC EDGAR: {category}") from None
                    delay = self._retry_delay(error.headers.get("Retry-After") if error.headers else None)
                with self.lock:
                    self.next_request = max(self.next_request, self.timer() + delay)
                if attempt or delay > MAX_RETRY_WAIT:
                    raise EdgarError("SEC EDGAR: HTTP 429, consulta aplazada") from None
            except (UnicodeError, ValueError):
                raise EdgarError("Respuesta SEC EDGAR inválida") from None
            except OSError as error:
                if isinstance(error, EdgarError):
                    raise
                raise EdgarError("No se pudo conectar a SEC EDGAR") from None
        raise AssertionError("Reintento EDGAR fuera del límite")

    def _retry_delay(self, header: str | None) -> float:
        if not header:
            return 1.0
        if header.isascii() and header.isdigit():
            return float(header) if len(header) < 10 else float("inf")
        try:
            deadline = parsedate_to_datetime(header)
            if deadline.tzinfo is not None:
                return max(0.0, (deadline - self.clock()).total_seconds())
        except (ValueError, TypeError, OverflowError):
            pass
        return 1.0


def configured_edgar() -> EdgarClient:
    if os.environ.get("ENABLE_LIVE_EDGAR") != "1":
        raise EdgarError("SEC EDGAR en vivo está desactivado en el worker")
    return _live_client(os.environ.get("EDGAR_CONTACT", ""))


@lru_cache(maxsize=1)
def _live_client(contact: str) -> EdgarClient:
    return EdgarClient(contact)


class EdgarAdapter:
    def __init__(self, client: EdgarClient, cik: str, forms: tuple[str, ...], name: str | None = None):
        self.client = client
        self.cik = cik
        self.forms = forms
        self.name = name or NAMES.get(EDGAR_ISSUERS.get(cik), f"CIK {cik}")
        self.resolved_cik = cik if name else None
        self.archives: list[str] = []

    def fetch(self, section: Section, window: Window, cursor: str | None, page: str | None) -> Page:
        try:
            if page is None:
                data = self.client.fetch(self.cik, f"CIK{self.cik}.json", resolved_cik=self.resolved_cik)
                if int(data["cik"]) != int(self.cik):
                    raise EdgarError("El CIK de la respuesta SEC EDGAR no coincide")
                filings = data["filings"]
                records = filings["recent"]
                self.archives = [
                    item["name"] for item in filings["files"]
                    if date.fromisoformat(item["filingFrom"]) <= window.end.date()
                    and date.fromisoformat(item["filingTo"]) >= window.start.date() - timedelta(days=1)
                ]
            else:
                if not self.archives or page != self.archives.pop(0):
                    raise EdgarError("Página SEC EDGAR fuera del índice")
                records = self.client.fetch(self.cik, page, resolved_cik=self.resolved_cik)
            entries = self._entries(records, window)
        except (AttributeError, KeyError, TypeError, ValueError, OverflowError):
            raise EdgarError("Datos SEC EDGAR incompletos o inválidos") from None
        high_water = max(window.end, datetime.fromisoformat(cursor)) if cursor else window.end
        return Page(entries=entries, cursor=high_water.isoformat(),
                    next_page=self.archives[0] if self.archives else None)

    def _entries(self, records, window: Window) -> tuple[Publication, ...]:
        forms = records["form"]
        accessions = records["accessionNumber"]
        filing_dates = records["filingDate"]
        accepted = records.get("acceptanceDateTime", [None] * len(forms))
        columns = (forms, accessions, filing_dates, accepted)
        if not all(isinstance(values, list) and len(values) == len(forms) for values in columns):
            raise EdgarError("Columnas SEC EDGAR incompletas")
        result = []
        for form, accession, filing_date, accepted_at in zip(*columns):
            if not isinstance(form, str) or not form:
                raise EdgarError("Formulario SEC EDGAR incompleto")
            if form not in self.forms:
                continue
            filed = date.fromisoformat(filing_date)
            if accepted_at:
                published = datetime.fromisoformat(accepted_at)
                if published.tzinfo is None:
                    raise EdgarError("Fecha de aceptación SEC EDGAR sin zona horaria")
                published = published.astimezone(timezone.utc)
            else:
                # La fecha de presentación carece de hora. El fin del día EST es un corte conservador.
                published = datetime.combine(filed, time(5, tzinfo=timezone.utc)) + timedelta(days=1)
            if not window.start < published <= window.end:
                continue
            if not re.fullmatch(r"[0-9]{10}-[0-9]{2}-[0-9]{6}", accession):
                raise EdgarError("Número de acceso SEC EDGAR inválido")
            result.append(self._publication(form, accession, filed, accepted_at, published))
        return tuple(result)

    def _publication(self, form, accession, filed, accepted_at, published) -> Publication:
        name = self.name
        values = {
            "cik": self.cik, "accessionNumber": accession, "form": form, "filingDate": filed.isoformat(),
            "title": f"{name} · Presentación {form}",
        }
        if accepted_at:
            values["acceptanceDateTime"] = accepted_at
        fields = tuple(DocumentField(name=key, value=value, kind="source_metadata", citable=key != "title")
                       for key, value in values.items())
        archive = str(int(self.cik)) + "/" + accession.replace("-", "")
        url = HttpUrl(f"https://www.sec.gov/Archives/edgar/data/{archive}/{accession}-index.htm")
        return Publication(accession, published, form, "en", fields, originator=name, canonical_url=url)
