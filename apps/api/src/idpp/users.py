from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from idpp.audit import SystemActor, append_audit_event
from idpp.auth import AuthenticatedActor, permissions_for_actor
from idpp.domain.enums import UserRole, role_code
from idpp.models import USERNAME_UNIQUE_CONSTRAINT, AuthSession, Role, User
from idpp.schemas import UserCreateInput, UserUpdateInput
from idpp.security import hash_password


class UsernameAlreadyExists(Exception):
    pass


class UserNotFound(Exception):
    pass


class LastActiveAdministrator(Exception):
    pass


class InitialAdministratorAlreadyExists(Exception):
    pass


class RoleNotFound(Exception):
    pass


class InactiveRole(Exception):
    pass


class RoleAssignmentForbidden(Exception):
    pass


@dataclass(frozen=True)
class UserSnapshot:
    id: UUID
    username: str
    role: UserRole | str
    is_active: bool


def normalize_username(username: str) -> tuple[str, str]:
    display_name = username.strip()
    normalized = display_name.casefold()
    if "\x00" in normalized:
        raise ValueError("Username cannot contain NUL.")
    if not normalized or len(normalized) > 120:
        raise ValueError("Username must contain between 1 and 120 characters.")
    if any(character.isspace() for character in normalized):
        raise ValueError("Username cannot contain whitespace.")
    return display_name, normalized


def user_snapshot(user: User) -> UserSnapshot:
    return UserSnapshot(
        id=user.id,
        username=user.username,
        role=user.role,
        is_active=user.is_active,
    )


def resolve_active_role(session: Session, code: str) -> Role:
    role = session.scalar(select(Role).where(Role.code == code).with_for_update())
    if role is None:
        raise RoleNotFound
    if not role.is_active:
        raise InactiveRole
    return role


def ensure_actor_can_grant_role(
    session: Session,
    *,
    actor: AuthenticatedActor | SystemActor,
    role: Role,
) -> None:
    """Reject grants that would confer permissions the actor does not hold."""
    if isinstance(actor, SystemActor):
        return
    granted_permissions = {permission.code for permission in role.permissions}
    if not granted_permissions.issubset(permissions_for_actor(session, actor)):
        raise RoleAssignmentForbidden


def create_user(
    session: Session,
    *,
    data: UserCreateInput,
    actor: AuthenticatedActor | SystemActor,
) -> User:
    target_role = resolve_active_role(session, data.role)
    ensure_actor_can_grant_role(session, actor=actor, role=target_role)
    username, username_normalized = normalize_username(data.username)
    if session.scalar(select(User.id).where(User.username_normalized == username_normalized)):
        raise UsernameAlreadyExists

    user = User(
        username=username,
        username_normalized=username_normalized,
        password_hash=hash_password(data.password),
        role=data.role,
        is_active=True,
        must_change_password=data.role != UserRole.ADMIN,
    )
    session.add(user)
    _flush_with_username_conflict_translation(session)

    append_audit_event(
        session,
        actor=actor,
        event_type="user_created",
        target_type="user",
        target_id=user.id,
        details={"after": _snapshot_dict(user_snapshot(user))},
    )
    return user


def create_initial_admin(
    session: Session,
    *,
    username: str,
    password: str,
) -> User:
    active_admin_id = session.scalar(
        select(User.id).where(
            User.role == UserRole.ADMIN,
            User.is_active.is_(True),
        )
    )
    if active_admin_id is not None:
        raise InitialAdministratorAlreadyExists
    return create_user(
        session,
        data=UserCreateInput(username=username, password=password, role=role_code(UserRole.ADMIN)),
        actor=SystemActor(name="bootstrap_admin"),
    )


def update_user(
    session: Session,
    *,
    user_id: UUID,
    data: UserUpdateInput,
    actor: AuthenticatedActor,
) -> User:
    user = session.get(User, user_id)
    if user is None:
        raise UserNotFound

    before = user_snapshot(user)
    username = user.username
    username_normalized = user.username_normalized
    if "username" in data.model_fields_set and data.username is not None:
        username, username_normalized = normalize_username(data.username)
        duplicate = session.scalar(
            select(User.id).where(
                User.username_normalized == username_normalized,
                User.id != user.id,
            )
        )
        if duplicate:
            raise UsernameAlreadyExists

    new_role = (
        data.role
        if "role" in data.model_fields_set and data.role is not None
        else role_code(user.role)
    )
    new_is_active = (
        data.is_active
        if "is_active" in data.model_fields_set and data.is_active is not None
        else user.is_active
    )
    role_assigned = "role" in data.model_fields_set
    reactivating = new_is_active and not user.is_active
    if role_assigned or reactivating:
        target_role = resolve_active_role(session, new_role)
        grants_new_role = role_assigned and new_role != role_code(user.role)
        if grants_new_role or reactivating:
            ensure_actor_can_grant_role(session, actor=actor, role=target_role)

    removes_active_admin = (
        role_code(user.role) == UserRole.ADMIN
        and user.is_active
        and (new_role != UserRole.ADMIN or not new_is_active)
    )
    if removes_active_admin:
        active_admin_ids = list(
            session.scalars(
                select(User.id)
                .where(User.role == UserRole.ADMIN, User.is_active.is_(True))
                .order_by(User.id)
                .with_for_update()
            )
        )
        if len(active_admin_ids) <= 1:
            raise LastActiveAdministrator

    user.username = username
    user.username_normalized = username_normalized
    user.role = new_role
    user.is_active = new_is_active
    _flush_with_username_conflict_translation(session)

    after = user_snapshot(user)

    if before.username != after.username:
        append_audit_event(
            session,
            actor=actor,
            event_type="user_updated",
            target_type="user",
            target_id=user.id,
            details={
                "field": "username",
                "before": before.username,
                "after": after.username,
            },
        )
    if before.role != after.role:
        append_audit_event(
            session,
            actor=actor,
            event_type="user_role_changed",
            target_type="user",
            target_id=user.id,
            details={"before": role_code(before.role), "after": role_code(after.role)},
        )
    if before.is_active != after.is_active:
        event_type = "user_enabled" if after.is_active else "user_disabled"
        append_audit_event(
            session,
            actor=actor,
            event_type=event_type,
            target_type="user",
            target_id=user.id,
            details={"before": before.is_active, "after": after.is_active},
        )
        if not after.is_active:
            session.execute(
                update(AuthSession)
                .where(
                    AuthSession.user_id == user.id,
                    AuthSession.revoked_at.is_(None),
                )
                .values(revoked_at=datetime.now(UTC))
            )
    return user


def _snapshot_dict(snapshot: UserSnapshot) -> dict[str, str | bool]:
    return {
        "id": str(snapshot.id),
        "username": snapshot.username,
        "role": role_code(snapshot.role),
        "is_active": snapshot.is_active,
    }


def _is_username_conflict(error: IntegrityError) -> bool:
    original = error.orig
    diagnostic = getattr(original, "diag", None)
    return getattr(diagnostic, "constraint_name", None) == USERNAME_UNIQUE_CONSTRAINT


def _flush_with_username_conflict_translation(session: Session) -> None:
    try:
        session.flush()
    except IntegrityError as error:
        if _is_username_conflict(error):
            raise UsernameAlreadyExists from error
        raise
