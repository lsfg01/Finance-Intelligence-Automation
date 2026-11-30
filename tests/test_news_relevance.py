import json
from datetime import timedelta
from pathlib import Path

from app.news.contracts import CompositionMembership, DocumentField, DocumentVersion, EvidenceBundleV1
from app.news.relevance import portfolio_scope, resolve
from app.portfolio.analysis_view import PortfolioAnalysisView


EXAMPLES = Path(__file__).resolve().parents[1] / "docs" / "ejemplos"


def document_with_title(title, *, citable=True):
    bundle = EvidenceBundleV1.model_validate_json((EXAMPLES / "evidence_bundle_v1_demo.json").read_bytes())
    original, = bundle.documents
    fields = (DocumentField(name="title", kind="fixture_text", value=title, citable=citable),)
    return original.model_copy(update={"fields": fields, "field_hash": DocumentVersion.hash_fields(fields)})


def csv_view():
    data = json.loads((EXAMPLES / "analisis_cartera_importada_demo.json").read_bytes())
    return PortfolioAnalysisView.model_validate(data["input"]["view"])


def test_context_ambiguity_and_permission():
    scope = portfolio_scope(csv_view())
    for title, reason in (
        ("A spy appears in a fictional story", "identidad_ambigua"),
        ("Panorama del sector: Microsoft, NVIDIA y otros valores", "mencion_incidental"),
        ("Centros de datos y diseño de redes", "sin_relacion_documental"),
        ("Microsoftiana anuncia una iniciativa", "sin_relacion_documental"),
    ):
        result = resolve(document_with_title(title), scope, ())
        assert result.relations == () and result.reason == reason
    denied = resolve(document_with_title("Microsoft anuncia una iniciativa", citable=False), scope, ())
    assert denied.relations == () and denied.reason == "sin_permiso"
    doc = document_with_title("CENTRÓS de datos y diseño de redes")
    link, = resolve(doc, scope, ("centros-de-datos",)).relations
    assert link.relation == "theme" and link.position_id is None
    assert link.evidence.excerpt == "CENTRÓS de datos"
    link.evidence.validate_against(doc)


def test_subject_participant_and_multiactive_document():
    scope = portfolio_scope(csv_view())
    doc = document_with_title("Microsoft y NVIDIA anuncian un proyecto")
    links = resolve(doc, scope, ()).relations
    assert [(item.issuer_id, item.role) for item in links] == [("MICROSOFT", "subject"), ("NVIDIA", "subject")]
    assert len({item.position_id for item in links}) == 2
    doc = document_with_title("Microsoft publica un informe en colaboración con NVIDIA")
    assert [item.role for item in resolve(doc, scope, ()).relations] == ["subject", "participant"]


def test_spy_has_no_implicit_components_and_cutoffs_apply():
    view = csv_view()
    document = document_with_title("NVIDIA anuncia una nueva iniciativa")
    actual = portfolio_scope(view)
    links = resolve(document, actual, ()).relations
    assert [(item.relation, item.instrument_id) for item in links] == [("direct", "A03")]
    membership = CompositionMembership.model_validate_json((EXAMPLES / "composicion_spy_simulada.json").read_bytes())
    with_composition = portfolio_scope(view, (membership,))
    relations = resolve(document, with_composition, ()).relations
    assert [(item.relation, item.instrument_id) for item in relations] == [("direct", "A03"), ("composition", "E04")]
    assert relations[1].composition_id == membership.composition_id
    unknown = portfolio_scope(view, (membership.model_copy(update={"weight": None}),))
    assert resolve(document, unknown, ()).relations == relations
    assert unknown.components[0].weight is None
    for update in ({"as_of": membership.as_of + timedelta(days=1)},
                   {"retrieved_at": membership.retrieved_at + timedelta(seconds=1)}):
        too_late = portfolio_scope(view, (membership.model_copy(update=update),))
        assert too_late.components == ()
        assert resolve(document, too_late, ()).relations == links
