# DevPilot — AI-Powered Software Development Assistant

**Repository:** [`singhsharman2907-afk/DevPilot`](https://github.com/singhsharman2907-afk/DevPilot)

DevPilot is a full-stack, repository-aware AI software engineering platform that connects to GitHub repositories, parses source code into AST-aligned semantic chunks, builds module dependency graphs, and orchestrates five specialized LangGraph AI agents alongside deterministic static analysis and hybrid RAG retrieval.

---

## Key Features

- **Minimum-Scope GitHub Integration**: Connect via GitHub OAuth 2.0 (`read:user public_repo` by default; optional `repo` for private repos) or a scoped read-only Personal Access Token, or attach any public repository directly by `owner/name`.
- **Repository Understanding Engine**: Incremental SHA-diff ingestion pipeline that excludes binaries, lockfiles, oversized files, and sensitive credentials (`.env*`, `*.pem`, `*.key`), redacts accidental secret tokens, parses Python/JavaScript/TypeScript via **Tree-sitter + Python AST**, constructs module dependency graphs, and indexes dense + lexical vectors.
- **Five Specialized LangGraph AI Agents**:
  1. **Repository Analysis Agent** — Maps project modules, entry points, tech stack, and Mermaid architecture diagrams.
  2. **Bug Detection Agent** — Combines deterministic AST/regex static analysis with LLM bug hunting, citing exact file/line evidence and fixes.
  3. **Code Review Agent** — Repository-, file-, or function-scoped reviews classified by severity (`Critical` → `Informational`), strictly separating **Confirmed Static Analysis** from **AI Potential Issues**.
  4. **Documentation Agent** — Generates README sections, architecture guides, setup instructions, and module docs.
  5. **Testing Agent** — Generates `pytest`, `vitest`, and `jest` suites covering normal, boundary, invalid, exception, and mocked cases — displayed for review only without executing untrusted code.
- **Grounded Repository Chat (Hybrid RAG)**: Combines dense cosine similarity with BM25 lexical & symbol-name ranking via Reciprocal Rank Fusion (RRF), backed by an anti-hallucination manifest gate so fabricated file paths cannot be cited.
- **IDE-Inspired Developer Dashboard**: React 19 + TypeScript + Tailwind CSS + **Monaco Editor** with Dark & Light modes across 10 focused workspace views.

---

## Screenshot

![DevPilot Dashboard Overview](docs/screenshots/dashboard_overview.png)

---

## System Architecture

```mermaid
flowchart TB
    subgraph Client["Frontend (React + TypeScript + Vite + Tailwind + Monaco)"]
        UI[Developer IDE Dashboard]
        Monaco[Monaco Source & Test Viewer]
        ChatUI[Grounded RAG Chat]
    end

    subgraph API["Backend API (FastAPI + Python 3.12+)"]
        Auth[JWT Auth + JTI Revocation]
        RateLimit[Sliding-Window Rate Limiter]
        Routers[REST API Routers]
        Webhook[HMAC-SHA256 Webhook Verifier]
    end

    subgraph Engine["Intelligence & Ingestion Services"]
        GH[GitHub OAuth & REST Client]
        Ingest[Incremental SHA Ingestion & Secret Filter]
        Parser[Tree-sitter / Python AST + Static Analyzer]
        RAG[Hybrid Dense + BM25 RAG & Grounding Gate]
        LangGraph[LangGraph 5-Agent Orchestrator]
        AI[AI Provider Abstraction: Gemini / OpenAI]
    end

    subgraph Storage["Persistence & Encryption"]
        DB[(PostgreSQL + pgvector / SQLite)]
        Vault[Fernet Credential Vault]
    end

    UI --> Routers
    Monaco --> Routers
    ChatUI --> Routers
    Routers --> Auth
    Auth --> RateLimit
    Routers --> GH
    Routers --> Ingest
    Routers --> RAG
    Routers --> LangGraph
    Webhook --> Ingest
    GH --> Vault
    Ingest --> Parser
    Parser --> DB
    RAG --> DB
    LangGraph --> RAG
    LangGraph --> Parser
    LangGraph --> AI
```

---

## Technology Stack

| Layer | Technologies |
| :--- | :--- |
| **Frontend** | React 19, TypeScript, Vite 6, Tailwind CSS v4, `@monaco-editor/react`, `lucide-react`, `react-markdown` |
| **Backend** | Python 3.12, FastAPI, SQLAlchemy 2 (Async), Pydantic v2, PyJWT, Cryptography (Fernet), HTTPX |
| **AI & Agents** | LangGraph, LangChain Core, `langchain-google-genai` (Gemini), `langchain-openai` (OpenAI) |
| **Code Intelligence** | `tree-sitter`, `tree-sitter-python`, `tree-sitter-javascript`, `tree-sitter-typescript`, Python `ast` |
| **Database** | PostgreSQL (`pgvector`) for production; SQLite (`aiosqlite`) supported out-of-the-box for local dev/testing |
| **Infrastructure & QA** | Docker, Docker Compose, GitHub Actions CI, Pytest, Ruff |

---

## Installation Instructions

### Prerequisites
- Python 3.12+
- Node.js 20+ and npm
- Optional: Docker & Docker Compose (for PostgreSQL + `pgvector` deployment)

### 1. Clone and Configure Environment

```bash
git clone https://github.com/singhsharman2907-afk/DevPilot.git
cd DevPilot
cp .env.example .env
```

### 2. Backend Setup

```bash
cd backend
python -m venv .venv
# Windows: .venv\Scripts\activate
# macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

### 3. Frontend Setup

```bash
cd frontend
npm install
npm run dev
```

Open `http://localhost:5173` in your browser.

---

## Environment Configuration

See [`.env.example`](.env.example) for all available options:

- `SECRET_KEY`: Signing key for HS256 JWT tokens (32+ random characters).
- `ENCRYPTION_KEY`: Optional 32-byte URL-safe base64 Fernet key for encrypting stored GitHub tokens & user API keys (falls back to SHA-256 derivation of `SECRET_KEY` in local dev).
- `DATABASE_URL`: Defaults to `sqlite+aiosqlite:///./devpilot.db`; set `postgresql+asyncpg://...` for PostgreSQL.
- `GEMINI_API_KEY` / `OPENAI_API_KEY`: Optional server-wide LLM credentials (users may also store personal encrypted keys in **Settings**).
- `GITHUB_CLIENT_ID`, `GITHUB_CLIENT_SECRET`, `GITHUB_REDIRECT_URI`: GitHub OAuth App settings.
- `GITHUB_WEBHOOK_SECRET`: Secret used to validate `X-Hub-Signature-256` on `POST /api/webhooks/github`.

---

## GitHub OAuth Setup

1. Navigate to **GitHub Settings → Developer settings → OAuth Apps → New OAuth App**.
2. Set **Homepage URL** to `http://localhost:5173`.
3. Set **Authorization callback URL** to `http://localhost:8000/api/github/oauth/callback`.
4. Copy the **Client ID** and **Client Secret** into `.env` (`GITHUB_CLIENT_ID`, `GITHUB_CLIENT_SECRET`).
5. DevPilot requests `read:user public_repo` by default and only asks for `repo` if the user explicitly opts into private repositories. Users can also connect with a scoped read-only Personal Access Token directly from the **Repositories** view.

---

## API Documentation

Interactive OpenAPI / Swagger docs are served at `http://localhost:8000/docs` when the backend runs.

| Group | Endpoints |
| :--- | :--- |
| **Auth** | `POST /api/auth/register`, `POST /api/auth/login`, `POST /api/auth/logout`, `GET /api/auth/me` |
| **Settings** | `GET /api/settings`, `PUT /api/settings` |
| **GitHub** | `GET /api/github/status`, `GET /api/github/oauth/start`, `GET /api/github/oauth/callback`, `POST /api/github/pat`, `DELETE /api/github/disconnect`, `GET /api/github/repos` |
| **Repositories** | `POST /api/repos/connect`, `GET /api/repos`, `GET /api/repos/{id}`, `DELETE /api/repos/{id}`, `POST /api/repos/{id}/refresh`, `POST /api/repos/{id}/index`, `GET /api/repos/{id}/tree`, `GET /api/repos/{id}/file`, `GET /api/repos/{id}/branches`, `GET /api/repos/{id}/commits`, `GET /api/repos/{id}/graph` |
| **Agents & RAG** | `POST /api/repos/{id}/analyze`, `POST /api/repos/{id}/chat`, `GET /api/repos/{id}/conversations`, `GET /api/conversations/{cid}/messages`, `POST /api/repos/{id}/reviews`, `POST /api/repos/{id}/bugs`, `GET /api/repos/{id}/reviews`, `POST /api/repos/{id}/docs`, `GET /api/repos/{id}/docs`, `POST /api/repos/{id}/tests`, `GET /api/repos/{id}/tests` |
| **Audit & Webhooks** | `GET /api/history`, `POST /api/webhooks/github`, `GET /api/health` |

---

## Agent Workflow

```mermaid
flowchart LR
    Start([User Request]) --> Gather[Gather Context: RAG + Static Analyzer + Manifest + Graph]
    Gather --> Route{Task Router}
    Route -- architecture --> A1[Repository Analysis Agent]
    Route -- bugs --> A2[Bug Detection Agent]
    Route -- review --> A3[Code Review Agent]
    Route -- documentation --> A4[Documentation Agent]
    Route -- testing --> A5[Testing Agent]
    Route -- chat --> A6[RAG Chat Agent]
    A1 & A2 & A3 & A4 & A5 & A6 --> Gate[Grounding & Manifest Validator]
    Gate --> Done([Verified Output])
```

All repository code sent to AI models is wrapped inside `<untrusted_repository_data path="...">...</untrusted_repository_data>` delimiters with strict system instructions treating repository text as untrusted data.

---

## RAG Implementation

1. **AST-Aligned Chunking**: Python (`ast` + `tree-sitter-python`) and JS/TS (`tree-sitter-javascript`, `tree-sitter-typescript`) files are split at function, method, and class boundaries with module-header context.
2. **Embeddings**: Uses Gemini `text-embedding-004` or OpenAI `text-embedding-3-small` when configured, with a deterministic 384-dimensional L2-normalized token/sub-identifier hash projection fallback for offline or key-free environments.
3. **Hybrid Retrieval**: Combines dense cosine similarity with BM25 lexical + symbol/path matching via Reciprocal Rank Fusion (RRF).
4. **Anti-Hallucination Gate**: Validates every returned file reference against `repository_files` before returning answers or review findings.

---

## Testing Instructions

### Backend Lint & Tests

```bash
cd backend
ruff check app tests
pytest -v
```

### Frontend Type-Check & Production Build

```bash
cd frontend
npm run build
```

---

## Deployment Instructions

Deploy the full stack (PostgreSQL with `pgvector`, FastAPI backend, Nginx-served React frontend) using Docker Compose:

```bash
cp .env.example .env
# Populate SECRET_KEY, ENCRYPTION_KEY, and optional OAuth/LLM keys in .env
docker compose up --build -d
```

- Frontend: `http://localhost:5173`
- Backend API: `http://localhost:8000`

---

## Known Limitations

- **External LLM Keys Optional**: Without a Gemini or OpenAI API key configured (either in `.env` or per-user **Settings**), DevPilot still performs full GitHub sync, Tree-sitter/AST parsing, static security/quality analysis, hybrid RAG retrieval, dependency graph analysis, and test scaffolding, but natural-language synthesis requires an LLM key.
- **File Count Budget**: Default ingestion caps indexing at `MAX_REPO_FILES=500` and `MAX_FILE_SIZE_BYTES=524288` per repository to protect GitHub API rate limits and memory budgets.
- **Static Test Display**: Generated unit tests are intentionally never executed on the DevPilot server to preserve strict sandboxing against untrusted repository code.
- **In-Memory OAuth State & Rate Limiter**: Single-node in-memory stores are used for OAuth CSRF states and sliding-window rate limiting; multi-replica production deployments should back these with Redis.
