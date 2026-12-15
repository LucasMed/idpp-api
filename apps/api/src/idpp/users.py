"""Bootstrap helper and compatibility re-exports for account/role errors."""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from idpp.application.actors import SystemActor
from idpp.application.use_cases.accounts import CreateUser
from idpp.domain.accounts import (
    Account,
    LastActiveAdministrator,
    UsernameAlreadyExists,
    UserNotFound,
)
from idpp.domain.enums import UserRole
from idpp.domain.roles import InactiveRole, RoleAssignmentForbidden, RoleNotFound
from idpp.infrastructure.persistence.accounts import SqlAlchemyAccountRepository
from idpp.infrastructure.persistence.audit import SqlAlchemyAuditLog
from idpp.infrastructure.persistence.auth import SqlAlchemyPermissionRepository
from idpp.infrastructure.persistence.roles import SqlAlchemyRoleRepository
from idpp.infrastructure.security import Argon2PasswordHasher, SecretsPasswordGenerator
from idpp.models import User

__all__ = [
    "InitialAdministratorAlreadyExists",
    "InactiveRole",
    "LastActiveAdministrator",
    "RoleAssignmentForbidden",
    "RoleNotFound",
    "UserNotFound",
    "UsernameAlreadyExists",
    "create_initial_admin",
]


class InitialAdministratorAlreadyExists(Exception):
    pass


def create_initial_admin(
    session: Session,
    *,
    username: str,
    password: str,
) -> Account:
    active_admin_id = session.scalar(
        select(User.id).where(
            User.role == UserRole.ADMIN,
            User.is_active.is_(True),
        )
    )
    if active_admin_id is not None:
        raise InitialAdministratorAlreadyExists

    use_case = CreateUser(
        accounts=SqlAlchemyAccountRepository(session),
        roles=SqlAlchemyRoleRepository(session),
        permissions=SqlAlchemyPermissionRepository(session),
        hasher=Argon2PasswordHasher(),
        password_generator=SecretsPasswordGenerator(),
        audit=SqlAlchemyAuditLog(session),
    )
    result = use_case.execute(
        SystemActor(name="bootstrap_admin"),
        username=username,
        password=password,
        role=UserRole.ADMIN.value,
    )
    return result.user
