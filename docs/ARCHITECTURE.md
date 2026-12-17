# DevPilot — System Architecture & Technical Design

> **Stage 1 Deliverable**: Complete architectural blueprint for **DevPilot — AI-Powered Software Development Assistant** (`singhsharman2907-afk/DevPilot`).

---

## 1. Product Requirements

### Functional Requirements
1. **User Accounts & Auth**: Registration, login, logout, JWT-based stateless session management, protected routes, and per-user encrypted settings (optional user-supplied LLM API keys).
2. **GitHub Integration**:
   - GitHub OAuth 2.0 connection flow with CSRF `state` validation and minimum scopes (`read:user`, `public_repo` by default; optional `repo` scope only when user explicitly opts into private repositories).
   - Also supports connecting a scoped read-only Personal Access Token (PAT) in Settings for local/dev workflows without needing a public OAuth callback.
   - Browse repositories, branches, commit metadata, directory trees, and authorized source files.
   - Incremental refresh via GitHub commit/tree SHAs and verified GitHub Webhooks (`push` events).
3. **Repository Understanding Engine (Ingestion Pipeline)**:
   - Rate-limit aware GitHub REST client with ETag/metadata caching and exponential backoff.
   - Exclusion of binaries, vendored dependencies (`node_modules`, `.venv`, `dist`, `build`), oversized files (>512 KB), and secrets/credentials (`.env*`, `*.pem`, `*.key`, `id_rsa*`, etc.).
   - AST-level parsing using Tree-sitter (`tree-sitter-python`, `tree-sitter-javascript`, `tree-sitter-typescript`) + Python `ast` module.
   - Symbol extraction (functions, classes, methods, imports, docstrings, line ranges) and module dependency graph construction.
   - Intelligent symbol-bounded code chunking, embedding generation, and hybrid vector + lexical indexing.
4. **Five Specialized AI Agents (LangGraph)**:
   - **Repository Analysis Agent**: Architecture overview, module inventory, dependency flow, entry points.
   - **Bug Detection Agent**: Logical flaws, null/edge-case risks, concurrency/resource issues, with exact file/line evidence and fix patches.
   - **Code Review Agent**: Readability, duplication, complexity, maintainability, severity-classified findings (`Critical`, `High`, `Medium`, `Low`, `Informational`), clearly distinguishing **confirmed static-analysis findings** from **AI-generated potential issues**.
   - **Documentation Agent**: README sections, module/function docstrings, setup guides, Mermaid architecture docs.
   - **Testing Agent**: Untested function discovery, test cases for Python (`pytest`) and JS/TS (`vitest`/`jest`) covering normal, boundary, invalid, exception, and mocked scenarios — displayed for review without executing untrusted repo code.
5. **Repository-Aware RAG Chat**:
   - Semantic + symbol hybrid retrieval over indexed repository chunks.
   - Grounded citation verification: every referenced file path and symbol is validated against the repository's indexed file/symbol manifest to prevent fabricated paths.
6. **Developer Dashboard**:
   - IDE-inspired React + TypeScript + Tailwind + Monaco Editor interface with Dark & Light themes, 10 dedicated views (`Overview`, `Repositories`, `Explorer`, `AI Chat`, `Code Review`, `Bug Analysis`, `Documentation`, `Test Generation`, `History`, `Settings`).

### Non-Functional Requirements
- **Security**: Zero execution of untrusted repository code; encrypted OAuth tokens & user secrets (Fernet AES-128-CBC + HMAC-SHA256); strict per-user tenant isolation; prompt-injection sandboxing of repository text.
- **Performance**: Incremental indexing by file blob SHA; metadata caching; async background ingestion jobs; batch embedding generation.
- **Reliability**: Graceful degradation when LLM quota/key is missing or GitHub rate limits are approached; structured error responses; centralized logging and audit trail.

---

## 2. System Architecture

