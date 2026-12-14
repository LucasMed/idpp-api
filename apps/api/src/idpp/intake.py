"""Write side of the backoffice: intake attempts, processing issues, review cases."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from idpp.domain.enums import (
    IntakeAttemptStatus,
    IntakeChannel,
    IntakeStage,
    ProcessingIssueSeverity,
    ProcessingIssueStage,
    ReviewCaseStatus,
    ReviewPriority,
)
from idpp.extraction import ExtractionRuntimeUnavailable
from idpp.extraction_store import ExtractionPersistenceError
from idpp.invoice_extraction import ExtractionOutcome, InvoiceExtractionResult
from idpp.invoice_validation import InvoiceValidation
from idpp.models import (
    IntakeAttempt,
    ProcessingIssue,
    ProcessingRun,
    ReviewCase,
)
from idpp.storage import (
    DocumentTooLarge,
    InvalidDocument,
    StorageCollision,
    UnsupportedDocumentType,
)
from idpp.validation_store import ValidationPersistenceError

RETRYABLE_REASON_CODES = frozenset({"provider_unavailable", "invalid_provider_output"})


@dataclass(frozen=True)
class IntakeFailure:
    status: IntakeAttemptStatus
    stage: IntakeStage
    error_code: str
    display_message: str
    retryable: bool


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


def open_intake_attempt(
    session_factory: sessionmaker[Session],
    *,
    submitted_by_user_id: UUID,
    channel: IntakeChannel,
    original_filename: str | None,
) -> UUID:
    """Record the attempt in its own transaction so it survives an ingest rollback."""
    with session_factory() as session:
        attempt = IntakeAttempt(
            submitted_by_user_id=submitted_by_user_id,
            channel=channel,
            status=IntakeAttemptStatus.PENDING,
            original_filename=original_filename,
        )
        session.add(attempt)
        session.commit()
        return attempt.id


def mark_attempt_accepted(session: Session, attempt_id: UUID, document_id: UUID) -> None:
    """Mark the attempt accepted inside the ingest transaction."""
    attempt = session.get(IntakeAttempt, attempt_id)
    if attempt is None:
        return
    attempt.status = IntakeAttemptStatus.ACCEPTED
    attempt.document_id = document_id
    attempt.failed_stage = None
    attempt.error_code = None
    attempt.display_message = None
    attempt.retryable = False
    attempt.completed_at = datetime.now(UTC)


def mark_attempt_failed(
    session_factory: sessionmaker[Session],
    attempt_id: UUID,
    failure: IntakeFailure,
) -> None:
    """Record the failure in its own transaction after the ingest rollback."""
    with session_factory() as session:
        attempt = session.get(IntakeAttempt, attempt_id)
        if attempt is None:
            return
        attempt.status = failure.status
        attempt.failed_stage = failure.stage
        attempt.error_code = failure.error_code
        attempt.display_message = failure.display_message
        attempt.retryable = failure.retryable
        attempt.completed_at = datetime.now(UTC)
        session.commit()


def record_run_outcome(
    session: Session,
    run: ProcessingRun,
    invoice_result: InvoiceExtractionResult,
    validation: InvoiceValidation,
) -> None:
    """Persist processing issues and keep the document review case in sync."""
    issues: list[ProcessingIssue] = []
    if invoice_result.reason_code is not None:
        issues.append(
            ProcessingIssue(
                processing_run_id=run.id,
                stage=ProcessingIssueStage.INVOICE_EXTRACTION,
                severity=ProcessingIssueSeverity.ERROR,
                code=invoice_result.reason_code,
                message="Structured invoice extraction did not produce a safe result.",
                retryable=invoice_result.reason_code in RETRYABLE_REASON_CODES,
            )
        )
    if validation.issue_reason_code is not None:
        issues.append(
            ProcessingIssue(
                processing_run_id=run.id,
                stage=ProcessingIssueStage.VALIDATION,
                severity=ProcessingIssueSeverity.WARNING,
                code=validation.issue_reason_code,
                message="Deterministic validation requires human review.",
                retryable=False,
            )
        )
    for issue in issues:
        session.add(issue)

    sync_review_case(
        session,
        document_id=run.document_id,
        run=run,
        needs_review=validation.outcome is ExtractionOutcome.NEEDS_REVIEW,
    )
    session.flush()


def sync_review_case(
    session: Session,
    *,
    document_id: UUID,
    run: ProcessingRun,
    needs_review: bool,
) -> ReviewCase | None:
    """Point the document case at the current run and resolve it when possible."""
    case = session.scalar(select(ReviewCase).where(ReviewCase.document_id == document_id))
    now = datetime.now(UTC)
    if not needs_review:
        if case is None:
            return None
        case.current_run_id = run.id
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
            current_run_id=run.id,
            status=ReviewCaseStatus.OPEN,
            priority=ReviewPriority.NORMAL,
        )
        session.add(case)
        return case

    case.current_run_id = run.id
    if case.status in {ReviewCaseStatus.RESOLVED, ReviewCaseStatus.CANCELLED}:
        case.status = ReviewCaseStatus.OPEN
    case.resolution_code = None
    case.resolved_at = None
    case.resolution_note = None
    case.reopen_reason = None
    case.reopen_note = None
    return case
