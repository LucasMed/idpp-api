from __future__ import annotations

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select

from idpp.auth import AuthenticatedActor, require_csrf, require_permission
from idpp.db import DbSession
from idpp.domain.enums import ProcessingRunStatus
from idpp.extraction_store import verify_extraction_snapshot
from idpp.intake import sync_review_case
from idpp.interfaces.http.presenters import _processing_issue_payload
from idpp.invoice_validation import FieldSource, validation_payload
from idpp.models import Document, ProcessingIssue, ProcessingRun
from idpp.permissions import PermissionCode
from idpp.schemas import InvoiceCorrectionInput, InvoiceCorrectionsInput
from idpp.validation_store import (
    ValidationPersistenceError,
    correct_invoice_field,
    correct_invoice_fields,
    latest_processing_run,
    load_validation,
    verify_manifest,
    verify_validation_snapshot,
)

router = APIRouter()


@router.post(
    "/processing-runs/{run_id}/corrections",
    status_code=status.HTTP_201_CREATED,
)
def correct_invoice_field_endpoint(
    run_id: UUID,
    payload: InvoiceCorrectionInput,
    actor: Annotated[
        AuthenticatedActor,
        Depends(require_permission(PermissionCode.DOCUMENTS_CORRECT)),
    ],
    _csrf: Annotated[None, Depends(require_csrf)],
    db: DbSession,
) -> dict[str, object]:
    requested_run = db.get(ProcessingRun, run_id)
    if requested_run is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Processing run not found.",
        )
    run = latest_processing_run(db, requested_run.document_id)
    if payload.expected_run_id is not None and payload.expected_run_id != run.id:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="The document changed since it was loaded. Reload and try again.",
        )
    try:
        correction = correct_invoice_field(
            db,
            parent_run=run,
            field=payload.field,
            value=payload.value,
            actor=actor,
            source=FieldSource(payload.source),
        )
    except LookupError as error:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Validation results were not found for this run.",
        ) from error
    except ValueError as error:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=str(error),
        ) from error
    except ValidationPersistenceError as error:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Validation results could not be stored.",
        ) from error

    sync_review_case(
        db,
        document_id=correction.document_id,
        run_id=correction.id,
        needs_review=correction.status is ProcessingRunStatus.NEEDS_REVIEW,
    )
    validation = load_validation(db, correction.id)
    return {
        "processing_run_id": str(correction.id),
        "parent_run_id": (str(correction.parent_run_id) if correction.parent_run_id else None),
        "document_id": str(correction.document_id),
        "run_number": correction.run_number,
        "status": correction.status.value,
        "validation": validation_payload(validation),
        "validation_sha256": correction.validation_sha256,
        "manifest_sha256": correction.manifest_sha256,
    }


@router.post(
    "/processing-runs/{run_id}/corrections/batch",
    status_code=status.HTTP_201_CREATED,
)
def correct_invoice_fields_endpoint(
    run_id: UUID,
    payload: InvoiceCorrectionsInput,
    actor: Annotated[
        AuthenticatedActor,
        Depends(require_permission(PermissionCode.DOCUMENTS_CORRECT)),
    ],
    _csrf: Annotated[None, Depends(require_csrf)],
    db: DbSession,
) -> dict[str, object]:
    requested_run = db.get(ProcessingRun, run_id)
    if requested_run is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Processing run not found.",
        )
    run = latest_processing_run(db, requested_run.document_id)
    if payload.expected_run_id is not None and payload.expected_run_id != run.id:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="The document changed since it was loaded. Reload and try again.",
        )
    try:
        correction = correct_invoice_fields(
            db,
            parent_run=run,
            corrections=tuple(
                (item.field, item.value, FieldSource(item.source)) for item in payload.corrections
            ),
            actor=actor,
        )
    except LookupError as error:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Validation results were not found for this run.",
        ) from error
    except ValueError as error:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=str(error),
        ) from error
    except ValidationPersistenceError as error:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Validation results could not be stored.",
        ) from error

    sync_review_case(
        db,
        document_id=correction.document_id,
        run_id=correction.id,
        needs_review=correction.status is ProcessingRunStatus.NEEDS_REVIEW,
    )
    validation = load_validation(db, correction.id)
    return {
        "processing_run_id": str(correction.id),
        "parent_run_id": str(correction.parent_run_id) if correction.parent_run_id else None,
        "document_id": str(correction.document_id),
        "run_number": correction.run_number,
        "status": correction.status.value,
        "validation": validation_payload(validation),
        "validation_sha256": correction.validation_sha256,
        "manifest_sha256": correction.manifest_sha256,
    }


@router.get("/processing-runs/{run_id}")
def get_processing_run(
    run_id: UUID,
    actor: Annotated[
        AuthenticatedActor,
        Depends(require_permission(PermissionCode.PROCESSING_RUNS_READ)),
    ],
    db: DbSession,
) -> dict[str, object]:
    run = db.get(ProcessingRun, run_id)
    if run is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Processing run not found.",
        )
    document = db.get(Document, run.document_id)
    try:
        validation = load_validation(db, run.id)
    except LookupError as error:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Validation results were not found for this run.",
        ) from error
    return {
        "processing_run_id": str(run.id),
        "document_id": str(run.document_id),
        "parent_run_id": str(run.parent_run_id) if run.parent_run_id else None,
        "run_number": run.run_number,
        "kind": run.kind.value,
        "status": run.status.value,
        "original_filename": document.original_filename if document else None,
        "validation": validation_payload(validation),
        "validation_sha256": run.validation_sha256,
        "manifest_sha256": run.manifest_sha256,
    }


@router.get("/processing-runs/{run_id}/verification")
def verify_processing_run(
    run_id: UUID,
    actor: Annotated[
        AuthenticatedActor,
        Depends(require_permission(PermissionCode.PROCESSING_RUNS_VERIFY)),
    ],
    db: DbSession,
) -> dict[str, object]:
    run = db.get(ProcessingRun, run_id)
    if run is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Processing run not found.",
        )
    return {
        "processing_run_id": str(run.id),
        "extraction_sha256": run.extraction_sha256,
        "validation_sha256": run.validation_sha256,
        "manifest_sha256": run.manifest_sha256,
        "extraction_verified": (
            verify_extraction_snapshot(db, run.id) if run.extraction_sha256 is not None else None
        ),
        "validation_verified": verify_validation_snapshot(db, run.id),
        "manifest_verified": verify_manifest(db, run.id),
    }


@router.get("/processing-runs/{run_id}/issues")
def list_processing_issues(
    run_id: UUID,
    actor: Annotated[
        AuthenticatedActor,
        Depends(require_permission(PermissionCode.PROCESSING_ISSUES_READ)),
    ],
    db: DbSession,
) -> list[dict[str, object]]:
    if db.get(ProcessingRun, run_id) is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Processing run not found.",
        )
    issues = db.scalars(
        select(ProcessingIssue)
        .where(ProcessingIssue.processing_run_id == run_id)
        .order_by(ProcessingIssue.created_at)
    ).all()
    return [_processing_issue_payload(issue) for issue in issues]
