"""Revoke the authenticated actor's current session."""

from __future__ import annotations

from idpp.application.actors import AuthenticatedActor
from idpp.application.ports import Clock, SessionRepository


class Logout:
    def __init__(self, *, sessions: SessionRepository, clock: Clock) -> None:
        self._sessions = sessions
        self._clock = clock

    def execute(self, actor: AuthenticatedActor) -> None:
        session = self._sessions.get(actor.session_id)
        if session is not None and session.revoked_at is None:
            self._sessions.revoke(session.id, self._clock.now())
