"""SQLAlchemy adapter for the audit port."""

from __future__ import annotations

from uuid import UUID

from sqlalchemy.orm import Session

from idpp.application.actors import AuthenticatedActor, SystemActor
from idpp.audit import append_audit_event


class SqlAlchemyAuditLog:
    def __init__(self, session: Session) -> None:
        self._session = session

    def record(
        self,
        *,
        actor: AuthenticatedActor | SystemActor,
        event_type: str,
        target_type: str,
        target_id: UUID,
        details: dict[str, object],
    ) -> None:
        append_audit_event(
            self._session,
            actor=actor,
            event_type=event_type,
            target_type=target_type,
            target_id=target_id,
            details=details,
        )
        self._session.flush()
