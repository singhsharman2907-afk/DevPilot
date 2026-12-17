"""Tests for GitHub integration, error handling, ingestion filtering, SHA diffing, and Tree-sitter/AST."""

from __future__ import annotations

import base64

import httpx
import pytest
from sqlalchemy import select

from app.db.models import Repository, RepositoryFile
from app.db.session import get_session_factory
from app.services.code_parser import parse_source_file, run_static_analysis
from app.services.github_service import (
    GitHubNotFoundError,
    GitHubPermissionError,
    GitHubRateLimitError,
    GitHubService,
)
from app.services.ingestion import index_repository_contents, is_sensitive_or_ignored_path, redact_secrets
from tests.conftest import register_and_login


@pytest.mark.asyncio
async def test_github_oauth_minimum_scopes_and_state_validation(client):
    token, _ = await register_and_login(client)

    # Default requests minimal read:user public_repo scope
    start = await client.get("/api/github/oauth/start", headers={"Authorization": f"Bearer {token}"})
    assert start.status_code == 200
    auth_url = start.json()["authorize_url"]
    assert "public_repo" in auth_url
    assert "delete_repo" not in auth_url

    # Invalid OAuth state rejected
    bad_cb = await client.get("/api/github/oauth/callback?code=abc&state=forged_state")
    assert bad_cb.status_code == 400


