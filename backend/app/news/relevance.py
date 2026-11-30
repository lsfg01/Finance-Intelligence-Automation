from dataclasses import dataclass
import re
import unicodedata

from app.portfolio.analysis_view import PortfolioAnalysisView
from app.portfolio.models import AssetType, HoldingReference

from .contracts import (
    CompositionMembership, DocumentVersion, Locator, PortfolioScope, PositionIdentity, Relation,
)
from .identities import EditorialAlias, HoldingIdentity, editorial_aliases, is_bitcoin, merged_aliases
from .sources import EDGAR_ISSUERS, EDGAR_KEY, edgar_excerpt


ALIASES_VERSION = "1"
CATALOG_ALIASES_VERSION = "2"
ALIASES = {
    "MICROSOFT": ("Microsoft Corporation", "Microsoft", "MSFT"),
    "NVIDIA": ("NVIDIA Corporation", "NVIDIA", "NVDA"),
    "E04": ("SPDR S&P 500 ETF Trust", "SPY"),
    "K01": ("Bitcoin", "BTC"),
}
THEMES = {"centros-de-datos": ("centros de datos", "centro de datos", "data centers", "data center")}
SUBJECT_END = re.compile(
    r"^\s*(?:presenta\w*|presents?|anuncia\w*|announc\w*|publica\w*|publish\w*|"
    r"lanza\w*|launch\w*|informa\w*|report\w*|amplia\w*|expand\w*|introduc\w*)\b"
)
PARTICIPANT = re.compile(r"\b(?:en colaboracion con|junto con|en acuerdo con|partners? with|in partnership with)\s+$")
CONJUNCTION = re.compile(r"\s*(?:,\s*(?:y |and )?| y | and | & )\s*")
FINANCIAL_CONTEXT = re.compile(r"\b(?:etf|fund|fondo|cotiza\w*|ticker|shares|acciones|portfolio|cartera)\b")
APPLE_CONTEXT = re.compile(
    r"\b(?:iphone|ipad|macbook|ios|cupertino|tim cook|mac|watch|app store|"
    r"productos?|products?|dispositivos?|devices?|tecnolog\w*|earnings|resultados)\b"
)
APPLE_NON_COMPANY = re.compile(r"\b(?:harvest\w*|orchards?|growers?|cosecha\w*|manzanas?|fruit)\b")


def portfolio_scope(
    view: PortfolioAnalysisView, components: tuple[CompositionMembership, ...] = (),
    *, references: dict[str, tuple[HoldingReference, ...]] | None = None,
) -> PortfolioScope:
    instruments = {item.instrument_id: item for item in view.instruments}
    funds = {item.instrument_id for item in view.instruments if item.asset_type in {AssetType.ETF, AssetType.MUTUAL_FUND}}
    valuation = view.valuation
    def asset_type(position):
        if position.instrument_id in instruments:
            return instruments[position.instrument_id].asset_type
        for ref in (references or {}).get(position.position_id, position.references):
            if is_bitcoin(ref):
                return AssetType.CRYPTO
            kind = (ref.asset_class or "").upper()
            if kind == "US_EQUITY":
                return AssetType.EQUITY
            if kind in AssetType.__members__:
                return AssetType[kind]
        return None

    return PortfolioScope(
        portfolio_id=view.portfolio.portfolio_id, portfolio_version=view.portfolio.version,
        valuation_id=valuation.snapshot_id, valuation_as_of=valuation.as_of,
        valuation_calculated_at=valuation.calculated_at,
        positions=tuple(PositionIdentity(
            position_id=item.position_id, instrument_id=item.instrument_id,
            issuer_id=instruments[item.instrument_id].issuer_id if item.instrument_id in instruments else None,
            asset_type=asset_type(item),
        ) for item in view.portfolio.positions),
        components=tuple(item for item in components
                         if item.instrument_id in funds and item.as_of <= valuation.as_of
                         and item.retrieved_at <= valuation.calculated_at),
    )


