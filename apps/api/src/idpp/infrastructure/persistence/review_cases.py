"""SQLAlchemy adapter for the review-case repository port."""

from __future__ import annotations

from uuid import UUID

from sqlalchemy.orm import Session

from idpp.application.use_cases.review_cases.errors import ReviewCaseNotFound
from idpp.domain.review_case import ReviewCase
from idpp.models import ReviewCase as ReviewCaseModel


def _to_entity(case: ReviewCaseModel) -> ReviewCase:
    return ReviewCase(
        id=case.id,
        document_id=case.document_id,
        current_run_id=case.current_run_id,
        status=case.status,
        priority=case.priority,
        assigned_reviewer_user_id=case.assigned_reviewer_user_id,
        resolution_code=case.resolution_code,
        resolution_note=case.resolution_note,
        reopen_reason=case.reopen_reason,
        reopen_note=case.reopen_note,
        created_at=case.created_at,
        updated_at=case.updated_at,
        resolved_at=case.resolved_at,
    )


class SqlAlchemyReviewCaseRepository:
    def __init__(self, session: Session) -> None:
        self._session = session

    def get(self, case_id: UUID) -> ReviewCase | None:
        case = self._session.get(ReviewCaseModel, case_id)
        return _to_entity(case) if case is not None else None

    def save(self, case: ReviewCase) -> ReviewCase:
        model = self._session.get(ReviewCaseModel, case.id)
        if model is None:
            raise ReviewCaseNotFound
        model.status = case.status
        model.assigned_reviewer_user_id = case.assigned_reviewer_user_id
        model.resolution_code = case.resolution_code
        model.resolution_note = case.resolution_note
        model.reopen_reason = case.reopen_reason
        model.reopen_note = case.reopen_note
        model.resolved_at = case.resolved_at
        self._session.flush()
        self._session.refresh(model)
        return _to_entity(model)
