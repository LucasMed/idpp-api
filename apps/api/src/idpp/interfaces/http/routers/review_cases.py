from __future__ import annotations

from datetime import UTC, datetime
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select

from idpp.audit import append_audit_event
from idpp.auth import AuthenticatedActor, require_csrf, require_permission
from idpp.backoffice import document_corrections, document_run_history
from idpp.db import DbSession
from idpp.domain.enums import ReviewCaseStatus
from idpp.interfaces.http.presenters import _processing_issue_payload, _review_case_payload
from idpp.invoice_validation import validation_payload
from idpp.models import Document, ProcessingIssue, ProcessingRun, ReviewCase, User
from idpp.permissions import PermissionCode
from idpp.schemas import ReviewCaseReopenInput, ReviewCaseResolveInput
from idpp.validation_store import load_validation

router = APIRouter()


@router.get("/review-cases")
def list_review_cases(
    actor: Annotated[
        AuthenticatedActor,
        Depends(require_permission(PermissionCode.REVIEW_CASES_READ)),
    ],
    db: DbSession,
    status_filter: Annotated[str | None, Query(alias="status")] = None,
    assigned_to_me: Annotated[bool, Query()] = False,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
) -> list[dict[str, object]]:
    statement = select(ReviewCase)
    if status_filter is not None:
        statement = statement.where(ReviewCase.status == status_filter)
    if assigned_to_me:
        statement = statement.where(ReviewCase.assigned_reviewer_user_id == actor.user_id)
    cases = db.scalars(statement.order_by(ReviewCase.created_at.desc()).limit(limit)).all()
    return [_review_case_payload(case) for case in cases]


@router.get("/review-cases/{case_id}")
def get_review_case(
    case_id: UUID,
    actor: Annotated[
        AuthenticatedActor,
        Depends(require_permission(PermissionCode.REVIEW_CASES_READ)),
    ],
    db: DbSession,
) -> dict[str, object]:
    case = db.get(ReviewCase, case_id)
    if case is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Review case not found.",
        )
    document = db.get(Document, case.document_id)
    run = db.get(ProcessingRun, case.current_run_id)
    issues = db.scalars(
        select(ProcessingIssue)
        .where(ProcessingIssue.processing_run_id == case.current_run_id)
        .order_by(ProcessingIssue.created_at)
    ).all()
    submitter = db.get(User, document.uploaded_by_user_id) if document else None
    validation = None
    if run is not None:
        try:
            validation = validation_payload(load_validation(db, run.id))
        except LookupError:
            validation = None
    payload = _review_case_payload(case)
    payload["document"] = (
        {
            "document_id": str(document.id),
            "original_filename": document.original_filename,
            "mime_type": document.mime_type,
            "byte_size": document.byte_size,
            "sha256": document.sha256,
            "created_at": document.created_at.isoformat(),
            "submitted_by_username": submitter.username if submitter else None,
        }
        if document
        else None
    )
    payload["current_run"] = (
        {
            "processing_run_id": str(run.id),
            "run_number": run.run_number,
            "kind": run.kind.value,
            "status": run.status.value,
            "created_at": run.created_at.isoformat(),
            "validation": validation,
        }
        if run
        else None
    )
    payload["run_history"] = document_run_history(db, case.document_id)
    payload["corrections"] = document_corrections(db, case.document_id)
    payload["issues"] = [_processing_issue_payload(issue) for issue in issues]
    return payload


@router.post("/review-cases/{case_id}/assign", status_code=status.HTTP_200_OK)
def assign_review_case(
    case_id: UUID,
    actor: Annotated[
        AuthenticatedActor,
        Depends(require_permission(PermissionCode.REVIEW_CASES_ASSIGN)),
    ],
    _csrf: Annotated[None, Depends(require_csrf)],
    db: DbSession,
) -> dict[str, object]:
    case = db.get(ReviewCase, case_id)
    if case is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Review case not found.",
        )
    if case.status is ReviewCaseStatus.RESOLVED or case.status is ReviewCaseStatus.CANCELLED:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="A closed review case cannot be assigned.",
        )
    case.assigned_reviewer_user_id = actor.user_id
    if case.status is ReviewCaseStatus.OPEN:
        case.status = ReviewCaseStatus.IN_REVIEW
    append_audit_event(
        db,
        actor=actor,
        event_type="review_case_assigned",
        target_type="review_case",
        target_id=case.id,
        details={
            "document_id": str(case.document_id),
            "assigned_reviewer_user_id": str(actor.user_id),
        },
    )
    db.flush()
    return _review_case_payload(case)


