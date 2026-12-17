"""User settings routes for AI provider preferences and encrypted API keys."""

from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user
from app.core.config import get_settings
from app.core.security import decrypt_secret, encrypt_secret, mask_secret
from app.db.models import User
from app.db.session import get_db
from app.schemas import SettingsResponse, SettingsUpdateRequest
from app.services.audit import log_audit

router = APIRouter(prefix="/api/settings", tags=["Settings"])


def _build_settings_response(user: User) -> SettingsResponse:
    cfg = get_settings()
    gemini_plain = decrypt_secret(user.encrypted_gemini_key) if user.encrypted_gemini_key else ""
    openai_plain = decrypt_secret(user.encrypted_openai_key) if user.encrypted_openai_key else ""
    return SettingsResponse(
        preferred_provider=user.preferred_provider or cfg.default_ai_provider,
        gemini_key_masked=mask_secret(gemini_plain),
        openai_key_masked=mask_secret(openai_plain),
        server_gemini_configured=bool(cfg.gemini_api_key.strip()),
        server_openai_configured=bool(cfg.openai_api_key.strip()),
        github_oauth_configured=bool(cfg.github_client_id.strip() and cfg.github_client_secret.strip()),
    )


@router.get("", response_model=SettingsResponse)
async def get_user_settings(current_user: User = Depends(get_current_user)) -> SettingsResponse:
    return _build_settings_response(current_user)


@router.put("", response_model=SettingsResponse)
async def update_user_settings(
    payload: SettingsUpdateRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> SettingsResponse:
    if payload.full_name is not None:
        current_user.full_name = payload.full_name.strip()
    if payload.preferred_provider is not None:
        current_user.preferred_provider = payload.preferred_provider
    if payload.gemini_api_key is not None:
        cleaned = payload.gemini_api_key.strip()
        current_user.encrypted_gemini_key = encrypt_secret(cleaned) if cleaned else ""
    if payload.openai_api_key is not None:
        cleaned = payload.openai_api_key.strip()
        current_user.encrypted_openai_key = encrypt_secret(cleaned) if cleaned else ""

    await log_audit(
        db,
        action="settings.update",
        user_id=current_user.id,
        resource_type="user",
        resource_id=current_user.id,
    )
    await db.commit()
    await db.refresh(current_user)
    return _build_settings_response(current_user)
