"""jd_repo — DB access for rrf_jd_versions (no business rules)."""
from __future__ import annotations

import uuid

from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.session import lock_sequence
from app.models.jd_version import RrfJdVersion


async def next_version_no(db: AsyncSession, rrf_id: uuid.UUID) -> int:
    """1-based, monotonic per RRF (matches UNIQUE (rrf_id, version_no))."""
    await lock_sequence(db, f"jd:{rrf_id}")
    current = (
        await db.execute(
            select(func.coalesce(func.max(RrfJdVersion.version_no), 0)).where(
                RrfJdVersion.rrf_id == rrf_id
            )
        )
    ).scalar_one()
    return int(current) + 1


async def list_for_rrf(db: AsyncSession, rrf_id: uuid.UUID) -> list[RrfJdVersion]:
    rows = (
        await db.execute(
            select(RrfJdVersion)
            .where(RrfJdVersion.rrf_id == rrf_id)
            .order_by(RrfJdVersion.version_no.desc())
        )
    ).scalars().all()
    return list(rows)


async def set_public(db: AsyncSession, rrf_id: uuid.UUID, jd_id: uuid.UUID | None) -> None:
    """Make jd_id the only public version of the RRF, or none when jd_id is None."""
    await lock_sequence(db, f"jd:{rrf_id}")
    await db.execute(
        update(RrfJdVersion)
        .where(RrfJdVersion.rrf_id == rrf_id, RrfJdVersion.is_public)
        .values(is_public=False)
    )
    if jd_id is not None:
        await db.execute(
            update(RrfJdVersion)
            .where(RrfJdVersion.rrf_id == rrf_id, RrfJdVersion.jd_id == jd_id)
            .values(is_public=True)
        )


async def get_public_markdown(db: AsyncSession, rrf_id: uuid.UUID) -> str | None:
    return (
        await db.execute(
            select(RrfJdVersion.jd_markdown).where(
                RrfJdVersion.rrf_id == rrf_id, RrfJdVersion.is_public
            )
        )
    ).scalar_one_or_none()
