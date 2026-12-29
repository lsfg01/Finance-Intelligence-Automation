"""Lote provisional de indicadores del contrato de entrada v1 y traza de cálculo de la aplicación."""

from datetime import datetime
from decimal import Decimal
from enum import StrEnum
from typing import Annotated, Literal

from pydantic import AwareDatetime, Field, PlainSerializer, model_validator

from app.portfolio.models import CalendarDate, DomainModel, ExactDecimal, NonEmpty


def plain(value: Decimal) -> str:
    return format(value, "f")


# El esquema admite notación científica; la forma fija evita depender del exponente de Decimal.
PlainDecimal = Annotated[ExactDecimal, PlainSerializer(plain, return_type=str)]


class Metric(StrEnum):
    MARKET_CAP = "market_cap"
    ENTERPRISE_VALUE = "enterprise_value"
    REVENUE_GROWTH = "revenue_growth"
    GROSS_MARGIN = "gross_margin"
    EBITDA_MARGIN = "ebitda_margin"
    EBIT_MARGIN = "ebit_margin"
    DILUTED_EPS = "diluted_eps"
    HISTORICAL_PE = "historical_pe"
    FORWARD_PE = "forward_pe"
    EV_EBITDA = "ev_ebitda"
    PRICE_SALES = "price_sales"
    NET_MARGIN = "net_margin"
    NET_DEBT_EBITDA = "net_debt_ebitda"
    INTEREST_COVERAGE = "interest_coverage"
    DEBT_EQUITY = "debt_equity"
    CURRENT_RATIO = "current_ratio"
    QUICK_RATIO = "quick_ratio"
    PRICE_BOOK = "price_book"
    PEG_RATIO = "peg_ratio"
    DILUTED_SHARES_GROWTH = "diluted_shares_growth"


class IncomingIndicator(DomainModel):
    company_id: NonEmpty
    metric: Metric
    value: PlainDecimal | None
    unit: str | None = None
    period: str | None = None
    as_of: CalendarDate | None = None
    sector: str | None = None
    source: NonEmpty
    available_at: AwareDatetime | None = None
    retrieved_at: AwareDatetime
    missing_reason: str | None = None

    @model_validator(mode="after")
    def validate_absence(self):
        if (self.value is None) != bool(self.missing_reason and self.missing_reason.strip()):
            raise ValueError("Un indicador lleva valor o motivo de ausencia")
        return self


class IndicatorBatch(DomainModel):
    contract_version: Literal["provisional-1"] = "provisional-1"
    batch_id: NonEmpty
    classification: Literal["SIMULATED", "EXTERNAL_UNVERIFIED"]
    cutoff: AwareDatetime
    target_company_id: NonEmpty
    peer_company_ids: Annotated[tuple[NonEmpty, ...], Field(max_length=100)] = ()
    observations: Annotated[tuple[IncomingIndicator, ...], Field(max_length=2020)]

    @model_validator(mode="after")
    def validate_batch(self):
        companies = {self.target_company_id, *self.peer_company_ids}
        keys = {(row.company_id, row.metric) for row in self.observations}
        if len(keys) != len(self.observations):
            raise ValueError("Indicador duplicado en el lote")
        for row in self.observations:
            if row.company_id not in companies:
                raise ValueError("Observación de una empresa ajena al lote")
            if row.retrieved_at > self.cutoff or (row.available_at and row.available_at > self.cutoff):
                raise ValueError("Observación posterior al corte del lote")
        return self


class IssuerIdentity(DomainModel):
    """Identidad del emisor y vía por la que se resolvió."""

    company_id: NonEmpty
    name: NonEmpty
    method: Literal["isin", "ticker_exchange", "listing_table"]
    isin: str | None = None
    ticker: str | None = None
    share_class_figi: str | None = None
    cik: str | None = None
    lei: str | None = None
    depositary_receipt: bool = False


class SourceRecord(DomainModel):
    """Captura usada en el cálculo. El cuerpo se conserva por su huella SHA-256."""

    source_id: NonEmpty
    label: NonEmpty
    url: NonEmpty
    sha256: str | None = None
    available_at: AwareDatetime | None = None
    retrieved_at: AwareDatetime


class TraceInput(DomainModel):
    concept: NonEmpty
    value: PlainDecimal
    unit: NonEmpty
    start: CalendarDate | None = None
    end: CalendarDate
    source_id: NonEmpty


Status = Literal["value", "not_applicable", "not_disclosed", "not_found", "source_unavailable", "source_pending"]


class MetricTrace(DomainModel):
    metric: Metric
    formula: NonEmpty
    inputs: tuple[TraceInput, ...] = ()
    notes: tuple[str, ...] = ()
    # Los informes anteriores a los estados se leen con None.
    status: Status | None = None


class IssuerFundamentals(DomainModel):
    identity: IssuerIdentity
    position_ids: tuple[str, ...] = ()
    batch: IndicatorBatch
    traces: tuple[MetricTrace, ...]
    sources: tuple[SourceRecord, ...]
    # 1 completo, 2 índice admitido con huecos, 3 resto. None en informes anteriores.
    level: int | None = None


class SkippedPosition(DomainModel):
    position_id: NonEmpty
    label: NonEmpty
    kind: Literal["not_equity", "unresolved"]
    reason: NonEmpty


class PortfolioFundamentals(DomainModel):
    """Sección del informe. `issuers[].batch` es el elemento de `indicator_batches` del contrato v1."""

    definitions_version: NonEmpty
    status: Literal["calculated", "disabled", "failed"]
    captured_at: datetime | None = None
    issuers: tuple[IssuerFundamentals, ...] = ()
    skipped: tuple[SkippedPosition, ...] = ()
