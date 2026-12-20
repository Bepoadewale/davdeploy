"""Append-only audit events for actions taken by a principal."""

from __future__ import annotations

from typing import Any

from sqlalchemy.orm import Session

from davdeploy.models import AuditEvent
from davdeploy.security import Principal


def record_audit(
    db: Session,
    principal: Principal,
    action: str,
    entity_type: str,
    entity_id: str,
    detail: dict[str, Any],
) -> None:
    """Add an audit event to the caller's transaction; the caller commits."""
    db.add(
        AuditEvent(
            organization_id=principal.organization_id,
            actor_subject=principal.subject,
            action=action,
            entity_type=entity_type,
            entity_id=entity_id,
            detail=detail,
        )
    )
