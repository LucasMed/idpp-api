"""Account administration use cases and their error types."""

from __future__ import annotations

from idpp.domain.accounts import (
    LastActiveAdministrator,
    UsernameAlreadyExists,
    UserNotFound,
)
from idpp.domain.roles import (
    InactiveRole,
    RoleAssignmentForbidden,
    RoleNotFound,
)

from .create_user import CreateUser
from .errors import AdministratorPasswordRequired
from .reset_password import ResetPassword
from .results import CreateUserResult
from .revoke_sessions import RevokeSessions
from .update_user import UpdateUser

__all__ = [
    "AdministratorPasswordRequired",
    "CreateUser",
    "CreateUserResult",
    "InactiveRole",
    "LastActiveAdministrator",
    "ResetPassword",
    "RevokeSessions",
    "RoleAssignmentForbidden",
    "RoleNotFound",
    "UpdateUser",
    "UserNotFound",
    "UsernameAlreadyExists",
]
