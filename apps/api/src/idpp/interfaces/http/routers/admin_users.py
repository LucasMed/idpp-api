from __future__ import annotations

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select

from idpp.application.use_cases.accounts import (
    AdministratorPasswordRequired,
    CreateUser,
    InactiveRole,
    LastActiveAdministrator,
    ResetPassword,
    RevokeSessions,
    RoleAssignmentForbidden,
    RoleNotFound,
    UpdateUser,
    UsernameAlreadyExists,
    UserNotFound,
)
from idpp.auth import AuthenticatedActor, require_csrf, require_permission
from idpp.db import DbSession
from idpp.infrastructure.persistence.accounts import SqlAlchemyAccountRepository
from idpp.infrastructure.persistence.audit import SqlAlchemyAuditLog
from idpp.infrastructure.persistence.auth import (
    SqlAlchemyPermissionRepository,
    SqlAlchemySessionRepository,
)
from idpp.infrastructure.persistence.roles import SqlAlchemyRoleRepository
from idpp.infrastructure.security import (
    Argon2PasswordHasher,
    SecretsPasswordGenerator,
    SystemClock,
)
from idpp.interfaces.http.presenters import _public_user
from idpp.models import User
from idpp.permissions import PermissionCode
from idpp.schemas import (
    AdminUserCreateInput,
    PasswordResetInput,
    UserUpdateInput,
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
    use_case = CreateUser(
        accounts=SqlAlchemyAccountRepository(db),
        roles=SqlAlchemyRoleRepository(db),
        permissions=SqlAlchemyPermissionRepository(db),
        hasher=Argon2PasswordHasher(),
        password_generator=SecretsPasswordGenerator(),
        audit=SqlAlchemyAuditLog(db),
    )
    try:
        result = use_case.execute(
            actor,
            username=payload.username,
            password=payload.password,
            role=payload.role,
        )
    except AdministratorPasswordRequired as error:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Administrator accounts require a password.",
        ) from error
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
    response = _public_user(result.user)
    if result.temporary_password is not None:
        response["temporary_password"] = result.temporary_password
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
    use_case = UpdateUser(
        accounts=SqlAlchemyAccountRepository(db),
        roles=SqlAlchemyRoleRepository(db),
        permissions=SqlAlchemyPermissionRepository(db),
        sessions=SqlAlchemySessionRepository(db),
        audit=SqlAlchemyAuditLog(db),
        clock=SystemClock(),
    )
    try:
        user = use_case.execute(
            actor,
            user_id,
            username=payload.username,
            role=payload.role,
            is_active=payload.is_active,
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
    use_case = RevokeSessions(
        accounts=SqlAlchemyAccountRepository(db),
        sessions=SqlAlchemySessionRepository(db),
        audit=SqlAlchemyAuditLog(db),
        clock=SystemClock(),
    )
    try:
        user = use_case.execute(actor, user_id)
    except UserNotFound as error:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="User not found.",
        ) from error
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
    use_case = ResetPassword(
        accounts=SqlAlchemyAccountRepository(db),
        sessions=SqlAlchemySessionRepository(db),
        hasher=Argon2PasswordHasher(),
        audit=SqlAlchemyAuditLog(db),
        clock=SystemClock(),
    )
    try:
        user = use_case.execute(
            actor,
            user_id,
            temporary_password=payload.temporary_password,
        )
    except UserNotFound as error:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="User not found.",
        ) from error
    except ValueError as error:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=str(error),
        ) from error
    return _public_user(user)
