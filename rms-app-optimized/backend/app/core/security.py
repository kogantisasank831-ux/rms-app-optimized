"""Password hashing (bcrypt) + JWT create/verify (HS256, 8h, 60s clock-skew leeway)."""
from __future__ import annotations

import hashlib
import hmac
from datetime import datetime, timedelta, timezone

import bcrypt
from fastapi.concurrency import run_in_threadpool
from jose import ExpiredSignatureError, JWTError, jwt

from app.core.config import settings
from app.core.errors import AuthError, ValidationError

_ROUNDS = 12
_ALGO = "HS256"
_LEEWAY_SECONDS = 60  # clock-skew tolerance
_BCRYPT_MAX_BYTES = 72  # bcrypt rejects anything longer

# Checked when the email is unknown, so response time does not reveal which emails have accounts.
_UNUSED_HASH = "$2b$12$MCFlCL8Z/oWYnN787mx9kOxtIiXBnJSOb04SZ11w4g5e5MJtJf7h2"


def get_password_hash(password: str) -> str:
    return bcrypt.hashpw(password.encode("utf-8"), bcrypt.gensalt(rounds=_ROUNDS)).decode("utf-8")


def verify_password(password: str, password_hash: str) -> bool:
    try:
        return bcrypt.checkpw(password.encode("utf-8"), password_hash.encode("utf-8"))
    except ValueError:
        return False


async def hash_password(password: str) -> str:
    """bcrypt takes ~0.2s of CPU; keep it off the event loop so other requests are not stalled."""
    return await run_in_threadpool(get_password_hash, password)


async def check_password(password: str, password_hash: str | None) -> bool:
    """Off-loop verify. `password_hash=None` (unknown user) costs the same and returns False."""
    matches = await run_in_threadpool(verify_password, password, password_hash or _UNUSED_HASH)
    return matches and password_hash is not None


def validate_new_password(password: str, *, min_length: int = 8) -> None:
    if len(password) < min_length:
        raise ValidationError(f"Password must be at least {min_length} characters", code="RMS-E-4001")
    if len(password.encode("utf-8")) > _BCRYPT_MAX_BYTES:
        raise ValidationError(f"Password must be at most {_BCRYPT_MAX_BYTES} bytes", code="RMS-E-4001")


def password_stamp(password_hash: str) -> str:
    """Changes whenever the password does. Access tokens carry it, so a new password signs out
    every session opened with the old one."""
    return hmac.new(settings.JWT_SECRET.encode(), password_hash.encode(), hashlib.sha256).hexdigest()[:16]


def _reset_key(email: str, password_hash: str) -> str:
    return f"{settings.JWT_SECRET}:password-reset:{email.lower()}:{password_hash}"


def create_reset_token(user_id: str, email: str, password_hash: str) -> str:
    """Token for a password reset link. The current password hash is part of the signing key, so
    the link stops working once it has been used, without storing anything."""
    exp = datetime.now(timezone.utc) + timedelta(minutes=settings.PASSWORD_RESET_MINUTES)
    return jwt.encode({"sub": str(user_id), "exp": exp}, _reset_key(email, password_hash), algorithm=_ALGO)


def reset_token_subject(token: str) -> str | None:
    """Whose link this claims to be. NOT verified: check it with `reset_token_valid`."""
    try:
        return jwt.get_unverified_claims(token).get("sub")
    except JWTError:
        return None


def reset_token_valid(token: str, email: str, password_hash: str) -> bool:
    try:
        jwt.decode(token, _reset_key(email, password_hash), algorithms=[_ALGO])
    except JWTError:
        return False
    return True


def create_access_token(subject: str, role: str, password_hash: str) -> tuple[str, int]:
    """Return (jwt, expires_in_seconds). Claims: sub, role, pwd (see password_stamp), iat, exp."""
    expires_in = settings.JWT_EXPIRE_MINUTES * 60
    now = datetime.now(timezone.utc)
    payload = {
        "sub": str(subject),
        "role": role,
        "pwd": password_stamp(password_hash),
        "iat": now,
        "exp": now + timedelta(seconds=expires_in),
    }
    token = jwt.encode(payload, settings.JWT_SECRET, algorithm=_ALGO)
    return token, expires_in


def decode_token(token: str) -> dict:
    """Decode + verify a JWT. Raises AuthError (401) on expiry/invalid."""
    try:
        return jwt.decode(
            token,
            settings.JWT_SECRET,
            algorithms=[_ALGO],
            options={"leeway": _LEEWAY_SECONDS},
        )
    except ExpiredSignatureError as exc:
        raise AuthError("Token expired", code="RMS-E-4012") from exc
    except JWTError as exc:
        raise AuthError("Invalid authentication token", code="RMS-E-4013") from exc
