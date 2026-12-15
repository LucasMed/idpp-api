"""Review-case aggregate with its allowed state transitions."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

from idpp.domain.enums import ReviewCaseStatus, ReviewPriority


class ReviewCaseTransitionError(Exception):
    """A review-case action is not allowed from the current state."""


def _normalized_note(note: str | None) -> str | None:
    return note.strip() if note else None


@dataclass
class ReviewCase:
    id: UUID
    document_id: UUID
    current_run_id: UUID
    status: ReviewCaseStatus
    priority: ReviewPriority
    assigned_reviewer_user_id: UUID | None
    resolution_code: str | None
    resolution_note: str | None
    reopen_reason: str | None
    reopen_note: str | None
    created_at: datetime
    updated_at: datetime
    resolved_at: datetime | None

    def assign(self, reviewer_user_id: UUID) -> None:
        if self.status in {ReviewCaseStatus.RESOLVED, ReviewCaseStatus.CANCELLED}:
            raise ReviewCaseTransitionError("A closed review case cannot be assigned.")
        self.assigned_reviewer_user_id = reviewer_user_id
        if self.status is ReviewCaseStatus.OPEN:
            self.status = ReviewCaseStatus.IN_REVIEW

    def resolve(self, *, resolution_code: str, note: str | None, now: datetime) -> None:
        if self.status not in {ReviewCaseStatus.OPEN, ReviewCaseStatus.IN_REVIEW}:
            raise ReviewCaseTransitionError("Only open or in-review cases can be resolved.")
        self.status = ReviewCaseStatus.RESOLVED
        self.resolution_code = resolution_code
        self.resolution_note = _normalized_note(note)
        self.reopen_reason = None
        self.reopen_note = None
        self.resolved_at = now

    def reopen(self, *, reason: str, note: str | None) -> None:
        if self.status is not ReviewCaseStatus.RESOLVED:
            raise ReviewCaseTransitionError("Only resolved cases can be reopened.")
        self.status = ReviewCaseStatus.OPEN
        self.resolution_code = None
        self.resolution_note = None
        self.resolved_at = None
        self.reopen_reason = reason
        self.reopen_note = _normalized_note(note)

    def cancel(self) -> None:
        if self.status in {ReviewCaseStatus.RESOLVED, ReviewCaseStatus.CANCELLED}:
            raise ReviewCaseTransitionError("The review case is already closed.")
        self.status = ReviewCaseStatus.CANCELLED
        self.resolution_code = "cancelled_by_reviewer"
        self.resolution_note = None
        self.reopen_reason = None
        self.reopen_note = None
