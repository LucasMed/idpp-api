"""Ports used to record document intake attempts and processing-run outcomes."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol
from uuid import UUID

from idpp.domain.enums import IntakeAttemptStatus, IntakeChannel, IntakeStage
from idpp.invoice_extraction import InvoiceExtractionResult
from idpp.invoice_validation import InvoiceValidation


@dataclass(frozen=True)
class IntakeFailure:
    status: IntakeAttemptStatus
    stage: IntakeStage
    error_code: str
    display_message: str
    retryable: bool


class IntakeAttemptRepository(Protocol):
    def open(
        self,
        *,
        submitted_by_user_id: UUID,
        channel: IntakeChannel,
        original_filename: str | None,
    ) -> UUID: ...

    def mark_accepted(self, attempt_id: UUID, document_id: UUID) -> None: ...

    def mark_failed(self, attempt_id: UUID, failure: IntakeFailure) -> None: ...


class RunOutcomeRepository(Protocol):
    def record(
        self,
        *,
        run_id: UUID,
        document_id: UUID,
        invoice_result: InvoiceExtractionResult,
        validation: InvoiceValidation,
    ) -> None: ...
