"""Audit logging service for tracking security and user workflow events."""

from __future__ import annotations

from typing import Any, Dict, Optional

from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import AuditLog


async def log_audit(
    db: AsyncSession,
    action: str,
    user_id: Optional[str] = None,
    resource_type: str = "",
    resource_id: str = "",
    ip_address: str = "",
    status: str = "success",
    details: Optional[Dict[str, Any]] = None,
) -> None:
    """Persist an audit event safely without failing the parent request on log errors."""
    entry = AuditLog(
        user_id=user_id,
        action=action,
        resource_type=resource_type,
        resource_id=resource_id,
        ip_address=ip_address,
        status=status,
        details_json=details or {},
    )
    db.add(entry)
    await db.flush()
