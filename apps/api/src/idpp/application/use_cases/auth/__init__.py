"""Authentication use cases and their result/error types."""

from __future__ import annotations

from .authenticate import PASSWORD_CHANGE_ALLOWED_PATHS, AuthenticateSession
from .change_password import ChangePassword
from .errors import (
    InvalidCredentials,
    InvalidCurrentPassword,
    PasswordChangeRequired,
    Unauthenticated,
)
from .get_current_user import GetCurrentUser
from .login import Login
from .logout import Logout
from .results import AuthenticatedUserView, LoginResult

__all__ = [
    "PASSWORD_CHANGE_ALLOWED_PATHS",
    "AuthenticateSession",
    "AuthenticatedUserView",
    "ChangePassword",
    "GetCurrentUser",
    "InvalidCredentials",
    "InvalidCurrentPassword",
    "Login",
    "LoginResult",
    "Logout",
    "PasswordChangeRequired",
    "Unauthenticated",
]
