"""offer_repo — DB access for Offer (no business rules)."""
from __future__ import annotations

import uuid

from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.session import lock_sequence
from app.models.application import Application
from app.models.offer import Offer
from app.models.rrf import RRF


async def next_offer_code(db: AsyncSession, year: int) -> str:
    await lock_sequence(db, "offer_code")
    row = await db.execute(
        text(
            "SELECT COALESCE(MAX(CAST(split_part(offer_code, '-', 3) AS int)), 0) "
            "FROM offers WHERE offer_code LIKE :p"
        ),
        {"p": f"OFR-{year}-%"},
    )
    return f"OFR-{year}-{int(row.scalar_one()) + 1:04d}"


async def get_by_id(db: AsyncSession, offer_id: uuid.UUID) -> Offer | None:
    return (
        await db.execute(select(Offer).where(Offer.offer_id == offer_id))
    ).scalar_one_or_none()


async def lock_by_id(db: AsyncSession, offer_id: uuid.UUID) -> Offer | None:
    """Load the current row and hold it until commit, so e.g. a candidate's accept and HR's
    withdraw cannot both win."""
    stmt = (
        select(Offer).where(Offer.offer_id == offer_id)
        .with_for_update().execution_options(populate_existing=True)
    )
    return (await db.execute(stmt)).scalar_one_or_none()


async def get_by_application(db: AsyncSession, application_id: uuid.UUID) -> Offer | None:
    return (
        await db.execute(select(Offer).where(Offer.application_id == application_id))
    ).scalar_one_or_none()


async def released_by(db: AsyncSession, offer_id: uuid.UUID) -> uuid.UUID | None:
    """Who shared the offer with the candidate."""
    return (
        await db.execute(
            text(
                "SELECT changed_by FROM offer_status_history "
                "WHERE offer_id = :o AND to_status = 'RELEASED' ORDER BY history_id DESC LIMIT 1"
            ),
            {"o": offer_id},
        )
    ).scalar_one_or_none()


async def list_scoped(db: AsyncSession, *, hm_user_id: uuid.UUID | None = None) -> list[Offer]:
    stmt = select(Offer)
    if hm_user_id is not None:
        stmt = (
            stmt.join(Application, Application.application_id == Offer.application_id)
            .join(RRF, RRF.rrf_id == Application.rrf_id)
            .where(RRF.created_by == hm_user_id)
        )
    return list((await db.execute(stmt)).scalars().all())

