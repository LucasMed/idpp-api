"""SQLAlchemy adapter for the role repository port."""

from __future__ import annotations

from collections.abc import Sequence

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from idpp.domain.roles import Role, RoleConflict, RoleNotFound
from idpp.models import Permission as PermissionModel
from idpp.models import Role as RoleModel
from idpp.models import User as UserModel


def _to_role(role: RoleModel) -> Role:
    return Role(
        code=role.code,
        name=role.name,
        description=role.description,
        is_system=role.is_system,
        is_active=role.is_active,
        permission_codes=frozenset(permission.code for permission in role.permissions),
    )


def _is_role_conflict(error: IntegrityError) -> bool:
    diagnostic = getattr(error.orig, "diag", None)
    return getattr(diagnostic, "constraint_name", None) in {
        "roles_pkey",
        "uq_roles_name",
    }


class SqlAlchemyRoleRepository:
    def __init__(self, session: Session) -> None:
        self._session = session

    def get_for_update(self, code: str) -> Role | None:
        model = self._session.scalar(
            select(RoleModel).where(RoleModel.code == code).with_for_update()
        )
        return _to_role(model) if model is not None else None

    def get_by_code_or_name(self, code: str, name: str) -> Role | None:
        model = self._session.scalar(
            select(RoleModel).where((RoleModel.code == code) | (RoleModel.name == name))
        )
        return _to_role(model) if model is not None else None

    def role_name_exists(self, name: str, *, exclude_code: str) -> bool:
        return (
            self._session.scalar(
                select(RoleModel.code).where(
                    RoleModel.name == name,
                    RoleModel.code != exclude_code,
                )
            )
            is not None
        )

    def find_existing_permission_codes(self, codes: Sequence[str]) -> frozenset[str]:
        if not codes:
            return frozenset()
        statement = select(PermissionModel.code).where(PermissionModel.code.in_(codes))
        return frozenset(self._session.scalars(statement).all())

    def has_active_user_assigned(self, role_code: str) -> bool:
        return (
            self._session.scalar(
                select(UserModel.id)
                .where(UserModel.role == role_code, UserModel.is_active.is_(True))
                .limit(1)
            )
            is not None
        )

    def create(self, role: Role) -> Role:
        permissions = list(
            self._session.scalars(
                select(PermissionModel).where(PermissionModel.code.in_(role.permission_codes))
            ).all()
        )
        model = RoleModel(
            code=role.code,
            name=role.name,
            description=role.description,
            is_system=role.is_system,
            is_active=role.is_active,
            permissions=permissions,
        )
        self._session.add(model)
        try:
            self._session.flush()
        except IntegrityError as error:
            if _is_role_conflict(error):
                self._session.rollback()
                raise RoleConflict("A role with this code or name already exists.") from error
            raise
        return _to_role(model)

    def save(self, role: Role) -> Role:
        model = self._session.get(RoleModel, role.code)
        if model is None:
            raise RoleNotFound
        model.name = role.name
        model.description = role.description
        model.is_active = role.is_active
        current_codes = frozenset(permission.code for permission in model.permissions)
        if current_codes != role.permission_codes:
            model.permissions = list(
                self._session.scalars(
                    select(PermissionModel).where(PermissionModel.code.in_(role.permission_codes))
                ).all()
            )
        try:
            self._session.flush()
        except IntegrityError as error:
            if _is_role_conflict(error):
                self._session.rollback()
                raise RoleConflict("A role with this code or name already exists.") from error
            raise
        return _to_role(model)
