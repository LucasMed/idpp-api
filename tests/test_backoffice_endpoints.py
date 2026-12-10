from __future__ import annotations

from datetime import UTC, datetime

import pytest
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session
from starlette.testclient import TestClient

from idpp.models import (
    Document,
    IntakeAttempt,
    IntakeAttemptStatus,
    IntakeChannel,
    IntakeStage,
    ProcessingIssue,
    ProcessingIssueSeverity,
    ProcessingIssueStage,
    ProcessingRun,
    ProcessingRunKind,
    ProcessingRunStatus,
    ReviewCase,
    ReviewCaseStatus,
    ReviewPriority,
    User,
    UserRole,
)

from .conftest import create_test_user, login

FIXTURE_SHA256 = "b" * 64


def _document_and_run(engine: Engine, username: str) -> tuple[Document, ProcessingRun]:
    user = create_test_user(engine, username, role=UserRole.SUBMITTER)
    with Session(engine) as session:
        document = Document(
            storage_key=f"key-{user.id}",
            original_filename="invoice.pdf",
            byte_size=10,
            mime_type="application/pdf",
            sha256=FIXTURE_SHA256,
            uploaded_by_user_id=user.id,
        )
        session.add(document)
        session.flush()
        run = ProcessingRun(
            document_id=document.id,
            run_number=1,
            kind=ProcessingRunKind.AUTOMATED,
            status=ProcessingRunStatus.NEEDS_REVIEW,
            source_document_sha256=document.sha256,
        )
        session.add(run)
        session.commit()
        session.refresh(document)
        session.refresh(run)
        return document, run


def _failed_attempt(engine: Engine, username: str) -> IntakeAttempt:
    user = create_test_user(engine, username, role=UserRole.SUBMITTER)
    with Session(engine) as session:
        attempt = IntakeAttempt(
            submitted_by_user_id=user.id,
            channel=IntakeChannel.MOBILE,
            status=IntakeAttemptStatus.FAILED,
            failed_stage=IntakeStage.STORE,
            error_code="storage_unavailable",
            display_message="The document could not be stored.",
            retryable=True,
            original_filename="invoice.pdf",
            completed_at=datetime.now(UTC),
        )
        session.add(attempt)
        session.commit()
        session.refresh(attempt)
        return attempt


def test_submitter_lists_only_own_intake_attempts(client: TestClient, engine: Engine) -> None:
    own = _failed_attempt(engine, "own-submitter")
    other = _failed_attempt(engine, "other-submitter")
    login(client, "own-submitter")

    response = client.get("/intake-attempts")

    assert response.status_code == 200
    ids = {item["id"] for item in response.json()}
    assert ids == {str(own.id)}
    assert str(other.id) not in ids


def test_submitter_cannot_read_another_submitters_attempt(
    client: TestClient, engine: Engine
) -> None:
    _failed_attempt(engine, "attempt-owner")
    create_test_user(engine, "intruder-submitter", role=UserRole.SUBMITTER)
    login(client, "intruder-submitter")

    response = client.get(f"/intake-attempts/{_failed_attempt(engine, 'second-owner').id}")

    assert response.status_code == 404


def test_failed_attempt_exposes_stage_and_retryable_detail(
    client: TestClient, engine: Engine
) -> None:
    attempt = _failed_attempt(engine, "detail-submitter")
    login(client, "detail-submitter")

    response = client.get(f"/intake-attempts/{attempt.id}")

    assert response.status_code == 200
    body = response.json()
    assert body["failed_stage"] == "store"
    assert body["error_code"] == "storage_unavailable"
    assert body["retryable"] is True
    assert body["document_id"] is None


def test_reviewer_lists_processing_issues_for_a_run(client: TestClient, engine: Engine) -> None:
    _, run = _document_and_run(engine, "issues-submitter")
    with Session(engine) as session:
        session.add(
            ProcessingIssue(
                processing_run_id=run.id,
                stage=ProcessingIssueStage.OCR,
                severity=ProcessingIssueSeverity.ERROR,
                code="ocr_runtime_unavailable",
                message="The OCR engine could not process the page.",
                retryable=True,
            )
        )
        session.commit()
    create_test_user(engine, "issues-reviewer", role=UserRole.REVIEWER)
    login(client, "issues-reviewer")

    response = client.get(f"/processing-runs/{run.id}/issues")

    assert response.status_code == 200
    issues = response.json()
    assert len(issues) == 1
    assert issues[0]["stage"] == "ocr"
    assert issues[0]["severity"] == "error"
    assert issues[0]["code"] == "ocr_runtime_unavailable"


def test_submitter_cannot_list_processing_issues(client: TestClient, engine: Engine) -> None:
    _, run = _document_and_run(engine, "denied-submitter")
    login(client, "denied-submitter")

    response = client.get(f"/processing-runs/{run.id}/issues")

    assert response.status_code == 403


