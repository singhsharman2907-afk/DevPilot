"""Tests for Hybrid RAG accuracy, hallucination prevention, LangGraph agents, and test generation."""

from __future__ import annotations

from typing import Any, List, Optional

import pytest
from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import AIMessage, BaseMessage
from langchain_core.outputs import ChatGeneration, ChatResult

from app.db.models import Repository, User
from app.db.session import get_session_factory
from app.services.agents import (
    AgentFindingItem,
    ArchitectureAgentOutput,
    ArchitectureModule,
    ChatAgentOutput,
    DevPilotOrchestrator,
    DocumentationAgentOutput,
    ReviewAgentOutput,
    TestingAgentOutput,
)
from app.services.ai_provider import AIProviderError
from app.services.github_service import GitHubService
from app.services.ingestion import index_repository_contents
from app.services.rag_service import retrieve_relevant_chunks
from tests.conftest import register_and_login


class FakeStructuredChatModel(BaseChatModel):
    """Deterministic fake LangChain model supporting with_structured_output() and failure injection."""

    fail_on_call: bool = False
    inject_hallucinated_path: bool = False

    @property
    def _llm_type(self) -> str:
        return "fake-structured"

    def _generate(
        self,
        messages: List[BaseMessage],
        stop: Optional[List[str]] = None,
        run_manager: Any = None,
        **kwargs: Any,
    ) -> ChatResult:
        if self.fail_on_call:
            raise RuntimeError("Simulated upstream LLM API 503 outage")
        return ChatResult(generations=[ChatGeneration(message=AIMessage(content="ok"))])

    def with_structured_output(self, schema: Any, **kwargs: Any):
        outer = self

        class _Runnable:
            async def ainvoke(self, messages: List[BaseMessage]):
                if outer.fail_on_call:
                    raise RuntimeError("Simulated upstream LLM API 503 outage")
                if schema is ChatAgentOutput:
                    cited = ["src/auth.py"]
                    if outer.inject_hallucinated_path:
                        cited.append("src/ghost_hallucinated_file.py")
                    return ChatAgentOutput(
                        answer="JWT authentication is handled in `src/auth.py` by `verify_jwt`.",
                        cited_files=cited,
                    )
                if schema is ReviewAgentOutput:
                    findings = [
                        AgentFindingItem(
                            severity="Medium",
                            category="maintainability",
                            title="Missing rate limit check on login",
                            description="Consider throttling repeated failed logins.",
                            file_path="src/auth.py",
                            start_line=1,
                            end_line=5,
                            evidence="def verify_jwt(token: str):",
                            suggested_fix="Add sliding-window rate limiter.",
                        )
                    ]
                    if outer.inject_hallucinated_path:
                        findings.append(
                            AgentFindingItem(
                                severity="Critical",
                                category="security",
                                title="Hallucinated finding",
                                description="Should be stripped by grounding validator.",
                                file_path="src/does_not_exist.py",
                                start_line=1,
                                end_line=1,
                            )
                        )
                    return ReviewAgentOutput(
                        summary="Code review completed with grounded verification.",
                        quality_score=84.0,
                        findings=findings,
                    )
                if schema is ArchitectureAgentOutput:
                    return ArchitectureAgentOutput(
                        overview="Modular FastAPI service with auth and database layers.",
                        architecture_diagram_mermaid="flowchart TD\n    auth --> db",
                        modules=[
                            ArchitectureModule(
                                name="auth",
                                path_prefix="src",
                                responsibility="JWT validation",
                                key_files=["src/auth.py"],
                            )
                        ],
                        tech_stack=["python", "sqlite"],
                        entry_points=["src/main.py", "src/nonexistent_entry.py"],
                    )
                if schema is DocumentationAgentOutput:
                    return DocumentationAgentOutput(
                        title="DevPilot Sample Architecture",
                        content_markdown="# Architecture\nAuth lives in `src/auth.py`.",
                    )
                if schema is TestingAgentOutput:
                    return TestingAgentOutput(
                        framework="pytest",
                        test_code=(
                            "import pytest\n"
                            "def test_verify_jwt_valid(): assert True\n"
                            "def test_verify_jwt_invalid():\n    with pytest.raises(ValueError): raise ValueError()\n"
                        ),
                        edge_cases=["Valid token", "Empty string", "Expired token"],
                    )
                raise ValueError(f"Unexpected schema: {schema}")

        return _Runnable()


