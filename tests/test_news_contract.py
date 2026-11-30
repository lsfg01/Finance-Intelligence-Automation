import json
from pathlib import Path

import pytest
from pydantic import ValidationError

from app.intelligence.evidence_test_consumer import read_evidence
from app.news.contracts import DocumentField, DocumentVersion, EvidenceBundleV1
from app.portfolio.fixtures import DEMO_INSTRUMENTS


EXAMPLES = Path(__file__).resolve().parents[1] / "docs" / "ejemplos"


def example(name="demo"):
    return (EXAMPLES / f"evidence_bundle_v1_{name}.json").read_text(encoding="utf-8")


def test_published_schema_and_portable_examples():
    assert json.loads((EXAMPLES / "evidence_bundle_v1.schema.json").read_text(encoding="utf-8")) == (
        EvidenceBundleV1.model_json_schema()
    )
    for name in ("demo", "empty", "f4a_s1"):
        raw = example(name)
        bundle = EvidenceBundleV1.model_validate_json(raw)
        assert json.loads(bundle.model_dump_json()) == json.loads(raw)
        assert read_evidence(raw)["selection_id"] == bundle.selection_id
    card, = read_evidence(example())["cards"]
    assert card["rank"] == 1
    assert card["documents"][0]["version_id"] == card["representative"]
    issuers = {item.instrument_id: item.issuer_id for item in DEMO_INSTRUMENTS}
    assert {item["issuer_id"] for item in card["relations"]} == {"MICROSOFT", "NVIDIA"}
    assert all(item["issuer_id"] == issuers[item["instrument_id"]] for item in card["relations"])
    assert read_evidence(example("empty"))["cards"] == []


@pytest.mark.parametrize(
    ("path", "replacement", "error"),
    [
        (("schema_version",), "2", "literal_error"),
        (("cards", 0, "document_versions", 0), "orphan-version", "Referencias de tarjeta"),
        (("cards", 0, "relations", 0, "evidence", "excerpt"), "Microsoft alterada", "cita no coincide"),
        (("cards", 0, "relations", 0, "position_id"), "P-NVDA", "posiciones del snapshot"),
        (("cards", 0, "relations", 0, "issuer_id"), "NVIDIA", "Identidad directa"),
        (("documents", 0, "published_at"), "2026-11-27T10:01:00Z", "fuera de la ventana"),
        (("documents", 0, "published_at"), "2026-11-20T10:00:00Z", "fuera de la ventana"),
        (("documents", 0, "captured_at"), "2026-11-27T10:05:01Z", "fuera de la ventana"),
    ],
)
def test_invalid_exchange(path, replacement, error):
    data = json.loads(example())
    node = data
    for key in path[:-1]:
        node = node[key]
    node[path[-1]] = replacement
    with pytest.raises(ValidationError, match=error):
        read_evidence(json.dumps(data))


def test_cross_field_validation_is_stricter_than_schema():
    data = json.loads(example())
    changed = "P-ajena"
    position_schema = EvidenceBundleV1.model_json_schema()["$defs"]["Relation"]["properties"]["position_id"]
    string_schema = next(item for item in position_schema["anyOf"] if item["type"] == "string")
    assert len(changed) >= string_schema["minLength"]
    # JSON Schema acepta la forma del ID. El lector comprueba que aparezca en el snapshot.
    data["cards"][0]["relations"][0]["position_id"] = changed
    with pytest.raises(ValidationError, match="posiciones del snapshot"):
        EvidenceBundleV1.model_validate(data)


def test_citation_requires_permission_even_with_valid_hash():
    data = json.loads(example())
    document = data["documents"][0]
    document["fields"][0]["citable"] = False
    fields = tuple(DocumentField.model_validate(item) for item in document["fields"])
    document["field_hash"] = DocumentVersion.hash_fields(fields)
    with pytest.raises(ValidationError, match="Campo sin permiso"):
        EvidenceBundleV1.model_validate(data)