@router.post("/review-cases/{case_id}/resolve", status_code=status.HTTP_200_OK)
def resolve_review_case(
    case_id: UUID,
    payload: ReviewCaseResolveInput,
    actor: Annotated[
        AuthenticatedActor,
        Depends(require_permission(PermissionCode.REVIEW_CASES_RESOLVE)),
    ],
    _csrf: Annotated[None, Depends(require_csrf)],
    db: DbSession,
) -> dict[str, object]:
    case = db.get(ReviewCase, case_id)
    if case is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Review case not found.",
        )
    if (
        payload.expected_run_id != case.current_run_id
        or payload.expected_updated_at != case.updated_at
    ):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="The review case changed since it was loaded. Reload and try again.",
        )
    if case.status not in {ReviewCaseStatus.OPEN, ReviewCaseStatus.IN_REVIEW}:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Only open or in-review cases can be resolved.",
        )

    case.status = ReviewCaseStatus.RESOLVED
    case.resolution_code = payload.resolution_code
    case.resolution_note = payload.note.strip() if payload.note else None
    case.reopen_reason = None
    case.reopen_note = None
    case.resolved_at = datetime.now(UTC)
    append_audit_event(
        db,
        actor=actor,
        event_type="review_case_resolved",
        target_type="review_case",
        target_id=case.id,
        details={
            "document_id": str(case.document_id),
            "current_run_id": str(case.current_run_id),
            "resolution_code": case.resolution_code,
            "note": case.resolution_note,
        },
    )
    db.flush()
    return _review_case_payload(case)


@router.post("/review-cases/{case_id}/reopen", status_code=status.HTTP_200_OK)
def reopen_review_case(
    case_id: UUID,
    payload: ReviewCaseReopenInput,
    actor: Annotated[
        AuthenticatedActor,
        Depends(require_permission(PermissionCode.REVIEW_CASES_REOPEN)),
    ],
    _csrf: Annotated[None, Depends(require_csrf)],
    db: DbSession,
) -> dict[str, object]:
    case = db.get(ReviewCase, case_id)
    if case is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Review case not found.",
        )
    if (
        payload.expected_run_id != case.current_run_id
        or payload.expected_updated_at != case.updated_at
    ):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="The review case changed since it was loaded. Reload and try again.",
        )
    if case.status is not ReviewCaseStatus.RESOLVED:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Only resolved cases can be reopened.",
        )

    case.status = ReviewCaseStatus.OPEN
    case.resolution_code = None
    case.resolution_note = None
    case.resolved_at = None
    case.reopen_reason = payload.reason
    case.reopen_note = payload.note.strip() if payload.note else None
    append_audit_event(
        db,
        actor=actor,
        event_type="review_case_reopened",
        target_type="review_case",
        target_id=case.id,
        details={
            "document_id": str(case.document_id),
            "current_run_id": str(case.current_run_id),
            "reason": case.reopen_reason,
            "note": case.reopen_note,
        },
    )
    db.flush()
    return _review_case_payload(case)


@router.post("/review-cases/{case_id}/cancel", status_code=status.HTTP_200_OK)
def cancel_review_case(
    case_id: UUID,
    actor: Annotated[
        AuthenticatedActor,
        Depends(require_permission(PermissionCode.REVIEW_CASES_CANCEL)),
    ],
    _csrf: Annotated[None, Depends(require_csrf)],
    db: DbSession,
) -> dict[str, object]:
    case = db.get(ReviewCase, case_id)
    if case is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Review case not found.",
        )
    if case.status is ReviewCaseStatus.RESOLVED or case.status is ReviewCaseStatus.CANCELLED:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="The review case is already closed.",
        )
    case.status = ReviewCaseStatus.CANCELLED
    case.resolution_code = "cancelled_by_reviewer"
    case.resolution_note = None
    case.reopen_reason = None
    case.reopen_note = None
    append_audit_event(
        db,
        actor=actor,
        event_type="review_case_cancelled",
        target_type="review_case",
        target_id=case.id,
        details={"document_id": str(case.document_id)},
    )
    db.flush()
    return _review_case_payload(case)
