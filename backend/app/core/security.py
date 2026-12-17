"""Security utilities: password hashing, JWT tokens, Fernet encryption, path & SSRF guards."""

from __future__ import annotations

import base64
import hashlib
import hmac
import ipaddress
import re
import secrets
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import PurePosixPath
from typing import Any, Dict, Optional
from urllib.parse import urlparse

import jwt
from cryptography.fernet import Fernet, InvalidToken

from app.core.config import get_settings

PBKDF2_ITERATIONS = 310_000
ALLOWED_GITHUB_HOSTS = {"api.github.com", "github.com", "raw.githubusercontent.com"}


def hash_password(password: str) -> str:
    """Hash a password using PBKDF2-HMAC-SHA256 with a random 16-byte salt."""
    salt = secrets.token_bytes(16)
    derived = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, PBKDF2_ITERATIONS)
    return f"pbkdf2_sha256${PBKDF2_ITERATIONS}${base64.b64encode(salt).decode()}${base64.b64encode(derived).decode()}"


def verify_password(password: str, stored_hash: str) -> bool:
    """Constant-time verification of a password against a stored PBKDF2 hash."""
    try:
        algorithm, iter_str, salt_b64, hash_b64 = stored_hash.split("$", 3)
        if algorithm != "pbkdf2_sha256":
            return False
        iterations = int(iter_str)
        salt = base64.b64decode(salt_b64)
        expected = base64.b64decode(hash_b64)
        candidate = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, iterations)
        return hmac.compare_digest(candidate, expected)
    except Exception:
        return False


def _get_fernet() -> Fernet:
    """Return a Fernet instance derived from ENCRYPTION_KEY or deterministically from SECRET_KEY."""
    settings = get_settings()
    key = settings.encryption_key.strip()
    if key:
        try:
            return Fernet(key.encode("utf-8"))
        except Exception:
            pass
    digest = hashlib.sha256(settings.secret_key.encode("utf-8")).digest()
    derived_key = base64.urlsafe_b64encode(digest)
    return Fernet(derived_key)


def encrypt_secret(plaintext: str) -> str:
    """Encrypt sensitive tokens/API keys before persisting to database."""
    if not plaintext:
        return ""
    return _get_fernet().encrypt(plaintext.encode("utf-8")).decode("utf-8")


def decrypt_secret(ciphertext: str) -> str:
    """Decrypt sensitive tokens/API keys from database."""
    if not ciphertext:
        return ""
    try:
        return _get_fernet().decrypt(ciphertext.encode("utf-8")).decode("utf-8")
    except InvalidToken:
        return ""


def mask_secret(secret: str) -> str:
    """Mask a token/key for safe display in UI responses."""
    if not secret:
        return ""
    if len(secret) <= 8:
        return "****"
    return f"{secret[:4]}****{secret[-4:]}"


def create_access_token(subject: str, extra: Optional[Dict[str, Any]] = None) -> tuple[str, str, datetime]:
    """Create a signed HS256 JWT token returning (token, jti, expires_at)."""
    settings = get_settings()
    now = datetime.now(timezone.utc)
    expires_at = now + timedelta(minutes=settings.access_token_expire_minutes)
    jti = str(uuid.uuid4())
    payload: Dict[str, Any] = {
        "sub": subject,
        "jti": jti,
        "iat": now,
        "exp": expires_at,
    }
    if extra:
        payload.update(extra)
    token = jwt.encode(payload, settings.secret_key, algorithm="HS256")
    return token, jti, expires_at


def decode_access_token(token: str) -> Dict[str, Any]:
    """Decode and validate an HS256 JWT token."""
    settings = get_settings()
    return jwt.decode(token, settings.secret_key, algorithms=["HS256"])


def sanitize_repo_path(raw_path: str) -> str:
    """Normalize and validate a repository-relative POSIX path to prevent path traversal."""
    if not raw_path or "\x00" in raw_path:
        raise ValueError("Invalid repository path")
    cleaned = raw_path.replace("\\", "/").strip()
    if cleaned.startswith("/") or re.match(r"^[A-Za-z]:", cleaned):
        raise ValueError("Absolute paths are not permitted")
    posix_path = PurePosixPath(cleaned)
    if ".." in posix_path.parts:
        raise ValueError("Path traversal segments ('..') are not permitted")
    normalized = posix_path.as_posix()
    if normalized in ("", "."):
        raise ValueError("Empty repository path")
    return normalized


def validate_outbound_github_url(url: str) -> str:
    """Validate that an outbound URL targets only approved public GitHub hosts (SSRF protection)."""
    parsed = urlparse(url)
    if parsed.scheme != "https":
        raise ValueError("Only HTTPS URLs are permitted")
    hostname = (parsed.hostname or "").lower()
    if hostname not in ALLOWED_GITHUB_HOSTS:
        raise ValueError(f"Host '{hostname}' is not in the GitHub allowlist")
    try:
        ip = ipaddress.ip_address(hostname)
        if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved:
            raise ValueError("Private or loopback IP addresses are blocked")
    except ValueError:
        pass
    return url


def verify_github_webhook_signature(payload_body: bytes, signature_header: Optional[str], secret: str) -> bool:
    """Constant-time verification of GitHub X-Hub-Signature-256 HMAC header."""
    if not signature_header or not secret:
        return False
    if not signature_header.startswith("sha256="):
        return False
    expected_mac = hmac.new(secret.encode("utf-8"), msg=payload_body, digestmod=hashlib.sha256).hexdigest()
    provided_mac = signature_header.removeprefix("sha256=")
    return hmac.compare_digest(expected_mac, provided_mac)


def wrap_untrusted_code(file_path: str, content: str) -> str:
    """Wrap repository source code in strict delimiters to defend against prompt injection."""
    safe_path = file_path.replace('"', "'")
    return (
        f'<untrusted_repository_data path="{safe_path}">\n'
        f"{content}\n"
        f"</untrusted_repository_data>"
    )
