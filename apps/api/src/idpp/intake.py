"""Intake failure classification and automatic review-case synchronization."""

from __future__ import annotations

from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from idpp.application.ports.intake import IntakeFailure
from idpp.domain.enums import (
    IntakeAttemptStatus,
    IntakeStage,
    ReviewCaseStatus,
    ReviewPriority,
)
from idpp.extraction import ExtractionRuntimeUnavailable
from idpp.extraction_store import ExtractionPersistenceError
from idpp.models import ReviewCase
from idpp.storage import (
    DocumentTooLarge,
    InvalidDocument,
    StorageCollision,
    UnsupportedDocumentType,
)
from idpp.validation_store import ValidationPersistenceError

__all__ = ["IntakeFailure", "describe_intake_failure", "sync_review_case"]


def describe_intake_failure(error: Exception) -> IntakeFailure:
    """Map an ingestion error to a safe, displayable failure description."""
    if isinstance(error, DocumentTooLarge):
        return IntakeFailure(
            status=IntakeAttemptStatus.REJECTED,
            stage=IntakeStage.RECEIVE,
            error_code="document_too_large",
            display_message="The document exceeds the configured size limit.",
            retryable=False,
        )
    if isinstance(error, UnsupportedDocumentType):
        return IntakeFailure(
            status=IntakeAttemptStatus.REJECTED,
            stage=IntakeStage.VALIDATE,
            error_code="unsupported_document_type",
            display_message="The document type is not supported.",
            retryable=False,
        )
    if isinstance(error, InvalidDocument):
        return IntakeFailure(
            status=IntakeAttemptStatus.REJECTED,
            stage=IntakeStage.VALIDATE,
            error_code="invalid_document",
            display_message="The document content is not valid for its declared type.",
            retryable=False,
        )
    if isinstance(error, StorageCollision):
        return IntakeFailure(
            status=IntakeAttemptStatus.FAILED,
            stage=IntakeStage.STORE,
            error_code="storage_collision",
            display_message="The document could not be stored. Try again.",
            retryable=True,
        )
    if isinstance(error, ExtractionRuntimeUnavailable):
        return IntakeFailure(
            status=IntakeAttemptStatus.FAILED,
            stage=IntakeStage.EXTRACT,
            error_code="extraction_unavailable",
            display_message="Document text extraction is temporarily unavailable.",
            retryable=True,
        )
    if isinstance(error, ExtractionPersistenceError):
        return IntakeFailure(
            status=IntakeAttemptStatus.FAILED,
            stage=IntakeStage.PERSIST,
            error_code="extraction_persistence_failed",
            display_message="Extraction results could not be stored. Try again.",
            retryable=True,
        )
    if isinstance(error, ValidationPersistenceError):
        return IntakeFailure(
            status=IntakeAttemptStatus.FAILED,
            stage=IntakeStage.PERSIST,
            error_code="validation_persistence_failed",
            display_message="Validation results could not be stored. Try again.",
            retryable=True,
        )
    return IntakeFailure(
        status=IntakeAttemptStatus.FAILED,
        stage=IntakeStage.PERSIST,
        error_code="unexpected_failure",
        display_message="The document could not be processed. Try again.",
        retryable=True,
    )


def sync_review_case(
    session: Session,
    *,
    document_id: UUID,
    run_id: UUID,
    needs_review: bool,
) -> ReviewCase | None:
    """Point the document case at the current run and resolve it when possible."""
    case = session.scalar(select(ReviewCase).where(ReviewCase.document_id == document_id))
    now = datetime.now(UTC)
    if not needs_review:
        if case is None:
            return None
        case.current_run_id = run_id
        case.status = ReviewCaseStatus.RESOLVED
        case.resolution_code = "validation_completed"
        case.resolved_at = now
        case.resolution_note = None
        case.reopen_reason = None
        case.reopen_note = None
        return case

    if case is None:
        case = ReviewCase(
            document_id=document_id,
            current_run_id=run_id,
            status=ReviewCaseStatus.OPEN,
            priority=ReviewPriority.NORMAL,
        )
        session.add(case)
        return case

    case.current_run_id = run_id
    if case.status in {ReviewCaseStatus.RESOLVED, ReviewCaseStatus.CANCELLED}:
        case.status = ReviewCaseStatus.OPEN
    case.resolution_code = None
    case.resolved_at = None
    case.resolution_note = None
    case.reopen_reason = None
    case.reopen_note = None
    return case
