"""notification_repo — DB access for a user's own in-app notifications (no business rules)."""
from __future__ import annotations

import uuid

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession


async def list_for_user(db: AsyncSession, user_id: uuid.UUID, *, limit: int, offset: int) -> list[dict]:
    rows = await db.execute(
        text(
            "SELECT notification_id, title, body, link_path, is_read, created_at "
            "FROM notifications WHERE user_id = :u "
            "ORDER BY notification_id DESC LIMIT :l OFFSET :o"
        ),
        {"u": user_id, "l": limit, "o": offset},
    )
    return [dict(r) for r in rows.mappings()]


async def counts(db: AsyncSession, user_id: uuid.UUID) -> tuple[int, int]:
    """(total, unread)"""
    row = (
        await db.execute(
            text(
                "SELECT count(*), count(*) FILTER (WHERE NOT is_read) "
                "FROM notifications WHERE user_id = :u"
            ),
            {"u": user_id},
        )
    ).one()
    return row[0], row[1]


async def mark_read(db: AsyncSession, user_id: uuid.UUID, notification_id: int) -> bool:
    """False when the notification does not exist or belongs to someone else."""
    result = await db.execute(
        text("UPDATE notifications SET is_read = TRUE WHERE notification_id = :n AND user_id = :u"),
        {"n": notification_id, "u": user_id},
    )
    return result.rowcount > 0


async def mark_read_up_to(db: AsyncSession, user_id: uuid.UUID, notification_id: int) -> int:
    result = await db.execute(
        text(
            "UPDATE notifications SET is_read = TRUE "
            "WHERE user_id = :u AND NOT is_read AND notification_id <= :n"
        ),
        {"n": notification_id, "u": user_id},
    )
    return result.rowcount
