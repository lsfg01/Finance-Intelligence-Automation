from datetime import date, timedelta
from hashlib import sha256
import json
from typing import Annotated, Literal

from pydantic import AwareDatetime, Field, HttpUrl, model_validator

from app.portfolio.models import AssetType, DomainModel, ExactDecimal, NonEmpty


Positive = Annotated[int, Field(ge=1)]
Count = Annotated[int, Field(ge=0)]
Language = Literal["es", "en"]
ChannelMode = Literal["sample", "live", "link"]
Status = Literal["ok", "empty", "partial", "failed", "disabled", "link"]
FieldKind = Literal["fixture_text", "original_text", "source_metadata"]


class Window(DomainModel):
    start: AwareDatetime
    end: AwareDatetime

    @model_validator(mode="after")
    def validate_interval(self):
        if self.start >= self.end or any(
            dt.utcoffset() != timedelta(0) for dt in (self.start, self.end)
        ):
            raise ValueError("La ventana requiere dos cortes UTC en orden")
        return self


class Channel(DomainModel):
    source_id: NonEmpty
    section: NonEmpty
    enabled: bool = True
    priority: Count = 0
    content_types: tuple[NonEmpty, ...] = ()
    manual_url: HttpUrl | None = None

    @property
    def key(self):
        return self.source_id, self.section


class SourceConfig(DomainModel):
    version: Positive
    channels: tuple[Channel, ...]
    themes: tuple[NonEmpty, ...] = ()
    languages: tuple[Language, ...] = ("es", "en")
    top_k: Positive = 5
    initial_days: Positive = 7

    @model_validator(mode="after")
    def unique_preferences(self):
        if len({channel.key for channel in self.channels}) != len(self.channels):
            raise ValueError("Canales duplicados")
        if len(set(self.themes)) != len(self.themes) or len(set(self.languages)) != len(self.languages):
            raise ValueError("Temas o idiomas duplicados")
        return self


class Coverage(DomainModel):
    source_id: NonEmpty
    section: NonEmpty
    partition: NonEmpty | None = None
    mode: ChannelMode
    status: Status
    interval: Window | None = None
    received: Count = 0
    admitted: Count = 0
    late: Count = 0
    error: str | None = None
    gaps: tuple[str, ...] = ()


class DocumentField(DomainModel):
    name: NonEmpty
    value: NonEmpty
    kind: FieldKind
    citable: bool


class DocumentVersion(DomainModel):
    document_id: NonEmpty
    version_id: NonEmpty
    source_id: NonEmpty
    section: NonEmpty
    publisher: NonEmpty
    originator: NonEmpty | None = None
    canonical_url: HttpUrl | None = None
    local_ref: NonEmpty | None = None
    content_type: NonEmpty
    origin: Literal["sample", "external"]
    language: Language
    published_at: AwareDatetime
    captured_at: AwareDatetime
    event_on: date | None = None
    fact_ref: NonEmpty | None = None
    field_hash: Annotated[str, Field(pattern=r"^[0-9a-f]{64}$")]
    fields: tuple[DocumentField, ...]

    @property
    def partition(self) -> str | None:
        if self.origin == "external" and (self.source_id, self.section) == ("sec", "edgar"):
            return next((item.value for item in self.fields if item.name == "cik"), None)
        return None

    @staticmethod
    def hash_fields(fields: tuple[DocumentField, ...]) -> str:
        data = [item.model_dump(mode="json") for item in sorted(fields, key=lambda item: item.name)]
        return sha256(json.dumps(data, ensure_ascii=False, sort_keys=True).encode("utf-8")).hexdigest()

    @model_validator(mode="after")
    def validate_document(self):
        if not self.fields or len({item.name for item in self.fields}) != len(self.fields):
            raise ValueError("Campos documentales ausentes o duplicados")
        if self.field_hash != self.hash_fields(self.fields):
            raise ValueError("El hash documental no coincide")
        if self.published_at > self.captured_at:
            raise ValueError("La captura precede a la publicación")
        if self.origin == "sample" and not self.local_ref:
            raise ValueError("La muestra necesita referencia local")
        if self.origin == "external" and not self.canonical_url:
            raise ValueError("El documento externo necesita URL canónica")
        if any((item.kind == "fixture_text") != (self.origin == "sample") for item in self.fields):
            raise ValueError("La clase de evidencia no corresponde al origen")
        return self


