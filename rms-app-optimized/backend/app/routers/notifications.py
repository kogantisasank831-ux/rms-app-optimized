"""/notifications router — the signed-in user's own in-app notifications."""
from __future__ import annotations

from fastapi import APIRouter, Depends, Path, Query
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.deps import get_current_user, get_db
from app.models.user import User
from app.services import notification_service

router = APIRouter(prefix="/notifications", tags=["notifications"])

_MAX_ID = 2**63 - 1  # BIGSERIAL


class ReadAllPayload(BaseModel):
    # The newest notification on screen, so one that arrives meanwhile is not marked read unseen.
    up_to: int = Field(ge=1, le=_MAX_ID)


@router.get("")
async def list_notifications(
    page: int = Query(default=1, ge=1, le=100_000),
    limit: int = Query(default=20, ge=1, le=100),
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
) -> dict:
    rows, meta = await notification_service.list_mine(db, user, page, limit)
    return {"success": True, "data": rows, "meta": meta}


@router.post("/read-all")
async def mark_all_read(
    body: ReadAllPayload,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
) -> dict:
    return {"success": True, "data": await notification_service.mark_all_read(db, user, body.up_to)}


@router.post("/{notification_id}/read")
async def mark_read(
    notification_id: int = Path(..., ge=1, le=_MAX_ID),
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
) -> dict:
    return {"success": True, "data": await notification_service.mark_read(db, user, notification_id)}
