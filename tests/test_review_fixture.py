from __future__ import annotations

from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from idpp.models import ProcessingIssue, ReviewCase, ReviewCaseStatus, UserRole
from tests.conftest import create_test_user, csrf_headers, login
from tests.test_document_ingestion import StaticInvoiceExtractor, upload_client

REVIEW_FIXTURE = Path(__file__).parent / "fixtures/documents/synthetic-review-invoice.pdf"


def test_review_fixture_upload_opens_a_review_case(engine, tmp_path) -> None:
    create_test_user(engine, "fixture-submitter", role=UserRole.SUBMITTER)
    create_test_user(engine, "fixture-reviewer", role=UserRole.REVIEWER)
    client = upload_client(
        engine,
        tmp_path / "private-documents",
        invoice_extractor=StaticInvoiceExtractor(),
    )
    login(client, "fixture-submitter")

    upload = client.post(
        "/documents",
        files={"file": ("review-invoice.pdf", REVIEW_FIXTURE.read_bytes(), "application/pdf")},
        headers=csrf_headers(client),
    )

    assert upload.status_code == 201
    body = upload.json()
    assert body["status"] == "needs_review"
    assert body["validation"]["outcome"] == "needs_review"

    login(client, "fixture-reviewer")
    queue = client.get("/review-cases", params={"status": "open"})
    assert queue.status_code == 200
    cases = queue.json()
    assert len(cases) == 1
    case = cases[0]
    assert case["document_id"] == body["id"]
    assert case["current_run_id"] == body["processing_run_id"]

    detail = client.get(f"/review-cases/{case['id']}")
    assert detail.status_code == 200
    assert detail.json()["issues"]

    with Session(engine) as session:
        stored_case = session.scalars(select(ReviewCase)).one()
        issues = session.scalars(select(ProcessingIssue)).all()
    assert stored_case.status is ReviewCaseStatus.OPEN
    assert issues
    client.close()


def test_review_fixture_document_listing_reports_no_corrections(engine, tmp_path) -> None:
    create_test_user(engine, "listing-fixture-submitter", role=UserRole.SUBMITTER)
    create_test_user(engine, "listing-fixture-reviewer", role=UserRole.REVIEWER)
    client = upload_client(
        engine,
        tmp_path / "private-documents",
        invoice_extractor=StaticInvoiceExtractor(),
    )
    login(client, "listing-fixture-submitter")
    client.post(
        "/documents",
        files={"file": ("review-invoice.pdf", REVIEW_FIXTURE.read_bytes(), "application/pdf")},
        headers=csrf_headers(client),
    )
    login(client, "listing-fixture-reviewer")

    response = client.get("/documents")

    assert response.status_code == 200
    entry = response.json()[0]
    assert entry["submitted_by_username"] == "listing-fixture-submitter"
    assert entry["latest_run"]["status"] == "needs_review"
    assert entry["has_corrections"] is False
    client.close()
