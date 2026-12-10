from __future__ import annotations

from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from idpp.invoice_extraction import (
    InvoiceExtractionResponse,
    InvoiceFieldName,
    InvoiceFieldProposal,
)
from idpp.models import (
    IntakeAttempt,
    IntakeAttemptStatus,
    IntakeChannel,
    IntakeStage,
    ProcessingIssue,
    ProcessingIssueStage,
    ReviewCase,
    ReviewCaseStatus,
    UserRole,
)
from tests.conftest import create_test_user, csrf_headers, login
from tests.test_document_ingestion import (
    PDF_BYTES,
    StaticDocumentExtractor,
    StaticInvoiceExtractor,
    upload_client,
)

COMPLETE_VALUES: dict[InvoiceFieldName, str] = {
    InvoiceFieldName.ISSUER_NAME: "Acme SA",
    InvoiceFieldName.ISSUER_TAX_ID: "30-12345678-9",
    InvoiceFieldName.ISSUE_DATE: "2026-12-01",
    InvoiceFieldName.SUBTOTAL: "100.00",
    InvoiceFieldName.TAX_TOTAL: "21.00",
    InvoiceFieldName.TOTAL: "121.00",
}


def _complete_extractor() -> StaticInvoiceExtractor:
    return StaticInvoiceExtractor(
        InvoiceExtractionResponse(
            fields=[
                InvoiceFieldProposal(field=name, value=value, evidence_refs=["p1:e0"])
                for name, value in COMPLETE_VALUES.items()
            ]
        )
    )


def _incomplete_extractor() -> StaticInvoiceExtractor:
    return StaticInvoiceExtractor(
        InvoiceExtractionResponse(
            fields=[
                InvoiceFieldProposal(field=name, value=value, evidence_refs=["p1:e0"])
                for name, value in COMPLETE_VALUES.items()
                if name is not InvoiceFieldName.ISSUER_TAX_ID
            ]
        )
    )


def _attempt(engine, attempt_id: str) -> IntakeAttempt | None:
    with Session(engine) as session:
        return session.get(IntakeAttempt, UUID(attempt_id))


def test_successful_upload_records_accepted_attempt(engine, tmp_path) -> None:
    create_test_user(engine, "intake-submitter", role=UserRole.SUBMITTER)
    client = upload_client(
        engine,
        tmp_path / "private-documents",
        invoice_extractor=_complete_extractor(),
    )
    login(client, "intake-submitter")

    response = client.post(
        "/documents",
        files={"file": ("invoice.pdf", PDF_BYTES, "application/pdf")},
        headers=csrf_headers(client),
    )

    assert response.status_code == 201
    body = response.json()
    attempt = _attempt(engine, body["intake_attempt_id"])
    assert attempt is not None
    assert attempt.status is IntakeAttemptStatus.ACCEPTED
    assert attempt.channel is IntakeChannel.WEB
    assert attempt.document_id == UUID(body["id"])
    assert attempt.failed_stage is None
    assert attempt.original_filename == "invoice.pdf"
    client.close()


def test_upload_channel_is_recorded(engine, tmp_path) -> None:
    create_test_user(engine, "channel-submitter", role=UserRole.SUBMITTER)
    client = upload_client(
        engine,
        tmp_path / "private-documents",
        invoice_extractor=_complete_extractor(),
    )
    login(client, "channel-submitter")

    response = client.post(
        "/documents",
        params={"channel": "mobile"},
        files={"file": ("invoice.pdf", PDF_BYTES, "application/pdf")},
        headers=csrf_headers(client),
    )

    assert response.status_code == 201
    attempt = _attempt(engine, response.json()["intake_attempt_id"])
    assert attempt is not None
    assert attempt.channel is IntakeChannel.MOBILE
    client.close()


def test_oversize_upload_records_rejected_attempt(engine, tmp_path) -> None:
    create_test_user(engine, "oversize-submitter", role=UserRole.SUBMITTER)
    client = upload_client(
        engine,
        tmp_path / "private-documents",
        invoice_extractor=_complete_extractor(),
        max_upload_bytes=1024,
    )
    login(client, "oversize-submitter")

    response = client.post(
        "/documents",
        files={"file": ("invoice.pdf", PDF_BYTES, "application/pdf")},
        headers=csrf_headers(client),
    )

    assert response.status_code == 413
    with Session(engine) as session:
        attempts = session.scalars(select(IntakeAttempt)).all()
    assert len(attempts) == 1
    attempt = attempts[0]
    assert attempt.status is IntakeAttemptStatus.REJECTED
    assert attempt.failed_stage is IntakeStage.RECEIVE
    assert attempt.error_code == "document_too_large"
    assert attempt.retryable is False
    assert attempt.document_id is None
    client.close()


def test_unsupported_type_records_rejected_attempt(engine, tmp_path) -> None:
    create_test_user(engine, "unsupported-submitter", role=UserRole.SUBMITTER)
    client = upload_client(
        engine,
        tmp_path / "private-documents",
        invoice_extractor=_complete_extractor(),
    )
    login(client, "unsupported-submitter")

    response = client.post(
        "/documents",
        files={"file": ("invoice.txt", b"not a supported document", "text/plain")},
        headers=csrf_headers(client),
    )

    assert response.status_code in {415, 422}
    with Session(engine) as session:
        attempt = session.scalars(select(IntakeAttempt)).one()
    assert attempt.status is IntakeAttemptStatus.REJECTED
    assert attempt.failed_stage is IntakeStage.VALIDATE
    assert attempt.document_id is None
    client.close()


