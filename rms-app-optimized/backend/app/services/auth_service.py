"""auth_service — credential verification, token issue, login auditing (INV-02)."""
from __future__ import annotations

import uuid

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.errors import AuthError, EmailNotConfiguredError, RateLimitError, ValidationError
from app.core.security import (
    check_password, create_access_token, create_reset_token, hash_password, reset_token_subject,
    reset_token_valid, validate_new_password,
)
from app.models.user import User
from app.repositories import user_repo
from app.services import audit_service, avatar_service, email_service


_ENTITY_ID_MAX = 64  # audit_logs.entity_id width


async def _recent_failures(db: AsyncSession, email_key: str) -> int:
    """Failed sign-ins for this email inside the lock window (uses idx_audit_entity). Resetting the
    password by email proves ownership, so it clears earlier failures."""
    return (await db.execute(
        text(
            "SELECT count(*) FROM audit_logs WHERE entity_type = 'USER' AND entity_id = :k "
            "AND action = 'LOGIN_FAILED' AND created_at > greatest(now() - make_interval(mins => :m), "
            "(SELECT max(created_at) FROM audit_logs WHERE entity_type = 'USER' AND entity_id = :k "
            "AND action = 'PASSWORD_RESET_BY_EMAIL'))"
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

    token, expires_in = create_access_token(user.user_id, user.role_code, user.password_hash)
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


async def change_password(db: AsyncSession, user: User, current: str, new: str) -> dict:
    """Signs out every other session. Returns a new token so that this one can carry on."""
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
    token, expires_in = create_access_token(user.user_id, user.role_code, user.password_hash)
    return {"access_token": token, "token_type": "bearer", "expires_in": expires_in}


async def request_password_reset(db: AsyncSession, email: str) -> None:
    """Email a reset link if the address has an active account. The caller always gets the same
    answer, so this does not reveal who has an account."""
    if not settings.email_enabled and not settings.is_local:
        raise EmailNotConfiguredError(
            "Password reset by email is not available yet. Please contact your administrator or recruiter."
        )
    email = email.strip()
    email_key = email.lower()[:_ENTITY_ID_MAX]
    recent = (await db.execute(
        text(
            "SELECT count(*) FROM audit_logs WHERE entity_type = 'USER' AND entity_id = :k "
            "AND action = 'PASSWORD_RESET_REQUESTED' AND created_at > now() - make_interval(mins => :m)"
        ),
        {"k": email_key, "m": settings.LOGIN_LOCK_MINUTES},
    )).scalar_one()
    if recent >= settings.PASSWORD_RESET_MAX_REQUESTS:
        return  # stops someone flooding an inbox; the earlier links still work

    user = await user_repo.get_by_email(db, email)
    await audit_service.record(
        db, entity_type="USER", entity_id=email_key, action="PASSWORD_RESET_REQUESTED",
        performed_by=user.user_id if user else None,
    )
    await db.commit()
    if user is None or not user.is_active:
        return

    page = "/careers/reset-password" if user.role_code == "CANDIDATE" else "/reset-password"
    token = create_reset_token(user.user_id, user.email, user.password_hash)
    email_service.send_soon(email_service.Email(
        to=user.email, greeting_name=user.full_name,
        subject=f"Reset your {settings.PRODUCT_NAME} password",
        intro="We received a request to reset your password. Use the link below to choose a new one.",
        # After "#", so the token never reaches web server logs.
        button=("Choose a new password", f"{settings.app_url}{page}#token={token}"),
        outro=f"The link works once, for {settings.PASSWORD_RESET_MINUTES} minutes. "
              "If you did not ask for this, ignore this email and your password stays the same.",
        entity_type="USER", entity_id=str(user.user_id),
    ))


async def reset_password_with_token(db: AsyncSession, token: str, new: str) -> dict:
    """Set a new password from an emailed link. Every existing session is signed out."""
    invalid = ValidationError(
        "This reset link has expired or was already used. Please request a new one.", code="RMS-E-4002"
    )
    try:
        user_id = uuid.UUID(str(reset_token_subject(token)))
    except ValueError:
        raise invalid from None
    user = await user_repo.lock_by_id(db, user_id)
    if user is None or not user.is_active or not reset_token_valid(token, user.email, user.password_hash):
        raise invalid
    validate_new_password(new)
    user.password_hash = await hash_password(new)
    await audit_service.record(
        db, entity_type="USER", entity_id=user.email.lower()[:_ENTITY_ID_MAX],
        action="PASSWORD_RESET_BY_EMAIL", performed_by=user.user_id,
    )
    await db.commit()
    return {"changed": True}


async def _user_public(user: User) -> dict:
    return {
        "user_id": str(user.user_id),
        "full_name": user.full_name,
        "email": user.email,
        "role": user.role_code,
        "designation": user.designation,
        **await avatar_service.urls(user.photo_icon_key, user.photo_object_key),
    }
