"""Actor identity shared across the application and interface layers."""

from __future__ import annotations

from dataclasses import dataclass, field
from uuid import UUID

from idpp.domain.enums import UserRole


@dataclass(frozen=True)
class AuthenticatedActor:
    user_id: UUID
    username: str
    role: UserRole | str
    session_id: UUID
    session_token: str = field(repr=False)
    auth_method: str = "cookie"


@dataclass(frozen=True)
class SystemActor:
    name: str