def holding_catalog(
    view: PortfolioAnalysisView, references: dict[str, tuple[HoldingReference, ...]],
) -> tuple[HoldingIdentity, ...]:
    instruments = {item.instrument_id: item for item in view.instruments}
    listings = {item.listing_id: item for item in view.listings}
    demo_ciks = {issuer: cik for cik, issuer in EDGAR_ISSUERS.items()}
    identities = []
    for position in view.portfolio.positions:
        refs = references[position.position_id]
        instrument = instruments.get(position.instrument_id)
        listing = listings.get(position.listing_id)
        issuer = instrument.issuer_id if instrument else None
        cik = demo_ciks.get(issuer)
        aliases = editorial_aliases(instrument.name if instrument else None, listing.ticker if listing else None)
        aliases = merged_aliases(aliases, *(
            editorial_aliases(ref.name if (ref.name or "").upper() != ref.ticker else None, ref.ticker)
            for ref in refs
        ))
        aliases = merged_aliases(aliases, *(
            editorial_aliases(None, ref.original_symbol.upper())
            for ref in refs if ref.original_symbol and ref.original_symbol.upper() != ref.ticker
        ))
        if any(is_bitcoin(ref) for ref in refs) or position.instrument_id == "K01":
            aliases = merged_aliases(aliases, editorial_aliases("Bitcoin", "BTC"))
        for name in {"MICROSOFT": ("Microsoft Corporation",), "NVIDIA": ("NVIDIA Corporation",)}.get(issuer, ()):
            aliases = merged_aliases(aliases, editorial_aliases(name, None))
        identities.append(HoldingIdentity(
            position_id=position.position_id, references=refs, aliases=aliases,
            cik=cik, sec_match="demo:SEC" if cik else None,
        ))
    return tuple(identities)


def normalized(text):
    normalized_text, offsets = [], []
    for index, char in enumerate(text):
        for part in unicodedata.normalize("NFKD", char.casefold()):
            if not unicodedata.combining(part):
                normalized_text.append(part)
                offsets.append(index)
    return "".join(normalized_text), offsets


def _matches(text, aliases):
    for alias in aliases:
        term, _ = normalized(alias)
        yield from re.finditer(rf"(?<!\w){re.escape(term)}(?!\w)", text)


@dataclass(frozen=True)
class Relevance:
    relations: tuple[Relation, ...]
    reason: str


