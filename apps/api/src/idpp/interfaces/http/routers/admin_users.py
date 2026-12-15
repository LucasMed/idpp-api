from __future__ import annotations

import secrets
from datetime import UTC, datetime
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select, update

from idpp.audit import append_audit_event
from idpp.auth import AuthenticatedActor, require_csrf, require_permission
from idpp.db import DbSession
from idpp.domain.enums import UserRole
from idpp.interfaces.http.presenters import _public_user
from idpp.models import AuthSession, User
from idpp.permissions import PermissionCode
from idpp.schemas import (
    AdminUserCreateInput,
    PasswordResetInput,
    UserCreateInput,
    UserUpdateInput,
)
from idpp.security import hash_password
from idpp.users import (
    InactiveRole,
    LastActiveAdministrator,
    RoleAssignmentForbidden,
    RoleNotFound,
    UsernameAlreadyExists,
    UserNotFound,
    create_user,
    update_user,
)

router = APIRouter()


@router.get("/admin/users")
def list_users(
    actor: Annotated[
        AuthenticatedActor,
        Depends(require_permission(PermissionCode.USERS_READ)),
    ],
    db: DbSession,
) -> list[dict[str, object]]:
    users = db.scalars(select(User).order_by(User.username_normalized)).all()
    return [_public_user(user) for user in users]


@router.post("/admin/users", status_code=status.HTTP_201_CREATED)
def create_account(
    payload: AdminUserCreateInput,
    actor: Annotated[
        AuthenticatedActor,
        Depends(require_permission(PermissionCode.USERS_MANAGE)),
    ],
    _csrf: Annotated[None, Depends(require_csrf)],
    db: DbSession,
) -> dict[str, object]:
    temporary_password = None
    if payload.role == UserRole.ADMIN:
        if payload.password is None:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail="Administrator accounts require a password.",
            )
        password = payload.password
    else:
        temporary_password = payload.password or secrets.token_urlsafe(18)
        password = temporary_password

    try:
        user = create_user(
            db,
            data=UserCreateInput(
                username=payload.username,
                password=password,
                role=payload.role,
            ),
            actor=actor,
        )
    except RoleNotFound as error:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Role not found.",
        ) from error
    except InactiveRole as error:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Role is inactive.",
        ) from error
    except RoleAssignmentForbidden as error:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Cannot assign a role that grants permissions you do not hold.",
        ) from error
    except UsernameAlreadyExists as error:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Username already exists.",
        ) from error
    except ValueError as error:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=str(error),
        ) from error
    response = _public_user(user)
    if temporary_password is not None:
        response["temporary_password"] = temporary_password
    return response


@router.patch("/admin/users/{user_id}")
def modify_account(
    user_id: UUID,
    payload: UserUpdateInput,
    actor: Annotated[
        AuthenticatedActor,
        Depends(require_permission(PermissionCode.USERS_MANAGE)),
    ],
    _csrf: Annotated[None, Depends(require_csrf)],
    db: DbSession,
) -> dict[str, object]:
    try:
        user = update_user(db, user_id=user_id, data=payload, actor=actor)
    except RoleNotFound as error:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Role not found.",
        ) from error
    except InactiveRole as error:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Role is inactive.",
        ) from error
    except UserNotFound as error:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="User not found.",
        ) from error
    except RoleAssignmentForbidden as error:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Cannot assign a role that grants permissions you do not hold.",
        ) from error
    except UsernameAlreadyExists as error:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Username already exists.",
        ) from error
    except LastActiveAdministrator as error:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="The last active administrator cannot be disabled or demoted.",
        ) from error
    except ValueError as error:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=str(error),
        ) from error
    return _public_user(user)


@router.post("/admin/users/{user_id}/revoke-sessions")
def revoke_user_sessions(
    user_id: UUID,
    actor: Annotated[
        AuthenticatedActor,
        Depends(require_permission(PermissionCode.USERS_MANAGE)),
    ],
    _csrf: Annotated[None, Depends(require_csrf)],
    db: DbSession,
) -> dict[str, object]:
    user = db.get(User, user_id)
    if user is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="User not found.",
        )
    now = datetime.now(UTC)
    db.execute(
        update(AuthSession)
        .where(
            AuthSession.user_id == user.id,
            AuthSession.revoked_at.is_(None),
        )
        .values(revoked_at=now)
    )
    append_audit_event(
        db,
        actor=actor,
        event_type="user_sessions_revoked",
        target_type="user",
        target_id=user.id,
        details={"revoked_at": now.isoformat()},
    )
    db.flush()
    return _public_user(user)


@router.post("/admin/users/{user_id}/reset-password")
def reset_user_password(
    user_id: UUID,
    payload: PasswordResetInput,
    actor: Annotated[
        AuthenticatedActor,
        Depends(require_permission(PermissionCode.USERS_MANAGE)),
    ],
    _csrf: Annotated[None, Depends(require_csrf)],
    db: DbSession,
) -> dict[str, object]:
    user = db.get(User, user_id)
    if user is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="User not found.",
        )
    try:
        user.password_hash = hash_password(payload.temporary_password)
    except ValueError as error:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=str(error),
        ) from error
    user.must_change_password = True
    now = datetime.now(UTC)
    db.execute(
        update(AuthSession)
        .where(
            AuthSession.user_id == user.id,
            AuthSession.revoked_at.is_(None),
        )
        .values(revoked_at=now)
    )
    append_audit_event(
        db,
        actor=actor,
        event_type="user_password_reset",
        target_type="user",
        target_id=user.id,
        details={"must_change_password": True},
    )
    db.flush()
    return _public_user(user)
