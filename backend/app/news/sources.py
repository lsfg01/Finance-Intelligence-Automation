from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Literal, Protocol
from pydantic import HttpUrl

from .contracts import Channel, DocumentField, SourceConfig, Window


POLICY_VERSION = "1"
EDGAR_KEY = ("sec", "edgar")
EDGAR_FORMS = ("8-K", "8-K/A", "10-Q", "10-Q/A")
EDGAR_ISSUERS = {"0000789019": "MICROSOFT", "0001045810": "NVIDIA"}
DEMO_CUTOFF = datetime(2026, 11, 27, 10, tzinfo=timezone.utc)
DEMO_CAPTURE = DEMO_CUTOFF.replace(minute=2)


@dataclass(frozen=True)
class Section:
    source_id: str
    section: str
    publisher: str
    reference_url: str
    content_types: tuple[str, ...]
    mode: Literal["sample", "live"] = "sample"

    @property
    def key(self):
        return self.source_id, self.section


SECTIONS = (
    Section("citadel", "market-insights", "Citadel Securities",
            "https://www.citadelsecurities.com/news-and-insights/market-insights/", ("insight",)),
    Section("a16z", "news-content", "Andreessen Horowitz",
            "https://a16z.com/news-content/", ("editorial", "investment")),
    Section("sequoia", "perspective", "Sequoia Capital", "https://sequoiacap.com/stories", ("perspective",)),
    Section("investing", "noticias", "Investing.com", "https://www.investing.com/news/", ("news",)),
    Section("investing", "analisis", "Investing.com", "https://www.investing.com/analysis/", ("analysis",)),
    Section(*EDGAR_KEY, "SEC EDGAR", "https://www.sec.gov/edgar/search/", EDGAR_FORMS, "live"),
)
CATALOG = {item.key: item for item in SECTIONS}
DEFAULT_CONFIG = SourceConfig(version=1, channels=tuple(
    Channel(source_id=item.source_id, section=item.section, content_types=item.content_types)
    for item in SECTIONS if item.mode == "sample" and item.section != "analisis"
))


def validate_channels(config: SourceConfig) -> None:
    for channel in config.channels:
        section = CATALOG.get(channel.key)
        if channel.manual_url is not None:
            if section or channel.content_types or channel.manual_url.username is not None:
                raise ValueError("Canal de lectura manual inválido")
        elif section is None or not set(channel.content_types) <= set(section.content_types):
            raise ValueError("Sección o tipo de contenido sin adaptador")


@dataclass(frozen=True)
class Publication:
    provider_id: str
    published_at: datetime
    content_type: str
    language: str
    fields: tuple[DocumentField, ...]
    originator: str | None = None
    fact_ref: str | None = None
    canonical_url: HttpUrl | None = None


@dataclass(frozen=True)
class Page:
    entries: tuple[Publication, ...] = ()
    next_page: str | None = None
    cursor: str | None = None


class Adapter(Protocol):
    def fetch(self, section: Section, window: Window, cursor: str | None, page: str | None) -> Page: ...


def _sample(id, day, content_type, text, language="es", fact_ref=None):
    return Publication(
        id, DEMO_CUTOFF.replace(day=day, hour=9), content_type, language,
        (DocumentField(name="title", kind="fixture_text", citable=True, value=text),),
        originator="Equipo de demo", fact_ref=fact_ref,
    )


SAMPLES = {
    ("investing", "noticias"): (
        _sample("D01", 26, "news", "Microsoft presenta novedades de Azure", fact_ref="demo:azure"),
        _sample("D02", 25, "news", "Microsoft presenta novedades de Azure", fact_ref="demo:azure"),
    ),
    ("a16z", "news-content"): (
        _sample("D03", 24, "editorial", "NVIDIA presents a new accelerator", "en"),
    ),
    ("sequoia", "perspective"): (
        _sample("D04", 23, "perspective", "Centros de datos y diseño de redes"),
    ),
    ("citadel", "market-insights"): (
        _sample("D05", 23, "insight", "A spy appears in a fictional story", "en"),
        _sample("D06", 22, "insight", "Panorama del sector: Microsoft, NVIDIA y otros valores"),
    ),
}


class SampleAdapter:
    def fetch(self, section: Section, window: Window, cursor: str | None, page: str | None) -> Page:
        return Page(entries=SAMPLES.get(section.key, ()), cursor="demo-1")
