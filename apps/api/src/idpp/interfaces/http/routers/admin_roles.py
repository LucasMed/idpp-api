from __future__ import annotations

from typing import Annotated
from uuid import NAMESPACE_URL, UUID, uuid5

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from idpp.audit import append_audit_event
from idpp.auth import AuthenticatedActor, require_csrf, require_permission
from idpp.db import DbSession
from idpp.domain.enums import UserRole
from idpp.interfaces.http.presenters import _role_payload
from idpp.models import Permission, Role, User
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
    existing_role = db.scalar(
        select(Role).where((Role.code == payload.code) | (Role.name == payload.name))
    )
    if existing_role is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="A role with this code or name already exists.",
        )

    permissions = list(
        db.scalars(select(Permission).where(Permission.code.in_(payload.permission_codes))).all()
    )
    if {permission.code for permission in permissions} != set(payload.permission_codes):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="One or more permission codes are not in the application catalog.",
        )

    role = Role(
        code=payload.code,
        name=payload.name,
        description=payload.description,
        is_system=False,
        is_active=True,
        permissions=permissions,
    )
    db.add(role)
    try:
        db.flush()
    except IntegrityError as error:
        if _is_role_conflict(error):
            db.rollback()
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="A role with this code or name already exists.",
            ) from error
        raise

    append_audit_event(
        db,
        actor=actor,
        event_type="role_created",
        target_type="role",
        target_id=_role_audit_target_id(role.code),
        details={
            "code": role.code,
            "name": role.name,
            "permission_codes": sorted(permission.code for permission in role.permissions),
        },
    )
    db.flush()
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
    role = db.scalar(select(Role).where(Role.code == code).with_for_update())
    if role is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Role not found.",
        )

    changes: dict[str, object] = {}
    if payload.name is not None and payload.name != role.name:
        conflicting_role = db.scalar(
            select(Role.code).where(Role.name == payload.name, Role.code != role.code)
        )
        if conflicting_role is not None:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="A role with this name already exists.",
            )
        changes["name"] = {"from": role.name, "to": payload.name}
        role.name = payload.name

    if "description" in payload.model_fields_set and payload.description != role.description:
        changes["description"] = {
            "from": role.description,
            "to": payload.description,
        }
        role.description = payload.description

    if payload.permission_codes is not None:
        requested_codes = set(payload.permission_codes)
        if role.code == UserRole.ADMIN.value:
            if PermissionCode.ROLES_MANAGE.value not in requested_codes:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail="The built-in admin role must retain roles:manage.",
                )
        elif PermissionCode.ROLES_MANAGE.value in requested_codes:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail="Only the built-in admin role may have roles:manage.",
            )

        permissions = list(
            db.scalars(
                select(Permission).where(Permission.code.in_(payload.permission_codes))
            ).all()
        )
        if {permission.code for permission in permissions} != requested_codes:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail="One or more permission codes are not in the application catalog.",
            )

        current_codes = sorted(permission.code for permission in role.permissions)
        next_codes = sorted(requested_codes)
        if current_codes != next_codes:
            changes["permission_codes"] = {
                "from": current_codes,
                "to": next_codes,
            }
            role.permissions = permissions

    if payload.is_active is not None and payload.is_active != role.is_active:
        if role.code == UserRole.ADMIN.value and not payload.is_active:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="The built-in admin role cannot be deactivated.",
            )
        if not payload.is_active:
            assigned_user_id = db.scalar(
                select(User.id).where(User.role == role.code, User.is_active.is_(True)).limit(1)
            )
            if assigned_user_id is not None:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail="Reassign active users before deactivating this role.",
                )
        changes["is_active"] = {
            "from": role.is_active,
            "to": payload.is_active,
        }
        role.is_active = payload.is_active

    if not changes:
        return _role_payload(role)

    event_type = "role_updated"
    if "is_active" in changes:
        event_type = "role_activated" if role.is_active else "role_deactivated"

    try:
        db.flush()
    except IntegrityError as error:
        if _is_role_conflict(error):
            db.rollback()
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="A role with this code or name already exists.",
            ) from error
        raise

    append_audit_event(
        db,
        actor=actor,
        event_type=event_type,
        target_type="role",
        target_id=_role_audit_target_id(role.code),
        details={"code": role.code, "changes": changes},
    )
    db.flush()
    return _role_payload(role)


def _is_role_conflict(error: IntegrityError) -> bool:
    diagnostic = getattr(error.orig, "diag", None)
    return getattr(diagnostic, "constraint_name", None) in {
        "roles_pkey",
        "uq_roles_name",
    }


def _role_audit_target_id(code: str) -> UUID:
    return uuid5(NAMESPACE_URL, f"idpp:role:{code}")