class Locator(DomainModel):
    kind: FieldKind
    field: NonEmpty
    excerpt: NonEmpty
    start: Count | None = None
    end: Positive | None = None

    def validate_against(self, document: DocumentVersion) -> None:
        field = next((item for item in document.fields if item.name == self.field), None)
        if field is None or not field.citable or field.kind != self.kind:
            raise ValueError("Campo sin permiso de cita")
        if self.kind == "source_metadata":
            valid = self.start is None and self.end is None and field.value == self.excerpt
        else:
            valid = (
                self.start is not None and self.end is not None
                and self.start < self.end <= len(field.value)
                and field.value[self.start:self.end] == self.excerpt
            )
        if not valid:
            raise ValueError("La cita no coincide con el campo congelado")


class PositionIdentity(DomainModel):
    position_id: NonEmpty
    instrument_id: NonEmpty
    issuer_id: NonEmpty | None = None
    asset_type: AssetType | None = None


class CompositionMembership(DomainModel):
    composition_id: NonEmpty
    instrument_id: NonEmpty
    issuer_id: NonEmpty
    as_of: date
    retrieved_at: AwareDatetime
    source: NonEmpty
    weight: Annotated[ExactDecimal, Field(ge=0, le=1)] | None = None


class PortfolioScope(DomainModel):
    portfolio_id: NonEmpty
    portfolio_version: Positive
    valuation_id: NonEmpty
    valuation_as_of: date
    valuation_calculated_at: AwareDatetime
    positions: tuple[PositionIdentity, ...]
    components: tuple[CompositionMembership, ...] = ()

    @model_validator(mode="after")
    def validate_components(self):
        if len({item.position_id for item in self.positions}) != len(self.positions):
            raise ValueError("Posiciones duplicadas")
        funds = {item.instrument_id for item in self.positions
                 if item.asset_type in {AssetType.ETF, AssetType.MUTUAL_FUND}}
        for item in self.components:
            if (item.instrument_id not in funds or item.as_of > self.valuation_as_of
                    or item.retrieved_at > self.valuation_calculated_at):
                raise ValueError("Componente ajeno o posterior a la valoración")
        if len({(item.composition_id, item.instrument_id, item.issuer_id) for item in self.components}) != len(self.components):
            raise ValueError("Componente duplicado")
        return self


class Relation(DomainModel):
    document_version_id: NonEmpty
    relation: Literal["direct", "composition", "theme"]
    position_id: NonEmpty | None = None
    instrument_id: NonEmpty | None = None
    issuer_id: NonEmpty | None = None
    theme: NonEmpty | None = None
    composition_id: NonEmpty | None = None
    role: Literal["subject", "participant", "topic"]
    reason_code: NonEmpty
    evidence: Locator


class OrderKey(DomainModel):
    relation_class: Count
    evidence_strength: Count
    source_priority: Count
    published_at: AwareDatetime
    stable_id: NonEmpty


class SelectionCard(DomainModel):
    group_id: NonEmpty
    rank: Positive
    representative: NonEmpty
    document_versions: tuple[NonEmpty, ...]
    relations: tuple[Relation, ...]
    order_key: OrderKey
    reason: NonEmpty
    grouping_rule: NonEmpty | None = None


