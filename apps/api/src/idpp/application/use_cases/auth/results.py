"""Result types returned by authentication use cases."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from uuid import UUID

from idpp.domain.enums import UserRole


@dataclass(frozen=True)
class AuthenticatedUserView:
    id: UUID
    username: str
    role: UserRole | str
    is_active: bool
    must_change_password: bool
    permissions: frozenset[str]


@dataclass(frozen=True)
class LoginResult:
    user: AuthenticatedUserView
    session_token: str = field(repr=False)
    expires_at: datetime
