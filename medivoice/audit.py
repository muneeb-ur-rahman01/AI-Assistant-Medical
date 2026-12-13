"""Traceable audit events (PRD FR-10, §10). Details must never contain PHI."""
from __future__ import annotations

from sqlalchemy.orm import Session

from .models import AuditEvent


def audit(
    db: Session,
    actor: str,
    role: str,
    action: str,
    resource_type: str | None = None,
    resource_id: str | None = None,
    details: dict | None = None,
    commit: bool = False,
    clinic_id: str | None = None,
) -> None:
    db.add(
        AuditEvent(
            clinic_id=clinic_id,
            actor=actor,
            role=role,
            action=action,
            resource_type=resource_type,
            resource_id=resource_id,
            details=details or {},
        )
    )
    if commit:
        db.commit()
