from __future__ import annotations

from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from idpp.invoice_extraction import (
    InvoiceExtractionResponse,
    InvoiceFieldName,
    InvoiceFieldProposal,
)
from idpp.models import AuditEvent, ReviewCase, ReviewCaseStatus, UserRole
from tests.conftest import create_test_user, csrf_headers, login
from tests.test_document_ingestion import (
    PDF_BYTES,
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


def _extractor(missing: InvoiceFieldName | None = None) -> StaticInvoiceExtractor:
    return StaticInvoiceExtractor(
        InvoiceExtractionResponse(
            fields=[
                InvoiceFieldProposal(field=name, value=value, evidence_refs=["p1:e0"])
                for name, value in COMPLETE_VALUES.items()
                if name is not missing
            ]
        )
    )


def _upload(client) -> dict:
    response = client.post(
        "/documents",
        files={"file": ("invoice.pdf", PDF_BYTES, "application/pdf")},
        headers=csrf_headers(client),
    )
    assert response.status_code == 201
    return response.json()


def test_case_detail_includes_document_run_history_and_validation(engine, tmp_path) -> None:
    create_test_user(engine, "detail-submitter", role=UserRole.SUBMITTER)
    create_test_user(engine, "detail-reviewer", role=UserRole.REVIEWER)
    client = upload_client(
        engine,
        tmp_path / "private-documents",
        invoice_extractor=_extractor(InvoiceFieldName.ISSUER_TAX_ID),
    )
    login(client, "detail-submitter")
    uploaded = _upload(client)
    login(client, "detail-reviewer")
    case_id = client.get("/review-cases").json()[0]["id"]

    response = client.get(f"/review-cases/{case_id}")

    assert response.status_code == 200
    body = response.json()
    assert body["document"]["document_id"] == uploaded["id"]
    assert body["document"]["submitted_by_username"] == "detail-submitter"
    assert body["current_run"]["processing_run_id"] == uploaded["processing_run_id"]
    assert body["current_run"]["validation"]["outcome"] == "needs_review"
    assert len(body["run_history"]) == 1
    assert body["corrections"] == []
    client.close()


def test_case_detail_reports_corrections_after_a_fix(engine, tmp_path) -> None:
    create_test_user(engine, "detail-fix-submitter", role=UserRole.SUBMITTER)
    create_test_user(engine, "detail-fix-reviewer", role=UserRole.REVIEWER)
    client = upload_client(
        engine,
        tmp_path / "private-documents",
        invoice_extractor=_extractor(InvoiceFieldName.ISSUER_TAX_ID),
    )
    login(client, "detail-fix-submitter")
    uploaded = _upload(client)
    login(client, "detail-fix-reviewer")
    case_id = client.get("/review-cases").json()[0]["id"]
    correction = client.post(
        f"/processing-runs/{uploaded['processing_run_id']}/corrections",
        json={"field": "issuer_tax_id", "value": "30-99999999-7"},
        headers=csrf_headers(client),
    )
    assert correction.status_code == 201

    body = client.get(f"/review-cases/{case_id}").json()

    assert body["current_run"]["processing_run_id"] == correction.json()["processing_run_id"]
    assert len(body["run_history"]) == 2
    assert len(body["corrections"]) == 1
    assert body["corrections"][0]["field"] == "issuer_tax_id"
    assert body["corrections"][0]["corrected_by_username"] == "detail-fix-reviewer"
    client.close()


def test_reviewer_can_take_an_open_case(engine, tmp_path) -> None:
    create_test_user(engine, "assign-submitter", role=UserRole.SUBMITTER)
    create_test_user(engine, "assign-reviewer", role=UserRole.REVIEWER)
    client = upload_client(
        engine,
        tmp_path / "private-documents",
        invoice_extractor=_extractor(InvoiceFieldName.ISSUER_TAX_ID),
    )
    login(client, "assign-submitter")
    _upload(client)
    login(client, "assign-reviewer")
    case = client.get("/review-cases").json()[0]

    response = client.post(
        f"/review-cases/{case['id']}/assign",
        headers=csrf_headers(client),
    )

    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "in_review"
    assert body["assigned_reviewer_user_id"] is not None

    mine = client.get("/review-cases", params={"assigned_to_me": True})
    assert [item["id"] for item in mine.json()] == [case["id"]]

    with Session(engine) as session:
        events = session.scalars(
            select(AuditEvent).where(AuditEvent.event_type == "review_case_assigned")
        ).all()
    assert len(events) == 1
    client.close()


def test_assign_requires_csrf(engine, tmp_path) -> None:
    create_test_user(engine, "csrf-submitter", role=UserRole.SUBMITTER)
    create_test_user(engine, "csrf-reviewer", role=UserRole.REVIEWER)
    client = upload_client(
        engine,
        tmp_path / "private-documents",
        invoice_extractor=_extractor(InvoiceFieldName.ISSUER_TAX_ID),
    )
    login(client, "csrf-submitter")
    _upload(client)
    login(client, "csrf-reviewer")
    case = client.get("/review-cases").json()[0]

    response = client.post(f"/review-cases/{case['id']}/assign")

    assert response.status_code == 403
    client.close()


def test_reviewer_can_cancel_an_open_case(engine, tmp_path) -> None:
    create_test_user(engine, "cancel-submitter", role=UserRole.SUBMITTER)
    create_test_user(engine, "cancel-reviewer", role=UserRole.REVIEWER)
    client = upload_client(
        engine,
        tmp_path / "private-documents",
        invoice_extractor=_extractor(InvoiceFieldName.ISSUER_TAX_ID),
    )
    login(client, "cancel-submitter")
    _upload(client)
    login(client, "cancel-reviewer")
    case = client.get("/review-cases").json()[0]

    response = client.post(
        f"/review-cases/{case['id']}/cancel",
        headers=csrf_headers(client),
    )

    assert response.status_code == 200
    assert response.json()["status"] == "cancelled"
    with Session(engine) as session:
        stored = session.get(ReviewCase, UUID(case["id"]))
    assert stored is not None
    assert stored.status is ReviewCaseStatus.CANCELLED
    client.close()


def test_closed_case_cannot_be_assigned_or_cancelled_again(engine, tmp_path) -> None:
    create_test_user(engine, "closed-submitter", role=UserRole.SUBMITTER)
    create_test_user(engine, "closed-reviewer", role=UserRole.REVIEWER)
    client = upload_client(
        engine,
        tmp_path / "private-documents",
        invoice_extractor=_extractor(InvoiceFieldName.ISSUER_TAX_ID),
    )
    login(client, "closed-submitter")
    _upload(client)
    login(client, "closed-reviewer")
    case = client.get("/review-cases").json()[0]
    client.post(f"/review-cases/{case['id']}/cancel", headers=csrf_headers(client))

    assign = client.post(f"/review-cases/{case['id']}/assign", headers=csrf_headers(client))
    cancel = client.post(f"/review-cases/{case['id']}/cancel", headers=csrf_headers(client))

    assert assign.status_code == 409
    assert cancel.status_code == 409
    client.close()


def test_submitter_cannot_take_or_cancel_cases(engine, tmp_path) -> None:
    create_test_user(engine, "denied-submitter", role=UserRole.SUBMITTER)
    create_test_user(engine, "denied-reviewer", role=UserRole.REVIEWER)
    client = upload_client(
        engine,
        tmp_path / "private-documents",
        invoice_extractor=_extractor(InvoiceFieldName.ISSUER_TAX_ID),
    )
    login(client, "denied-submitter")
    _upload(client)
    login(client, "denied-reviewer")
    case = client.get("/review-cases").json()[0]
    login(client, "denied-submitter")

    assign = client.post(f"/review-cases/{case['id']}/assign", headers=csrf_headers(client))
    cancel = client.post(f"/review-cases/{case['id']}/cancel", headers=csrf_headers(client))

    assert assign.status_code == 403
    assert cancel.status_code == 403
    client.close()
