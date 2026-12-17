"""Pydantic schemas for request validation and API responses."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Dict, List, Literal, Optional

from pydantic import BaseModel, Field


# --- Auth & Settings ---
class RegisterRequest(BaseModel):
    email: str = Field(..., min_length=5, max_length=255)
    username: str = Field(..., min_length=3, max_length=64, pattern=r"^[a-zA-Z0-9_-]+$")
    password: str = Field(..., min_length=8, max_length=128)
    full_name: str = Field(default="", max_length=120)


class LoginRequest(BaseModel):
    username_or_email: str = Field(..., min_length=3, max_length=255)
    password: str = Field(..., min_length=1, max_length=128)


class UserResponse(BaseModel):
    id: str
    email: str
    username: str
    full_name: str
    preferred_provider: str
    has_gemini_key: bool
    has_openai_key: bool
    created_at: datetime


class AuthResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    expires_at: datetime
    user: UserResponse


class SettingsUpdateRequest(BaseModel):
    full_name: Optional[str] = Field(default=None, max_length=120)
    preferred_provider: Optional[Literal["gemini", "openai"]] = None
    gemini_api_key: Optional[str] = Field(default=None, max_length=512)
    openai_api_key: Optional[str] = Field(default=None, max_length=512)


class SettingsResponse(BaseModel):
    preferred_provider: str
    gemini_key_masked: str
    openai_key_masked: str
    server_gemini_configured: bool
    server_openai_configured: bool
    github_oauth_configured: bool


# --- GitHub Integration ---
class GitHubPatConnectRequest(BaseModel):
    access_token: str = Field(..., min_length=10, max_length=512)


class GitHubStatusResponse(BaseModel):
    connected: bool
    github_login: Optional[str] = None
    avatar_url: Optional[str] = None
    scopes: Optional[str] = None
    connection_method: Optional[str] = None
    oauth_configured: bool = False
    connected_at: Optional[datetime] = None


class GitHubRepoSummary(BaseModel):
    github_repo_id: int
    owner: str
    name: str
    full_name: str
    description: str = ""
    default_branch: str = "main"
    is_private: bool = False
    language: str = "Unknown"
    stars_count: int = 0
    forks_count: int = 0
    html_url: str = ""
    updated_at: Optional[str] = None


# --- Repositories ---
class ConnectRepoRequest(BaseModel):
    owner: str = Field(..., min_length=1, max_length=120)
    name: str = Field(..., min_length=1, max_length=200)
    auto_index: bool = True


class RepositoryResponse(BaseModel):
    id: str
    owner: str
    name: str
    full_name: str
    description: str
    default_branch: str
    is_private: bool
    language: str
    stars_count: int
    forks_count: int
    html_url: str
    last_commit_sha: str
    index_status: str
    index_progress: int
    index_error: str
    indexed_files_count: int
    indexed_chunks_count: int
    last_indexed_at: Optional[datetime] = None
    architecture_summary: Optional[Dict[str, Any]] = None
    created_at: datetime


class RepoFileNode(BaseModel):
    path: str
    language: str
    size_bytes: int
    line_count: int
    is_indexed: bool
    symbols_count: int = 0


class RepoFileContentResponse(BaseModel):
    path: str
    language: str
    size_bytes: int
    line_count: int
    content: str
    symbols: List[Dict[str, Any]]
    imports: List[str]


# --- Chat & RAG ---
class ChatRequest(BaseModel):
    message: str = Field(..., min_length=2, max_length=4000)
    conversation_id: Optional[str] = None
    top_k: int = Field(default=6, ge=1, le=15)


class CitationItem(BaseModel):
    file_path: str
    start_line: int
    end_line: int
    symbol_name: str = ""
    snippet: str = ""
    score: float = 0.0
    verified: bool = True


class ChatMessageResponse(BaseModel):
    id: str
    role: str
    content: str
    citations: List[CitationItem] = []
    agent_name: str = "rag_chat"
    created_at: datetime


class ChatResponse(BaseModel):
    conversation_id: str
    message: ChatMessageResponse


class ConversationSummary(BaseModel):
    id: str
    repository_id: str
    title: str
    created_at: datetime
    updated_at: datetime


# --- Reviews & Bugs ---
class ReviewRequest(BaseModel):
    scope: Literal["repository", "file", "function"] = "repository"
    target_path: str = ""
    target_symbol: str = ""


class ReviewFindingResponse(BaseModel):
    id: str
    severity: Literal["Critical", "High", "Medium", "Low", "Informational"]
    source: Literal["static_analysis", "ai_agent"]
    category: str
    title: str
    description: str
    file_path: str
    start_line: int
    end_line: int
    evidence: str
    suggested_fix: str


class CodeReviewResponse(BaseModel):
    id: str
    repository_id: str
    scope: str
    mode: str
    target_path: str
    target_symbol: str
    summary: str
    quality_score: float
    status: str
    findings: List[ReviewFindingResponse]
    created_at: datetime


# --- Documentation ---
class DocGenRequest(BaseModel):
    doc_type: Literal["readme", "architecture", "module", "setup"] = "readme"
    target_path: str = ""


class DocumentationResponse(BaseModel):
    id: str
    repository_id: str
    doc_type: str
    target_path: str
    title: str
    content_markdown: str
    created_at: datetime


# --- Test Generation ---
class TestGenRequest(BaseModel):
    file_path: str = Field(..., min_length=1, max_length=1024)
    function_name: str = Field(default="", max_length=255)


class GeneratedTestResponse(BaseModel):
    id: str
    repository_id: str
    file_path: str
    function_name: str
    language: str
    framework: str
    test_code: str
    edge_cases: List[str]
    execution_notice: str = (
        "Displayed for review only. DevPilot never executes untrusted repository code on the server."
    )
    created_at: datetime


# --- Architecture & History ---
class RepoAnalysisResponse(BaseModel):
    repository_id: str
    overview: str
    architecture_diagram_mermaid: str
    modules: List[Dict[str, Any]]
    dependency_edges: List[Dict[str, str]]
    tech_stack: List[str]
    entry_points: List[str]
    generated_by: str


class HistoryItem(BaseModel):
    id: str
    type: str
    title: str
    repository_id: Optional[str] = None
    status: str
    created_at: datetime
    metadata: Dict[str, Any] = {}
