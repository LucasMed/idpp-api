from __future__ import annotations

from datetime import UTC, datetime
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select

from idpp.auth import AuthenticatedActor, require_permission
from idpp.db import DbSession
from idpp.interfaces.http.presenters import _audit_event_payload
from idpp.models import AuditEvent, User
from idpp.permissions import PermissionCode

router = APIRouter()


@router.get("/admin/audit-events")
def list_audit_events(
    actor: Annotated[
        AuthenticatedActor,
        Depends(require_permission(PermissionCode.AUDIT_READ)),
    ],
    db: DbSession,
    actor_user_id: Annotated[str | None, Query()] = None,
    target_type: Annotated[str | None, Query()] = None,
    target_id: Annotated[str | None, Query()] = None,
    action: Annotated[str | None, Query()] = None,
    from_: Annotated[str | None, Query(alias="from")] = None,
    to: Annotated[str | None, Query(alias="to")] = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> list[dict[str, object]]:
    actor_user_id = actor_user_id.strip() if actor_user_id else None
    target_type = target_type.strip() if target_type else None
    target_id = target_id.strip() if target_id else None
    action = action.strip() if action else None
    from_value = from_.strip() if from_ else None
    to_value = to.strip() if to else None

    try:
        parsed_actor_user_id = UUID(actor_user_id) if actor_user_id else None
        parsed_target_id = UUID(target_id) if target_id else None
    except ValueError as error:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="actor_user_id and target_id must be valid UUIDs.",
        ) from error

    def parse_datetime(value: str, field: str) -> datetime:
        try:
            parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
        except ValueError as error:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail=f"{field} must be a valid ISO-8601 date.",
            ) from error
        if parsed.tzinfo is None:
            return parsed.replace(tzinfo=UTC)
        return parsed.astimezone(UTC)

    parsed_from = parse_datetime(from_value, "from") if from_value else None
    parsed_to = parse_datetime(to_value, "to") if to_value else None
    if parsed_from is not None and parsed_to is not None and parsed_from > parsed_to:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="The from date must be earlier than or equal to the to date.",
        )

    statement = select(AuditEvent)
    if parsed_actor_user_id is not None:
        statement = statement.where(AuditEvent.actor_user_id == parsed_actor_user_id)
    if target_type is not None:
        statement = statement.where(AuditEvent.target_type == target_type)
    if parsed_target_id is not None:
        statement = statement.where(AuditEvent.target_id == parsed_target_id)
    if action is not None:
        statement = statement.where(AuditEvent.event_type == action)
    if parsed_from is not None:
        statement = statement.where(AuditEvent.occurred_at >= parsed_from)
    if parsed_to is not None:
        statement = statement.where(AuditEvent.occurred_at <= parsed_to)

    events = db.scalars(
        statement.order_by(AuditEvent.occurred_at.desc(), AuditEvent.id.desc())
        .limit(limit)
        .offset(offset)
    ).all()
    actor_ids = {event.actor_user_id for event in events if event.actor_user_id is not None}
    users = db.scalars(select(User).where(User.id.in_(actor_ids))).all() if actor_ids else []
    usernames = {user.id: user.username for user in users}
    return [_audit_event_payload(event, usernames) for event in events]
