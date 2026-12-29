"""Hechos XBRL normalizados de SEC EDGAR y ESEF, y elección del ejercicio anual."""

from collections import Counter, defaultdict
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta, timezone
from decimal import Decimal, InvalidOperation


ANNUAL_FORMS = {"10-K", "10-K/A", "10-KT", "20-F", "20-F/A", "40-F", "40-F/A"}
PERIODIC_FORMS = ANNUAL_FORMS | {"10-Q", "10-Q/A"}
YEAR_DAYS = range(350, 381)
# Doce meses de ejercicio siguiente más seis de margen para presentar las cuentas.
MAX_ACCOUNTS_AGE = timedelta(days=550)
PROFIT_CONCEPTS = ("NetIncomeLoss", "ProfitLoss", "ProfitLossAttributableToOwnersOfParent",
                   "NetIncomeLossAvailableToCommonStockholdersBasic")


class AccountsError(ValueError):
    """Motivo publicable por el que faltan cuentas anuales utilizables."""


def check_age(year_end: date, cutoff: datetime) -> None:
    if cutoff.date() - year_end > MAX_ACCOUNTS_AGE:
        raise AccountsError(
            f"Las últimas cuentas anuales disponibles cierran el {year_end} y superan 18 meses de antigüedad")


@dataclass(frozen=True)
class Fact:
    concept: str
    start: date | None
    end: date
    value: Decimal
    unit: str
    filing: str
    available_at: datetime

    @property
    def is_year(self) -> bool:
        return self.start is not None and (self.end - self.start).days + 1 in YEAR_DAYS


def end_of_day(day: date) -> datetime:
    """Corte conservador para fechas sin hora: fin del día en la costa este de EE. UU."""
    return datetime.combine(day, time(5), tzinfo=timezone.utc) + timedelta(days=1)


def _decimal(value: object) -> Decimal | None:
    try:
        number = Decimal(str(value))
    except InvalidOperation:
        return None
    return number if number.is_finite() else None


def _rounding_step(value: Decimal) -> Decimal:
    """Unidad de la última cifra significativa: 8.000.000 → 1.000.000."""
    return Decimal(1).scaleb(value.normalize().as_tuple().exponent) if value else Decimal(1)


@dataclass(frozen=True)
class Accounts:
    """Cuentas de un ejercicio, tomadas de una sola presentación, y últimos recuentos de acciones."""

    taxonomy: str
    currency: str
    year_end: date
    filing: str
    available_at: datetime
    facts: Mapping[str, tuple[Fact, ...]]
    share_facts: Mapping[str, tuple[Fact, ...]]

    def _single(self, facts: Iterable[Fact]) -> Fact | None:
        found = list(facts)
        if len({fact.value for fact in found}) <= 1:
            return found[0] if found else None
        # Si las cifras solo difieren por el redondeo de la menos precisa, vale la más precisa.
        precise = min(found, key=lambda fact: _rounding_step(fact.value))
        margin = abs(precise.value) / 200  # Nunca se admite más de un 0,5 % de diferencia.
        if any(abs(fact.value - precise.value) > min(_rounding_step(fact.value) / 2, margin) for fact in found):
            raise AccountsError(f"Valores distintos para {found[0].concept} en la misma presentación")
        return precise

    def year(self, concept: str, unit: str) -> Fact | None:
        return self._single(fact for fact in self.facts.get(concept, ())
                            if fact.unit == unit and fact.is_year and fact.end == self.year_end)

    def prior_year(self, concept: str, unit: str) -> Fact | None:
        return self._single(fact for fact in self.facts.get(concept, ())
                            if fact.unit == unit and fact.is_year
                            and 355 <= (self.year_end - fact.end).days <= 375)

    def instant(self, concept: str, unit: str) -> Fact | None:
        return self._single(fact for fact in self.facts.get(concept, ())
                            if fact.unit == unit and fact.start is None and fact.end == self.year_end)

    def latest_shares(self, concept: str) -> Fact | None:
        """Último recuento publicado al corte y, a igual fecha, el del periodo más corto."""
        found = [fact for fact in self.share_facts.get(concept, ()) if fact.end >= self.year_end]
        if not found:
            return None
        end = max(fact.end for fact in found)
        found = [fact for fact in found if fact.end == end]
        start = max((fact.start or end) for fact in found)
        found = [fact for fact in found if (fact.start or end) == start]
        filed = max(fact.available_at for fact in found)
        return self._single(fact for fact in found if fact.available_at == filed)


