"""Role aggregate and the invariants protecting the role catalog."""

from __future__ import annotations

from dataclasses import dataclass
from uuid import NAMESPACE_URL, UUID, uuid5

from idpp.domain.enums import UserRole
from idpp.permissions import PermissionCode


class RoleNotFound(Exception):
    """The requested role does not exist."""


class InactiveRole(Exception):
    """The requested role exists but is deactivated."""


class RoleAssignmentForbidden(Exception):
    """The actor cannot grant a role that holds permissions they lack."""


class RoleConflict(Exception):
    """A role code or name already exists."""


class InvalidPermissionCodes(Exception):
    """One or more permission codes are not in the application catalog."""


class CustomRoleCannotManageRoles(Exception):
    """Custom roles cannot receive roles:manage."""


class AdminRoleMustRetainRolesManage(Exception):
    """The built-in admin role cannot lose roles:manage."""


class OnlyAdminMayManageRoles(Exception):
    """Only the built-in admin role may hold roles:manage."""


class AdminRoleCannotBeDeactivated(Exception):
    """The built-in admin role cannot be deactivated."""


class RoleHasActiveAssignments(Exception):
    """A role with active assigned users cannot be deactivated."""


@dataclass
class Role:
    code: str
    name: str
    description: str | None
    is_system: bool
    is_active: bool
    permission_codes: frozenset[str]

    def ensure_active(self) -> None:
        if not self.is_active:
            raise InactiveRole

    def validate_permission_update(self, requested_codes: frozenset[str]) -> None:
        if self.code == UserRole.ADMIN.value:
            if PermissionCode.ROLES_MANAGE.value not in requested_codes:
                raise AdminRoleMustRetainRolesManage
        elif PermissionCode.ROLES_MANAGE.value in requested_codes:
            raise OnlyAdminMayManageRoles

    def validate_deactivation(self, *, active_assignments_exist: bool) -> None:
        if self.code == UserRole.ADMIN.value:
            raise AdminRoleCannotBeDeactivated
        if active_assignments_exist:
            raise RoleHasActiveAssignments


def role_audit_target_id(code: str) -> UUID:
    return uuid5(NAMESPACE_URL, f"idpp:role:{code}")


def ensure_custom_role_permissions(permission_codes: frozenset[str]) -> None:
    if PermissionCode.ROLES_MANAGE.value in permission_codes:
        raise CustomRoleCannotManageRoles


def resolve_active_role(role: Role | None) -> Role:
    if role is None:
        raise RoleNotFound
    role.ensure_active()
    return role


def ensure_role_grantable(
    actor_permissions: frozenset[str] | None,
    role_permission_codes: frozenset[str],
) -> None:
    """Reject grants that would confer permissions the actor does not hold.

    ``None`` represents a system actor, which may grant any role.
    """
    if actor_permissions is None:
        return
    if not role_permission_codes.issubset(actor_permissions):
        raise RoleAssignmentForbidden
