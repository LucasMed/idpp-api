from __future__ import annotations

from datetime import datetime
from typing import BinaryIO
from uuid import UUID

from fastapi import Request, Response

from idpp.application.actors import AuthenticatedActor
from idpp.application.use_cases.auth.results import (
    AuthenticatedUserView,
    DeviceTokenResult,
)
from idpp.config import Settings
from idpp.domain.accounts import Account
from idpp.domain.enums import role_code
from idpp.domain.review_case import ReviewCase as ReviewCaseEntity
from idpp.domain.roles import Role as RoleEntity
from idpp.models import AuditEvent, IntakeAttempt, ProcessingIssue, ReviewCase, Role, User


def _intake_attempt_payload(attempt: IntakeAttempt) -> dict[str, object]:
    return {
        "id": str(attempt.id),
        "submitted_by_user_id": str(attempt.submitted_by_user_id),
        "document_id": str(attempt.document_id) if attempt.document_id else None,
        "channel": attempt.channel.value,
        "status": attempt.status.value,
        "failed_stage": attempt.failed_stage.value if attempt.failed_stage else None,
        "error_code": attempt.error_code,
        "display_message": attempt.display_message,
        "retryable": attempt.retryable,
        "original_filename": attempt.original_filename,
        "created_at": attempt.created_at.isoformat(),
        "completed_at": attempt.completed_at.isoformat() if attempt.completed_at else None,
    }


def _safe_audit_details(details: dict[str, object]) -> dict[str, object]:
    sensitive_names = ("password", "session", "token", "secret", "credential")

    def _safe_value(value: object) -> object:
        if isinstance(value, dict):
            return _safe_audit_details(value)
        if isinstance(value, list):
            return [_safe_value(item) for item in value]
        return value

    return {
        key: _safe_value(value)
        for key, value in details.items()
        if not any(name in key.casefold() for name in sensitive_names)
    }


def _role_payload(role: Role | RoleEntity) -> dict[str, object]:
    if isinstance(role, RoleEntity):
        permission_codes = sorted(role.permission_codes)
    else:
        permission_codes = sorted(permission.code for permission in role.permissions)
    return {
        "code": role.code,
        "name": role.name,
        "description": role.description,
        "is_system": role.is_system,
        "is_active": role.is_active,
        "permission_codes": permission_codes,
    }


def _audit_event_payload(
    event: AuditEvent,
    usernames: dict[UUID, str],
) -> dict[str, object]:
    return {
        "id": str(event.id),
        "actor_type": event.actor_type.value,
        "actor_user_id": str(event.actor_user_id) if event.actor_user_id else None,
        "actor_username": (
            usernames.get(event.actor_user_id) if event.actor_user_id is not None else None
        ),
        "actor_system": event.actor_system,
        "action": event.event_type,
        "target_type": event.target_type,
        "target_id": str(event.target_id),
        "details": _safe_audit_details(event.details),
        "occurred_at": event.occurred_at.isoformat(),
    }


def _processing_issue_payload(issue: ProcessingIssue) -> dict[str, object]:
    return {
        "id": str(issue.id),
        "processing_run_id": str(issue.processing_run_id),
        "stage": issue.stage.value,
        "severity": issue.severity.value,
        "code": issue.code,
        "message": issue.message,
        "retryable": issue.retryable,
        "created_at": issue.created_at.isoformat(),
    }


def _review_case_payload(case: ReviewCase | ReviewCaseEntity) -> dict[str, object]:
    return {
        "id": str(case.id),
        "document_id": str(case.document_id),
        "current_run_id": str(case.current_run_id),
        "status": case.status.value,
        "priority": case.priority.value,
        "assigned_reviewer_user_id": (
            str(case.assigned_reviewer_user_id) if case.assigned_reviewer_user_id else None
        ),
        "resolution_code": case.resolution_code,
        "resolution_note": case.resolution_note,
        "reopen_reason": case.reopen_reason,
        "reopen_note": case.reopen_note,
        "created_at": case.created_at.isoformat(),
        "updated_at": case.updated_at.isoformat(),
        "resolved_at": case.resolved_at.isoformat() if case.resolved_at else None,
    }


def _public_user(user: User | AuthenticatedActor | Account) -> dict[str, object]:
    if isinstance(user, AuthenticatedActor):
        user_id = user.user_id
        is_active = True
        must_change_password = False
    else:
        user_id = user.id
        is_active = user.is_active
        must_change_password = user.must_change_password
    return {
        "id": str(user_id),
        "username": user.username,
        "role": role_code(user.role),
        "is_active": is_active,
        "must_change_password": must_change_password,
    }


def _authenticated_user(view: AuthenticatedUserView) -> dict[str, object]:
    return {
        "id": str(view.id),
        "username": view.username,
        "role": role_code(view.role),
        "is_active": view.is_active,
        "must_change_password": view.must_change_password,
        "permissions": sorted(view.permissions),
    }


def _device_token_payload(result: DeviceTokenResult) -> dict[str, object]:
    return {
        "token_type": "Bearer",
        "user": _authenticated_user(result.user),
        "access_token": result.access_token,
        "access_expires_at": result.access_expires_at.isoformat(),
        "refresh_token": result.refresh_token,
        "refresh_expires_at": result.refresh_expires_at.isoformat(),
    }


def _set_session_cookie(
    response: Response,
    *,
    request: Request,
    settings: Settings,
    token: str,
    expires_at: datetime,
) -> None:
    response.set_cookie(
        key=settings.session_cookie_name,
        value=token,
        max_age=settings.session_ttl_seconds,
        expires=expires_at,
        path="/",
        secure=request.url.scheme == "https",
        httponly=True,
        samesite=settings.cookie_samesite,
    )


def _clear_session_cookie(response: Response, *, request: Request, settings: Settings) -> None:
    response.delete_cookie(
        key=settings.session_cookie_name,
        path="/",
        secure=request.url.scheme == "https",
        httponly=True,
        samesite=settings.cookie_samesite,
    )


def _clear_login_nonce_cookie(
    response: Response,
    *,
    request: Request,
    settings: Settings,
) -> None:
    response.delete_cookie(
        key=settings.login_nonce_cookie_name,
        path="/",
        secure=request.url.scheme == "https",
        httponly=True,
        samesite="strict",
    )


def _stream_document(source: BinaryIO):
    try:
        while chunk := source.read(64 * 1024):
            yield chunk
    finally:
        source.close()
