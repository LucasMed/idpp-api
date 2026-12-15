"""Resolve a review case with a controlled resolution code."""

from __future__ import annotations

from datetime import datetime
from uuid import UUID

from idpp.application.actors import AuthenticatedActor
from idpp.application.ports import AuditLog, Clock, ReviewCaseRepository
from idpp.domain.review_case import ReviewCase

from .concurrency import ensure_expected_state
from .errors import ReviewCaseNotFound


class ResolveCase:
    def __init__(
        self,
        *,
        cases: ReviewCaseRepository,
        audit: AuditLog,
        clock: Clock,
    ) -> None:
        self._cases = cases
        self._audit = audit
        self._clock = clock

    def execute(
        self,
        actor: AuthenticatedActor,
        case_id: UUID,
        *,
        resolution_code: str,
        note: str | None,
        expected_run_id: UUID,
        expected_updated_at: datetime,
    ) -> ReviewCase:
        case = self._cases.get(case_id)
        if case is None:
            raise ReviewCaseNotFound
        ensure_expected_state(
            case,
            expected_run_id=expected_run_id,
            expected_updated_at=expected_updated_at,
        )
        case.resolve(resolution_code=resolution_code, note=note, now=self._clock.now())
        saved = self._cases.save(case)
        self._audit.record(
            actor=actor,
            event_type="review_case_resolved",
            target_type="review_case",
            target_id=saved.id,
            details={
                "document_id": str(saved.document_id),
                "current_run_id": str(saved.current_run_id),
                "resolution_code": saved.resolution_code,
                "note": saved.resolution_note,
            },
        )
        return saved
