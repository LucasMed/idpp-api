from __future__ import annotations

from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from idpp.extraction import EvidenceFragmentData, ExtractionMethod, ExtractionResult, PageExtraction
from idpp.invoice_extraction import (
    InvoiceExtractionResponse,
    InvoiceFieldName,
    InvoiceFieldProposal,
)
from idpp.models import ProcessingRun, ReviewCase, ReviewCaseStatus, UserRole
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


def _fields(payload: dict) -> dict[str, dict]:
    return {field["field"]: field for field in payload["validation"]["fields"]}


def test_successive_corrections_accumulate_on_the_latest_run(engine, tmp_path) -> None:
    create_test_user(engine, "accumulate-submitter", role=UserRole.SUBMITTER)
    create_test_user(engine, "accumulate-reviewer", role=UserRole.REVIEWER)
    client = upload_client(
        engine,
        tmp_path / "private-documents",
        invoice_extractor=_extractor(missing=InvoiceFieldName.ISSUER_TAX_ID),
    )
    login(client, "accumulate-submitter")
    uploaded = _upload(client)
    original_run_id = uploaded["processing_run_id"]
    login(client, "accumulate-reviewer")

    first = client.post(
        f"/processing-runs/{original_run_id}/corrections",
        json={"field": "issuer_name", "value": "Acme Sociedad Anonima"},
        headers=csrf_headers(client),
    )
    assert first.status_code == 201
    second = client.post(
        # The client keeps sending the original run; the server applies the
        # correction on top of the latest run of the document.
        f"/processing-runs/{original_run_id}/corrections",
        json={"field": "issuer_tax_id", "value": "30-99999999-7"},
        headers=csrf_headers(client),
    )

    assert second.status_code == 201
    fields = _fields(second.json())
    assert fields["issuer_name"]["validated_value"] == "Acme Sociedad Anonima"
    assert fields["issuer_name"]["source"] == "human"
    assert fields["issuer_tax_id"]["validated_value"] == "30-99999999-7"
    assert second.json()["parent_run_id"] == first.json()["processing_run_id"]
    client.close()


def test_review_case_follows_the_current_run(engine, tmp_path) -> None:
    create_test_user(engine, "follow-submitter", role=UserRole.SUBMITTER)
    create_test_user(engine, "follow-reviewer", role=UserRole.REVIEWER)
    client = upload_client(
        engine,
        tmp_path / "private-documents",
        invoice_extractor=_extractor(missing=InvoiceFieldName.ISSUER_TAX_ID),
    )
    login(client, "follow-submitter")
    uploaded = _upload(client)
    login(client, "follow-reviewer")

    correction = client.post(
        f"/processing-runs/{uploaded['processing_run_id']}/corrections",
        json={"field": "issuer_tax_id", "value": "30-99999999-7"},
        headers=csrf_headers(client),
    )
    assert correction.status_code == 201

    queue = client.get("/review-cases")
    assert queue.status_code == 200
    cases = queue.json()
    assert len(cases) == 1
    assert cases[0]["document_id"] == uploaded["id"]
    assert cases[0]["current_run_id"] == correction.json()["processing_run_id"]
    assert cases[0]["status"] == "resolved"
    assert cases[0]["resolution_code"] == "validation_completed"
    client.close()


def test_reviewer_correction_resolves_case_after_partial_page_extraction(engine, tmp_path) -> None:
    create_test_user(engine, "partial-submitter", role=UserRole.SUBMITTER)
    create_test_user(engine, "partial-reviewer", role=UserRole.REVIEWER)
    client = upload_client(
        engine,
        tmp_path / "private-documents",
        document_extractor=StaticDocumentExtractor(
            ExtractionResult(
                pages=(
                    PageExtraction(
                        page_number=1,
                        text="Fixture invoice text",
                        method=ExtractionMethod.PDF_TEXT,
                        engine="test-engine",
                        engine_version="1",
                        evidence=(
                            EvidenceFragmentData(
                                text="Fixture invoice text",
                                method=ExtractionMethod.PDF_TEXT,
                            ),
                        ),
                    ),
                    PageExtraction(
                        page_number=2,
                        text="",
                        method=ExtractionMethod.PDF_TEXT,
                        engine="test-engine",
                        engine_version="1",
                        evidence=(),
                    ),
                )
            )
        ),
        invoice_extractor=_extractor(),
    )
    login(client, "partial-submitter")
    uploaded = _upload(client)
    assert uploaded["status"] == "needs_review"
    assert uploaded["validation"]["reason_code"] == "partial_page_evidence"
    login(client, "partial-reviewer")
    case = client.get("/review-cases").json()[0]
    assigned = client.post(
        f"/review-cases/{case['id']}/assign",
        headers=csrf_headers(client),
    )
    assert assigned.status_code == 200
    assert assigned.json()["status"] == "in_review"

    correction = client.post(
        f"/processing-runs/{uploaded['processing_run_id']}/corrections/batch",
        json={
            "expected_run_id": uploaded["processing_run_id"],
            "corrections": [
                {"field": "issuer_name", "value": "Acme Sociedad Anonima", "source": "human"}
            ],
        },
        headers=csrf_headers(client),
    )

    assert correction.status_code == 201
    assert correction.json()["status"] == "completed"
    assert correction.json()["validation"]["outcome"] == "completed"
    case = client.get("/review-cases").json()[0]
    assert case["status"] == "resolved"
    assert case["resolution_code"] == "validation_completed"
    assert case["current_run_id"] == correction.json()["processing_run_id"]
    client.close()


