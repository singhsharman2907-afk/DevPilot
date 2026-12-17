"""Repository intelligence routes: Architecture analysis, RAG chat, Code Review, Bugs, Docs, Tests."""

from __future__ import annotations

from typing import List

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.api.deps import get_current_user, get_owned_repository
from app.core.rate_limit import enforce_rate_limit
from app.core.security import sanitize_repo_path
from app.db.models import (
    AIConversation,
    AIMessage,
    CodeReview,
    DocumentationOutput,
    GeneratedTest,
    Repository,
    ReviewFinding,
    User,
)
from app.db.session import get_db
from app.schemas import (
    ChatMessageResponse,
    ChatRequest,
    ChatResponse,
    CitationItem,
    CodeReviewResponse,
    ConversationSummary,
    DocGenRequest,
    DocumentationResponse,
    GeneratedTestResponse,
    RepoAnalysisResponse,
    ReviewFindingResponse,
    ReviewRequest,
    TestGenRequest,
)
from app.services.agents import DevPilotOrchestrator
from app.services.ai_provider import AIProviderError
from app.services.audit import log_audit

router = APIRouter(prefix="/api", tags=["AI Intelligence"])


def _to_review_response(review: CodeReview) -> CodeReviewResponse:
    return CodeReviewResponse(
        id=review.id,
        repository_id=review.repository_id,
        scope=review.scope,
        mode=review.mode,
        target_path=review.target_path,
        target_symbol=review.target_symbol,
        summary=review.summary,
        quality_score=review.quality_score,
        status=review.status,
        findings=[
            ReviewFindingResponse(
                id=f.id,
                severity=f.severity,  # type: ignore[arg-type]
                source=f.source,  # type: ignore[arg-type]
                category=f.category,
                title=f.title,
                description=f.description,
                file_path=f.file_path,
                start_line=f.start_line,
                end_line=f.end_line,
                evidence=f.evidence,
                suggested_fix=f.suggested_fix,
            )
            for f in review.findings
        ],
        created_at=review.created_at,
    )


@router.post("/repos/{repo_id}/analyze", response_model=RepoAnalysisResponse)
async def analyze_repository(
    request: Request,
    repo: Repository = Depends(get_owned_repository),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> RepoAnalysisResponse:
    await enforce_rate_limit(request, limit_override=30)
    orchestrator = DevPilotOrchestrator(db=db, repository=repo, user=current_user)
    try:
        result = await orchestrator.run({"task_type": "architecture", "repository_id": repo.id})
    except AIProviderError as exc:
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=str(exc))

    repo.architecture_summary_json = result
    await log_audit(db, action="agent.architecture", user_id=current_user.id, resource_id=repo.id)
    await db.commit()
    return RepoAnalysisResponse(**result)


@router.post("/repos/{repo_id}/chat", response_model=ChatResponse)
async def repo_chat(
    payload: ChatRequest,
    request: Request,
    repo: Repository = Depends(get_owned_repository),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> ChatResponse:
    await enforce_rate_limit(request, limit_override=60)

    if payload.conversation_id:
        conversation = await db.scalar(
            select(AIConversation).where(
                AIConversation.id == payload.conversation_id,
                AIConversation.user_id == current_user.id,
                AIConversation.repository_id == repo.id,
            )
        )
        if conversation is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Conversation not found")
    else:
        conversation = AIConversation(
            user_id=current_user.id,
            repository_id=repo.id,
            title=payload.message.strip()[:80],
        )
        db.add(conversation)
        await db.flush()

    user_msg = AIMessage(
        conversation_id=conversation.id,
        role="user",
        content=payload.message.strip(),
        agent_name="user",
    )
    db.add(user_msg)
    await db.flush()

    orchestrator = DevPilotOrchestrator(db=db, repository=repo, user=current_user)
    try:
        result = await orchestrator.run(
            {"task_type": "chat", "repository_id": repo.id, "query": payload.message.strip()}
        )
    except AIProviderError as exc:
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=str(exc))

    citations = result.get("citations", [])
    assistant_msg = AIMessage(
        conversation_id=conversation.id,
        role="assistant",
        content=result.get("answer", ""),
        citations_json=citations,
        agent_name="rag_chat",
    )
    db.add(assistant_msg)
    await log_audit(db, action="agent.chat", user_id=current_user.id, resource_id=repo.id)
    await db.commit()
    await db.refresh(assistant_msg)

    return ChatResponse(
        conversation_id=conversation.id,
        message=ChatMessageResponse(
            id=assistant_msg.id,
            role=assistant_msg.role,
            content=assistant_msg.content,
            citations=[CitationItem(**c) for c in citations],
            agent_name=assistant_msg.agent_name,
            created_at=assistant_msg.created_at,
        ),
    )


