"""Audit port used by application use cases."""

from __future__ import annotations

from typing import Protocol
from uuid import UUID

from idpp.application.actors import AuthenticatedActor, SystemActor


class AuditLog(Protocol):
    def record(
        self,
        *,
        actor: AuthenticatedActor | SystemActor,
        event_type: str,
        target_type: str,
        target_id: UUID,
        details: dict[str, object],
    ) -> None: ...
