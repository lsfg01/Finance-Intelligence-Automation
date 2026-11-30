from typing import Annotated

from fastapi import APIRouter, Header, HTTPException, Response

from .contracts import SourceConfig
from .jobs import NewsJobs, SelectionConflict, SelectionRequest
from .sources import SECTIONS
from .store import ConfigConflict, NewsStore


def source_router(store: NewsStore) -> APIRouter:
    router = APIRouter(prefix="/api/sources")

    @router.get("")
    def catalog():
        return {"sections": SECTIONS, "mode": "sample", "manual_links": True}

    @router.get("/config", response_model=SourceConfig)
    def config():
        return store.config()

    @router.put("/config", response_model=SourceConfig)
    def save(payload: SourceConfig):
        try:
            return store.save_config(payload)
        except ConfigConflict as error:
            raise HTTPException(409, str(error)) from None
        except ValueError as error:
            raise HTTPException(422, str(error)) from None

    return router


def selection_router(jobs: NewsJobs) -> APIRouter:
    router = APIRouter(prefix="/api/news/selections")

    @router.post("", status_code=202)
    def submit(
        payload: SelectionRequest, response: Response,
        idempotency_key: Annotated[str | None, Header(min_length=1, max_length=128)] = None,
    ):
        try:
            result = jobs.submit(payload, idempotency_key)
        except SelectionConflict as error:
            raise HTTPException(409, str(error)) from None
        response.headers["Location"] = f"/api/news/selections/{result['id']}"
        return result

    @router.get("/{selection_id}")
    def get(selection_id: str):
        result = jobs.get(selection_id)
        if result is None:
            raise HTTPException(404, "Selección no encontrada")
        return result

    @router.get("/{selection_id}/audit")
    def audit(selection_id: str):
        try:
            result = jobs.audit(selection_id)
        except SelectionConflict as error:
            raise HTTPException(409, str(error)) from None
        if result is None:
            raise HTTPException(404, "Selección no encontrada")
        return result

    return router