def select_accounts(taxonomy: str, facts: Iterable[Fact], shares: Iterable[Fact], cutoff: datetime,
                    year_end: date | None = None) -> Accounts:
    available = [fact for fact in facts if fact.available_at <= cutoff]
    ends = {fact.end for fact in available if fact.concept in PROFIT_CONCEPTS and fact.is_year}
    if year_end is not None:
        ends &= {year_end}
    if not ends:
        raise AccountsError("Sin cuentas anuales XBRL disponibles al corte")
    end = max(ends)
    check_age(end, cutoff)
    # Una enmienda completa sustituye a la original. Las que omiten el resultado no compiten.
    available_at, filing = max((fact.available_at, fact.filing) for fact in available
                               if fact.concept in PROFIT_CONCEPTS and fact.is_year and fact.end == end)
    chosen = defaultdict(list)
    units = Counter()
    for fact in available:
        if fact.filing == filing:
            chosen[fact.concept].append(fact)
            if fact.end == end and len(fact.unit) == 3:
                units[fact.unit] += 1
    ranking = units.most_common(2)
    if not ranking or (len(ranking) == 2 and ranking[0][1] == ranking[1][1]):
        raise AccountsError("La moneda de presentación de las cuentas es ambigua")
    counts = defaultdict(list)
    for fact in shares:
        if fact.available_at <= cutoff and fact.unit == "shares" and fact.value > 0:
            counts[fact.concept].append(fact)
    return Accounts(taxonomy, ranking[0][0], end, filing, available_at,
                    {key: tuple(rows) for key, rows in chosen.items()},
                    {key: tuple(rows) for key, rows in counts.items()})


def sec_acceptances(submissions: dict) -> dict[str, datetime]:
    recent = submissions["filings"]["recent"]
    result = {}
    for accession, accepted in zip(recent["accessionNumber"], recent.get("acceptanceDateTime", ())):
        if accepted:
            moment = datetime.fromisoformat(accepted)
            if moment.tzinfo is not None:
                result[accession] = moment.astimezone(timezone.utc)
    return result


def sec_accounts(payload: dict, submissions: dict, cutoff: datetime) -> Accounts:
    accepted = sec_acceptances(submissions)
    annual, shares = defaultdict(list), []
    for taxonomy in ("us-gaap", "ifrs-full", "dei"):
        for concept, detail in payload["facts"].get(taxonomy, {}).items():
            for unit, rows in detail["units"].items():
                is_count = unit == "shares"
                for row in rows:
                    form = row.get("form")
                    if form not in PERIODIC_FORMS or (form not in ANNUAL_FORMS and not is_count):
                        continue
                    value = _decimal(row.get("val"))
                    if value is None:
                        continue
                    filing = row["accn"]
                    fact = Fact(concept, date.fromisoformat(row["start"]) if row.get("start") else None,
                                date.fromisoformat(row["end"]), value, unit, filing,
                                accepted.get(filing) or end_of_day(date.fromisoformat(row["filed"])))
                    if form in ANNUAL_FORMS and taxonomy != "dei":
                        annual[taxonomy].append(fact)
                    if is_count:
                        shares.append(fact)
    problems = []
    for taxonomy in ("us-gaap", "ifrs-full"):
        if annual[taxonomy]:
            try:
                return select_accounts(taxonomy, annual[taxonomy], shares, cutoff)
            except AccountsError as error:
                problems.append(error)
    raise problems[-1] if problems else AccountsError("SEC EDGAR no publica cuentas anuales XBRL de este emisor")


def _esef_unit(value: str) -> str:
    parts = [part.partition(":")[2] or part for part in value.split("/")]
    return "/".join(parts)


def _esef_day(value: str) -> date:
    """xBRL-JSON expresa el final del día como la medianoche siguiente."""
    moment = datetime.fromisoformat(value)
    return moment.date() if moment.time() != time(0) else moment.date() - timedelta(days=1)


def esef_accounts(payload: dict, filing: str, year_end: date, available_at: datetime, cutoff: datetime) -> Accounts:
    facts = []
    for row in payload["facts"].values():
        dimensions = row["dimensions"]
        concept = dimensions["concept"]
        # Las dimensiones añadidas describen componentes del patrimonio, segmentos u otras vistas parciales.
        if (not concept.startswith("ifrs-full:") or "unit" not in dimensions or "period" not in dimensions
                or not set(dimensions) <= {"concept", "entity", "period", "unit", "language"}):
            continue
        value = _decimal(row.get("value"))
        if value is None:
            continue
        start, _, end = dimensions["period"].rpartition("/")
        facts.append(Fact(concept.partition(":")[2],
                          datetime.fromisoformat(start).date() if start else None, _esef_day(end), value,
                          _esef_unit(dimensions["unit"]), filing, available_at))
    return select_accounts("ifrs-full", facts, facts, cutoff, year_end)
