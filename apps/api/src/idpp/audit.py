from __future__ import annotations

from dataclasses import dataclass
from typing import Any
from uuid import UUID

from sqlalchemy.orm import Session

from idpp.auth import AuthenticatedActor
from idpp.domain.enums import ActorType
from idpp.models import AuditEvent


@dataclass(frozen=True)
class SystemActor:
    name: str


def append_audit_event(
    session: Session,
    *,
    actor: AuthenticatedActor | SystemActor,
    event_type: str,
    target_type: str,
    target_id: UUID,
    details: dict[str, Any],
) -> AuditEvent:
    if isinstance(actor, AuthenticatedActor):
        event = AuditEvent(
            actor_type=ActorType.HUMAN,
            actor_user_id=actor.user_id,
            actor_system=None,
            event_type=event_type,
            target_type=target_type,
            target_id=target_id,
            details=details,
        )
    else:
        event = AuditEvent(
            actor_type=ActorType.SYSTEM,
            actor_user_id=None,
            actor_system=actor.name,
            event_type=event_type,
            target_type=target_type,
            target_id=target_id,
            details=details,
        )
    session.add(event)
    return event
