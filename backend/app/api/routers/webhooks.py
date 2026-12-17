"""GitHub Webhook receiver with HMAC-SHA256 signature validation."""

from __future__ import annotations

import json

from fastapi import APIRouter, BackgroundTasks, Depends, Header, HTTPException, Request, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.security import verify_github_webhook_signature
from app.db.models import Repository
from app.db.session import get_db
from app.services.audit import log_audit
from app.services.ingestion import run_background_indexing

router = APIRouter(prefix="/api/webhooks", tags=["Webhooks"])


@router.post("/github")
async def github_webhook(
    request: Request,
    background_tasks: BackgroundTasks,
    x_hub_signature_256: str | None = Header(default=None),
    x_github_event: str | None = Header(default="push"),
    db: AsyncSession = Depends(get_db),
) -> dict[str, str]:
    cfg = get_settings()
    body = await request.body()

    if not cfg.github_webhook_secret:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Webhook secret is not configured",
        )

    if not verify_github_webhook_signature(body, x_hub_signature_256, cfg.github_webhook_secret):
        await log_audit(
            db,
            action="webhook.github",
            status="rejected_invalid_signature",
            ip_address=request.client.host if request.client else "",
        )
        await db.commit()
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid webhook signature")

    if x_github_event != "push":
        return {"status": "ignored", "event": str(x_github_event)}

    try:
        payload = json.loads(body.decode("utf-8"))
    except Exception:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid JSON payload")

    full_name = (payload.get("repository") or {}).get("full_name")
    if not full_name:
        return {"status": "ignored", "reason": "missing_repository_full_name"}

    repos = (await db.scalars(select(Repository).where(Repository.full_name == full_name))).all()
    for repo in repos:
        repo.index_status = "queued"
        background_tasks.add_task(run_background_indexing, repo.id, repo.user_id)

    await log_audit(
        db,
        action="webhook.github.push",
        resource_type="repository",
        details={"full_name": full_name, "matched_repos": len(repos)},
    )
    await db.commit()
    return {"status": "accepted", "queued_repositories": str(len(repos))}
