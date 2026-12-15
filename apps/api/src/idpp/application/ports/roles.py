"""Ports required by the role administration use cases."""

from __future__ import annotations

from collections.abc import Sequence
from typing import Protocol

from idpp.domain.roles import Role


class RoleRepository(Protocol):
    def get_for_update(self, code: str) -> Role | None: ...

    def get_by_code_or_name(self, code: str, name: str) -> Role | None: ...

    def role_name_exists(self, name: str, *, exclude_code: str) -> bool: ...

    def find_existing_permission_codes(self, codes: Sequence[str]) -> frozenset[str]: ...

    def has_active_user_assigned(self, role_code: str) -> bool: ...

    def create(self, role: Role) -> Role: ...

    def save(self, role: Role) -> Role: ...
