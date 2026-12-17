"""DevPilot FastAPI Application Entry Point."""

from __future__ import annotations

from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.api.routers import auth, github, history, intelligence, repos, settings, webhooks
from app.core.config import get_settings
from app.core.logging import get_logger, setup_logging
from app.db.session import close_db, init_db

cfg = get_settings()
setup_logging(debug=cfg.debug)
logger = get_logger(__name__)


@asynccontextmanager
async def lifespan(_app: FastAPI):
    logger.info("Starting %s (%s)", cfg.app_name, cfg.app_env)
    await init_db()
    yield
    await close_db()
    logger.info("Shutting down %s", cfg.app_name)


app = FastAPI(
    title="DevPilot — AI-Powered Software Development Assistant",
    version="1.0.0",
    description="Repository-aware AI engineering platform powered by LangGraph, Tree-sitter, and Hybrid RAG.",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=cfg.cors_origin_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.middleware("http")
async def security_headers_middleware(request: Request, call_next):
    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    return response


@app.exception_handler(Exception)
async def global_exception_handler(request: Request, exc: Exception):
    logger.exception("Unhandled error on %s %s: %s", request.method, request.url.path, exc)
    return JSONResponse(
        status_code=500,
        content={"detail": "An internal server error occurred."},
    )


app.include_router(auth.router)
app.include_router(settings.router)
app.include_router(github.router)
app.include_router(repos.router)
app.include_router(intelligence.router)
app.include_router(history.router)
app.include_router(webhooks.router)


@app.get("/api/health", tags=["Health"])
async def health_check() -> dict[str, str]:
    return {"status": "healthy", "service": cfg.app_name, "version": "1.0.0"}
