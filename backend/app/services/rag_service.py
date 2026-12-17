"""Hybrid RAG service: dense vector similarity + BM25/symbol scoring + grounding verification."""

from __future__ import annotations

import math
import re
from dataclasses import dataclass
from typing import Dict, List, Optional, Set

import numpy as np
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import CodeEmbedding, IndexedCodeChunk, RepositoryFile, User
from app.services.ai_provider import compute_local_hash_embedding, generate_embeddings


@dataclass
class RetrievedChunk:
    chunk_id: str
    file_path: str
    symbol_name: str
    chunk_type: str
    language: str
    start_line: int
    end_line: int
    content: str
    score: float


def _tokenize(text: str) -> List[str]:
    tokens = re.findall(r"[A-Za-z_][A-Za-z0-9_]*|[0-9]+", text)
    out: List[str] = []
    for tok in tokens:
        out.append(tok.lower())
        parts = re.findall(r"[A-Z]?[a-z]+|[A-Z]+(?=[A-Z]|$)|[0-9]+", tok)
        for p in parts:
            lp = p.lower()
            if lp != tok.lower():
                out.append(lp)
    return out


def _cosine_similarity(a: List[float], b: List[float]) -> float:
    if not a or not b or len(a) != len(b):
        return 0.0
    va = np.asarray(a, dtype=np.float32)
    vb = np.asarray(b, dtype=np.float32)
    denom = float(np.linalg.norm(va) * np.linalg.norm(vb))
    if denom == 0.0:
        return 0.0
    return float(np.dot(va, vb) / denom)


async def retrieve_relevant_chunks(
    db: AsyncSession,
    repository_id: str,
    query: str,
    user: Optional[User] = None,
    top_k: int = 6,
) -> List[RetrievedChunk]:
    """Hybrid dense vector + BM25/symbol Reciprocal Rank Fusion retrieval."""
    stmt = (
        select(IndexedCodeChunk, CodeEmbedding)
        .outerjoin(CodeEmbedding, CodeEmbedding.chunk_id == IndexedCodeChunk.id)
        .where(IndexedCodeChunk.repository_id == repository_id)
    )
    rows = (await db.execute(stmt)).all()
    if not rows:
        return []

    query_tokens = _tokenize(query)
    query_token_set = set(query_tokens)

    # Determine dominant embedding provider for this repo so query vector aligns in dimension
    providers = {emb.provider for _, emb in rows if emb is not None}
    use_external = bool(providers - {"local-hash"})
    if use_external:
        q_vecs, _, _ = await generate_embeddings([query], user=user)
        query_vec = q_vecs[0] if q_vecs else compute_local_hash_embedding(query)
    else:
        query_vec = compute_local_hash_embedding(query)

    # Compute dense scores and BM25-like lexical scores
    dense_scores: Dict[str, float] = {}
    lexical_scores: Dict[str, float] = {}
    chunk_map: Dict[str, IndexedCodeChunk] = {}

    doc_tokens_map: Dict[str, List[str]] = {}
    df: Dict[str, int] = {}
    total_len = 0

    for chunk, emb in rows:
        chunk_map[chunk.id] = chunk
        d_tokens = _tokenize(f"{chunk.file_path} {chunk.symbol_name} {chunk.content}")
        doc_tokens_map[chunk.id] = d_tokens
        total_len += len(d_tokens)
        for t in set(d_tokens):
            df[t] = df.get(t, 0) + 1

        if emb is not None and len(emb.vector_json) == len(query_vec):
            dense_scores[chunk.id] = _cosine_similarity(query_vec, emb.vector_json)
        else:
            fallback_vec = compute_local_hash_embedding(chunk.content)
            local_q = compute_local_hash_embedding(query)
            dense_scores[chunk.id] = _cosine_similarity(local_q, fallback_vec)

    n_docs = max(1, len(rows))
    avg_dl = max(1.0, total_len / n_docs)
    k1 = 1.5
    b = 0.75

    for chunk_id, d_tokens in doc_tokens_map.items():
        chunk = chunk_map[chunk_id]
        tf: Dict[str, int] = {}
        for t in d_tokens:
            tf[t] = tf.get(t, 0) + 1
        dl = len(d_tokens)
        score = 0.0
        for qt in query_token_set:
            if qt not in tf:
                continue
            freq = tf[qt]
            idf = math.log(1.0 + (n_docs - df.get(qt, 0) + 0.5) / (df.get(qt, 0) + 0.5))
            score += idf * ((freq * (k1 + 1.0)) / (freq + k1 * (1.0 - b + b * dl / avg_dl)))

        # Symbol and filename match boost
        sym_low = (chunk.symbol_name or "").lower()
        path_low = (chunk.file_path or "").lower()
        for qt in query_token_set:
            if len(qt) >= 3:
                if qt in sym_low:
                    score += 2.5
                if qt in path_low:
                    score += 1.5
        lexical_scores[chunk_id] = score

    # Reciprocal Rank Fusion (RRF)
    dense_rank = {
        cid: rank + 1
        for rank, (cid, _) in enumerate(sorted(dense_scores.items(), key=lambda x: x[1], reverse=True))
    }
    lex_rank = {
        cid: rank + 1
        for rank, (cid, _) in enumerate(sorted(lexical_scores.items(), key=lambda x: x[1], reverse=True))
    }

    rrf_k = 60.0
    combined: List[tuple[str, float]] = []
    for cid in chunk_map:
        rrf = (1.0 / (rrf_k + dense_rank[cid])) + (1.2 / (rrf_k + lex_rank[cid]))
        combined.append((cid, rrf))

    combined.sort(key=lambda x: x[1], reverse=True)

    results: List[RetrievedChunk] = []
    for cid, score in combined[:top_k]:
        c = chunk_map[cid]
        results.append(
            RetrievedChunk(
                chunk_id=c.id,
                file_path=c.file_path,
                symbol_name=c.symbol_name,
                chunk_type=c.chunk_type,
                language=c.language,
                start_line=c.start_line,
                end_line=c.end_line,
                content=c.content,
                score=round(score, 4),
            )
        )
    return results


async def get_valid_repo_paths(db: AsyncSession, repository_id: str) -> Set[str]:
    """Return all verified indexed file paths in a repository for anti-hallucination checks."""
    rows = (
        await db.scalars(select(RepositoryFile.path).where(RepositoryFile.repository_id == repository_id))
    ).all()
    return set(rows)


def filter_verified_citations(
    cited_paths: List[str], valid_paths: Set[str]
) -> tuple[List[str], List[str]]:
    """Separate verified repository file paths from any unverified/hallucinated paths."""
    verified = [p for p in cited_paths if p in valid_paths]
    unverified = [p for p in cited_paths if p not in valid_paths]
    return verified, unverified
