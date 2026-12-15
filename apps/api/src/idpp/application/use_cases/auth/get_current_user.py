"""Return the authenticated user's current account state and permissions."""

from __future__ import annotations

from idpp.application.actors import AuthenticatedActor
from idpp.application.ports import PermissionRepository, UserRepository

from .results import AuthenticatedUserView


class GetCurrentUser:
    def __init__(
        self,
        *,
        users: UserRepository,
        permissions: PermissionRepository,
    ) -> None:
        self._users = users
        self._permissions = permissions

    def execute(self, actor: AuthenticatedActor) -> AuthenticatedUserView:
        user = self._users.get_by_id(actor.user_id)
        permissions = self._permissions.permissions_for_role(actor.role)
        if user is None:
            return AuthenticatedUserView(
                id=actor.user_id,
                username=actor.username,
                role=actor.role,
                is_active=True,
                must_change_password=False,
                permissions=permissions,
            )
        return AuthenticatedUserView(
            id=user.id,
            username=user.username,
            role=user.role,
            is_active=user.is_active,
            must_change_password=user.must_change_password,
            permissions=permissions,
        )
