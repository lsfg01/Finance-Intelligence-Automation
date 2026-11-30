from fastapi import APIRouter, HTTPException

from .contracts import SourceConfig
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
