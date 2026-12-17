"""Execution history & audit log endpoint."""

from __future__ import annotations

from typing import List

from fastapi import APIRouter, Depends, Query
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user
from app.db.models import (
    AuditLog,
    CodeReview,
    DocumentationOutput,
    GeneratedTest,
    User,
)
from app.db.session import get_db
from app.schemas import HistoryItem

router = APIRouter(prefix="/api/history", tags=["History"])


@router.get("", response_model=List[HistoryItem])
async def get_execution_history(
    limit: int = Query(default=40, ge=1, le=100),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> List[HistoryItem]:
    items: List[HistoryItem] = []

    reviews = (
        await db.scalars(
            select(CodeReview)
            .where(CodeReview.user_id == current_user.id)
            .order_by(CodeReview.created_at.desc())
            .limit(limit)
        )
    ).all()
    for r in reviews:
        items.append(
            HistoryItem(
                id=r.id,
                type="bug_analysis" if r.mode == "bugs" else "code_review",
                title=f"{r.mode.title()} ({r.scope}): {r.target_path or 'Repository-wide'}",
                repository_id=r.repository_id,
                status=r.status,
                created_at=r.created_at,
                metadata={"quality_score": r.quality_score},
            )
        )

    tests = (
        await db.scalars(
            select(GeneratedTest)
            .where(GeneratedTest.user_id == current_user.id)
            .order_by(GeneratedTest.created_at.desc())
            .limit(limit)
        )
    ).all()
    for t in tests:
        items.append(
            HistoryItem(
                id=t.id,
                type="test_generation",
                title=f"Generated {t.framework} tests for {t.file_path} ({t.function_name})",
                repository_id=t.repository_id,
                status="completed",
                created_at=t.created_at,
                metadata={"language": t.language, "framework": t.framework},
            )
        )

    docs = (
        await db.scalars(
            select(DocumentationOutput)
            .where(DocumentationOutput.user_id == current_user.id)
            .order_by(DocumentationOutput.created_at.desc())
            .limit(limit)
        )
    ).all()
    for d in docs:
        items.append(
            HistoryItem(
                id=d.id,
                type="documentation",
                title=d.title,
                repository_id=d.repository_id,
                status="completed",
                created_at=d.created_at,
                metadata={"doc_type": d.doc_type},
            )
        )

    audits = (
        await db.scalars(
            select(AuditLog)
            .where(AuditLog.user_id == current_user.id)
            .order_by(AuditLog.created_at.desc())
            .limit(limit)
        )
    ).all()
    for a in audits:
        items.append(
            HistoryItem(
                id=a.id,
                type="audit",
                title=a.action,
                repository_id=a.resource_id or None,
                status=a.status,
                created_at=a.created_at,
                metadata=a.details_json or {},
            )
        )

    items.sort(key=lambda x: x.created_at, reverse=True)
    return items[:limit]
