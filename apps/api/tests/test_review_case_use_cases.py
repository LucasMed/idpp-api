from __future__ import annotations

import copy
import subprocess
import sys
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

import pytest

from idpp.application.actors import AuthenticatedActor
from idpp.application.use_cases.review_cases import (
    AssignCase,
    CancelCase,
    ReopenCase,
    ResolveCase,
    ReviewCaseNotFound,
    ReviewCaseTransitionError,
    StaleReviewCase,
)
from idpp.domain.enums import ReviewCaseStatus, ReviewPriority, UserRole
from idpp.domain.review_case import ReviewCase

NOW = datetime(2026, 1, 1, 12, 0, tzinfo=UTC)
SAVED_AT = NOW + timedelta(minutes=1)


class FixedClock:
    def __init__(self, now: datetime = NOW) -> None:
        self._now = now

    def now(self) -> datetime:
        return self._now


class FakeReviewCaseRepository:
    def __init__(self, *cases: ReviewCase) -> None:
        self.cases: dict[UUID, ReviewCase] = {case.id: copy.deepcopy(case) for case in cases}
        self.saved: list[ReviewCase] = []

    def get(self, case_id: UUID) -> ReviewCase | None:
        case = self.cases.get(case_id)
        return copy.deepcopy(case) if case is not None else None

    def save(self, case: ReviewCase) -> ReviewCase:
        stored = copy.deepcopy(case)
        stored.updated_at = SAVED_AT
        self.cases[stored.id] = stored
        self.saved.append(copy.deepcopy(stored))
        return copy.deepcopy(stored)


class FakeAuditLog:
    def __init__(self) -> None:
        self.events: list[dict[str, object]] = []

    def record(
        self,
        *,
        actor: AuthenticatedActor,
        event_type: str,
        target_type: str,
        target_id: UUID,
        details: dict[str, object],
    ) -> None:
        self.events.append(
            {
                "actor": actor,
                "event_type": event_type,
                "target_type": target_type,
                "target_id": target_id,
                "details": details,
            }
        )


def _case(
    *,
    status: ReviewCaseStatus = ReviewCaseStatus.OPEN,
    assigned_reviewer_user_id: UUID | None = None,
    resolution_code: str | None = None,
    resolution_note: str | None = None,
    reopen_reason: str | None = None,
    reopen_note: str | None = None,
    resolved_at: datetime | None = None,
) -> ReviewCase:
    return ReviewCase(
        id=uuid4(),
        document_id=uuid4(),
        current_run_id=uuid4(),
        status=status,
        priority=ReviewPriority.NORMAL,
        assigned_reviewer_user_id=assigned_reviewer_user_id,
        resolution_code=resolution_code,
        resolution_note=resolution_note,
        reopen_reason=reopen_reason,
        reopen_note=reopen_note,
        created_at=NOW - timedelta(hours=1),
        updated_at=NOW,
        resolved_at=resolved_at,
    )


def _actor() -> AuthenticatedActor:
    return AuthenticatedActor(
        user_id=uuid4(),
        username="reviewer",
        role=UserRole.REVIEWER,
        session_id=uuid4(),
        session_token="raw-token",
    )


def test_assign_open_case_moves_to_in_review_and_records_audit() -> None:
    case = _case()
    repo = FakeReviewCaseRepository(case)
    audit = FakeAuditLog()
    actor = _actor()

    result = AssignCase(cases=repo, audit=audit).execute(actor, case.id)

    assert result.status is ReviewCaseStatus.IN_REVIEW
    assert result.assigned_reviewer_user_id == actor.user_id
    assert repo.saved[0].status is ReviewCaseStatus.IN_REVIEW
    assert audit.events == [
        {
            "actor": actor,
            "event_type": "review_case_assigned",
            "target_type": "review_case",
            "target_id": case.id,
            "details": {
                "document_id": str(case.document_id),
                "assigned_reviewer_user_id": str(actor.user_id),
            },
        }
    ]


def test_assign_in_review_case_keeps_status_and_reassigns() -> None:
    case = _case(status=ReviewCaseStatus.IN_REVIEW)
    actor = _actor()

    result = AssignCase(cases=FakeReviewCaseRepository(case), audit=FakeAuditLog()).execute(
        actor, case.id
    )

    assert result.status is ReviewCaseStatus.IN_REVIEW
    assert result.assigned_reviewer_user_id == actor.user_id


