"""SQLAlchemy adapter for the account repository port."""

from __future__ import annotations

from uuid import UUID

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from idpp.domain.accounts import Account, UsernameAlreadyExists, UserNotFound
from idpp.domain.enums import UserRole, role_code
from idpp.models import USERNAME_UNIQUE_CONSTRAINT, User


def _to_account(user: User) -> Account:
    return Account(
        id=user.id,
        username=user.username,
        username_normalized=user.username_normalized,
        role=role_code(user.role),
        is_active=user.is_active,
        must_change_password=user.must_change_password,
        password_hash=user.password_hash,
    )


def _is_username_conflict(error: IntegrityError) -> bool:
    diagnostic = getattr(error.orig, "diag", None)
    return getattr(diagnostic, "constraint_name", None) == USERNAME_UNIQUE_CONSTRAINT


class SqlAlchemyAccountRepository:
    def __init__(self, session: Session) -> None:
        self._session = session

    def get_by_id(self, user_id: UUID) -> Account | None:
        user = self._session.get(User, user_id)
        return _to_account(user) if user is not None else None

    def username_taken(
        self,
        username_normalized: str,
        *,
        exclude_user_id: UUID | None = None,
    ) -> bool:
        statement = select(User.id).where(User.username_normalized == username_normalized)
        if exclude_user_id is not None:
            statement = statement.where(User.id != exclude_user_id)
        return self._session.scalar(statement.limit(1)) is not None

    def list_active_administrator_ids(self, *, for_update: bool) -> list[UUID]:
        statement = (
            select(User.id)
            .where(User.role == UserRole.ADMIN, User.is_active.is_(True))
            .order_by(User.id)
        )
        if for_update:
            statement = statement.with_for_update()
        return list(self._session.scalars(statement))

    def create(self, account: Account) -> Account:
        user = User(
            id=account.id,
            username=account.username,
            username_normalized=account.username_normalized,
            password_hash=account.password_hash,
            role=account.role,
            is_active=account.is_active,
            must_change_password=account.must_change_password,
        )
        self._session.add(user)
        self._flush_with_username_conflict_translation()
        return _to_account(user)

    def save(self, account: Account) -> Account:
        user = self._session.get(User, account.id)
        if user is None:
            raise UserNotFound
        user.username = account.username
        user.username_normalized = account.username_normalized
        user.role = account.role
        user.is_active = account.is_active
        user.password_hash = account.password_hash
        user.must_change_password = account.must_change_password
        self._flush_with_username_conflict_translation()
        return _to_account(user)

    def _flush_with_username_conflict_translation(self) -> None:
        try:
            self._session.flush()
        except IntegrityError as error:
            if _is_username_conflict(error):
                raise UsernameAlreadyExists from error
            raise