@router.get("/repos/{repo_id}/conversations", response_model=List[ConversationSummary])
async def list_conversations(
    repo: Repository = Depends(get_owned_repository),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> List[ConversationSummary]:
    rows = (
        await db.scalars(
            select(AIConversation)
            .where(AIConversation.repository_id == repo.id, AIConversation.user_id == current_user.id)
            .order_by(AIConversation.updated_at.desc())
        )
    ).all()
    return [
        ConversationSummary(
            id=c.id,
            repository_id=c.repository_id,
            title=c.title,
            created_at=c.created_at,
            updated_at=c.updated_at,
        )
        for c in rows
    ]


@router.get("/conversations/{conversation_id}/messages", response_model=List[ChatMessageResponse])
async def get_conversation_messages(
    conversation_id: str,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> List[ChatMessageResponse]:
    conv = await db.scalar(
        select(AIConversation)
        .options(selectinload(AIConversation.messages))
        .where(AIConversation.id == conversation_id, AIConversation.user_id == current_user.id)
    )
    if conv is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Conversation not found")
    return [
        ChatMessageResponse(
            id=m.id,
            role=m.role,
            content=m.content,
            citations=[CitationItem(**c) for c in (m.citations_json or [])],
            agent_name=m.agent_name,
            created_at=m.created_at,
        )
        for m in conv.messages
    ]


async def _execute_review_or_bugs(
    mode: str,
    payload: ReviewRequest,
    repo: Repository,
    current_user: User,
    db: AsyncSession,
) -> CodeReviewResponse:
    safe_target_path = ""
    if payload.target_path.strip():
        try:
            safe_target_path = sanitize_repo_path(payload.target_path.strip())
        except ValueError as exc:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))

    orchestrator = DevPilotOrchestrator(db=db, repository=repo, user=current_user)
    try:
        result = await orchestrator.run(
            {
                "task_type": "bugs" if mode == "bugs" else "review",
                "repository_id": repo.id,
                "scope": payload.scope,
                "target_path": safe_target_path,
                "target_symbol": payload.target_symbol.strip(),
            }
        )
    except AIProviderError as exc:
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=str(exc))

    review = CodeReview(
        user_id=current_user.id,
        repository_id=repo.id,
        scope=payload.scope,
        mode=mode,
        target_path=safe_target_path,
        target_symbol=payload.target_symbol.strip(),
        summary=result.get("summary", ""),
        quality_score=float(result.get("quality_score", 80.0)),
        status="completed",
    )
    db.add(review)
    await db.flush()

    for f in result.get("findings", []):
        db.add(
            ReviewFinding(
                review_id=review.id,
                severity=f.get("severity", "Low"),
                source=f.get("source", "ai_agent"),
                category=f.get("category", "quality"),
                title=f.get("title", "Issue")[:255],
                description=f.get("description", ""),
                file_path=f.get("file_path", ""),
                start_line=int(f.get("start_line", 1)),
                end_line=int(f.get("end_line", 1)),
                evidence=f.get("evidence", ""),
                suggested_fix=f.get("suggested_fix", ""),
            )
        )

    await log_audit(db, action=f"agent.{mode}", user_id=current_user.id, resource_id=repo.id)
    await db.commit()

    loaded = await db.scalar(
        select(CodeReview).options(selectinload(CodeReview.findings)).where(CodeReview.id == review.id)
    )
    assert loaded is not None
    return _to_review_response(loaded)