@pytest.mark.parametrize("status", [ReviewCaseStatus.RESOLVED, ReviewCaseStatus.CANCELLED])
def test_assign_closed_case_is_rejected(status: ReviewCaseStatus) -> None:
    case = _case(status=status)
    repo = FakeReviewCaseRepository(case)
    audit = FakeAuditLog()

    with pytest.raises(ReviewCaseTransitionError) as error:
        AssignCase(cases=repo, audit=audit).execute(_actor(), case.id)

    assert str(error.value) == "A closed review case cannot be assigned."
    assert repo.saved == []
    assert audit.events == []


def test_resolve_open_case_sets_fields_and_records_audit() -> None:
    case = _case()
    repo = FakeReviewCaseRepository(case)
    audit = FakeAuditLog()
    actor = _actor()

    result = ResolveCase(cases=repo, audit=audit, clock=FixedClock()).execute(
        actor,
        case.id,
        resolution_code="manual_review",
        note="  Verified against source documents.  ",
        expected_run_id=case.current_run_id,
        expected_updated_at=case.updated_at,
    )

    assert result.status is ReviewCaseStatus.RESOLVED
    assert result.resolution_code == "manual_review"
    assert result.resolution_note == "Verified against source documents."
    assert result.reopen_reason is None
    assert result.reopen_note is None
    assert result.resolved_at == NOW
    assert audit.events == [
        {
            "actor": actor,
            "event_type": "review_case_resolved",
            "target_type": "review_case",
            "target_id": case.id,
            "details": {
                "document_id": str(case.document_id),
                "current_run_id": str(case.current_run_id),
                "resolution_code": "manual_review",
                "note": "Verified against source documents.",
            },
        }
    ]


def test_resolve_in_review_case_is_allowed() -> None:
    case = _case(status=ReviewCaseStatus.IN_REVIEW)

    result = ResolveCase(
        cases=FakeReviewCaseRepository(case),
        audit=FakeAuditLog(),
        clock=FixedClock(),
    ).execute(
        _actor(),
        case.id,
        resolution_code="duplicate",
        note=None,
        expected_run_id=case.current_run_id,
        expected_updated_at=case.updated_at,
    )

    assert result.status is ReviewCaseStatus.RESOLVED
    assert result.resolution_note is None


@pytest.mark.parametrize("status", [ReviewCaseStatus.RESOLVED, ReviewCaseStatus.CANCELLED])
def test_resolve_closed_case_is_rejected(status: ReviewCaseStatus) -> None:
    case = _case(status=status)
    repo = FakeReviewCaseRepository(case)
    audit = FakeAuditLog()

    with pytest.raises(ReviewCaseTransitionError) as error:
        ResolveCase(cases=repo, audit=audit, clock=FixedClock()).execute(
            _actor(),
            case.id,
            resolution_code="manual_review",
            note=None,
            expected_run_id=case.current_run_id,
            expected_updated_at=case.updated_at,
        )

    assert str(error.value) == "Only open or in-review cases can be resolved."
    assert repo.saved == []
    assert audit.events == []


def test_resolve_rejects_stale_state_before_mutation() -> None:
    case = _case()
    repo = FakeReviewCaseRepository(case)
    audit = FakeAuditLog()
    use_case = ResolveCase(cases=repo, audit=audit, clock=FixedClock())

    with pytest.raises(StaleReviewCase):
        use_case.execute(
            _actor(),
            case.id,
            resolution_code="manual_review",
            note=None,
            expected_run_id=uuid4(),
            expected_updated_at=case.updated_at,
        )
    with pytest.raises(StaleReviewCase):
        use_case.execute(
            _actor(),
            case.id,
            resolution_code="manual_review",
            note=None,
            expected_run_id=case.current_run_id,
            expected_updated_at=NOW - timedelta(days=1),
        )

    assert repo.saved == []
    assert audit.events == []


def test_reopen_resolved_case_clears_resolution_and_records_audit() -> None:
    case = _case(
        status=ReviewCaseStatus.RESOLVED,
        resolution_code="manual_review",
        resolution_note="Verified.",
        resolved_at=NOW,
    )
    repo = FakeReviewCaseRepository(case)
    audit = FakeAuditLog()
    actor = _actor()

    result = ReopenCase(cases=repo, audit=audit).execute(
        actor,
        case.id,
        reason="new_evidence",
        note="  New source received.  ",
        expected_run_id=case.current_run_id,
        expected_updated_at=case.updated_at,
    )

    assert result.status is ReviewCaseStatus.OPEN
    assert result.resolution_code is None
    assert result.resolution_note is None
    assert result.resolved_at is None
    assert result.reopen_reason == "new_evidence"
    assert result.reopen_note == "New source received."
    assert audit.events == [
        {
            "actor": actor,
            "event_type": "review_case_reopened",
            "target_type": "review_case",
            "target_id": case.id,
            "details": {
                "document_id": str(case.document_id),
                "current_run_id": str(case.current_run_id),
                "reason": "new_evidence",
                "note": "New source received.",
            },
        }
    ]