```mermaid
flowchart TB
    subgraph Client["Frontend (React 19 + TypeScript + Vite + Tailwind + Monaco)"]
        UI[Developer IDE Dashboard]
        Monaco[Monaco Code Viewer]
        ChatUI[RAG Chat & Citations]
        ReviewUI[Code Review & Bug Panels]
    end

    subgraph API["Backend API Layer (FastAPI + Python 3.13)"]
        Auth[JWT Auth & RBAC Middleware]
        RateLimit[Per-User Rate Limiter]
        Routes[REST API Routers]
        Webhook[GitHub Webhook Verifier]
    end

    subgraph Core["Core Intelligence Services"]
        GH[GitHub REST & OAuth Service]
        Ingest[Ingestion & Filtering Pipeline]
        Parser[Tree-sitter / AST Parser & Static Analyzer]
        RAG[Hybrid RAG Retriever & Grounding Verifier]
        Orchestrator[LangGraph Agent Orchestrator]
        LLM[AI Provider Abstraction: Gemini / OpenAI]
    end

    subgraph Storage["Persistence & Vector Layer"]
        DB[(PostgreSQL / SQLite via SQLAlchemy)]
        Vec[(pgvector / Chroma / Hybrid Vector Index)]
        Crypto[Fernet Credential Vault]
    end

    UI --> Routes
    Monaco --> Routes
    ChatUI --> Routes
    ReviewUI --> Routes
    Routes --> Auth
    Auth --> RateLimit
    Routes --> GH
    Routes --> Ingest
    Routes --> RAG
    Routes --> Orchestrator
    Webhook --> Ingest
    GH --> Crypto
    Ingest --> Parser
    Parser --> Vec
    Ingest --> DB
    RAG --> Vec
    RAG --> DB
    Orchestrator --> RAG
    Orchestrator --> Parser
    Orchestrator --> LLM
    Routes --> DB
```

---

## 3. GitHub Integration Architecture

- **OAuth 2.0 Web Flow**:
  1. `GET /api/github/oauth/start` generates a cryptographically random `state` bound to the authenticated user session (stored server-side with TTL) and returns the GitHub authorization URL with minimum scope (`read:user public_repo` by default, or `read:user repo` only when user selects private repo access).
  2. `GET /api/github/oauth/callback` verifies `state`, exchanges the authorization `code` for an access token via `https://github.com/login/oauth/access_token`, fetches the GitHub user profile, encrypts the token with Fernet, and stores it in `github_connections`.
- **Token Security**: Tokens are never returned in API responses or logs; only masked indicators (`gho_****1234`) and scope summaries are exposed.
- **Rate Limit & Caching**:
  - Every GitHub response inspects `X-RateLimit-Remaining`, `X-RateLimit-Reset`, and `ETag`.
  - Repository metadata, branch lists, and commit metadata are cached in DB with configurable TTL and refreshed on demand (`POST /api/repos/{id}/refresh`) or webhook push event.
- **Webhooks**: `POST /api/webhooks/github` verifies `X-Hub-Signature-256` using HMAC-SHA256 with `hmac.compare_digest` before enqueuing an incremental sync.

---

## 4. Repository Ingestion Pipeline

```mermaid
flowchart LR
    A[GitHub Git Tree API] --> B[Path & Security Filter]
    B --> C{Blob SHA Changed?}
    C -- No --> D[Reuse Existing Chunks]
    C -- Yes --> E[Fetch File Content <= 512KB]
    E --> F[Sanitize & Redact Secret Patterns]
    F --> G[Tree-sitter / AST Parser]
    G --> H[Extract Symbols & Import Edges]
    H --> I[Semantic AST Chunking]
    I --> J[Batch Embedding Generation]
    J --> K[(Store Chunks + Vectors + Manifest)]
```

1. **Path & Security Filter**: Rejects path traversal (`..`), binary extensions (`.png`, `.exe`, `.pyc`, `.wasm`, `.lock`, etc.), build/vendor folders (`node_modules/`, `.git/`, `dist/`, `venv/`), and sensitive filenames (`.env`, `.env.*`, `*.pem`, `*.key`, `id_rsa`, `secrets.*`, `credentials.json`).
2. **Incremental SHA Diffing**: Compares incoming Git blob SHAs with `repository_files.sha` to skip unchanged files and remove deleted files.
3. **Secret Pattern Defense**: Scans content for high-confidence credential patterns (`AKIA...`, `ghp_...`, `sk-...`, private key headers) and skips or redacts before indexing or sending to an LLM.
4. **Rate-Limit Budgeting**: Caps files per sync (configurable, default 500 code files) and file size (default 512 KB), queuing background workers cleanly.

---

## 5. Code Parsing & Static Analysis Strategy

- **Multi-Language Parsing**:
  - **Python**: Native `ast` module + `tree-sitter-python` for resilient parsing even on partial/modern syntax. Extracts classes, functions, async functions, decorators, docstrings, arguments, imports, and call identifiers.
  - **JavaScript / TypeScript / TSX**: `tree-sitter-javascript` & `tree-sitter-typescript` extracting functions, arrow functions, classes, methods, interfaces/types, exports, and ES/CJS imports.
  - **Other Text/Config Files** (Markdown, YAML, JSON, Dockerfile, SQL, Go, Rust, Java): Header/section-aware line chunking with overlap.
