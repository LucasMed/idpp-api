from __future__ import annotations

from datetime import UTC, datetime

import pytest
from sqlalchemy import select
from sqlalchemy.engine import Engine
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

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
    UserRole,
)

from .conftest import create_test_user


def _document(engine: Engine, username: str = "doc-owner") -> Document:
    user = create_test_user(engine, username, role=UserRole.SUBMITTER)
    with Session(engine) as session:
        document = Document(
            storage_key=f"key-{user.id}",
            original_filename="invoice.pdf",
            byte_size=10,
            mime_type="application/pdf",
            sha256="a" * 64,
            uploaded_by_user_id=user.id,
        )
        session.add(document)
        session.commit()
        session.refresh(document)
        return document


def _run(engine: Engine, document: Document, run_number: int = 1) -> ProcessingRun:
    with Session(engine) as session:
        run = ProcessingRun(
            document_id=document.id,
            run_number=run_number,
            kind=ProcessingRunKind.AUTOMATED,
            status=ProcessingRunStatus.NEEDS_REVIEW,
            source_document_sha256=document.sha256,
        )
        session.add(run)
        session.commit()
        session.refresh(run)
        return run


def test_submitter_role_is_persisted(engine: Engine) -> None:
    user = create_test_user(engine, "submitter-user", role=UserRole.SUBMITTER)

    with Session(engine) as session:
        stored = session.get(type(user), user.id)

    assert stored is not None
    assert stored.role is UserRole.SUBMITTER


def test_failed_intake_attempt_is_persisted_without_document(engine: Engine) -> None:
    user = create_test_user(engine, "failed-submitter", role=UserRole.SUBMITTER)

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
        attempt_id = attempt.id

    with Session(engine) as session:
        stored = session.get(IntakeAttempt, attempt_id)

    assert stored is not None
    assert stored.document_id is None
    assert stored.failed_stage is IntakeStage.STORE
    assert stored.retryable is True


def test_accepted_intake_attempt_requires_a_document(engine: Engine) -> None:
    user = create_test_user(engine, "accepted-submitter", role=UserRole.SUBMITTER)

    with Session(engine) as session:
        session.add(
            IntakeAttempt(
                submitted_by_user_id=user.id,
                channel=IntakeChannel.WEB,
                status=IntakeAttemptStatus.ACCEPTED,
            )
        )
        with pytest.raises(IntegrityError):
            session.commit()
        session.rollback()


def test_accepted_intake_attempt_links_to_document(engine: Engine) -> None:
    document = _document(engine)
    user = create_test_user(engine, "linked-submitter", role=UserRole.SUBMITTER)

    with Session(engine) as session:
        attempt = IntakeAttempt(
            submitted_by_user_id=user.id,
            document_id=document.id,
            channel=IntakeChannel.WEB,
            status=IntakeAttemptStatus.ACCEPTED,
            original_filename="invoice.pdf",
        )
        session.add(attempt)
        session.commit()
        attempt_id = attempt.id

    with Session(engine) as session:
        stored = session.get(IntakeAttempt, attempt_id)

    assert stored is not None
    assert stored.document_id == document.id
    assert stored.failed_stage is None


def test_processing_issue_records_stage_and_severity(engine: Engine) -> None:
    document = _document(engine, "issue-owner")
    run = _run(engine, document)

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

    with Session(engine) as session:
        issues = session.scalars(
            select(ProcessingIssue).where(ProcessingIssue.processing_run_id == run.id)
        ).all()

    assert len(issues) == 1
    assert issues[0].stage is ProcessingIssueStage.OCR
    assert issues[0].severity is ProcessingIssueSeverity.ERROR


def test_review_case_is_unique_per_document(engine: Engine) -> None:
    document = _document(engine, "review-owner")
    run = _run(engine, document)

    with Session(engine) as session:
        session.add(
            ReviewCase(
                document_id=document.id,
                current_run_id=run.id,
                status=ReviewCaseStatus.OPEN,
                priority=ReviewPriority.HIGH,
            )
        )
        session.commit()

    with Session(engine) as session:
        session.add(
            ReviewCase(
                document_id=document.id,
                current_run_id=run.id,
                status=ReviewCaseStatus.OPEN,
                priority=ReviewPriority.NORMAL,
            )
        )
        with pytest.raises(IntegrityError):
            session.commit()
        session.rollback()


def test_resolved_review_case_requires_resolution_timestamp(engine: Engine) -> None:
    document = _document(engine, "resolved-owner")
    run = _run(engine, document)

    with Session(engine) as session:
        session.add(
            ReviewCase(
                document_id=document.id,
                current_run_id=run.id,
                status=ReviewCaseStatus.RESOLVED,
                priority=ReviewPriority.NORMAL,
            )
        )
        with pytest.raises(IntegrityError):
            session.commit()
        session.rollback()


def test_review_case_can_be_assigned_and_resolved(engine: Engine) -> None:
    document = _document(engine, "assigned-owner")
    run = _run(engine, document)
    reviewer = create_test_user(engine, "assigned-reviewer", role=UserRole.REVIEWER)
    resolved_at = datetime.now(UTC)

    with Session(engine) as session:
        case = ReviewCase(
            document_id=document.id,
            current_run_id=run.id,
            status=ReviewCaseStatus.RESOLVED,
            priority=ReviewPriority.HIGH,
            assigned_reviewer_user_id=reviewer.id,
            resolution_code="manual_correction",
            resolved_at=resolved_at,
        )
        session.add(case)
        session.commit()
        case_id = case.id

    with Session(engine) as session:
        stored = session.get(ReviewCase, case_id)

    assert stored is not None
    assert stored.assigned_reviewer_user_id == reviewer.id
    assert stored.resolution_code == "manual_correction"
    assert stored.resolved_at is not None