@pytest.mark.parametrize(
    "status",
    [ReviewCaseStatus.OPEN, ReviewCaseStatus.IN_REVIEW, ReviewCaseStatus.CANCELLED],
)
def test_reopen_non_resolved_case_is_rejected(status: ReviewCaseStatus) -> None:
    case = _case(status=status)
    repo = FakeReviewCaseRepository(case)
    audit = FakeAuditLog()

    with pytest.raises(ReviewCaseTransitionError) as error:
        ReopenCase(cases=repo, audit=audit).execute(
            _actor(),
            case.id,
            reason="new_evidence",
            note=None,
            expected_run_id=case.current_run_id,
            expected_updated_at=case.updated_at,
        )

    assert str(error.value) == "Only resolved cases can be reopened."
    assert repo.saved == []
    assert audit.events == []


def test_reopen_rejects_stale_state_before_mutation() -> None:
    case = _case(status=ReviewCaseStatus.RESOLVED, resolved_at=NOW)
    repo = FakeReviewCaseRepository(case)
    audit = FakeAuditLog()

    with pytest.raises(StaleReviewCase):
        ReopenCase(cases=repo, audit=audit).execute(
            _actor(),
            case.id,
            reason="new_evidence",
            note=None,
            expected_run_id=case.current_run_id,
            expected_updated_at=NOW - timedelta(days=1),
        )

    assert repo.saved == []
    assert audit.events == []


@pytest.mark.parametrize("status", [ReviewCaseStatus.OPEN, ReviewCaseStatus.IN_REVIEW])
def test_cancel_open_or_in_review_case_is_allowed(status: ReviewCaseStatus) -> None:
    case = _case(status=status)
    repo = FakeReviewCaseRepository(case)
    audit = FakeAuditLog()
    actor = _actor()

    result = CancelCase(cases=repo, audit=audit).execute(actor, case.id)

    assert result.status is ReviewCaseStatus.CANCELLED
    assert result.resolution_code == "cancelled_by_reviewer"
    assert result.resolution_note is None
    assert result.reopen_reason is None
    assert result.reopen_note is None
    assert audit.events == [
        {
            "actor": actor,
            "event_type": "review_case_cancelled",
            "target_type": "review_case",
            "target_id": case.id,
            "details": {"document_id": str(case.document_id)},
        }
    ]


@pytest.mark.parametrize("status", [ReviewCaseStatus.RESOLVED, ReviewCaseStatus.CANCELLED])
def test_cancel_closed_case_is_rejected(status: ReviewCaseStatus) -> None:
    case = _case(status=status)
    repo = FakeReviewCaseRepository(case)
    audit = FakeAuditLog()

    with pytest.raises(ReviewCaseTransitionError) as error:
        CancelCase(cases=repo, audit=audit).execute(_actor(), case.id)

    assert str(error.value) == "The review case is already closed."
    assert repo.saved == []
    assert audit.events == []


def test_missing_case_raises_not_found() -> None:
    missing_id = uuid4()
    repo = FakeReviewCaseRepository()
    audit = FakeAuditLog()

    with pytest.raises(ReviewCaseNotFound):
        AssignCase(cases=repo, audit=audit).execute(_actor(), missing_id)
    with pytest.raises(ReviewCaseNotFound):
        CancelCase(cases=repo, audit=audit).execute(_actor(), missing_id)
    with pytest.raises(ReviewCaseNotFound):
        ResolveCase(cases=repo, audit=audit, clock=FixedClock()).execute(
            _actor(),
            missing_id,
            resolution_code="manual_review",
            note=None,
            expected_run_id=uuid4(),
            expected_updated_at=NOW,
        )
    with pytest.raises(ReviewCaseNotFound):
        ReopenCase(cases=repo, audit=audit).execute(
            _actor(),
            missing_id,
            reason="new_evidence",
            note=None,
            expected_run_id=uuid4(),
            expected_updated_at=NOW,
        )
    assert audit.events == []


def test_review_case_use_cases_import_without_framework_or_persistence() -> None:
    script = (
        "import sys\n"
        "import idpp.application.use_cases.review_cases\n"
        "forbidden = {'sqlalchemy', 'fastapi'}\n"
        "loaded = sorted(forbidden & {name.split('.')[0] for name in sys.modules})\n"
        "assert not loaded, loaded\n"
    )
    result = subprocess.run(
        [sys.executable, "-c", script],
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr
