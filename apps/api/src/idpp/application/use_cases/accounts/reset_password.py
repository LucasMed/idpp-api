"""Set a temporary password, force a password change, and revoke sessions."""

from __future__ import annotations

from dataclasses import replace
from uuid import UUID

from idpp.application.actors import AuthenticatedActor
from idpp.application.ports import (
    AccountRepository,
    AuditLog,
    Clock,
    PasswordHasher,
    SessionRepository,
)
from idpp.domain.accounts import Account, UserNotFound


class ResetPassword:
    def __init__(
        self,
        *,
        accounts: AccountRepository,
        sessions: SessionRepository,
        hasher: PasswordHasher,
        audit: AuditLog,
        clock: Clock,
    ) -> None:
        self._accounts = accounts
        self._sessions = sessions
        self._hasher = hasher
        self._audit = audit
        self._clock = clock

    def execute(
        self,
        actor: AuthenticatedActor,
        user_id: UUID,
        *,
        temporary_password: str,
    ) -> Account:
        account = self._accounts.get_by_id(user_id)
        if account is None:
            raise UserNotFound

        password_hash = self._hasher.hash(temporary_password)
        updated = replace(
            account,
            password_hash=password_hash,
            must_change_password=True,
        )
        saved = self._accounts.save(updated)
        self._sessions.revoke_all_for_user(saved.id, self._clock.now())
        self._audit.record(
            actor=actor,
            event_type="user_password_reset",
            target_type="user",
            target_id=saved.id,
            details={"must_change_password": True},
        )
        return saved
