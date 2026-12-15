"""Change the authenticated user's password and revoke all sessions."""

from __future__ import annotations

from idpp.application.actors import AuthenticatedActor
from idpp.application.ports import (
    AuditLog,
    Clock,
    PasswordHasher,
    SessionRepository,
    UserRepository,
)

from .errors import InvalidCurrentPassword


class ChangePassword:
    def __init__(
        self,
        *,
        users: UserRepository,
        sessions: SessionRepository,
        hasher: PasswordHasher,
        audit: AuditLog,
        clock: Clock,
    ) -> None:
        self._users = users
        self._sessions = sessions
        self._hasher = hasher
        self._audit = audit
        self._clock = clock

    def execute(
        self,
        actor: AuthenticatedActor,
        *,
        current_password: str,
        new_password: str,
    ) -> None:
        user = self._users.get_by_id(actor.user_id)
        if user is None or not self._hasher.verify(user.password_hash, current_password):
            raise InvalidCurrentPassword

        new_password_hash = self._hasher.hash(new_password)
        self._users.update_password(
            user.id,
            password_hash=new_password_hash,
            must_change_password=False,
        )
        self._sessions.revoke_all_for_user(user.id, self._clock.now())
        self._audit.record(
            actor=actor,
            event_type="user_password_changed",
            target_type="user",
            target_id=user.id,
            details={"must_change_password": False},
        )
