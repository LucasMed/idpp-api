"""Create a custom role from catalog permission codes."""

from __future__ import annotations

from collections.abc import Sequence

from idpp.application.actors import AuthenticatedActor
from idpp.application.ports import AuditLog, RoleRepository
from idpp.domain.roles import (
    InvalidPermissionCodes,
    Role,
    RoleConflict,
    ensure_custom_role_permissions,
    role_audit_target_id,
)


class CreateRole:
    def __init__(self, *, roles: RoleRepository, audit: AuditLog) -> None:
        self._roles = roles
        self._audit = audit

    def execute(
        self,
        actor: AuthenticatedActor,
        *,
        code: str,
        name: str,
        description: str | None,
        permission_codes: Sequence[str],
    ) -> Role:
        requested_codes = frozenset(permission_codes)
        if self._roles.get_by_code_or_name(code, name) is not None:
            raise RoleConflict("A role with this code or name already exists.")
        ensure_custom_role_permissions(requested_codes)
        existing_codes = self._roles.find_existing_permission_codes(tuple(permission_codes))
        if existing_codes != requested_codes:
            raise InvalidPermissionCodes

        role = Role(
            code=code,
            name=name,
            description=description,
            is_system=False,
            is_active=True,
            permission_codes=requested_codes,
        )
        created = self._roles.create(role)
        self._audit.record(
            actor=actor,
            event_type="role_created",
            target_type="role",
            target_id=role_audit_target_id(created.code),
            details={
                "code": created.code,
                "name": created.name,
                "permission_codes": sorted(created.permission_codes),
            },
        )
        return created