@router.post("/repos/{repo_id}/reviews", response_model=CodeReviewResponse)
async def create_code_review(
    payload: ReviewRequest,
    request: Request,
    repo: Repository = Depends(get_owned_repository),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> CodeReviewResponse:
    await enforce_rate_limit(request, limit_override=30)
    return await _execute_review_or_bugs("review", payload, repo, current_user, db)


@router.post("/repos/{repo_id}/bugs", response_model=CodeReviewResponse)
async def run_bug_detection(
    payload: ReviewRequest,
    request: Request,
    repo: Repository = Depends(get_owned_repository),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> CodeReviewResponse:
    await enforce_rate_limit(request, limit_override=30)
    return await _execute_review_or_bugs("bugs", payload, repo, current_user, db)


@router.get("/repos/{repo_id}/reviews", response_model=List[CodeReviewResponse])
async def list_code_reviews(
    repo: Repository = Depends(get_owned_repository),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> List[CodeReviewResponse]:
    rows = (
        await db.scalars(
            select(CodeReview)
            .options(selectinload(CodeReview.findings))
            .where(CodeReview.repository_id == repo.id, CodeReview.user_id == current_user.id)
            .order_by(CodeReview.created_at.desc())
        )
    ).all()
    return [_to_review_response(r) for r in rows]


@router.post("/repos/{repo_id}/docs", response_model=DocumentationResponse)
async def generate_documentation(
    payload: DocGenRequest,
    request: Request,
    repo: Repository = Depends(get_owned_repository),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> DocumentationResponse:
    await enforce_rate_limit(request, limit_override=30)
    safe_path = ""
    if payload.target_path.strip():
        try:
            safe_path = sanitize_repo_path(payload.target_path.strip())
        except ValueError as exc:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))

    orchestrator = DevPilotOrchestrator(db=db, repository=repo, user=current_user)
    try:
        result = await orchestrator.run(
            {
                "task_type": "documentation",
                "repository_id": repo.id,
                "doc_type": payload.doc_type,
                "target_path": safe_path,
            }
        )
    except AIProviderError as exc:
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=str(exc))

    doc = DocumentationOutput(
        user_id=current_user.id,
        repository_id=repo.id,
        doc_type=payload.doc_type,
        target_path=safe_path,
        title=result.get("title", f"{repo.name} Documentation")[:255],
        content_markdown=result.get("content_markdown", ""),
    )
    db.add(doc)
    await log_audit(db, action="agent.documentation", user_id=current_user.id, resource_id=repo.id)
    await db.commit()
    await db.refresh(doc)

    return DocumentationResponse(
        id=doc.id,
        repository_id=doc.repository_id,
        doc_type=doc.doc_type,
        target_path=doc.target_path,
        title=doc.title,
        content_markdown=doc.content_markdown,
        created_at=doc.created_at,
    )


@router.get("/repos/{repo_id}/docs", response_model=List[DocumentationResponse])
async def list_documentation(
    repo: Repository = Depends(get_owned_repository),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> List[DocumentationResponse]:
    rows = (
        await db.scalars(
            select(DocumentationOutput)
            .where(
                DocumentationOutput.repository_id == repo.id,
                DocumentationOutput.user_id == current_user.id,
            )
            .order_by(DocumentationOutput.created_at.desc())
        )
    ).all()
    return [
        DocumentationResponse(
            id=d.id,
            repository_id=d.repository_id,
            doc_type=d.doc_type,
            target_path=d.target_path,
            title=d.title,
            content_markdown=d.content_markdown,
            created_at=d.created_at,
        )
        for d in rows
    ]


@router.post("/repos/{repo_id}/tests", response_model=GeneratedTestResponse)
async def generate_tests(
    payload: TestGenRequest,
    request: Request,
    repo: Repository = Depends(get_owned_repository),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> GeneratedTestResponse:
    await enforce_rate_limit(request, limit_override=30)
    try:
        safe_path = sanitize_repo_path(payload.file_path.strip())
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))

    orchestrator = DevPilotOrchestrator(db=db, repository=repo, user=current_user)
    try:
        result = await orchestrator.run(
            {
                "task_type": "testing",
                "repository_id": repo.id,
                "target_path": safe_path,
                "target_symbol": payload.function_name.strip(),
            }
        )
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc))
    except AIProviderError as exc:
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=str(exc))

    test_row = GeneratedTest(
        user_id=current_user.id,
        repository_id=repo.id,
        file_path=safe_path,
        function_name=result.get("function_name", payload.function_name),
        language=result.get("language", "python"),
        framework=result.get("framework", "pytest"),
        test_code=result.get("test_code", ""),
        edge_cases_json=result.get("edge_cases", []),
    )
    db.add(test_row)
    await log_audit(db, action="agent.testing", user_id=current_user.id, resource_id=repo.id)
    await db.commit()
    await db.refresh(test_row)

    return GeneratedTestResponse(
        id=test_row.id,
        repository_id=test_row.repository_id,
        file_path=test_row.file_path,
        function_name=test_row.function_name,
        language=test_row.language,
        framework=test_row.framework,
        test_code=test_row.test_code,
        edge_cases=test_row.edge_cases_json,
        created_at=test_row.created_at,
    )


@router.get("/repos/{repo_id}/tests", response_model=List[GeneratedTestResponse])
async def list_generated_tests(
    repo: Repository = Depends(get_owned_repository),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> List[GeneratedTestResponse]:
    rows = (
        await db.scalars(
            select(GeneratedTest)
            .where(GeneratedTest.repository_id == repo.id, GeneratedTest.user_id == current_user.id)
            .order_by(GeneratedTest.created_at.desc())
        )
    ).all()
    return [
        GeneratedTestResponse(
            id=t.id,
            repository_id=t.repository_id,
            file_path=t.file_path,
            function_name=t.function_name,
            language=t.language,
            framework=t.framework,
            test_code=t.test_code,
            edge_cases=t.edge_cases_json,
            created_at=t.created_at,
        )
        for t in rows
    ]
