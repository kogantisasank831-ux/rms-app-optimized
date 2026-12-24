"""candidate_repo — DB access for Candidate (no business rules)."""
from __future__ import annotations

import uuid

from sqlalchemy import func, literal_column, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import defer

from app.models.application import Application
from app.models.candidate import Candidate
from app.models.rrf import RRF


async def get_by_id(db: AsyncSession, candidate_id: uuid.UUID) -> Candidate | None:
    return (
        await db.execute(select(Candidate).where(Candidate.candidate_id == candidate_id))
    ).scalar_one_or_none()


async def get_by_email(db: AsyncSession, email: str) -> Candidate | None:
    return (
        await db.execute(select(Candidate).where(func.lower(Candidate.email) == func.lower(email)))
    ).scalar_one_or_none()


async def get_by_phone(db: AsyncSession, phone_digits: str) -> Candidate | None:
    """Match on digits only, so formatting differences (+91, spaces) don't defeat the check."""
    stmt = select(Candidate).where(
        # Literals, not bind parameters, so this matches the idx_candidates_phone_digits expression.
        func.regexp_replace(Candidate.phone, literal_column(r"'\D'"), literal_column("''"), literal_column("'g'"))
        == phone_digits
    )
    return (await db.execute(stmt)).scalars().first()


async def set_photo(db: AsyncSession, candidate: Candidate, icon_key: str, profile_key: str) -> Candidate:
    candidate.photo_icon_key = icon_key
    candidate.photo_object_key = profile_key
    await db.flush()
    return candidate


def _visible_to_hm(hm_user_id: uuid.UUID):
    """HM sees only candidates that applied to one of their RRFs."""
    return Candidate.candidate_id.in_(
        select(Application.candidate_id)
        .join(RRF, RRF.rrf_id == Application.rrf_id)
        .where(RRF.created_by == hm_user_id)
    )


async def is_visible_to_hm(db: AsyncSession, candidate_id: uuid.UUID, hm_user_id: uuid.UUID) -> bool:
    stmt = select(Candidate.candidate_id).where(
        Candidate.candidate_id == candidate_id, _visible_to_hm(hm_user_id)
    )
    return (await db.execute(stmt)).first() is not None


async def list_scoped(
    db: AsyncSession, *, hm_user_id: uuid.UUID | None, limit: int, offset: int, q: str | None = None,
) -> tuple[list[Candidate], int]:
    conditions = []
    if hm_user_id is not None:
        conditions.append(_visible_to_hm(hm_user_id))
    if q and q.strip():
        term = q.strip()
        conditions.append(or_(*(
            col.icontains(term, autoescape=True)
            for col in (Candidate.full_name, Candidate.email, Candidate.current_company)
        )))

    total = (
        await db.execute(select(func.count()).select_from(Candidate).where(*conditions))
    ).scalar_one()
    rows = (
        await db.execute(
            select(Candidate)
            .where(*conditions)
            # CV text can be 200 KB per person and is never shown in the list.
            .options(defer(Candidate.cv_text), defer(Candidate.parsed_cv))
            .order_by(Candidate.created_at.desc(), Candidate.candidate_id)
            .limit(limit).offset(offset)
        )
    ).scalars().all()
    return list(rows), total