@pytest.mark.asyncio
async def test_github_service_errors_invalid_private_and_rate_limit():
    def handler(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if path == "/repos/missing/repo":
            return httpx.Response(404, json={"message": "Not Found"})
        if path == "/repos/org/private":
            return httpx.Response(403, json={"message": "Resource not accessible"})
        if path == "/repos/org/ratelimited":
            return httpx.Response(
                403,
                json={"message": "API rate limit exceeded"},
                headers={"X-RateLimit-Remaining": "0", "X-RateLimit-Reset": "1800000000"},
            )
        if path == "/repos/octocat/demo":
            return httpx.Response(
                200,
                json={
                    "id": 101,
                    "name": "demo",
                    "full_name": "octocat/demo",
                    "owner": {"login": "octocat"},
                    "default_branch": "main",
                    "private": False,
                    "language": "Python",
                },
            )
        return httpx.Response(404)

    gh = GitHubService(transport=httpx.MockTransport(handler))

    with pytest.raises(GitHubNotFoundError):
        await gh.get_repository("missing", "repo")

    with pytest.raises(GitHubPermissionError):
        await gh.get_repository("org", "private")

    with pytest.raises(GitHubRateLimitError):
        await gh.get_repository("org", "ratelimited")

    meta = await gh.get_repository("octocat", "demo")
    assert meta["full_name"] == "octocat/demo"


def test_ingestion_filtering_secrets_and_parsing_multilang():
    # Binary, vendor, lockfiles, and secrets excluded
    assert is_sensitive_or_ignored_path(".env")[0] is True
    assert is_sensitive_or_ignored_path("certs/private.pem")[0] is True
    assert is_sensitive_or_ignored_path("node_modules/react/index.js")[0] is True
    assert is_sensitive_or_ignored_path("assets/logo.png")[0] is True
    assert is_sensitive_or_ignored_path("big.py", size_bytes=900_000)[0] is True
    assert is_sensitive_or_ignored_path("src/auth.py", size_bytes=1200)[0] is False
    assert is_sensitive_or_ignored_path(".env.example", size_bytes=200)[0] is False

    # Secret pattern redaction
    redacted = redact_secrets("token = 'ghp_1234567890abcdef1234567890abcdef'")
    assert "ghp_" not in redacted
    assert "[REDACTED_GITHUB_TOKEN]" in redacted

    # Python AST + Tree-sitter parsing
    py_code = '''
import os
from fastapi import APIRouter

def authenticate_user(username: str, items=[]):
    """Authenticate a user."""
    return eval(username)
'''
    py_parsed = parse_source_file("app/auth.py", py_code)
    assert py_parsed.language == "python"
    assert any(s.name == "authenticate_user" for s in py_parsed.symbols)
    assert "fastapi" in py_parsed.imports
    assert len(py_parsed.chunks) >= 1

    # Static analysis detects eval() and mutable default
    static_hits = run_static_analysis([{"path": "app/auth.py", "language": "python", "content": py_code}])
    titles = [h.title for h in static_hits]
    assert any("eval()" in t for t in titles)
    assert any("Mutable default" in t for t in titles)

    # TypeScript Tree-sitter parsing
    ts_code = '''
import { api } from "./client";

export class AuthService {
  login(user: string): boolean {
    return Boolean(user);
  }
}

export const verifyToken = (token: string): boolean => token.length > 10;
'''
    ts_parsed = parse_source_file("src/auth.ts", ts_code)
    assert ts_parsed.language == "typescript"
    sym_names = [s.name for s in ts_parsed.symbols]
    assert "AuthService" in sym_names
    assert "AuthService.login" in sym_names
    assert "verifyToken" in sym_names
    assert "./client" in ts_parsed.imports


@pytest.mark.asyncio
async def test_incremental_indexing_sha_diffing_and_dependency_graph(client):
    _, user = await register_and_login(client)

    tree_files = {
        "app/main.py": base64.b64encode(b"from app.db import get_db\n\ndef start_app():\n    return get_db()\n").decode(),
        "app/db.py": base64.b64encode(b"def get_db():\n    return 'sqlite'\n").decode(),
        ".env": base64.b64encode(b"SECRET=should_be_ignored\n").decode(),
    }
    fetch_counts = {"app/main.py": 0, "app/db.py": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        p = request.url.path
        if p.endswith("/commits"):
            return httpx.Response(200, json=[{"sha": "commit_sha_1", "commit": {"message": "init", "author": {"name": "dev"}}}])
        if "/git/trees/" in p:
            return httpx.Response(
                200,
                json={
                    "tree": [
                        {"path": "app/main.py", "type": "blob", "sha": "sha_main_v1", "size": 70},
                        {"path": "app/db.py", "type": "blob", "sha": "sha_db_v1", "size": 40},
                        {"path": ".env", "type": "blob", "sha": "sha_env", "size": 25},
                    ]
                },
            )
        if "/contents/" in p:
            rel = p.split("/contents/", 1)[1]
            if rel in fetch_counts:
                fetch_counts[rel] += 1
            return httpx.Response(200, json={"encoding": "base64", "content": tree_files[rel]})
        return httpx.Response(404, json={"message": "Not Found"})

    gh = GitHubService(transport=httpx.MockTransport(handler))
    factory = get_session_factory()
    async with factory() as db:
        repo = Repository(
            user_id=user["id"],
            owner="octocat",
            name="sample",
            full_name="octocat/sample",
            default_branch="main",
        )
        db.add(repo)
        await db.commit()
        await db.refresh(repo)

        await index_repository_contents(db, repo, None, gh)
        assert repo.index_status == "completed"
        assert repo.indexed_files_count == 2  # .env excluded!
        assert fetch_counts["app/main.py"] == 1
        assert fetch_counts["app/db.py"] == 1
        edges = (repo.dependency_graph_json or {}).get("edges", [])
        assert any(e["source"] == "app/main.py" and e["target"] == "app/db.py" for e in edges)

        # Second run with identical SHAs should NOT re-fetch blobs (incremental skip!)
        await index_repository_contents(db, repo, None, gh)
        assert fetch_counts["app/main.py"] == 1
        assert fetch_counts["app/db.py"] == 1

        stored_paths = (
            await db.scalars(select(RepositoryFile.path).where(RepositoryFile.repository_id == repo.id))
        ).all()
        assert ".env" not in stored_paths
        assert set(stored_paths) == {"app/main.py", "app/db.py"}
