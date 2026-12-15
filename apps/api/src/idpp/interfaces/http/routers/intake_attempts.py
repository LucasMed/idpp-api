from __future__ import annotations

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, HTTPException, Query, status
from sqlalchemy import select

from idpp.auth import CurrentActor, permissions_for_actor
from idpp.db import DbSession
from idpp.interfaces.http.presenters import _intake_attempt_payload
from idpp.models import IntakeAttempt
from idpp.permissions import PermissionCode

router = APIRouter()


@router.get("/intake-attempts")
def list_intake_attempts(
    actor: CurrentActor,
    db: DbSession,
    status_filter: Annotated[str | None, Query(alias="status")] = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
) -> list[dict[str, object]]:
    actor_permissions = permissions_for_actor(db, actor)
    can_read_all = PermissionCode.INTAKE_ATTEMPTS_READ_ALL.value in actor_permissions
    can_read_own = PermissionCode.INTAKE_ATTEMPTS_READ_OWN.value in actor_permissions
    if not can_read_all and not can_read_own:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN)

    statement = select(IntakeAttempt)
    if not can_read_all:
        statement = statement.where(IntakeAttempt.submitted_by_user_id == actor.user_id)
    if status_filter is not None:
        statement = statement.where(IntakeAttempt.status == status_filter)
    attempts = db.scalars(statement.order_by(IntakeAttempt.created_at.desc()).limit(limit)).all()
    return [_intake_attempt_payload(attempt) for attempt in attempts]


@router.get("/intake-attempts/{attempt_id}")
def get_intake_attempt(
    attempt_id: UUID,
    actor: CurrentActor,
    db: DbSession,
) -> dict[str, object]:
    actor_permissions = permissions_for_actor(db, actor)
    can_read_all = PermissionCode.INTAKE_ATTEMPTS_READ_ALL.value in actor_permissions
    can_read_own = PermissionCode.INTAKE_ATTEMPTS_READ_OWN.value in actor_permissions
    if not can_read_all and not can_read_own:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN)

    attempt = db.get(IntakeAttempt, attempt_id)
    if attempt is None or (not can_read_all and attempt.submitted_by_user_id != actor.user_id):
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Intake attempt not found.",
        )
    return _intake_attempt_payload(attempt)
