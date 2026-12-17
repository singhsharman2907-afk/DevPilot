"""Repository ingestion pipeline: filtering, secret redaction, incremental SHA diffing, parsing, and vector indexing."""

from __future__ import annotations

import asyncio
import re
from datetime import datetime, timezone
from pathlib import PurePosixPath
from typing import Any, Dict, List, Optional

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.logging import get_logger
from app.core.security import decrypt_secret, sanitize_repo_path
from app.db.models import (
    CodeEmbedding,
    GitHubConnection,
    IndexedCodeChunk,
    Repository,
    RepositoryFile,
    User,
)
from app.db.session import get_session_factory
from app.services.ai_provider import generate_embeddings
from app.services.code_parser import parse_source_file
from app.services.github_service import GitHubService

logger = get_logger(__name__)

IGNORED_DIRS = {
    ".git",
    "node_modules",
    "__pycache__",
    ".venv",
    "venv",
    "env",
    "dist",
    "build",
    ".next",
    ".nuxt",
    "coverage",
    ".pytest_cache",
    ".mypy_cache",
    ".ruff_cache",
    "target",
    "vendor",
}

BINARY_OR_IRRELEVANT_EXTS = {
    ".png",
    ".jpg",
    ".jpeg",
    ".gif",
    ".webp",
    ".ico",
    ".svg",
    ".pdf",
    ".zip",
    ".tar",
    ".gz",
    ".7z",
    ".rar",
    ".exe",
    ".dll",
    ".so",
    ".dylib",
    ".bin",
    ".wasm",
    ".pyc",
    ".pyo",
    ".class",
    ".jar",
    ".woff",
    ".woff2",
    ".ttf",
    ".eot",
    ".mp4",
    ".mp3",
    ".wav",
    ".sqlite",
    ".db",
    ".lock",
}

SENSITIVE_FILENAMES = {
    ".env",
    ".env.local",
    ".env.production",
    ".env.development",
    "credentials.json",
    "secrets.json",
    "secrets.yaml",
    "secrets.yml",
    "id_rsa",
    "id_ed25519",
    ".npmrc",
    ".pypirc",
}

SENSITIVE_EXTS = {".pem", ".key", ".p12", ".pfx", ".jks", ".keystore"}

SECRET_REGEXES = [
    (re.compile(r"(ghp_[A-Za-z0-9]{20,}|gho_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,})"), "[REDACTED_GITHUB_TOKEN]"),
    (re.compile(r"(sk-[A-Za-z0-9_-]{20,})"), "[REDACTED_API_KEY]"),
    (re.compile(r"(AIza[0-9A-Za-z\-_]{30,})"), "[REDACTED_GOOGLE_KEY]"),
    (re.compile(r"(AKIA[0-9A-Z]{16})"), "[REDACTED_AWS_ACCESS_KEY]"),
    (re.compile(r"-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----[\s\S]*?-----END [A-Z ]*PRIVATE KEY-----"), "[REDACTED_PRIVATE_KEY]"),
]


def is_sensitive_or_ignored_path(raw_path: str, size_bytes: int = 0) -> tuple[bool, str]:
    """Check if a path should be excluded due to security rules, binary type, vendor folder, or size."""
    try:
        path = sanitize_repo_path(raw_path)
    except ValueError:
        return True, "invalid_path"

    cfg = get_settings()
    if size_bytes > cfg.max_file_size_bytes:
        return True, "exceeds_size_limit"

    posix = PurePosixPath(path)
    parts_lower = [p.lower() for p in posix.parts]
    if any(part in IGNORED_DIRS for part in parts_lower[:-1]):
        return True, "ignored_directory"

    name_lower = posix.name.lower()
    if name_lower in SENSITIVE_FILENAMES or name_lower.startswith(".env."):
        if name_lower != ".env.example":
            return True, "sensitive_file"

    suffix_lower = posix.suffix.lower()
    if suffix_lower in SENSITIVE_EXTS:
        return True, "sensitive_extension"
    if suffix_lower in BINARY_OR_IRRELEVANT_EXTS:
        return True, "binary_or_irrelevant"
    if name_lower in ("package-lock.json", "yarn.lock", "pnpm-lock.yaml", "poetry.lock", "uv.lock"):
        return True, "lockfile"

    return False, ""


def redact_secrets(text: str) -> str:
    """Redact accidental secret patterns before indexing or passing to LLMs."""
    cleaned = text
    for pattern, replacement in SECRET_REGEXES:
        cleaned = pattern.sub(replacement, cleaned)
    return cleaned