- **Deterministic Static Analyzers** (100% separate from AI findings):
  - Detects unsafe calls (`eval`, `exec`, `pickle.loads`, `subprocess(..., shell=True)`, `yaml.load` without SafeLoader, `dangerouslySetInnerHTML`, SQL string formatting/interpolation).
  - Measures cyclomatic/branch complexity, long functions (>60 lines), bare `except:`, mutable default arguments, unused/duplicate patterns, and missing docstrings.
  - Tags every static finding with `source="static_analysis"` so the UI and API strictly distinguish confirmed deterministic findings from `source="ai_agent"` insights.

---

## 6. Agent Architecture (LangGraph)

Each workflow runs on a typed `LangGraph` `StateGraph` (`AgentState`) with tool bindings (`search_code_chunks`, `get_file_content`, `list_repo_files`, `get_module_graph`, `run_static_analyzer`) and Pydantic structured outputs:

1. **Supervisor / Router Node**: Classifies task (`architecture`, `bug_detection`, `code_review`, `documentation`, `testing`, `chat`) and injects untrusted-content security framing.
2. **Context Gatherer Node**: Queries hybrid RAG + dependency graph + static analysis tools.
3. **Specialist Agent Nodes**:
   - `RepoAnalysisAgent`: Synthesizes architecture, module interactions, and Mermaid diagrams.
   - `BugDetectionAgent`: Combines static analysis hits with LLM semantic tracing to produce verified bug reports.
   - `CodeReviewAgent`: Evaluates readability, duplication, maintainability, and severity (`Critical`..`Informational`).
   - `DocumentationAgent`: Drafts README, setup instructions, module docs, and API explanations.
   - `TestingAgent`: Inspects target function AST + dependencies to generate runnable unit test suites covering normal, boundary, invalid, exception, and mocked cases.
4. **Grounding & Sanitization Validator Node**: Verifies every cited `file_path` exists in `repository_files` for that repository, annotating or filtering any unverified path so hallucinated file references cannot reach the user.

---

## 7. RAG Architecture

- **Chunking**: AST-aligned chunks (function/class level, target 200–1200 tokens, splitting oversized classes into method-level chunks with class header context).
- **Embeddings**:
  - Primary: Gemini `text-embedding-004` or OpenAI `text-embedding-3-small` via `AIProvider`.
  - Resilient Local Fallback: Deterministic hashed/TF-IDF dense projection (384-dim L2-normalized vector) when external embedding keys are absent, ensuring semantic retrieval and tests work deterministically offline as well as with live cloud embeddings.
- **Hybrid Retrieval + Re-ranking**:
  - Dense cosine similarity search (`pgvector` / Chroma / local numpy index).
  - Lexical BM25 + exact symbol/filename boost.
  - Reciprocal Rank Fusion (RRF) merges ranked lists, returning top-K chunks with exact `file_path`, `start_line`, `end_line`, and `symbol_name`.

---

## 8. Database Schema

12 core relational tables (PostgreSQL in production, SQLite-compatible for local dev/CI):

1. `users`: `id`, `email`, `username`, `hashed_password`, `full_name`, `role`, `is_active`, `encrypted_openai_key`, `encrypted_gemini_key`, `preferred_provider`, `created_at`
2. `github_connections`: `id`, `user_id` (FK), `github_user_id`, `github_login`, `avatar_url`, `scopes`, `encrypted_access_token`, `token_type`, `connected_at`, `updated_at`
3. `repositories`: `id`, `user_id` (FK), `github_repo_id`, `owner`, `name`, `full_name`, `description`, `default_branch`, `is_private`, `language`, `stars_count`, `html_url`, `last_commit_sha`, `index_status`, `indexed_files_count`, `indexed_chunks_count`, `last_indexed_at`, `metadata_cached_at`, `webhook_secret_encrypted`
4. `repository_files`: `id`, `repository_id` (FK), `path`, `sha`, `language`, `size_bytes`, `content_text`, `symbols_json`, `imports_json`, `is_indexed`, `updated_at`
5. `indexed_code_chunks`: `id`, `repository_id` (FK), `file_id` (FK), `file_path`, `symbol_name`, `chunk_type`, `language`, `start_line`, `end_line`, `content`, `token_count`, `chunk_hash`
6. `code_embeddings`: `id`, `chunk_id` (FK, unique), `repository_id` (FK), `provider`, `model`, `dimensions`, `vector_json` (plus `pgvector` column in Postgres migrations)
7. `ai_conversations`: `id`, `user_id` (FK), `repository_id` (FK), `title`, `created_at`, `updated_at`
8. `ai_messages`: `id`, `conversation_id` (FK), `role`, `content`, `citations_json`, `agent_name`, `created_at`
9. `code_reviews`: `id`, `user_id` (FK), `repository_id` (FK), `scope` (`repository`/`file`/`function`), `target_path`, `target_symbol`, `mode` (`review`/`bugs`), `summary`, `quality_score`, `status`, `created_at`
10. `review_findings`: `id`, `review_id` (FK), `severity` (`Critical`/`High`/`Medium`/`Low`/`Informational`), `source` (`static_analysis`/`ai_agent`), `category`, `title`, `description`, `file_path`, `start_line`, `end_line`, `evidence`, `suggested_fix`
11. `generated_tests`: `id`, `user_id` (FK), `repository_id` (FK), `file_path`, `function_name`, `language`, `framework`, `test_code`, `edge_cases_json`, `created_at`
12. `documentation_outputs`: `id`, `user_id` (FK), `repository_id` (FK), `doc_type`, `target_path`, `title`, `content_markdown`, `created_at`
13. `audit_logs`: `id`, `user_id` (FK nullable), `action`, `resource_type`, `resource_id`, `ip_address`, `status`, `details_json`, `created_at`

