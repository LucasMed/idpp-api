from __future__ import annotations

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from idpp.application.ports.intake import IntakeFailure
from idpp.db import build_session_factory, register_rollback_cleanup
from idpp.domain.enums import (
    IntakeAttemptStatus,
    IntakeChannel,
    IntakeStage,
    UserRole,
)
from idpp.infrastructure.persistence.unit_of_work import SqlAlchemyUnitOfWork
from idpp.models import IntakeAttempt
from tests.conftest import create_test_user, csrf_headers, login
from tests.test_document_ingestion import PDF_BYTES, upload_client


def test_unit_of_work_commits_attempt_and_discards_cleanup_on_success(engine) -> None:
    user = create_test_user(engine, "uow-commit-user", role=UserRole.SUBMITTER)
    session_factory = build_session_factory(engine)
    cleanup_calls: list[str] = []

    with SqlAlchemyUnitOfWork(session_factory) as uow:
        attempt_id = uow.intake_attempts.open(
            submitted_by_user_id=user.id,
            channel=IntakeChannel.WEB,
            original_filename="invoice.pdf",
        )
        register_rollback_cleanup(uow.session, lambda: cleanup_calls.append("cleanup"))

    assert cleanup_calls == []
    with Session(engine) as session:
        attempt = session.get(IntakeAttempt, attempt_id)
        assert attempt is not None
        assert attempt.status is IntakeAttemptStatus.PENDING
        assert attempt.channel is IntakeChannel.WEB
        assert attempt.original_filename == "invoice.pdf"


def test_unit_of_work_rolls_back_and_runs_cleanup_on_error(engine) -> None:
    user = create_test_user(engine, "uow-rollback-user", role=UserRole.SUBMITTER)
    session_factory = build_session_factory(engine)
    cleanup_calls: list[str] = []

    with pytest.raises(RuntimeError):
        with SqlAlchemyUnitOfWork(session_factory) as uow:
            uow.intake_attempts.open(
                submitted_by_user_id=user.id,
                channel=IntakeChannel.API,
                original_filename="invoice.pdf",
            )
            register_rollback_cleanup(uow.session, lambda: cleanup_calls.append("cleaned"))
            raise RuntimeError("simulated database write failure")

    assert cleanup_calls == ["cleaned"]
    with Session(engine) as session:
        assert session.scalars(select(IntakeAttempt)).all() == []


def test_unit_of_work_records_safe_failed_attempt_fields(engine) -> None:
    user = create_test_user(engine, "uow-failed-user", role=UserRole.SUBMITTER)
    session_factory = build_session_factory(engine)
    with SqlAlchemyUnitOfWork(session_factory) as uow:
        attempt_id = uow.intake_attempts.open(
            submitted_by_user_id=user.id,
            channel=IntakeChannel.WEB,
            original_filename="invoice.pdf",
        )

    failure = IntakeFailure(
        status=IntakeAttemptStatus.FAILED,
        stage=IntakeStage.PERSIST,
        error_code="unexpected_failure",
        display_message="The document could not be processed. Try again.",
        retryable=True,
    )
    with SqlAlchemyUnitOfWork(session_factory) as uow:
        uow.intake_attempts.mark_failed(attempt_id, failure)

    with Session(engine) as session:
        attempt = session.get(IntakeAttempt, attempt_id)
        assert attempt is not None
        assert attempt.status is IntakeAttemptStatus.FAILED
        assert attempt.failed_stage is IntakeStage.PERSIST
        assert attempt.error_code == "unexpected_failure"
        assert attempt.display_message == "The document could not be processed. Try again."
        assert attempt.retryable is True
        assert attempt.document_id is None
        assert attempt.completed_at is not None


def test_database_failure_records_failed_attempt_and_cleans_stored_file(
    engine,
    tmp_path,
    monkeypatch,
) -> None:
    create_test_user(engine, "uow-failure-submitter", role=UserRole.SUBMITTER)
    storage_root = tmp_path / "private-documents"
    client = upload_client(engine, storage_root, raise_server_exceptions=False)
    login(client, "uow-failure-submitter")

    def fail_audit(*args, **kwargs):
        raise RuntimeError("simulated audit failure")

    monkeypatch.setattr("idpp.documents.append_audit_event", fail_audit)
    response = client.post(
        "/documents",
        files={"file": ("invoice.pdf", PDF_BYTES, "application/pdf")},
        headers=csrf_headers(client),
    )

    assert response.status_code == 500
    with Session(engine) as session:
        attempts = session.scalars(select(IntakeAttempt)).all()
        assert len(attempts) == 1
        attempt = attempts[0]
        assert attempt.status is IntakeAttemptStatus.FAILED
        assert attempt.failed_stage is IntakeStage.PERSIST
        assert attempt.error_code == "unexpected_failure"
        assert attempt.display_message == "The document could not be processed. Try again."
        assert attempt.retryable is True
        assert attempt.document_id is None
    assert not [path for path in storage_root.rglob("*") if path.is_file()]
    client.close()