def test_extraction_failure_records_retryable_attempt(engine, tmp_path) -> None:
    from idpp.extraction import ExtractionRuntimeUnavailable

    create_test_user(engine, "extraction-submitter", role=UserRole.SUBMITTER)
    client = upload_client(
        engine,
        tmp_path / "private-documents",
        invoice_extractor=_complete_extractor(),
        document_extractor=StaticDocumentExtractor(
            error=ExtractionRuntimeUnavailable("The required OCR engine is unavailable.")
        ),
    )
    login(client, "extraction-submitter")

    response = client.post(
        "/documents",
        files={"file": ("invoice.pdf", PDF_BYTES, "application/pdf")},
        headers=csrf_headers(client),
    )

    assert response.status_code == 503
    with Session(engine) as session:
        attempt = session.scalars(select(IntakeAttempt)).one()
    assert attempt.status is IntakeAttemptStatus.FAILED
    assert attempt.failed_stage is IntakeStage.EXTRACT
    assert attempt.error_code == "extraction_unavailable"
    assert attempt.retryable is True
    client.close()


def test_failed_attempt_message_never_contains_document_text(engine, tmp_path) -> None:
    from idpp.extraction import ExtractionRuntimeUnavailable

    create_test_user(engine, "safe-submitter", role=UserRole.SUBMITTER)
    client = upload_client(
        engine,
        tmp_path / "private-documents",
        invoice_extractor=_complete_extractor(),
        document_extractor=StaticDocumentExtractor(
            error=ExtractionRuntimeUnavailable("Invoice text leaked: SERVICIOS DEL SUR SRL")
        ),
    )
    login(client, "safe-submitter")

    response = client.post(
        "/documents",
        files={"file": ("invoice.pdf", PDF_BYTES, "application/pdf")},
        headers=csrf_headers(client),
    )

    assert response.status_code == 503
    with Session(engine) as session:
        attempt = session.scalars(select(IntakeAttempt)).one()
    assert attempt.display_message is not None
    assert "SERVICIOS DEL SUR" not in attempt.display_message
    client.close()


def test_needs_review_run_opens_review_case_and_issues(engine, tmp_path) -> None:
    create_test_user(engine, "review-submitter", role=UserRole.SUBMITTER)
    client = upload_client(
        engine,
        tmp_path / "private-documents",
        invoice_extractor=_incomplete_extractor(),
    )
    login(client, "review-submitter")

    response = client.post(
        "/documents",
        files={"file": ("invoice.pdf", PDF_BYTES, "application/pdf")},
        headers=csrf_headers(client),
    )

    assert response.status_code == 201
    body = response.json()
    run_id = UUID(body["processing_run_id"])
    with Session(engine) as session:
        case = session.scalars(
            select(ReviewCase).where(ReviewCase.document_id == UUID(body["id"]))
        ).one()
        issues = session.scalars(
            select(ProcessingIssue).where(ProcessingIssue.processing_run_id == run_id)
        ).all()
    assert case.status is ReviewCaseStatus.OPEN
    assert case.current_run_id == run_id
    assert any(issue.stage is ProcessingIssueStage.VALIDATION for issue in issues)
    assert any(issue.code == "missing_required_fields" for issue in issues)
    client.close()


def test_completed_run_opens_no_review_case(engine, tmp_path) -> None:
    create_test_user(engine, "complete-submitter", role=UserRole.SUBMITTER)
    client = upload_client(
        engine,
        tmp_path / "private-documents",
        invoice_extractor=_complete_extractor(),
    )
    login(client, "complete-submitter")

    response = client.post(
        "/documents",
        files={"file": ("invoice.pdf", PDF_BYTES, "application/pdf")},
        headers=csrf_headers(client),
    )

    assert response.status_code == 201
    assert response.json()["status"] == "completed"
    with Session(engine) as session:
        assert session.scalars(select(ReviewCase)).all() == []
    client.close()


def test_submitter_can_read_own_failed_attempt(engine, tmp_path) -> None:
    from idpp.extraction import ExtractionRuntimeUnavailable

    create_test_user(engine, "readback-submitter", role=UserRole.SUBMITTER)
    client = upload_client(
        engine,
        tmp_path / "private-documents",
        invoice_extractor=_complete_extractor(),
        document_extractor=StaticDocumentExtractor(
            error=ExtractionRuntimeUnavailable("The required OCR engine is unavailable.")
        ),
    )
    login(client, "readback-submitter")

    upload = client.post(
        "/documents",
        files={"file": ("invoice.pdf", PDF_BYTES, "application/pdf")},
        headers=csrf_headers(client),
    )
    assert upload.status_code == 503

    listing = client.get("/intake-attempts")
    assert listing.status_code == 200
    attempts = listing.json()
    assert len(attempts) == 1
    detail = client.get(f"/intake-attempts/{attempts[0]['id']}")
    assert detail.status_code == 200
    assert detail.json()["error_code"] == "extraction_unavailable"
    assert detail.json()["retryable"] is True
    client.close()