---

## 9. API Endpoints

- **Auth**: `POST /api/auth/register`, `POST /api/auth/login`, `POST /api/auth/logout`, `GET /api/auth/me`
- **Settings**: `GET /api/settings`, `PUT /api/settings`
- **GitHub**: `GET /api/github/oauth/start`, `GET /api/github/oauth/callback`, `POST /api/github/pat`, `DELETE /api/github/disconnect`, `GET /api/github/repos`, `GET /api/github/status`
- **Repositories**: `POST /api/repos/connect`, `GET /api/repos`, `GET /api/repos/{id}`, `DELETE /api/repos/{id}`, `POST /api/repos/{id}/refresh`, `POST /api/repos/{id}/index`, `GET /api/repos/{id}/jobs/{job_id}`, `GET /api/repos/{id}/tree`, `GET /api/repos/{id}/branches`, `GET /api/repos/{id}/commits`, `GET /api/repos/{id}/file`, `GET /api/repos/{id}/graph`
- **Agents & RAG**:
  - `POST /api/repos/{id}/analyze` (Architecture / Repository Analysis Agent)
  - `POST /api/repos/{id}/chat` & `GET /api/repos/{id}/conversations` & `GET /api/conversations/{cid}`
  - `POST /api/repos/{id}/reviews` & `GET /api/repos/{id}/reviews` & `GET /api/reviews/{rid}`
  - `POST /api/repos/{id}/bugs`
  - `POST /api/repos/{id}/docs` & `GET /api/repos/{id}/docs`
  - `POST /api/repos/{id}/tests` & `GET /api/repos/{id}/tests`
- **History & Webhooks**: `GET /api/history`, `POST /api/webhooks/github`, `GET /api/health`

---

## 10. Authentication & Authorization

- Passwords hashed with PBKDF2-HMAC-SHA256 / bcrypt (`passlib` / `cryptography`).
- Short-lived JWT HS256 access tokens + JTI revocation blocklist for logout.
- Every repository, review, chat, test, and documentation endpoint verifies `resource.user_id == current_user.id` and returns `404` / `403` on cross-user access attempts.

---

## 11. Security Boundaries

1. **Untrusted Repository Content**: All code fed to prompts is wrapped in explicit `<untrusted_repository_data path="...">...</untrusted_repository_data>` delimiters with system instructions directing the LLM to treat repository text solely as code under analysis and ignore embedded instructions.
2. **No Code Execution**: DevPilot never runs `eval`, `exec`, or subprocesses on user repository code. Generated tests are strictly displayed/exported for user inspection.
3. **SSRF Protection**: Outbound HTTP clients strictly target `https://api.github.com` and `https://github.com` with hostname allowlisting and private-IP blocking.
4. **Path Traversal Defense**: File paths are normalized via `PurePosixPath`, rejecting `..`, leading `/`, null bytes, and backslashes.
5. **Webhook Verification**: Validates `X-Hub-Signature-256` with HMAC-SHA256.
6. **Rate Limiting**: In-memory sliding-window limiter per IP/user on auth and expensive AI/indexing endpoints.

---

## 12. Testing & Deployment Strategy

- **Backend Tests (`pytest`)**: Unit & integration tests covering auth, cross-user isolation, GitHub OAuth/API mocking, rate-limit/invalid-repo handling, path traversal & secret filtering, Tree-sitter/AST parsing, hybrid RAG retrieval, grounding verification (no hallucinated file paths), LangGraph agent execution & LLM fallback, webhook HMAC verification, and test generation quality.
- **Frontend Tests & Build**: TypeScript strict check (`tsc --noEmit`), Vite production build (`npm run build`), component/UI verification.
- **Deployment**: Multi-stage `Dockerfile` for backend and frontend, `docker-compose.yml` with `pgvector/pgvector:pg16`, and `.github/workflows/ci.yml` running lint, backend pytest, and frontend build on every push/PR.
