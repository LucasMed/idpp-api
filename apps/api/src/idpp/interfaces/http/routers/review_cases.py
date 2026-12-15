from __future__ import annotations

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select

from idpp.application.use_cases.review_cases import (
    AssignCase,
    CancelCase,
    ReopenCase,
    ResolveCase,
    ReviewCaseNotFound,
    ReviewCaseTransitionError,
    StaleReviewCase,
)
from idpp.auth import AuthenticatedActor, require_csrf, require_permission
from idpp.backoffice import document_corrections, document_run_history
from idpp.db import DbSession
from idpp.infrastructure.persistence.audit import SqlAlchemyAuditLog
from idpp.infrastructure.persistence.review_cases import SqlAlchemyReviewCaseRepository
from idpp.infrastructure.security import SystemClock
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
    use_case = AssignCase(
        cases=SqlAlchemyReviewCaseRepository(db),
        audit=SqlAlchemyAuditLog(db),
    )
    try:
        case = use_case.execute(actor, case_id)
    except ReviewCaseNotFound as error:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Review case not found.",
        ) from error
    except ReviewCaseTransitionError as error:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(error),
        ) from error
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
    use_case = ResolveCase(
        cases=SqlAlchemyReviewCaseRepository(db),
        audit=SqlAlchemyAuditLog(db),
        clock=SystemClock(),
    )
    try:
        case = use_case.execute(
            actor,
            case_id,
            resolution_code=payload.resolution_code,
            note=payload.note,
            expected_run_id=payload.expected_run_id,
            expected_updated_at=payload.expected_updated_at,
        )
    except ReviewCaseNotFound as error:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Review case not found.",
        ) from error
    except StaleReviewCase as error:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="The review case changed since it was loaded. Reload and try again.",
        ) from error
    except ReviewCaseTransitionError as error:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(error),
        ) from error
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
    use_case = ReopenCase(
        cases=SqlAlchemyReviewCaseRepository(db),
        audit=SqlAlchemyAuditLog(db),
    )
    try:
        case = use_case.execute(
            actor,
            case_id,
            reason=payload.reason,
            note=payload.note,
            expected_run_id=payload.expected_run_id,
            expected_updated_at=payload.expected_updated_at,
        )
    except ReviewCaseNotFound as error:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Review case not found.",
        ) from error
    except StaleReviewCase as error:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="The review case changed since it was loaded. Reload and try again.",
        ) from error
    except ReviewCaseTransitionError as error:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(error),
        ) from error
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
    use_case = CancelCase(
        cases=SqlAlchemyReviewCaseRepository(db),
        audit=SqlAlchemyAuditLog(db),
    )
    try:
        case = use_case.execute(actor, case_id)
    except ReviewCaseNotFound as error:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Review case not found.",
        ) from error
    except ReviewCaseTransitionError as error:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(error),
        ) from error
    return _review_case_payload(case)
