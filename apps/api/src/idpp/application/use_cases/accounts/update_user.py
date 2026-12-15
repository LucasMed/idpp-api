"""Update a user account while preserving account invariants."""

from __future__ import annotations

from dataclasses import replace
from uuid import UUID

from idpp.application.actors import AuthenticatedActor
from idpp.application.ports import (
    AccountRepository,
    AuditLog,
    Clock,
    PermissionRepository,
    RoleRepository,
    SessionRepository,
)
from idpp.domain.accounts import (
    Account,
    UsernameAlreadyExists,
    UserNotFound,
    account_snapshot,
    ensure_last_active_administrator_preserved,
)
from idpp.domain.enums import UserRole, role_code
from idpp.domain.identity import normalize_username
from idpp.domain.roles import ensure_role_grantable, resolve_active_role


class UpdateUser:
    def __init__(
        self,
        *,
        accounts: AccountRepository,
        roles: RoleRepository,
        permissions: PermissionRepository,
        sessions: SessionRepository,
        audit: AuditLog,
        clock: Clock,
    ) -> None:
        self._accounts = accounts
        self._roles = roles
        self._permissions = permissions
        self._sessions = sessions
        self._audit = audit
        self._clock = clock

    def execute(
        self,
        actor: AuthenticatedActor,
        user_id: UUID,
        *,
        username: str | None = None,
        role: str | None = None,
        is_active: bool | None = None,
    ) -> Account:
        account = self._accounts.get_by_id(user_id)
        if account is None:
            raise UserNotFound

        before = account_snapshot(account)
        new_username = account.username
        new_username_normalized = account.username_normalized
        if username is not None:
            new_username, new_username_normalized = normalize_username(username)
            if self._accounts.username_taken(
                new_username_normalized,
                exclude_user_id=account.id,
            ):
                raise UsernameAlreadyExists

        new_role = role if role is not None else role_code(account.role)
        new_is_active = is_active if is_active is not None else account.is_active
        role_assigned = role is not None
        reactivating = new_is_active and not account.is_active
        if role_assigned or reactivating:
            target_role = resolve_active_role(self._roles.get_for_update(new_role))
            grants_new_role = role_assigned and new_role != role_code(account.role)
            if grants_new_role or reactivating:
                ensure_role_grantable(
                    self._permissions.permissions_for_role(actor.role),
                    target_role.permission_codes,
                )

        removes_active_admin = (
            account.role == UserRole.ADMIN.value
            and account.is_active
            and (new_role != UserRole.ADMIN.value or not new_is_active)
        )
        if removes_active_admin:
            active_admin_ids = self._accounts.list_active_administrator_ids(for_update=True)
            ensure_last_active_administrator_preserved(active_admin_ids)

        updated = replace(
            account,
            username=new_username,
            username_normalized=new_username_normalized,
            role=new_role,
            is_active=new_is_active,
        )
        saved = self._accounts.save(updated)
        after = account_snapshot(saved)

        if before.username != after.username:
            self._audit.record(
                actor=actor,
                event_type="user_updated",
                target_type="user",
                target_id=saved.id,
                details={
                    "field": "username",
                    "before": before.username,
                    "after": after.username,
                },
            )
        if before.role != after.role:
            self._audit.record(
                actor=actor,
                event_type="user_role_changed",
                target_type="user",
                target_id=saved.id,
                details={"before": before.role, "after": after.role},
            )
        if before.is_active != after.is_active:
            event_type = "user_enabled" if after.is_active else "user_disabled"
            self._audit.record(
                actor=actor,
                event_type=event_type,
                target_type="user",
                target_id=saved.id,
                details={"before": before.is_active, "after": after.is_active},
            )
            if not after.is_active:
                self._sessions.revoke_all_for_user(saved.id, self._clock.now())
        return saved