class EvidenceBundleV1(DomainModel):
    schema_version: Literal["1"]
    selection_id: NonEmpty
    portfolio: PortfolioScope
    configuration: SourceConfig
    window: Window
    top_k: Positive
    requested_at: AwareDatetime
    sealed_at: AwareDatetime
    rules_version: NonEmpty
    aliases_version: NonEmpty
    policy_version: NonEmpty
    coverage: tuple[Coverage, ...]
    documents: tuple[DocumentVersion, ...]
    cards: tuple[SelectionCard, ...]

    @model_validator(mode="after")
    def validate_manifest(self):
        if not self.window.end <= self.requested_at <= self.sealed_at:
            raise ValueError("Cortes del paquete fuera de orden")
        if self.portfolio.valuation_calculated_at > self.requested_at:
            raise ValueError("Valoración posterior a la petición")
        if len(self.cards) > self.top_k or [card.rank for card in self.cards] != list(range(1, len(self.cards) + 1)):
            raise ValueError("Puestos inválidos")
        if len({card.group_id for card in self.cards}) != len(self.cards):
            raise ValueError("Grupos duplicados")
        channels = {channel.key: channel for channel in self.configuration.channels}
        admitted = {
            (item.source_id, item.section, item.mode, item.partition) for item in self.coverage
            if item.status in {"ok", "partial"} and item.mode in {"sample", "live"}
        }
        if {(item.source_id, item.section) for item in self.coverage} != channels.keys():
            raise ValueError("Cobertura incompleta o ajena a la configuración")
        if len({(item.source_id, item.section, item.partition) for item in self.coverage}) != len(self.coverage):
            raise ValueError("Intentos de cobertura duplicados")
        for item in self.coverage:
            channel = channels[item.source_id, item.section]
            if (channel.enabled == (item.status == "disabled")
                    or (channel.manual_url is not None) != (item.mode == "link")
                    or (item.status == "link") != (channel.enabled and item.mode == "link")):
                raise ValueError("Cobertura incompatible con el modo del canal")
        by_id = {item.version_id: item for item in self.documents}
        if len(by_id) != len(self.documents) or len({d.document_id for d in self.documents}) != len(self.documents):
            raise ValueError("Hay varias versiones del mismo documento")
        for document in self.documents:
            key = document.source_id, document.section
            channel = channels.get(key)
            mode = "sample" if document.origin == "sample" else "live"
            if (not channel or not channel.enabled or (*key, mode, document.partition) not in admitted
                    or document.language not in self.configuration.languages
                    or (channel.content_types and document.content_type not in channel.content_types)):
                raise ValueError("Documento fuera de configuración o cobertura")
            if not self.window.start < document.published_at <= self.window.end or document.captured_at > self.sealed_at:
                raise ValueError("Documento posterior al corte o fuera de la ventana")
        positions = {item.position_id: item for item in self.portfolio.positions}
        used = set()
        for card in self.cards:
            members = set(card.document_versions)
            if (card.representative not in members or not members <= by_id.keys()
                    or used & members or len(members) != len(card.document_versions) or not card.relations):
                raise ValueError("Referencias de tarjeta inválidas")
            representative = by_id[card.representative]
            if (card.order_key.published_at != representative.published_at
                    or card.order_key.stable_id != representative.version_id):
                raise ValueError("La clave de orden no corresponde al representante")
            used.update(members)
            for relation in card.relations:
                if relation.document_version_id not in members:
                    raise ValueError("La cita pertenece a otro grupo")
                relation.evidence.validate_against(by_id[relation.document_version_id])
                self._validate_relation(relation, positions)
        if used != by_id.keys():
            raise ValueError("El paquete incluye documentos fuera del top")
        return self

    def _validate_relation(self, relation: Relation, positions: dict[str, PositionIdentity]):
        if relation.relation == "theme":
            if (relation.theme not in self.configuration.themes or relation.role != "topic"
                    or any((relation.position_id, relation.instrument_id, relation.issuer_id, relation.composition_id))):
                raise ValueError("Tema ajeno a preferencias o ruta temática inválida")
            return
        position = positions.get(relation.position_id)
        if not position or position.instrument_id != relation.instrument_id or relation.theme or relation.role == "topic":
            raise ValueError("Relación ajena a las posiciones del snapshot")
        if relation.relation == "direct":
            if position.issuer_id != relation.issuer_id or relation.composition_id:
                raise ValueError("Identidad directa incompatible con la posición")
        elif not any(
            item.composition_id == relation.composition_id and item.instrument_id == relation.instrument_id
            and item.issuer_id == relation.issuer_id for item in self.portfolio.components
        ):
            raise ValueError("Ruta indirecta sin componente acreditado")
