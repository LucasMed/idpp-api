"""Role administration use cases and their error types."""

from __future__ import annotations

from idpp.domain.roles import (
    AdminRoleCannotBeDeactivated,
    AdminRoleMustRetainRolesManage,
    CustomRoleCannotManageRoles,
    InvalidPermissionCodes,
    OnlyAdminMayManageRoles,
    RoleConflict,
    RoleHasActiveAssignments,
    RoleNotFound,
)

from .create_role import CreateRole
from .update_role import UpdateRole

__all__ = [
    "AdminRoleCannotBeDeactivated",
    "AdminRoleMustRetainRolesManage",
    "CreateRole",
    "CustomRoleCannotManageRoles",
    "InvalidPermissionCodes",
    "OnlyAdminMayManageRoles",
    "RoleConflict",
    "RoleHasActiveAssignments",
    "RoleNotFound",
    "UpdateRole",
]
