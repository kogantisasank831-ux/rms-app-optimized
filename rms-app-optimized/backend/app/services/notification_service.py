"""notification_service — in-app notifications (LLD: persisted, no email/SMS gateway).

notify() does not commit; it shares the caller's transaction so notifications land atomically
with the state change that triggered them.
"""
from __future__ import annotations

import uuid

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import NotFoundError
from app.models.user import User
from app.repositories import notification_repo
from app.utils import pagination

_TITLE_MAX = 160  # notifications.title column
ROUND_LABEL = {"R1_TECH": "Round 1", "R2_TECH": "Round 2", "MANAGEMENT": "Management round"}


async def notify(
    db: AsyncSession,
    *,
    user_id: uuid.UUID | str | None,
    title: str,
    body: str | None = None,
    link_path: str | None = None,
) -> None:
    if user_id is None:
        return
    await db.execute(
        text(
            "INSERT INTO notifications (user_id, title, body, link_path) "
            "VALUES (:u, :t, :b, :l)"
        ),
        {"u": str(user_id), "t": title[:_TITLE_MAX], "b": body, "l": link_path},
    )


async def list_mine(db: AsyncSession, user: User, page: int, limit: int) -> tuple[list[dict], dict]:
    pg = pagination.resolve(page, limit)
    rows = await notification_repo.list_for_user(db, user.user_id, limit=pg.limit, offset=pg.offset)
    total, unread = await notification_repo.counts(db, user.user_id)
    return rows, {**pagination.meta(pg, total), "unread": unread}


async def mark_read(db: AsyncSession, user: User, notification_id: int) -> dict:
    if not await notification_repo.mark_read(db, user.user_id, notification_id):
        raise NotFoundError("Notification not found", code="RMS-E-4041")
    await db.commit()
    return {"notification_id": notification_id, "is_read": True}


async def mark_all_read(db: AsyncSession, user: User, up_to: int) -> dict:
    marked = await notification_repo.mark_read_up_to(db, user.user_id, up_to)
    await db.commit()
    return {"marked": marked}