def test_reviewer_lists_review_cases_filtered_by_status(client: TestClient, engine: Engine) -> None:
    open_document, open_run = _document_and_run(engine, "open-submitter")
    resolved_document, resolved_run = _document_and_run(engine, "resolved-submitter")
    with Session(engine) as session:
        session.add(
            ReviewCase(
                document_id=open_document.id,
                current_run_id=open_run.id,
                status=ReviewCaseStatus.OPEN,
                priority=ReviewPriority.HIGH,
            )
        )
        session.add(
            ReviewCase(
                document_id=resolved_document.id,
                current_run_id=resolved_run.id,
                status=ReviewCaseStatus.RESOLVED,
                priority=ReviewPriority.NORMAL,
                resolution_code="manual_correction",
                resolved_at=datetime.now(UTC),
            )
        )
        session.commit()
    create_test_user(engine, "queue-reviewer", role=UserRole.REVIEWER)
    login(client, "queue-reviewer")

    response = client.get("/review-cases", params={"status": "open"})

    assert response.status_code == 200
    cases = response.json()
    assert len(cases) == 1
    assert cases[0]["document_id"] == str(open_document.id)
    assert cases[0]["current_run_id"] == str(open_run.id)
    assert cases[0]["priority"] == "high"


def test_reviewer_filters_review_cases_assigned_to_self(client: TestClient, engine: Engine) -> None:
    mine_document, mine_run = _document_and_run(engine, "mine-submitter")
    other_document, other_run = _document_and_run(engine, "other-queue-submitter")
    reviewer: User = create_test_user(engine, "self-reviewer", role=UserRole.REVIEWER)
    other_reviewer: User = create_test_user(engine, "other-reviewer", role=UserRole.REVIEWER)
    with Session(engine) as session:
        session.add(
            ReviewCase(
                document_id=mine_document.id,
                current_run_id=mine_run.id,
                status=ReviewCaseStatus.IN_REVIEW,
                priority=ReviewPriority.NORMAL,
                assigned_reviewer_user_id=reviewer.id,
            )
        )
        session.add(
            ReviewCase(
                document_id=other_document.id,
                current_run_id=other_run.id,
                status=ReviewCaseStatus.OPEN,
                priority=ReviewPriority.LOW,
                assigned_reviewer_user_id=other_reviewer.id,
            )
        )
        session.commit()
    login(client, "self-reviewer")

    response = client.get("/review-cases", params={"assigned_to_me": True})

    assert response.status_code == 200
    cases = response.json()
    assert len(cases) == 1
    assert cases[0]["assigned_reviewer_user_id"] == str(reviewer.id)


def test_review_case_detail_includes_its_issues(client: TestClient, engine: Engine) -> None:
    document, run = _document_and_run(engine, "detail-case-submitter")
    with Session(engine) as session:
        case = ReviewCase(
            document_id=document.id,
            current_run_id=run.id,
            status=ReviewCaseStatus.OPEN,
            priority=ReviewPriority.HIGH,
        )
        session.add(case)
        session.flush()
        session.add(
            ProcessingIssue(
                processing_run_id=run.id,
                stage=ProcessingIssueStage.VALIDATION,
                severity=ProcessingIssueSeverity.WARNING,
                code="missing_required_fields",
                retryable=False,
            )
        )
        session.commit()
        case_id = case.id
    create_test_user(engine, "detail-case-reviewer", role=UserRole.REVIEWER)
    login(client, "detail-case-reviewer")

    response = client.get(f"/review-cases/{case_id}")

    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "open"
    assert len(body["issues"]) == 1
    assert body["issues"][0]["code"] == "missing_required_fields"


def test_submitter_cannot_read_review_cases(client: TestClient, engine: Engine) -> None:
    document, run = _document_and_run(engine, "case-denied-submitter")
    with Session(engine) as session:
        case = ReviewCase(
            document_id=document.id,
            current_run_id=run.id,
            status=ReviewCaseStatus.OPEN,
            priority=ReviewPriority.NORMAL,
        )
        session.add(case)
        session.commit()
        case_id = case.id
    login(client, "case-denied-submitter")

    listing = client.get("/review-cases")
    detail = client.get(f"/review-cases/{case_id}")

    assert listing.status_code == 403
    assert detail.status_code == 403


def test_admin_can_read_review_cases(client: TestClient, engine: Engine) -> None:
    document, run = _document_and_run(engine, "admin-view-submitter")
    with Session(engine) as session:
        session.add(
            ReviewCase(
                document_id=document.id,
                current_run_id=run.id,
                status=ReviewCaseStatus.OPEN,
                priority=ReviewPriority.NORMAL,
            )
        )
        session.commit()
    create_test_user(engine, "queue-admin", role=UserRole.ADMIN)
    login(client, "queue-admin")

    response = client.get("/review-cases")

    assert response.status_code == 200
    assert len(response.json()) == 1


@pytest.mark.parametrize("path", ["/review-cases", "/intake-attempts"])
def test_unauthenticated_backoffice_requests_are_rejected(client: TestClient, path: str) -> None:
    response = client.get(path)

    assert response.status_code == 401
