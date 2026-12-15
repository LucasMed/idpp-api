from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select

from idpp.application.use_cases.roles import (
    AdminRoleCannotBeDeactivated,
    AdminRoleMustRetainRolesManage,
    CreateRole,
    CustomRoleCannotManageRoles,
    InvalidPermissionCodes,
    OnlyAdminMayManageRoles,
    RoleConflict,
    RoleHasActiveAssignments,
    RoleNotFound,
    UpdateRole,
)
from idpp.auth import AuthenticatedActor, require_csrf, require_permission
from idpp.db import DbSession
from idpp.infrastructure.persistence.audit import SqlAlchemyAuditLog
from idpp.infrastructure.persistence.roles import SqlAlchemyRoleRepository
from idpp.interfaces.http.presenters import _role_payload
from idpp.models import Role
from idpp.permissions import PERMISSION_CATALOG, PermissionCode
from idpp.schemas import RoleCreateInput, RoleUpdateInput

router = APIRouter()


@router.get("/admin/permissions")
def list_permissions(
    _actor: Annotated[
        AuthenticatedActor,
        Depends(require_permission(PermissionCode.ROLES_MANAGE)),
    ],
) -> list[dict[str, str]]:
    return [
        {
            "code": permission.code.value,
            "name": permission.name,
            "description": permission.description,
        }
        for permission in PERMISSION_CATALOG
    ]


@router.get("/admin/roles")
def list_roles(
    _actor: Annotated[
        AuthenticatedActor,
        Depends(require_permission(PermissionCode.ROLES_MANAGE)),
    ],
    db: DbSession,
) -> list[dict[str, object]]:
    roles = db.scalars(select(Role).order_by(Role.code)).all()
    return [_role_payload(role) for role in roles]


@router.post("/admin/roles", status_code=status.HTTP_201_CREATED)
def create_role(
    payload: RoleCreateInput,
    actor: Annotated[
        AuthenticatedActor,
        Depends(require_permission(PermissionCode.ROLES_MANAGE)),
    ],
    _csrf: Annotated[None, Depends(require_csrf)],
    db: DbSession,
) -> dict[str, object]:
    use_case = CreateRole(
        roles=SqlAlchemyRoleRepository(db),
        audit=SqlAlchemyAuditLog(db),
    )
    try:
        role = use_case.execute(
            actor,
            code=payload.code,
            name=payload.name,
            description=payload.description,
            permission_codes=payload.permission_codes,
        )
    except RoleConflict as error:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(error),
        ) from error
    except CustomRoleCannotManageRoles as error:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Custom roles cannot manage roles.",
        ) from error
    except InvalidPermissionCodes as error:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="One or more permission codes are not in the application catalog.",
        ) from error
    return _role_payload(role)


@router.patch("/admin/roles/{code}")
def update_role(
    code: str,
    payload: RoleUpdateInput,
    actor: Annotated[
        AuthenticatedActor,
        Depends(require_permission(PermissionCode.ROLES_MANAGE)),
    ],
    _csrf: Annotated[None, Depends(require_csrf)],
    db: DbSession,
) -> dict[str, object]:
    use_case = UpdateRole(
        roles=SqlAlchemyRoleRepository(db),
        audit=SqlAlchemyAuditLog(db),
    )
    try:
        role = use_case.execute(
            actor,
            code,
            name=payload.name,
            description=payload.description,
            description_provided="description" in payload.model_fields_set,
            permission_codes=payload.permission_codes,
            is_active=payload.is_active,
        )
    except RoleNotFound as error:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Role not found.",
        ) from error
    except RoleConflict as error:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(error),
        ) from error
    except AdminRoleMustRetainRolesManage as error:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="The built-in admin role must retain roles:manage.",
        ) from error
    except OnlyAdminMayManageRoles as error:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Only the built-in admin role may have roles:manage.",
        ) from error
    except InvalidPermissionCodes as error:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="One or more permission codes are not in the application catalog.",
        ) from error
    except AdminRoleCannotBeDeactivated as error:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="The built-in admin role cannot be deactivated.",
        ) from error
    except RoleHasActiveAssignments as error:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Reassign active users before deactivating this role.",
        ) from error
    return _role_payload(role)