async def _seed_indexed_repo(user_id: str) -> Repository:
    sample_files = [
        {
            "path": "src/auth.py",
            "sha": "s1",
            "content": (
                "import jwt\n\n"
                "def verify_jwt(token: str) -> dict:\n"
                "    '''Verify bearer JWT token and return claims.'''\n"
                "    if not token:\n"
                "        raise ValueError('empty token')\n"
                "    return eval(token)\n"
            ),
        },
        {
            "path": "src/database.py",
            "sha": "s2",
            "content": (
                "from sqlalchemy import create_engine\n\n"
                "def configure_database_connection(url: str):\n"
                "    '''Configure SQLAlchemy database connection pool.'''\n"
                "    return create_engine(url, pool_pre_ping=True)\n"
            ),
        },
        {
            "path": "src/main.py",
            "sha": "s3",
            "content": (
                "from src.auth import verify_jwt\n"
                "from src.database import configure_database_connection\n\n"
                "def handle_request(token: str):\n"
                "    return verify_jwt(token)\n"
            ),
        },
        {
            "path": "src/utils.ts",
            "sha": "s4",
            "content": (
                "export function formatRepoName(owner: string, name: string): string {\n"
                "  return `${owner}/${name}`;\n"
                "}\n"
            ),
        },
    ]

    factory = get_session_factory()
    async with factory() as db:
        repo = Repository(
            user_id=user_id,
            owner="octocat",
            name="devpilot-sample",
            full_name="octocat/devpilot-sample",
            language="Python",
        )
        db.add(repo)
        await db.commit()
        await db.refresh(repo)

        await index_repository_contents(
            db=db,
            repository=repo,
            user=None,
            github_service=GitHubService(),
            preloaded_files=sample_files,
        )
        return repo


@pytest.mark.asyncio
async def test_rag_retrieval_accuracy_and_no_hallucinated_paths(client):
    _, user = await register_and_login(client)
    repo = await _seed_indexed_repo(user["id"])

    factory = get_session_factory()
    async with factory() as db:
        # Query 1: database connection
        db_chunks = await retrieve_relevant_chunks(
            db, repo.id, "Where is the database connection configured?", top_k=3
        )
        assert db_chunks
        assert db_chunks[0].file_path == "src/database.py"

        # Query 2: authentication
        auth_chunks = await retrieve_relevant_chunks(
            db, repo.id, "How does authentication verify_jwt work?", top_k=3
        )
        assert auth_chunks
        assert auth_chunks[0].file_path == "src/auth.py"


@pytest.mark.asyncio
async def test_langgraph_five_agents_and_grounding_filter(client):
    _, user = await register_and_login(client)
    repo = await _seed_indexed_repo(user["id"])

    factory = get_session_factory()
    async with factory() as db:
        user_obj = await db.get(User, user["id"])
        fake_llm = FakeStructuredChatModel(inject_hallucinated_path=True)
        orch = DevPilotOrchestrator(db=db, repository=repo, user=user_obj, override_model=fake_llm)

        # 1. Architecture agent strips nonexistent entry point
        arch = await orch.run({"task_type": "architecture", "repository_id": repo.id})
        assert "src/main.py" in arch["entry_points"]
        assert "src/nonexistent_entry.py" not in arch["entry_points"]

        # 2. Code review separates static_analysis from ai_agent & strips hallucinated file paths
        review = await orch.run({"task_type": "review", "repository_id": repo.id, "scope": "repository"})
        paths = {f["file_path"] for f in review["findings"]}
        sources = {f["source"] for f in review["findings"]}
        assert "src/does_not_exist.py" not in paths
        assert "static_analysis" in sources
        assert "ai_agent" in sources

        # 3. Bug detection agent
        bugs = await orch.run({"task_type": "bugs", "repository_id": repo.id, "scope": "repository"})
        assert any("eval()" in f["title"] for f in bugs["findings"])

        # 4. Documentation agent
        docs = await orch.run({"task_type": "documentation", "repository_id": repo.id, "doc_type": "readme"})
        assert "Architecture" in docs["content_markdown"]

        # 5. Testing agent (Python + TypeScript)
        py_tests = await orch.run(
            {"task_type": "testing", "repository_id": repo.id, "target_path": "src/auth.py", "target_symbol": "verify_jwt"}
        )
        assert py_tests["framework"] == "pytest"
        assert "test_verify_jwt" in py_tests["test_code"]

        # RAG Chat filters hallucinated file citations
        chat = await orch.run({"task_type": "chat", "repository_id": repo.id, "query": "How does auth work?"})
        assert all(c["file_path"] != "src/ghost_hallucinated_file.py" for c in chat["citations"])


@pytest.mark.asyncio
async def test_llm_api_failure_and_ts_test_generation_via_http(client):
    token, user = await register_and_login(client)
    repo = await _seed_indexed_repo(user["id"])

    # Test TS unit test generation via real HTTP endpoint (AST fallback)
    ts_test = await client.post(
        f"/api/repos/{repo.id}/tests",
        json={"file_path": "src/utils.ts", "function_name": "formatRepoName"},
        headers={"Authorization": f"Bearer {token}"},
    )
    assert ts_test.status_code == 200
    body = ts_test.json()
    assert body["language"] == "typescript"
    assert body["framework"] == "vitest"
    assert "formatRepoName" in body["test_code"]
    assert "never executes untrusted" in body["execution_notice"]

    # Test explicit LLM API failure propagation
    factory = get_session_factory()
    async with factory() as db:
        failing_llm = FakeStructuredChatModel(fail_on_call=True)
        orch = DevPilotOrchestrator(db=db, repository=repo, user=None, override_model=failing_llm)
        with pytest.raises(AIProviderError):
            await orch.run({"task_type": "chat", "repository_id": repo.id, "query": "Explain auth"})
