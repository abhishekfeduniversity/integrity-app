from typing import Any

from fastapi import Request
from sqlalchemy.orm import Session

from app.models import AuditLog, User


def audit(
    db: Session,
    action: str,
    actor: User | None,
    *,
    entity_type: str | None = None,
    entity_id: Any = None,
    case_id: int | None = None,
    details: dict | None = None,
    request: Request | None = None,
) -> None:
    """Append an audit entry. Details must not contain student-identifying content."""
    db.add(
        AuditLog(
            actor_id=actor.id if actor else None,
            action=action,
            entity_type=entity_type,
            entity_id=str(entity_id) if entity_id is not None else None,
            case_id=case_id,
            details=details or {},
            ip_address=request.client.host if request and request.client else None,
        )
    )
