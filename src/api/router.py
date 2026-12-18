"""모든 endpoint를 /api로 묶는다."""

from typing import Literal

from fastapi import APIRouter
from pydantic import BaseModel

from src.api.endpoints import auth, chat, documents

router = APIRouter(prefix="/api")
router.include_router(auth.router)
router.include_router(chat.router)
router.include_router(documents.router)


class Health(BaseModel):
    status: Literal["ok"] = "ok"


@router.get("/health")
async def health() -> Health:
    return Health()
