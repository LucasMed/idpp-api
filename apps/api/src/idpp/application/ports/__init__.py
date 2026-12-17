"""Ports declared by the application layer and implemented by infrastructure."""

from __future__ import annotations

from idpp.application.ports.accounts import AccountRepository, PasswordGenerator
from idpp.application.ports.audit import AuditLog
from idpp.application.ports.auth import (
    Clock,
    DeviceRefreshTokenRecord,
    DeviceSessionRepository,
    LoginThrottleRepository,
    PasswordHasher,
    PermissionRepository,
    SessionRecord,
    SessionRepository,
    TokenService,
    UserRecord,
    UserRepository,
)
from idpp.application.ports.intake import (
    IntakeAttemptRepository,
    IntakeFailure,
    RunOutcomeRepository,
)
from idpp.application.ports.review_cases import ReviewCaseRepository
from idpp.application.ports.roles import RoleRepository
from idpp.application.ports.unit_of_work import UnitOfWork

__all__ = [
    "AccountRepository",
    "AuditLog",
    "Clock",
    "DeviceRefreshTokenRecord",
    "DeviceSessionRepository",
    "IntakeAttemptRepository",
    "IntakeFailure",
    "LoginThrottleRepository",
    "PasswordGenerator",
    "PasswordHasher",
    "PermissionRepository",
    "ReviewCaseRepository",
    "RoleRepository",
    "RunOutcomeRepository",
    "SessionRecord",
    "SessionRepository",
    "TokenService",
    "UnitOfWork",
    "UserRecord",
    "UserRepository",
]
