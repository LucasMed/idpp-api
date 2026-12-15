"""Create a user account with role assignment checks."""

from __future__ import annotations

from uuid import uuid4

from idpp.application.actors import AuthenticatedActor, SystemActor
from idpp.application.ports import (
    AccountRepository,
    AuditLog,
    PasswordGenerator,
    PasswordHasher,
    PermissionRepository,
    RoleRepository,
)
from idpp.domain.accounts import (
    Account,
    AccountSnapshot,
    UsernameAlreadyExists,
    account_snapshot,
)
from idpp.domain.enums import UserRole
from idpp.domain.identity import normalize_username
from idpp.domain.roles import ensure_role_grantable, resolve_active_role

from .errors import AdministratorPasswordRequired
from .results import CreateUserResult


def _snapshot_dict(snapshot: AccountSnapshot) -> dict[str, str | bool]:
    return {
        "id": str(snapshot.id),
        "username": snapshot.username,
        "role": snapshot.role,
        "is_active": snapshot.is_active,
    }


class CreateUser:
    def __init__(
        self,
        *,
        accounts: AccountRepository,
        roles: RoleRepository,
        permissions: PermissionRepository,
        hasher: PasswordHasher,
        password_generator: PasswordGenerator,
        audit: AuditLog,
    ) -> None:
        self._accounts = accounts
        self._roles = roles
        self._permissions = permissions
        self._hasher = hasher
        self._password_generator = password_generator
        self._audit = audit

    def execute(
        self,
        actor: AuthenticatedActor | SystemActor,
        *,
        username: str,
        password: str | None,
        role: str,
    ) -> CreateUserResult:
        temporary_password: str | None = None
        if role == UserRole.ADMIN.value:
            if password is None:
                raise AdministratorPasswordRequired
            chosen_password = password
        else:
            temporary_password = password or self._password_generator.generate()
            chosen_password = temporary_password

        target_role = resolve_active_role(self._roles.get_for_update(role))
        actor_permissions = (
            None
            if isinstance(actor, SystemActor)
            else self._permissions.permissions_for_role(actor.role)
        )
        ensure_role_grantable(actor_permissions, target_role.permission_codes)

        display_username, username_normalized = normalize_username(username)
        if self._accounts.username_taken(username_normalized):
            raise UsernameAlreadyExists

        account = Account(
            id=uuid4(),
            username=display_username,
            username_normalized=username_normalized,
            role=role,
            is_active=True,
            must_change_password=role != UserRole.ADMIN.value,
            password_hash=self._hasher.hash(chosen_password),
        )
        created = self._accounts.create(account)
        self._audit.record(
            actor=actor,
            event_type="user_created",
            target_type="user",
            target_id=created.id,
            details={"after": _snapshot_dict(account_snapshot(created))},
        )
        return CreateUserResult(user=created, temporary_password=temporary_password)
