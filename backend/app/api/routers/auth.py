"""Authentication routes: register, login, logout, current user."""

from __future__ import annotations

from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user
from app.core.rate_limit import enforce_rate_limit
from app.core.security import create_access_token, hash_password, verify_password
from app.db.models import RevokedToken, User
from app.db.session import get_db
from app.schemas import AuthResponse, LoginRequest, RegisterRequest, UserResponse
from app.services.audit import log_audit

router = APIRouter(prefix="/api/auth", tags=["Authentication"])


def _to_user_response(user: User) -> UserResponse:
    return UserResponse(
        id=user.id,
        email=user.email,
        username=user.username,
        full_name=user.full_name,
        preferred_provider=user.preferred_provider,
        has_gemini_key=bool(user.encrypted_gemini_key),
        has_openai_key=bool(user.encrypted_openai_key),
        created_at=user.created_at,
    )


@router.post("/register", response_model=AuthResponse, status_code=status.HTTP_201_CREATED)
async def register(
    payload: RegisterRequest,
    request: Request,
    db: AsyncSession = Depends(get_db),
) -> AuthResponse:
    await enforce_rate_limit(request, limit_override=30)
    normalized_email = payload.email.strip().lower()
    normalized_username = payload.username.strip()

    existing = await db.scalar(
        select(User).where(
            or_(User.email == normalized_email, User.username == normalized_username)
        )
    )
    if existing is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="An account with that email or username already exists",
        )

    user = User(
        email=normalized_email,
        username=normalized_username,
        hashed_password=hash_password(payload.password),
        full_name=payload.full_name.strip(),
    )
    db.add(user)
    await db.flush()

    token, _, expires_at = create_access_token(user.id, {"username": user.username})
    await log_audit(
        db,
        action="user.register",
        user_id=user.id,
        resource_type="user",
        resource_id=user.id,
        ip_address=request.client.host if request.client else "",
    )
    await db.commit()
    await db.refresh(user)

    return AuthResponse(access_token=token, expires_at=expires_at, user=_to_user_response(user))


@router.post("/login", response_model=AuthResponse)
async def login(
    payload: LoginRequest,
    request: Request,
    db: AsyncSession = Depends(get_db),
) -> AuthResponse:
    await enforce_rate_limit(request, limit_override=40)
    identifier = payload.username_or_email.strip()
    user = await db.scalar(
        select(User).where(
            or_(User.email == identifier.lower(), User.username == identifier)
        )
    )
    if user is None or not verify_password(payload.password, user.hashed_password):
        await log_audit(
            db,
            action="user.login",
            status="failed",
            ip_address=request.client.host if request.client else "",
            details={"identifier": identifier},
        )
        await db.commit()
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid username/email or password",
        )

    if not user.is_active:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Account disabled")

    token, _, expires_at = create_access_token(user.id, {"username": user.username})
    await log_audit(
        db,
        action="user.login",
        user_id=user.id,
        resource_type="user",
        resource_id=user.id,
        ip_address=request.client.host if request.client else "",
    )
    await db.commit()

    return AuthResponse(access_token=token, expires_at=expires_at, user=_to_user_response(user))


@router.post("/logout")
async def logout(
    request: Request,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, str]:
    jti = getattr(request.state, "token_jti", "")
    exp_ts = getattr(request.state, "token_exp", None)
    expires_at = (
        datetime.fromtimestamp(exp_ts, tz=timezone.utc)
        if isinstance(exp_ts, (int, float))
        else datetime.now(timezone.utc)
    )
    if jti:
        existing = await db.scalar(select(RevokedToken).where(RevokedToken.jti == jti))
        if existing is None:
            db.add(RevokedToken(jti=jti, expires_at=expires_at))
    await log_audit(
        db,
        action="user.logout",
        user_id=current_user.id,
        resource_type="user",
        resource_id=current_user.id,
        ip_address=request.client.host if request.client else "",
    )
    await db.commit()
    return {"status": "logged_out"}


@router.get("/me", response_model=UserResponse)
async def get_me(current_user: User = Depends(get_current_user)) -> UserResponse:
    return _to_user_response(current_user)
