"""auth_service — credential verification, token issue, login auditing (INV-02)."""
from __future__ import annotations

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.errors import AuthError, RateLimitError, ValidationError
from app.core.security import (
    check_password, create_access_token, hash_password, validate_new_password,
)
from app.models.user import User
from app.repositories import user_repo
from app.services import audit_service, avatar_service


_ENTITY_ID_MAX = 64  # audit_logs.entity_id width


async def _recent_failures(db: AsyncSession, email_key: str) -> int:
    """Failed sign-ins for this email inside the lock window (uses idx_audit_entity)."""
    return (await db.execute(
        text(
            "SELECT count(*) FROM audit_logs WHERE entity_type = 'USER' AND entity_id = :k "
            "AND action = 'LOGIN_FAILED' AND created_at > now() - make_interval(mins => :m)"
        ),
        {"k": email_key, "m": settings.LOGIN_LOCK_MINUTES},
    )).scalar_one()


async def login(db: AsyncSession, email: str, password: str) -> dict:
    """Authenticate and return the login payload. Audits success and failure."""
    email = email.strip()
    email_key = email.lower()[:_ENTITY_ID_MAX]
    if await _recent_failures(db, email_key) >= settings.LOGIN_MAX_FAILURES:
        raise RateLimitError(
            f"Too many failed sign-ins. Try again in {settings.LOGIN_LOCK_MINUTES} minutes."
        )

    user = await user_repo.get_by_email(db, email)
    password_ok = await check_password(password, user.password_hash if user else None)
    if user is None or not user.is_active or not password_ok:
        await audit_service.record(
            db,
            entity_type="USER",
            entity_id=email_key,
            action="LOGIN_FAILED",
            performed_by=user.user_id if user else None,
            after_state={"email": email, "reason": "invalid_credentials"},
        )
        await db.commit()
        raise AuthError("Invalid email or password", code="RMS-E-4011")

    token, expires_in = create_access_token(user.user_id, user.role_code)
    await audit_service.record(
        db,
        entity_type="USER",
        entity_id=str(user.user_id),
        action="LOGIN",
        performed_by=user.user_id,
        after_state={"email": user.email, "role": user.role_code},
    )
    await db.commit()

    return {
        "access_token": token,
        "token_type": "bearer",
        "expires_in": expires_in,
        "user": await _user_public(user),
    }


async def change_password(db: AsyncSession, user: User, current: str, new: str) -> None:
    if not await check_password(current, user.password_hash):
        raise ValidationError("Your current password is not correct", code="RMS-E-4001")
    validate_new_password(new)
    if new == current:
        raise ValidationError("Choose a password you are not already using", code="RMS-E-4001")
    user.password_hash = await hash_password(new)
    await audit_service.record(
        db, entity_type="USER", entity_id=str(user.user_id), action="PASSWORD_CHANGE",
        performed_by=user.user_id,
    )
    await db.commit()


async def _user_public(user: User) -> dict:
    return {
        "user_id": str(user.user_id),
        "full_name": user.full_name,
        "email": user.email,
        "role": user.role_code,
        "designation": user.designation,
        **await avatar_service.urls(user.photo_icon_key, user.photo_object_key),
    }
