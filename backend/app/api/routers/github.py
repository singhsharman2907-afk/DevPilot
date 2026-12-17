"""GitHub OAuth, Personal Access Token connection, and repository listing routes."""

from __future__ import annotations

import secrets
import time
from typing import Dict, List

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from fastapi.responses import RedirectResponse
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user
from app.core.config import get_settings
from app.core.security import decrypt_secret, encrypt_secret
from app.db.models import GitHubConnection, User
from app.db.session import get_db
from app.schemas import GitHubPatConnectRequest, GitHubRepoSummary, GitHubStatusResponse
from app.services.audit import log_audit
from app.services.github_service import GitHubAPIError, GitHubService

router = APIRouter(prefix="/api/github", tags=["GitHub"])

# In-memory OAuth CSRF state cache: state -> (user_id, expires_at)
_oauth_states: Dict[str, tuple[str, float]] = {}


def _get_gh() -> GitHubService:
    return GitHubService()


@router.get("/status", response_model=GitHubStatusResponse)
async def github_status(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> GitHubStatusResponse:
    cfg = get_settings()
    oauth_configured = bool(cfg.github_client_id.strip() and cfg.github_client_secret.strip())
    conn = await db.scalar(select(GitHubConnection).where(GitHubConnection.user_id == current_user.id))
    if conn is None:
        return GitHubStatusResponse(connected=False, oauth_configured=oauth_configured)
    return GitHubStatusResponse(
        connected=True,
        github_login=conn.github_login,
        avatar_url=conn.avatar_url,
        scopes=conn.scopes,
        connection_method=conn.connection_method,
        oauth_configured=oauth_configured,
        connected_at=conn.connected_at,
    )


@router.get("/oauth/start")
async def oauth_start(
    include_private: bool = Query(default=False),
    current_user: User = Depends(get_current_user),
) -> dict[str, str]:
    state = secrets.token_urlsafe(24)
    _oauth_states[state] = (current_user.id, time.time() + 600)
    try:
        url = _get_gh().build_oauth_authorize_url(state=state, include_private=include_private)
    except GitHubAPIError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc))
    return {"authorize_url": url, "state": state}


@router.get("/oauth/callback")
async def oauth_callback(
    code: str = Query(...),
    state: str = Query(...),
    db: AsyncSession = Depends(get_db),
):
    entry = _oauth_states.pop(state, None)
    if entry is None or entry[1] < time.time():
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid or expired OAuth state")

    user_id = entry[0]
    gh = _get_gh()
    try:
        token_data = await gh.exchange_oauth_code(code)
        access_token = token_data["access_token"]
        gh_user = await gh.get_authenticated_user(access_token)
    except GitHubAPIError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc))

    conn = await db.scalar(select(GitHubConnection).where(GitHubConnection.user_id == user_id))
    encrypted = encrypt_secret(access_token)
    scopes = token_data.get("scope") or gh_user.get("scopes") or "read:user public_repo"

    if conn is None:
        conn = GitHubConnection(
            user_id=user_id,
            github_user_id=gh_user["id"],
            github_login=gh_user["login"],
            avatar_url=gh_user.get("avatar_url", ""),
            scopes=scopes,
            encrypted_access_token=encrypted,
            connection_method="oauth",
        )
        db.add(conn)
    else:
        conn.github_user_id = gh_user["id"]
        conn.github_login = gh_user["login"]
        conn.avatar_url = gh_user.get("avatar_url", "")
        conn.scopes = scopes
        conn.encrypted_access_token = encrypted
        conn.connection_method = "oauth"

    await log_audit(
        db,
        action="github.oauth.connect",
        user_id=user_id,
        resource_type="github_connection",
        details={"github_login": gh_user["login"], "scopes": scopes},
    )
    await db.commit()

    cfg = get_settings()
    return RedirectResponse(url=f"{cfg.frontend_url}/repositories?github=connected")


@router.post("/pat", response_model=GitHubStatusResponse)
async def connect_with_pat(
    payload: GitHubPatConnectRequest,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> GitHubStatusResponse:
    """Connect a GitHub account using a scoped read-only Personal Access Token."""
    gh = _get_gh()
    try:
        gh_user = await gh.get_authenticated_user(payload.access_token.strip())
    except GitHubAPIError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc))

    encrypted = encrypt_secret(payload.access_token.strip())
    conn = await db.scalar(select(GitHubConnection).where(GitHubConnection.user_id == current_user.id))
    if conn is None:
        conn = GitHubConnection(
            user_id=current_user.id,
            github_user_id=gh_user["id"],
            github_login=gh_user["login"],
            avatar_url=gh_user.get("avatar_url", ""),
            scopes=gh_user.get("scopes", "read:user"),
            encrypted_access_token=encrypted,
            connection_method="pat",
        )
        db.add(conn)
    else:
        conn.github_user_id = gh_user["id"]
        conn.github_login = gh_user["login"]
        conn.avatar_url = gh_user.get("avatar_url", "")
        conn.scopes = gh_user.get("scopes", "read:user")
        conn.encrypted_access_token = encrypted
        conn.connection_method = "pat"

    await log_audit(
        db,
        action="github.pat.connect",
        user_id=current_user.id,
        resource_type="github_connection",
        ip_address=request.client.host if request.client else "",
        details={"github_login": gh_user["login"]},
    )
    await db.commit()
    await db.refresh(conn)

    cfg = get_settings()
    return GitHubStatusResponse(
        connected=True,
        github_login=conn.github_login,
        avatar_url=conn.avatar_url,
        scopes=conn.scopes,
        connection_method=conn.connection_method,
        oauth_configured=bool(cfg.github_client_id and cfg.github_client_secret),
        connected_at=conn.connected_at,
    )


@router.delete("/disconnect")
async def disconnect_github(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, str]:
    conn = await db.scalar(select(GitHubConnection).where(GitHubConnection.user_id == current_user.id))
    if conn is not None:
        await db.delete(conn)
        await log_audit(db, action="github.disconnect", user_id=current_user.id)
        await db.commit()
    return {"status": "disconnected"}


@router.get("/repos", response_model=List[GitHubRepoSummary])
async def list_github_repos(
    page: int = Query(default=1, ge=1, le=20),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> List[GitHubRepoSummary]:
    conn = await db.scalar(select(GitHubConnection).where(GitHubConnection.user_id == current_user.id))
    if conn is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Connect your GitHub account first to browse your repositories, or connect a public repo directly by owner/name.",
        )
    token = decrypt_secret(conn.encrypted_access_token)
    try:
        repos = await _get_gh().list_user_repositories(token, page=page)
    except GitHubAPIError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc))
    return [GitHubRepoSummary(**r) for r in repos]
