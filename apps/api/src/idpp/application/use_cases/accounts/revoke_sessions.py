"""Revoke every active session for a user account."""

from __future__ import annotations

from uuid import UUID

from idpp.application.actors import AuthenticatedActor
from idpp.application.ports import AccountRepository, AuditLog, Clock, SessionRepository
from idpp.domain.accounts import Account, UserNotFound


class RevokeSessions:
    def __init__(
        self,
        *,
        accounts: AccountRepository,
        sessions: SessionRepository,
        audit: AuditLog,
        clock: Clock,
    ) -> None:
        self._accounts = accounts
        self._sessions = sessions
        self._audit = audit
        self._clock = clock

    def execute(self, actor: AuthenticatedActor, user_id: UUID) -> Account:
        account = self._accounts.get_by_id(user_id)
        if account is None:
            raise UserNotFound
        revoked_at = self._clock.now()
        self._sessions.revoke_all_for_user(account.id, revoked_at)
        self._audit.record(
            actor=actor,
            event_type="user_sessions_revoked",
            target_type="user",
            target_id=account.id,
            details={"revoked_at": revoked_at.isoformat()},
        )
        return account