def test_stale_expected_run_is_rejected_with_conflict(engine, tmp_path) -> None:
    create_test_user(engine, "conflict-submitter", role=UserRole.SUBMITTER)
    create_test_user(engine, "conflict-reviewer", role=UserRole.REVIEWER)
    client = upload_client(
        engine,
        tmp_path / "private-documents",
        invoice_extractor=_extractor(missing=InvoiceFieldName.ISSUER_TAX_ID),
    )
    login(client, "conflict-submitter")
    uploaded = _upload(client)
    login(client, "conflict-reviewer")

    first = client.post(
        f"/processing-runs/{uploaded['processing_run_id']}/corrections",
        json={
            "field": "issuer_name",
            "value": "Acme Sociedad Anonima",
            "expected_run_id": uploaded["processing_run_id"],
        },
        headers=csrf_headers(client),
    )
    assert first.status_code == 201

    stale = client.post(
        f"/processing-runs/{uploaded['processing_run_id']}/corrections",
        json={
            "field": "issuer_tax_id",
            "value": "30-99999999-7",
            "expected_run_id": uploaded["processing_run_id"],
        },
        headers=csrf_headers(client),
    )

    assert stale.status_code == 409
    with Session(engine) as session:
        runs = session.scalars(
            select(ProcessingRun).where(ProcessingRun.document_id == UUID(uploaded["id"]))
        ).all()
    assert len(runs) == 2
    client.close()


def test_batch_item_expected_run_id_is_rejected(engine, tmp_path) -> None:
    create_test_user(engine, "batch-conflict-submitter", role=UserRole.SUBMITTER)
    create_test_user(engine, "batch-conflict-reviewer", role=UserRole.REVIEWER)
    client = upload_client(
        engine,
        tmp_path / "private-documents",
        invoice_extractor=_extractor(missing=InvoiceFieldName.ISSUER_TAX_ID),
    )
    login(client, "batch-conflict-submitter")
    uploaded = _upload(client)
    login(client, "batch-conflict-reviewer")

    response = client.post(
        f"/processing-runs/{uploaded['processing_run_id']}/corrections/batch",
        json={
            "corrections": [
                {
                    "field": "issuer_name",
                    "value": "Acme Sociedad Anonima",
                    "expected_run_id": uploaded["processing_run_id"],
                }
            ]
        },
        headers=csrf_headers(client),
    )

    assert response.status_code == 422
    client.close()


def test_case_reopens_when_a_correction_needs_review_again(engine, tmp_path) -> None:
    create_test_user(engine, "reopen-submitter", role=UserRole.SUBMITTER)
    create_test_user(engine, "reopen-reviewer", role=UserRole.REVIEWER)
    client = upload_client(
        engine,
        tmp_path / "private-documents",
        invoice_extractor=_extractor(missing=InvoiceFieldName.ISSUER_TAX_ID),
    )
    login(client, "reopen-submitter")
    uploaded = _upload(client)
    login(client, "reopen-reviewer")

    resolved = client.post(
        f"/processing-runs/{uploaded['processing_run_id']}/corrections",
        json={"field": "issuer_tax_id", "value": "30-99999999-7"},
        headers=csrf_headers(client),
    )
    assert resolved.status_code == 201
    assert resolved.json()["status"] == "completed"

    reopened = client.post(
        f"/processing-runs/{uploaded['processing_run_id']}/corrections",
        json={"field": "total", "value": "999.00"},
        headers=csrf_headers(client),
    )
    assert reopened.status_code == 201
    assert reopened.json()["status"] == "needs_review"

    with Session(engine) as session:
        case = session.scalars(
            select(ReviewCase).where(ReviewCase.document_id == UUID(uploaded["id"]))
        ).one()
    assert case.status is ReviewCaseStatus.OPEN
    assert case.resolved_at is None
    assert case.current_run_id == UUID(reopened.json()["processing_run_id"])
    client.close()
