"""AI provider abstraction for Gemini, OpenAI, and embeddings with graceful fallback."""

from __future__ import annotations

import hashlib
import math
import re
from typing import Any, List, Optional, Type, TypeVar

from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import HumanMessage, SystemMessage
from pydantic import BaseModel

from app.core.config import get_settings
from app.core.logging import get_logger
from app.core.security import decrypt_secret
from app.db.models import User

logger = get_logger(__name__)

T = TypeVar("T", bound=BaseModel)

LOCAL_EMBEDDING_DIM = 384


class AIProviderError(Exception):
    pass


class AIConfigurationError(AIProviderError):
    pass


def resolve_provider_credentials(user: Optional[User]) -> tuple[str, str, str]:
    """Resolve (provider_name, api_key, model_name) from user preferences or server settings."""
    cfg = get_settings()
    preferred = (user.preferred_provider if user and user.preferred_provider else cfg.default_ai_provider).lower()

    user_gemini = decrypt_secret(user.encrypted_gemini_key) if user and user.encrypted_gemini_key else ""
    user_openai = decrypt_secret(user.encrypted_openai_key) if user and user.encrypted_openai_key else ""

    gemini_key = user_gemini or cfg.gemini_api_key.strip()
    openai_key = user_openai or cfg.openai_api_key.strip()

    if preferred == "openai" and openai_key:
        return "openai", openai_key, cfg.openai_model
    if preferred == "gemini" and gemini_key:
        return "gemini", gemini_key, cfg.gemini_model
    if gemini_key:
        return "gemini", gemini_key, cfg.gemini_model
    if openai_key:
        return "openai", openai_key, cfg.openai_model
    return "none", "", ""


def build_chat_model(
    user: Optional[User] = None,
    override_model: Optional[BaseChatModel] = None,
    temperature: float = 0.2,
) -> Optional[BaseChatModel]:
    """Instantiate a LangChain chat model for Gemini or OpenAI, or return None if unconfigured."""
    if override_model is not None:
        return override_model

    provider, api_key, model_name = resolve_provider_credentials(user)
    if provider == "gemini" and api_key:
        from langchain_google_genai import ChatGoogleGenerativeAI

        return ChatGoogleGenerativeAI(
            model=model_name,
            google_api_key=api_key,
            temperature=temperature,
            max_retries=2,
        )
    if provider == "openai" and api_key:
        from langchain_openai import ChatOpenAI

        return ChatOpenAI(
            model=model_name,
            api_key=api_key,
            temperature=temperature,
            max_retries=2,
        )
    return None


def compute_local_hash_embedding(text: str, dim: int = LOCAL_EMBEDDING_DIM) -> List[float]:
    """Deterministic L2-normalized feature-hashing embedding over code tokens and trigrams."""
    vec = [0.0] * dim
    tokens = re.findall(r"[A-Za-z_][A-Za-z0-9_]*|[0-9]+", text)
    features: List[str] = []
    for tok in tokens:
        low = tok.lower()
        features.append(low)
        # Split camelCase / snake_case identifiers into sub-tokens
        parts = re.findall(r"[A-Z]?[a-z]+|[A-Z]+(?=[A-Z]|$)|[0-9]+", tok)
        for p in parts:
            features.append(p.lower())
    if not features:
        vec[0] = 1.0
        return vec

    for feat in features:
        digest = hashlib.blake2b(feat.encode("utf-8"), digest_size=8).digest()
        idx = int.from_bytes(digest[:4], "little") % dim
        sign = 1.0 if (digest[4] & 1) == 0 else -1.0
        vec[idx] += sign

    norm = math.sqrt(sum(v * v for v in vec)) or 1.0
    return [round(v / norm, 6) for v in vec]


async def generate_embeddings(
    texts: List[str],
    user: Optional[User] = None,
) -> tuple[List[List[float]], str, str]:
    """Generate embeddings using configured provider or deterministic local feature-hash fallback."""
    if not texts:
        return [], "local-hash", "hash-384"

    cfg = get_settings()
    provider, api_key, _ = resolve_provider_credentials(user)

    if provider == "openai" and api_key:
        try:
            from langchain_openai import OpenAIEmbeddings

            embedder = OpenAIEmbeddings(model=cfg.openai_embedding_model, api_key=api_key)
            vectors = await embedder.aembed_documents(texts)
            return vectors, "openai", cfg.openai_embedding_model
        except Exception as exc:
            logger.warning("OpenAI embedding failed (%s); falling back to local hash embeddings.", exc)

    if provider == "gemini" and api_key:
        try:
            from langchain_google_genai import GoogleGenerativeAIEmbeddings

            embedder = GoogleGenerativeAIEmbeddings(
                model=cfg.gemini_embedding_model,
                google_api_key=api_key,
            )
            vectors = await embedder.aembed_documents(texts)
            return vectors, "gemini", cfg.gemini_embedding_model
        except Exception as exc:
            logger.warning("Gemini embedding failed (%s); falling back to local hash embeddings.", exc)

    vectors = [compute_local_hash_embedding(t) for t in texts]
    return vectors, "local-hash", "hash-384"


async def invoke_structured_or_text(
    model: BaseChatModel,
    system_prompt: str,
    user_prompt: str,
    schema: Optional[Type[T]] = None,
) -> Any:
    """Invoke LLM with optional Pydantic structured output and explicit error wrapping."""
    messages = [
        SystemMessage(content=system_prompt),
        HumanMessage(content=user_prompt),
    ]
    try:
        if schema is not None:
            structured = model.with_structured_output(schema)
            return await structured.ainvoke(messages)
        response = await model.ainvoke(messages)
        return response.content if hasattr(response, "content") else str(response)
    except Exception as exc:
        logger.error("LLM invocation failed: %s", exc)
        raise AIProviderError(f"AI provider request failed: {exc}") from exc
