"""Lector de intercambio para la demo determinista de evidencia."""

from app.news.contracts import EvidenceBundleV1


def read_evidence(payload: str | bytes) -> dict:
    bundle = EvidenceBundleV1.model_validate_json(payload)
    documents = {document.version_id: document for document in bundle.documents}
    return {
        "selection_id": bundle.selection_id,
        "coverage": [item.model_dump(mode="json") for item in bundle.coverage],
        "cards": [
            {
                **card.model_dump(mode="json"),
                "documents": [documents[version].model_dump(mode="json") for version in card.document_versions],
            }
            for card in bundle.cards
        ],
    }
