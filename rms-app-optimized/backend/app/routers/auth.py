"""/auth router — login, password change and reset, current user."""
from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.deps import get_current_user, get_db
from app.models.user import User
from app.schemas.auth import (
    ChangePasswordRequest, ForgotPasswordRequest, LoginRequest, LoginResponse, MeResponse,
    ResetPasswordRequest,
)
from app.services import auth_service, avatar_service

router = APIRouter(prefix="/auth", tags=["auth"])


@router.post("/login", response_model=LoginResponse)
async def login(payload: LoginRequest, db: AsyncSession = Depends(get_db)) -> dict:
    data = await auth_service.login(db, payload.email, payload.password)
    return {"success": True, "data": data}


@router.post("/change-password")
async def change_password(
    payload: ChangePasswordRequest,
    db: AsyncSession = Depends(get_db),
    current: User = Depends(get_current_user),
) -> dict:
    data = await auth_service.change_password(db, current, payload.current_password, payload.new_password)
    return {"success": True, "data": data}


@router.post("/forgot-password")
async def forgot_password(payload: ForgotPasswordRequest, db: AsyncSession = Depends(get_db)) -> dict:
    """Public. Answers the same whether or not the email has an account."""
    await auth_service.request_password_reset(db, payload.email)
    return {"success": True, "data": {"requested": True}}


@router.post("/reset-password")
async def reset_password(payload: ResetPasswordRequest, db: AsyncSession = Depends(get_db)) -> dict:
    """Public. The token from the emailed link proves who is asking."""
    data = await auth_service.reset_password_with_token(db, payload.token, payload.new_password)
    return {"success": True, "data": data}


@router.get("/me", response_model=MeResponse)
async def me(current: User = Depends(get_current_user)) -> dict:
    return {
        "success": True,
        "data": {
            "user_id": str(current.user_id),
            "full_name": current.full_name,
            "email": current.email,
            "role": current.role_code,
            "designation": current.designation,
            **await avatar_service.urls(current.photo_icon_key, current.photo_object_key),
        },
    }
