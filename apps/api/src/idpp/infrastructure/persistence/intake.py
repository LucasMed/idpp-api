"""SQLAlchemy adapters for intake attempts and processing-run outcomes."""

from __future__ import annotations

from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy.orm import Session

from idpp.application.ports.intake import IntakeFailure
from idpp.domain.enums import (
    IntakeAttemptStatus,
    IntakeChannel,
    ProcessingIssueSeverity,
    ProcessingIssueStage,
)
from idpp.intake import sync_review_case
from idpp.invoice_extraction import ExtractionOutcome, InvoiceExtractionResult
from idpp.invoice_validation import InvoiceValidation
from idpp.models import IntakeAttempt, ProcessingIssue

_RETRYABLE_REASON_CODES = frozenset({"provider_unavailable", "invalid_provider_output"})


class SqlAlchemyIntakeAttemptRepository:
    def __init__(self, session: Session) -> None:
        self._session = session

    def open(
        self,
        *,
        submitted_by_user_id: UUID,
        channel: IntakeChannel,
        original_filename: str | None,
    ) -> UUID:
        attempt = IntakeAttempt(
            submitted_by_user_id=submitted_by_user_id,
            channel=channel,
            status=IntakeAttemptStatus.PENDING,
            original_filename=original_filename,
        )
        self._session.add(attempt)
        self._session.flush()
        return attempt.id

    def mark_accepted(self, attempt_id: UUID, document_id: UUID) -> None:
        attempt = self._session.get(IntakeAttempt, attempt_id)
        if attempt is None:
            return
        attempt.status = IntakeAttemptStatus.ACCEPTED
        attempt.document_id = document_id
        attempt.failed_stage = None
        attempt.error_code = None
        attempt.display_message = None
        attempt.retryable = False
        attempt.completed_at = datetime.now(UTC)

    def mark_failed(self, attempt_id: UUID, failure: IntakeFailure) -> None:
        attempt = self._session.get(IntakeAttempt, attempt_id)
        if attempt is None:
            return
        attempt.status = failure.status
        attempt.failed_stage = failure.stage
        attempt.error_code = failure.error_code
        attempt.display_message = failure.display_message
        attempt.retryable = failure.retryable
        attempt.completed_at = datetime.now(UTC)


class SqlAlchemyRunOutcomeRepository:
    def __init__(self, session: Session) -> None:
        self._session = session

    def record(
        self,
        *,
        run_id: UUID,
        document_id: UUID,
        invoice_result: InvoiceExtractionResult,
        validation: InvoiceValidation,
    ) -> None:
        issues: list[ProcessingIssue] = []
        if invoice_result.reason_code is not None:
            issues.append(
                ProcessingIssue(
                    processing_run_id=run_id,
                    stage=ProcessingIssueStage.INVOICE_EXTRACTION,
                    severity=ProcessingIssueSeverity.ERROR,
                    code=invoice_result.reason_code,
                    message="Structured invoice extraction did not produce a safe result.",
                    retryable=invoice_result.reason_code in _RETRYABLE_REASON_CODES,
                )
            )
        if validation.issue_reason_code is not None:
            issues.append(
                ProcessingIssue(
                    processing_run_id=run_id,
                    stage=ProcessingIssueStage.VALIDATION,
                    severity=ProcessingIssueSeverity.WARNING,
                    code=validation.issue_reason_code,
                    message="Deterministic validation requires human review.",
                    retryable=False,
                )
            )
        for issue in issues:
            self._session.add(issue)
        sync_review_case(
            self._session,
            document_id=document_id,
            run_id=run_id,
            needs_review=validation.outcome is ExtractionOutcome.NEEDS_REVIEW,
        )
        self._session.flush()