def resolve(document: DocumentVersion, portfolio: PortfolioScope, themes: tuple[str, ...],
            identities: tuple[HoldingIdentity, ...] | None = None) -> Relevance:
    aliases = {
        entity: tuple(EditorialAlias(text=alias, kind="ticker" if alias == "SPY" else "name") for alias in values)
        for entity, values in ALIASES.items()
        if identities is None or any(item.issuer_id == entity for item in portfolio.components)
    }
    positions = {}
    ciks = {}
    catalog = {item.position_id: item for item in identities or ()}
    for position in portfolio.positions:
        entity = position.issuer_id or position.instrument_id
        positions.setdefault(entity, []).append(position)
        if identities is not None:
            identity = catalog[position.position_id]
            aliases[entity] = merged_aliases(aliases.get(entity, ()), identity.aliases)
            if identity.cik:
                ciks.setdefault(identity.cik, []).append(position)
    relations = {}
    reasons = set()
    edgar_text = edgar_excerpt(document.fields) if (document.source_id, document.section) == EDGAR_KEY else None
    for field in sorted(document.fields, key=lambda item: (item.name != "title", item.name)):
        if field == edgar_text:
            continue  # The CIK establishes the relationship. Its original text supports the event.
        if not field.citable:
            reasons.add("sin_permiso")
            continue
        if field.kind == "source_metadata":
            entity = field.value if field.name == "issuer_id" else None
            if (document.source_id, document.section) == EDGAR_KEY and field.name == "cik":
                locator = (Locator(kind="original_text", field=edgar_text.name, excerpt=edgar_text.value,
                                   start=0, end=len(edgar_text.value)) if edgar_text else
                           Locator(kind=field.kind, field=field.name, excerpt=field.value))
                entity = EDGAR_ISSUERS.get(field.value)
                if identities is not None:
                    confirmed = ciks.get(field.value, ())
                    entity = confirmed[0].issuer_id if confirmed else entity
                    if entity:
                        _attach(relations, entity, "subject", "hecho_documentado" if edgar_text else
                                "identidad_estructurada", locator, document, portfolio, {entity: confirmed})
                    continue
                if entity:
                    _attach(relations, entity, "subject", "hecho_documentado" if edgar_text else
                            "identidad_estructurada", locator, document, portfolio, positions)
                continue
            if entity:
                _attach(relations, entity, "subject", "identidad_estructurada", Locator(
                    kind=field.kind, field=field.name, excerpt=field.value,
                ), document, portfolio, positions)
            continue
        text, offsets = normalized(field.value)
        mentions = []
        for entity, values in aliases.items():
            for alias in values:
                for match in _matches(text, (alias.text,)):
                    start, end = match.span()
                    raw = field.value[offsets[start]:offsets[end - 1] + 1]
                    if not _alias_context(alias, raw, text, start):
                        reasons.add("identidad_ambigua")
                        continue
                    mentions.append((start, end, entity))
        # At a shared start, the full name wins. A collision across identities stays ambiguous.
        mentions = sorted(set(mentions), key=lambda item: (item[0], -item[1], item[2]))
        best = []
        for start, end, entity in mentions:
            if any(left < end and start < right for left, right, _ in best):
                continue
            if sum((left, right) == (start, end) for left, right, _ in mentions) > 1:
                reasons.add("identidad_ambigua")
                continue
            best.append((start, end, entity))

        subjects = []
        if field.name == "title":
            last_end = 0
            for start, end, entity in best:
                separator = text[last_end:start].removesuffix("$")
                if not (CONJUNCTION.fullmatch(separator) if subjects else not separator.strip()):
                    break
                subjects.append((start, end, entity))
                last_end = end
            if not SUBJECT_END.match(text[last_end:]):
                subjects = []
        for start, end, entity in best:
            if (start, end, entity) in subjects:
                role, reason = "subject", "sujeto_del_titular"
            elif PARTICIPANT.search(text[:start]):
                role, reason = "participant", "participante_confirmado"
            else:
                reasons.add("mencion_incidental")
                continue
            _attach(relations, entity, role, reason, _locator(field, offsets, start, end),
                    document, portfolio, positions)

        for theme in sorted(themes):
            match = next(_matches(text, THEMES.get(theme, (theme,))), None)
            if match:
                relations.setdefault(("theme", theme), Relation(
                    document_version_id=document.version_id, relation="theme", theme=theme, role="topic",
                    reason_code="tema_solicitado", evidence=_locator(field, offsets, *match.span()),
                ))

    return Relevance(tuple(relations.values()), next(
        (item for item in ("identidad_ambigua", "mencion_incidental", "sin_permiso") if item in reasons),
        "sin_relacion_documental",
    ))


def _alias_context(alias: EditorialAlias, raw: str, text: str, start: int) -> bool:
    if alias.kind == "ticker":
        return raw == alias.text and (text[start - 1:start] == "$" or bool(FINANCIAL_CONTEXT.search(text))
                                      or (len(raw) >= 4 and any(char.isalpha() for char in raw)))
    if alias.text.casefold() == "apple":
        return bool(APPLE_CONTEXT.search(text)) and not APPLE_NON_COMPANY.search(text)
    return True


def _locator(field, offsets, start, end):
    left, right = offsets[start], offsets[end - 1] + 1
    while right < len(field.value) and unicodedata.combining(field.value[right]):
        right += 1
    return Locator(kind=field.kind, field=field.name, start=left, end=right, excerpt=field.value[left:right])


def _attach(relations, entity, role, reason, locator, document, portfolio, positions):
    for position in positions.get(entity, ()):
        relation = Relation(
            document_version_id=document.version_id, relation="direct", position_id=position.position_id,
            instrument_id=position.instrument_id, issuer_id=position.issuer_id,
            role=role, reason_code=reason, evidence=locator,
        )
        _prefer(relations, ("direct", position.position_id), relation)
    for component in portfolio.components:
        if component.issuer_id == entity:
            for position in portfolio.positions:
                if position.instrument_id == component.instrument_id:
                    relation = Relation(
                        document_version_id=document.version_id, relation="composition",
                        position_id=position.position_id, instrument_id=position.instrument_id, issuer_id=entity,
                        composition_id=component.composition_id, role=role, reason_code=reason, evidence=locator,
                    )
                    _prefer(relations, ("composition", position.position_id, component.composition_id, entity), relation)


def _prefer(relations, key, relation):
    previous = relations.get(key)
    if previous is None or (previous.role == "participant" and relation.role == "subject"):
        relations[key] = relation
