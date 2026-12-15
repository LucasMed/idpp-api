"""Assign a review case to the acting reviewer."""

from __future__ import annotations

from uuid import UUID

from idpp.application.actors import AuthenticatedActor
from idpp.application.ports import AuditLog, ReviewCaseRepository
from idpp.domain.review_case import ReviewCase

from .errors import ReviewCaseNotFound


class AssignCase:
    def __init__(self, *, cases: ReviewCaseRepository, audit: AuditLog) -> None:
        self._cases = cases
        self._audit = audit

    def execute(self, actor: AuthenticatedActor, case_id: UUID) -> ReviewCase:
        case = self._cases.get(case_id)
        if case is None:
            raise ReviewCaseNotFound
        case.assign(actor.user_id)
        saved = self._cases.save(case)
        self._audit.record(
            actor=actor,
            event_type="review_case_assigned",
            target_type="review_case",
            target_id=saved.id,
            details={
                "document_id": str(saved.document_id),
                "assigned_reviewer_user_id": str(actor.user_id),
            },
        )
        return saved
