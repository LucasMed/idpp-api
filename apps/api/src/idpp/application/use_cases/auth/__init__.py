"""Authentication use cases and their result/error types."""

from __future__ import annotations

from .authenticate import (
    DEVICE_PASSWORD_CHANGE_ALLOWED_PATHS,
    PASSWORD_CHANGE_ALLOWED_PATHS,
    AuthenticateDeviceSession,
    AuthenticateSession,
)
from .change_password import ChangePassword
from .device_sessions import (
    DeviceLogin,
    LogoutDeviceSession,
    RefreshDeviceSession,
)
from .errors import (
    InvalidCredentials,
    InvalidCurrentPassword,
    InvalidRefreshToken,
    LoginThrottled,
    PasswordChangeRequired,
    RefreshTokenReuseDetected,
    Unauthenticated,
)
from .get_current_user import GetCurrentUser
from .login import Login
from .logout import Logout
from .results import AuthenticatedUserView, DeviceTokenResult, LoginResult

__all__ = [
    "DEVICE_PASSWORD_CHANGE_ALLOWED_PATHS",
    "PASSWORD_CHANGE_ALLOWED_PATHS",
    "AuthenticateDeviceSession",
    "AuthenticateSession",
    "AuthenticatedUserView",
    "ChangePassword",
    "DeviceLogin",
    "DeviceTokenResult",
    "GetCurrentUser",
    "InvalidCredentials",
    "InvalidCurrentPassword",
    "InvalidRefreshToken",
    "Login",
    "LoginResult",
    "LoginThrottled",
    "Logout",
    "LogoutDeviceSession",
    "PasswordChangeRequired",
    "RefreshDeviceSession",
    "RefreshTokenReuseDetected",
    "Unauthenticated",
]