def build_dependency_graph(files: List[RepositoryFile]) -> Dict[str, Any]:
    """Compute a repository module dependency graph from parsed imports."""
    path_set = {f.path for f in files}
    stem_to_paths: Dict[str, List[str]] = {}
    for p in path_set:
        stem = PurePosixPath(p).with_suffix("").as_posix().replace("/", ".")
        stem_to_paths.setdefault(stem, []).append(p)
        short = PurePosixPath(p).stem
        stem_to_paths.setdefault(short, []).append(p)

    nodes = [
        {
            "id": f.path,
            "language": f.language,
            "symbols_count": len(f.symbols_json or []),
            "line_count": f.line_count,
        }
        for f in files
    ]
    edges: List[Dict[str, str]] = []
    seen_edges: set[tuple[str, str]] = set()

    for f in files:
        for imp in f.imports_json or []:
            normalized = imp.lstrip("./").replace("/", ".")
            targets = stem_to_paths.get(normalized) or stem_to_paths.get(normalized.split(".")[-1], [])
            for target in targets:
                if target != f.path and (f.path, target) not in seen_edges:
                    seen_edges.add((f.path, target))
                    edges.append({"source": f.path, "target": target, "import": imp})

    return {"nodes": nodes, "edges": edges}


async def index_repository_contents(
    db: AsyncSession,
    repository: Repository,
    user: Optional[User],
    github_service: GitHubService,
    token: str = "",
    preloaded_files: Optional[List[Dict[str, Any]]] = None,
) -> Repository:
    """Ingest and index repository files with incremental SHA diffing and vector embeddings."""
    cfg = get_settings()
    repository.index_status = "indexing"
    repository.index_progress = 5
    repository.index_error = ""
    await db.commit()

    try:
        file_entries: List[Dict[str, Any]] = []

        if preloaded_files is not None:
            for item in preloaded_files:
                ignored, _ = is_sensitive_or_ignored_path(item["path"], len(item.get("content", "").encode("utf-8")))
                if not ignored:
                    file_entries.append(
                        {
                            "path": sanitize_repo_path(item["path"]),
                            "sha": item.get("sha", ""),
                            "size": len(item.get("content", "").encode("utf-8")),
                            "content": item.get("content", ""),
                        }
                    )
        else:
            commits = await github_service.list_commits(
                repository.owner, repository.name, branch=repository.default_branch, token=token, per_page=1
            )
            latest_sha = commits[0]["sha"] if commits else repository.default_branch
            repository.last_commit_sha = latest_sha

            tree_data = await github_service.get_git_tree(
                repository.owner, repository.name, ref=latest_sha, token=token
            )
            blobs = [
                entry
                for entry in tree_data.get("tree", [])
                if entry.get("type") == "blob"
            ]

            filtered_blobs: List[Dict[str, Any]] = []
            for blob in blobs:
                bpath = blob.get("path", "")
                bsize = int(blob.get("size") or 0)
                ignored, _ = is_sensitive_or_ignored_path(bpath, bsize)
                if not ignored:
                    filtered_blobs.append(
                        {
                            "path": sanitize_repo_path(bpath),
                            "sha": blob.get("sha", ""),
                            "size": bsize,
                        }
                    )

            # Prioritize code files over docs/configs and enforce max_repo_files limit
            filtered_blobs = filtered_blobs[: cfg.max_repo_files]
            file_entries = filtered_blobs

        repository.index_progress = 20
        await db.commit()

        existing_files = (
            await db.scalars(select(RepositoryFile).where(RepositoryFile.repository_id == repository.id))
        ).all()
        existing_by_path: Dict[str, RepositoryFile] = {ef.path: ef for ef in existing_files}
        incoming_paths = {e["path"] for e in file_entries}

        # Delete removed files
        for old_path, old_file in existing_by_path.items():
            if old_path not in incoming_paths:
                await db.delete(old_file)

        new_chunks_buffer: List[tuple[IndexedCodeChunk, str]] = []
        total = max(1, len(file_entries))

        for idx, entry in enumerate(file_entries):
            path = entry["path"]
            sha = entry.get("sha", "")
            existing = existing_by_path.get(path)

            # Incremental SHA skip if content already indexed with matching SHA
            if existing is not None and sha and existing.sha == sha and existing.is_indexed:
                continue

            raw_content = entry.get("content")
            if raw_content is None:
                raw_content = await github_service.get_file_content(
                    repository.owner,
                    repository.name,
                    path,
                    ref=repository.last_commit_sha or repository.default_branch,
                    token=token,
                )
                # Respect secondary rate limits slightly for large repos
                if idx > 0 and idx % 20 == 0:
                    await asyncio.sleep(0.05)

            clean_content = redact_secrets(raw_content)
            parsed = parse_source_file(path, clean_content)
            line_count = len(clean_content.splitlines())

            if existing is None:
                repo_file = RepositoryFile(
                    repository_id=repository.id,
                    path=path,
                    sha=sha,
                    language=parsed.language,
                    size_bytes=len(clean_content.encode("utf-8", errors="ignore")),
                    line_count=line_count,
                    content_text=clean_content,
                    symbols_json=[s.to_dict() for s in parsed.symbols],
                    imports_json=parsed.imports,
                    is_indexed=True,
                )
                db.add(repo_file)
                await db.flush()
            else:
                await db.execute(delete(IndexedCodeChunk).where(IndexedCodeChunk.file_id == existing.id))
                existing.sha = sha
                existing.language = parsed.language
                existing.size_bytes = len(clean_content.encode("utf-8", errors="ignore"))
                existing.line_count = line_count
                existing.content_text = clean_content
                existing.symbols_json = [s.to_dict() for s in parsed.symbols]
                existing.imports_json = parsed.imports
                existing.is_indexed = True
                repo_file = existing

            for chunk_data in parsed.chunks:
                chunk_model = IndexedCodeChunk(
                    repository_id=repository.id,
                    file_id=repo_file.id,
                    file_path=chunk_data.file_path,
                    symbol_name=chunk_data.symbol_name,
                    chunk_type=chunk_data.chunk_type,
                    language=chunk_data.language,
                    start_line=chunk_data.start_line,
                    end_line=chunk_data.end_line,
                    content=chunk_data.content,
                    token_count=chunk_data.token_count,
                    chunk_hash=chunk_data.chunk_hash,
                )
                db.add(chunk_model)
                embed_text = f"File: {chunk_data.file_path}\nSymbol: {chunk_data.symbol_name}\n{chunk_data.content}"
                new_chunks_buffer.append((chunk_model, embed_text))

            if (idx + 1) % 10 == 0 or idx + 1 == total:
                repository.index_progress = 20 + int(((idx + 1) / total) * 55)
                await db.flush()

        await db.flush()

        # Batch generate embeddings for new/updated chunks
        if new_chunks_buffer:
            batch_size = 32
            for start in range(0, len(new_chunks_buffer), batch_size):
                batch = new_chunks_buffer[start : start + batch_size]
                texts = [t for _, t in batch]
                vectors, provider_name, model_name = await generate_embeddings(texts, user=user)
                for (chunk_model, _), vec in zip(batch, vectors):
                    db.add(
                        CodeEmbedding(
                            chunk_id=chunk_model.id,
                            repository_id=repository.id,
                            provider=provider_name,
                            model=model_name,
                            dimensions=len(vec),
                            vector_json=vec,
                        )
                    )

        repository.index_progress = 88
        await db.flush()

        all_files = (
            await db.scalars(select(RepositoryFile).where(RepositoryFile.repository_id == repository.id))
        ).all()
        all_chunks = (
            await db.scalars(select(IndexedCodeChunk).where(IndexedCodeChunk.repository_id == repository.id))
        ).all()

        repository.dependency_graph_json = build_dependency_graph(list(all_files))
        repository.indexed_files_count = len(all_files)
        repository.indexed_chunks_count = len(all_chunks)
        repository.index_status = "completed"
        repository.index_progress = 100
        repository.last_indexed_at = datetime.now(timezone.utc)
        await db.commit()
        await db.refresh(repository)
        return repository

    except Exception as exc:
        logger.exception("Repository indexing failed for %s: %s", repository.full_name, exc)
        repository.index_status = "failed"
        repository.index_error = str(exc)[:500]
        await db.commit()
        raise


async def run_background_indexing(repository_id: str, user_id: str) -> None:
    """Background task entry point that opens its own DB session."""
    factory = get_session_factory()
    async with factory() as db:
        repo = await db.scalar(select(Repository).where(Repository.id == repository_id))
        user = await db.scalar(select(User).where(User.id == user_id))
        if repo is None or user is None:
            return
        gh_conn = await db.scalar(select(GitHubConnection).where(GitHubConnection.user_id == user_id))
        token = decrypt_secret(gh_conn.encrypted_access_token) if gh_conn else ""
        try:
            await index_repository_contents(
                db=db,
                repository=repo,
                user=user,
                github_service=GitHubService(),
                token=token,
            )
        except Exception:
            # Error already persisted on repository.index_error
            pass
