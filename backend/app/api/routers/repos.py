"""Repository management, metadata, tree explorer, file viewer, and indexing routes."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user, get_owned_repository
from app.core.config import get_settings
from app.core.security import decrypt_secret, sanitize_repo_path
from app.db.models import GitHubConnection, Repository, RepositoryFile, User
from app.db.session import get_db
from app.schemas import (
    ConnectRepoRequest,
    RepoFileContentResponse,
    RepoFileNode,
    RepositoryResponse,
)
from app.services.audit import log_audit
from app.services.github_service import GitHubAPIError, GitHubService
from app.services.ingestion import run_background_indexing

router = APIRouter(prefix="/api/repos", tags=["Repositories"])


def _to_repo_response(r: Repository) -> RepositoryResponse:
    return RepositoryResponse(
        id=r.id,
        owner=r.owner,
        name=r.name,
        full_name=r.full_name,
        description=r.description,
        default_branch=r.default_branch,
        is_private=r.is_private,
        language=r.language,
        stars_count=r.stars_count,
        forks_count=r.forks_count,
        html_url=r.html_url,
        last_commit_sha=r.last_commit_sha,
        index_status=r.index_status,
        index_progress=r.index_progress,
        index_error=r.index_error,
        indexed_files_count=r.indexed_files_count,
        indexed_chunks_count=r.indexed_chunks_count,
        last_indexed_at=r.last_indexed_at,
        architecture_summary=r.architecture_summary_json,
        created_at=r.created_at,
    )


async def _user_github_token(db: AsyncSession, user_id: str) -> str:
    conn = await db.scalar(select(GitHubConnection).where(GitHubConnection.user_id == user_id))
    return decrypt_secret(conn.encrypted_access_token) if conn else ""


@router.post("/connect", response_model=RepositoryResponse, status_code=status.HTTP_201_CREATED)
async def connect_repository(
    payload: ConnectRepoRequest,
    background_tasks: BackgroundTasks,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> RepositoryResponse:
    owner = payload.owner.strip()
    name = payload.name.strip()
    token = await _user_github_token(db, current_user.id)
    gh = GitHubService()

    try:
        meta = await gh.get_repository(owner, name, token=token)
    except GitHubAPIError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc))

    existing = await db.scalar(
        select(Repository).where(
            Repository.user_id == current_user.id,
            Repository.full_name == meta["full_name"],
        )
    )
    now = datetime.now(timezone.utc)
    if existing is None:
        repo = Repository(
            user_id=current_user.id,
            github_repo_id=meta["github_repo_id"],
            owner=meta["owner"],
            name=meta["name"],
            full_name=meta["full_name"],
            description=meta["description"],
            default_branch=meta["default_branch"],
            is_private=meta["is_private"],
            language=meta["language"],
            stars_count=meta["stars_count"],
            forks_count=meta["forks_count"],
            html_url=meta["html_url"],
            metadata_cached_at=now,
            index_status="queued" if payload.auto_index else "pending",
        )
        db.add(repo)
    else:
        repo = existing
        repo.description = meta["description"]
        repo.default_branch = meta["default_branch"]
        repo.stars_count = meta["stars_count"]
        repo.forks_count = meta["forks_count"]
        repo.language = meta["language"]
        repo.metadata_cached_at = now
        if payload.auto_index:
            repo.index_status = "queued"

    await log_audit(
        db,
        action="repo.connect",
        user_id=current_user.id,
        resource_type="repository",
        details={"full_name": meta["full_name"]},
    )
    await db.commit()
    await db.refresh(repo)

    if payload.auto_index:
        background_tasks.add_task(run_background_indexing, repo.id, current_user.id)

    return _to_repo_response(repo)


@router.get("", response_model=List[RepositoryResponse])
async def list_repositories(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> List[RepositoryResponse]:
    repos = (
        await db.scalars(
            select(Repository)
            .where(Repository.user_id == current_user.id)
            .order_by(Repository.updated_at.desc())
        )
    ).all()
    return [_to_repo_response(r) for r in repos]


@router.get("/{repo_id}", response_model=RepositoryResponse)
async def get_repository(
    repo: Repository = Depends(get_owned_repository),
) -> RepositoryResponse:
    return _to_repo_response(repo)


@router.delete("/{repo_id}")
async def delete_repository(
    repo: Repository = Depends(get_owned_repository),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, str]:
    full_name = repo.full_name
    await db.delete(repo)
    await log_audit(
        db,
        action="repo.delete",
        user_id=current_user.id,
        resource_type="repository",
        resource_id=repo.id,
        details={"full_name": full_name},
    )
    await db.commit()
    return {"status": "deleted", "full_name": full_name}


@router.post("/{repo_id}/refresh", response_model=RepositoryResponse)
async def refresh_repository(
    background_tasks: BackgroundTasks,
    force: bool = Query(default=False),
    repo: Repository = Depends(get_owned_repository),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> RepositoryResponse:
    cfg = get_settings()
    now = datetime.now(timezone.utc)
    token = await _user_github_token(db, current_user.id)

    cached_at = repo.metadata_cached_at
    if cached_at and cached_at.tzinfo is None:
        cached_at = cached_at.replace(tzinfo=timezone.utc)

    # Cache metadata within TTL unless forced
    if force or not cached_at or (now - cached_at) > timedelta(seconds=cfg.github_cache_ttl_seconds):
        try:
            meta = await GitHubService().get_repository(repo.owner, repo.name, token=token)
            repo.description = meta["description"]
            repo.default_branch = meta["default_branch"]
            repo.stars_count = meta["stars_count"]
            repo.forks_count = meta["forks_count"]
            repo.language = meta["language"]
            repo.metadata_cached_at = now
        except GitHubAPIError as exc:
            raise HTTPException(status_code=exc.status_code, detail=str(exc))

    repo.index_status = "queued"
    repo.index_progress = 0
    await db.commit()
    await db.refresh(repo)

    background_tasks.add_task(run_background_indexing, repo.id, current_user.id)
    return _to_repo_response(repo)


@router.post("/{repo_id}/index", response_model=RepositoryResponse)
async def trigger_indexing(
    background_tasks: BackgroundTasks,
    repo: Repository = Depends(get_owned_repository),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> RepositoryResponse:
    repo.index_status = "queued"
    repo.index_progress = 0
    repo.index_error = ""
    await db.commit()
    await db.refresh(repo)
    background_tasks.add_task(run_background_indexing, repo.id, current_user.id)
    return _to_repo_response(repo)


@router.get("/{repo_id}/tree", response_model=List[RepoFileNode])
async def get_repository_tree(
    repo: Repository = Depends(get_owned_repository),
    db: AsyncSession = Depends(get_db),
) -> List[RepoFileNode]:
    files = (
        await db.scalars(
            select(RepositoryFile)
            .where(RepositoryFile.repository_id == repo.id)
            .order_by(RepositoryFile.path.asc())
        )
    ).all()
    return [
        RepoFileNode(
            path=f.path,
            language=f.language,
            size_bytes=f.size_bytes,
            line_count=f.line_count,
            is_indexed=f.is_indexed,
            symbols_count=len(f.symbols_json or []),
        )
        for f in files
    ]


@router.get("/{repo_id}/file", response_model=RepoFileContentResponse)
async def get_repository_file(
    path: str = Query(..., min_length=1),
    repo: Repository = Depends(get_owned_repository),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> RepoFileContentResponse:
    try:
        safe_path = sanitize_repo_path(path)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))

    file_row = await db.scalar(
        select(RepositoryFile).where(
            RepositoryFile.repository_id == repo.id,
            RepositoryFile.path == safe_path,
        )
    )
    if file_row is not None:
        return RepoFileContentResponse(
            path=file_row.path,
            language=file_row.language,
            size_bytes=file_row.size_bytes,
            line_count=file_row.line_count,
            content=file_row.content_text,
            symbols=file_row.symbols_json or [],
            imports=file_row.imports_json or [],
        )

    # Fallback fetch from GitHub if not yet indexed locally
    token = await _user_github_token(db, current_user.id)
    try:
        content = await GitHubService().get_file_content(
            repo.owner, repo.name, safe_path, ref=repo.default_branch, token=token
        )
    except GitHubAPIError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc))

    return RepoFileContentResponse(
        path=safe_path,
        language="text",
        size_bytes=len(content.encode("utf-8")),
        line_count=len(content.splitlines()),
        content=content,
        symbols=[],
        imports=[],
    )


@router.get("/{repo_id}/branches")
async def get_branches(
    repo: Repository = Depends(get_owned_repository),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> List[Dict[str, Any]]:
    token = await _user_github_token(db, current_user.id)
    try:
        return await GitHubService().list_branches(repo.owner, repo.name, token=token)
    except GitHubAPIError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc))


@router.get("/{repo_id}/commits")
async def get_commits(
    branch: str = Query(default=""),
    repo: Repository = Depends(get_owned_repository),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> List[Dict[str, Any]]:
    token = await _user_github_token(db, current_user.id)
    try:
        return await GitHubService().list_commits(
            repo.owner, repo.name, branch=branch or repo.default_branch, token=token
        )
    except GitHubAPIError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc))


@router.get("/{repo_id}/graph")
async def get_dependency_graph(
    repo: Repository = Depends(get_owned_repository),
) -> Dict[str, Any]:
    return repo.dependency_graph_json or {"nodes": [], "edges": []}
