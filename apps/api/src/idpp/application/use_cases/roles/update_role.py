"""Update a role while enforcing catalog and built-in role protections."""

from __future__ import annotations

from collections.abc import Sequence

from idpp.application.actors import AuthenticatedActor
from idpp.application.ports import AuditLog, RoleRepository
from idpp.domain.roles import (
    InvalidPermissionCodes,
    Role,
    RoleConflict,
    RoleNotFound,
    role_audit_target_id,
)


class UpdateRole:
    def __init__(self, *, roles: RoleRepository, audit: AuditLog) -> None:
        self._roles = roles
        self._audit = audit

    def execute(
        self,
        actor: AuthenticatedActor,
        code: str,
        *,
        name: str | None = None,
        description: str | None = None,
        description_provided: bool = False,
        permission_codes: Sequence[str] | None = None,
        is_active: bool | None = None,
    ) -> Role:
        role = self._roles.get_for_update(code)
        if role is None:
            raise RoleNotFound

        changes: dict[str, object] = {}
        if name is not None and name != role.name:
            if self._roles.role_name_exists(name, exclude_code=role.code):
                raise RoleConflict("A role with this name already exists.")
            changes["name"] = {"from": role.name, "to": name}
            role.name = name

        if description_provided and description != role.description:
            changes["description"] = {"from": role.description, "to": description}
            role.description = description

        if permission_codes is not None:
            requested_codes = frozenset(permission_codes)
            role.validate_permission_update(requested_codes)
            existing_codes = self._roles.find_existing_permission_codes(tuple(permission_codes))
            if existing_codes != requested_codes:
                raise InvalidPermissionCodes
            current_codes = sorted(role.permission_codes)
            next_codes = sorted(requested_codes)
            if current_codes != next_codes:
                changes["permission_codes"] = {
                    "from": current_codes,
                    "to": next_codes,
                }
                role.permission_codes = requested_codes

        if is_active is not None and is_active != role.is_active:
            if not is_active:
                role.validate_deactivation(
                    active_assignments_exist=self._roles.has_active_user_assigned(role.code)
                )
            changes["is_active"] = {"from": role.is_active, "to": is_active}
            role.is_active = is_active

        if not changes:
            return role

        event_type = "role_updated"
        if "is_active" in changes:
            event_type = "role_activated" if role.is_active else "role_deactivated"

        saved = self._roles.save(role)
        self._audit.record(
            actor=actor,
            event_type=event_type,
            target_type="role",
            target_id=role_audit_target_id(saved.code),
            details={"code": saved.code, "changes": changes},
        )
        return saved
