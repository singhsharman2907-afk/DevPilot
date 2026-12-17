"""GitHub OAuth & REST API client with strict SSRF checks, rate-limit handling, and minimum scopes."""

from __future__ import annotations

import base64
import time
from typing import Any, Dict, List, Optional
from urllib.parse import urlencode

import httpx

from app.core.config import get_settings
from app.core.logging import get_logger
from app.core.security import sanitize_repo_path, validate_outbound_github_url

logger = get_logger(__name__)

GITHUB_API_BASE = "https://api.github.com"
GITHUB_OAUTH_AUTHORIZE = "https://github.com/login/oauth/authorize"
GITHUB_OAUTH_TOKEN = "https://github.com/login/oauth/access_token"


class GitHubAPIError(Exception):
    def __init__(self, message: str, status_code: int = 502) -> None:
        super().__init__(message)
        self.status_code = status_code


class GitHubAuthError(GitHubAPIError):
    pass


class GitHubPermissionError(GitHubAPIError):
    pass


class GitHubNotFoundError(GitHubAPIError):
    pass


class GitHubRateLimitError(GitHubAPIError):
    def __init__(self, message: str, reset_at: int = 0) -> None:
        super().__init__(message, status_code=429)
        self.reset_at = reset_at


class GitHubService:
    """Async GitHub REST & OAuth client."""

    def __init__(self, transport: Optional[httpx.AsyncBaseTransport] = None) -> None:
        self._transport = transport

    def _client(self, token: str = "") -> httpx.AsyncClient:
        headers = {
            "Accept": "application/vnd.github+json",
            "User-Agent": "DevPilot-AI-Assistant/1.0",
            "X-GitHub-Api-Version": "2022-11-28",
        }
        if token:
            headers["Authorization"] = f"Bearer {token}"
        return httpx.AsyncClient(
            headers=headers,
            timeout=httpx.Timeout(20.0, connect=10.0),
            follow_redirects=False,
            transport=self._transport,
        )

    def build_oauth_authorize_url(self, state: str, include_private: bool = False) -> str:
        """Build GitHub OAuth URL requesting minimum necessary read-only scopes."""
        cfg = get_settings()
        if not cfg.github_client_id:
            raise GitHubAPIError("GitHub OAuth is not configured on the server", status_code=400)
        scope = "read:user repo" if include_private else "read:user public_repo"
        params = {
            "client_id": cfg.github_client_id,
            "redirect_uri": cfg.github_redirect_uri,
            "scope": scope,
            "state": state,
        }
        return f"{GITHUB_OAUTH_AUTHORIZE}?{urlencode(params)}"

    async def exchange_oauth_code(self, code: str) -> Dict[str, Any]:
        """Exchange OAuth authorization code for an access token."""
        cfg = get_settings()
        if not cfg.github_client_id or not cfg.github_client_secret:
            raise GitHubAPIError("GitHub OAuth credentials are not configured", status_code=400)
        url = validate_outbound_github_url(GITHUB_OAUTH_TOKEN)
        async with httpx.AsyncClient(
            headers={"Accept": "application/json"},
            timeout=15.0,
            transport=self._transport,
        ) as client:
            resp = await client.post(
                url,
                data={
                    "client_id": cfg.github_client_id,
                    "client_secret": cfg.github_client_secret,
                    "code": code,
                    "redirect_uri": cfg.github_redirect_uri,
                },
            )
        if resp.status_code >= 400:
            raise GitHubAuthError("Failed to exchange GitHub OAuth code", status_code=401)
        data = resp.json()
        if "error" in data or not data.get("access_token"):
            raise GitHubAuthError(
                data.get("error_description") or data.get("error") or "Invalid OAuth code",
                status_code=401,
            )
        return data

    async def _request(
        self,
        method: str,
        path: str,
        token: str = "",
        params: Optional[Dict[str, Any]] = None,
    ) -> tuple[Any, Dict[str, str]]:
        url = validate_outbound_github_url(f"{GITHUB_API_BASE}{path}")
        async with self._client(token) as client:
            resp = await client.request(method, url, params=params)

        remaining = resp.headers.get("X-RateLimit-Remaining")
        reset_header = resp.headers.get("X-RateLimit-Reset")
        if resp.status_code == 403 and remaining == "0":
            reset_ts = int(reset_header) if reset_header and reset_header.isdigit() else int(time.time()) + 60
            raise GitHubRateLimitError(
                "GitHub API rate limit exceeded. Please wait before retrying or connect a GitHub token.",
                reset_at=reset_ts,
            )
        if resp.status_code == 429:
            raise GitHubRateLimitError("GitHub API secondary rate limit hit.", reset_at=int(time.time()) + 60)
        if resp.status_code == 401:
            raise GitHubAuthError("GitHub token is invalid or expired.", status_code=401)
        if resp.status_code == 403:
            raise GitHubPermissionError(
                "Insufficient GitHub permissions for this repository.", status_code=403
            )
        if resp.status_code == 404:
            raise GitHubNotFoundError("GitHub repository or resource was not found.", status_code=404)
        if resp.status_code >= 400:
            detail = ""
            try:
                detail = resp.json().get("message", "")
            except Exception:
                detail = resp.text[:200]
            raise GitHubAPIError(f"GitHub API error ({resp.status_code}): {detail}", status_code=resp.status_code)

        return resp.json(), dict(resp.headers)

    async def get_authenticated_user(self, token: str) -> Dict[str, Any]:
        data, headers = await self._request("GET", "/user", token=token)
        scopes = headers.get("x-oauth-scopes") or headers.get("X-OAuth-Scopes") or "read:user"
        return {
            "id": str(data.get("id", "")),
            "login": data.get("login", ""),
            "avatar_url": data.get("avatar_url", ""),
            "name": data.get("name") or data.get("login", ""),
            "scopes": scopes,
        }

    async def list_user_repositories(
        self, token: str, page: int = 1, per_page: int = 50
    ) -> List[Dict[str, Any]]:
        data, _ = await self._request(
            "GET",
            "/user/repos",
            token=token,
            params={"sort": "updated", "direction": "desc", "per_page": per_page, "page": page},
        )
        return [self._normalize_repo(r) for r in data]

    async def get_repository(self, owner: str, name: str, token: str = "") -> Dict[str, Any]:
        safe_owner = owner.strip()
        safe_name = name.strip()
        data, _ = await self._request("GET", f"/repos/{safe_owner}/{safe_name}", token=token)
        return self._normalize_repo(data)

    async def list_branches(self, owner: str, name: str, token: str = "") -> List[Dict[str, Any]]:
        data, _ = await self._request(
            "GET", f"/repos/{owner}/{name}/branches", token=token, params={"per_page": 50}
        )
        return [
            {
                "name": b.get("name", ""),
                "sha": (b.get("commit") or {}).get("sha", ""),
                "protected": bool(b.get("protected", False)),
            }
            for b in data
        ]

    async def list_commits(
        self, owner: str, name: str, branch: str = "", token: str = "", per_page: int = 20
    ) -> List[Dict[str, Any]]:
        params: Dict[str, Any] = {"per_page": per_page}
        if branch:
            params["sha"] = branch
        data, _ = await self._request("GET", f"/repos/{owner}/{name}/commits", token=token, params=params)
        commits: List[Dict[str, Any]] = []
        for c in data:
            commit_info = c.get("commit") or {}
            author_info = commit_info.get("author") or {}
            commits.append(
                {
                    "sha": c.get("sha", ""),
                    "message": (commit_info.get("message") or "").splitlines()[0],
                    "author": author_info.get("name") or (c.get("author") or {}).get("login", "unknown"),
                    "date": author_info.get("date", ""),
                    "html_url": c.get("html_url", ""),
                }
            )
        return commits

    async def get_git_tree(
        self, owner: str, name: str, ref: str, token: str = ""
    ) -> Dict[str, Any]:
        data, _ = await self._request(
            "GET",
            f"/repos/{owner}/{name}/git/trees/{ref}",
            token=token,
            params={"recursive": "1"},
        )
        return data

    async def get_file_content(
        self, owner: str, name: str, file_path: str, ref: str = "", token: str = ""
    ) -> str:
        safe_path = sanitize_repo_path(file_path)
        params = {"ref": ref} if ref else None
        data, _ = await self._request(
            "GET", f"/repos/{owner}/{name}/contents/{safe_path}", token=token, params=params
        )
        if isinstance(data, list):
            raise GitHubAPIError(f"Path '{safe_path}' is a directory, not a file", status_code=400)
        encoding = data.get("encoding", "")
        raw_content = data.get("content", "")
        if encoding == "base64" and raw_content:
            decoded = base64.b64decode(raw_content)
            return decoded.decode("utf-8", errors="replace")
        return raw_content or ""

    @staticmethod
    def _normalize_repo(r: Dict[str, Any]) -> Dict[str, Any]:
        owner_login = (r.get("owner") or {}).get("login", "")
        return {
            "github_repo_id": int(r.get("id", 0)),
            "owner": owner_login,
            "name": r.get("name", ""),
            "full_name": r.get("full_name", f"{owner_login}/{r.get('name', '')}"),
            "description": r.get("description") or "",
            "default_branch": r.get("default_branch") or "main",
            "is_private": bool(r.get("private", False)),
            "language": r.get("language") or "Unknown",
            "stars_count": int(r.get("stargazers_count", 0)),
            "forks_count": int(r.get("forks_count", 0)),
            "html_url": r.get("html_url") or "",
            "updated_at": r.get("updated_at"),
        }
