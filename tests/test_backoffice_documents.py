from __future__ import annotations

from idpp.invoice_extraction import (
    InvoiceExtractionResponse,
    InvoiceFieldName,
    InvoiceFieldProposal,
)
from idpp.models import UserRole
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


def _extractor() -> StaticInvoiceExtractor:
    return StaticInvoiceExtractor(
        InvoiceExtractionResponse(
            fields=[
                InvoiceFieldProposal(field=name, value=value, evidence_refs=["p1:e0"])
                for name, value in COMPLETE_VALUES.items()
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


def test_document_listing_reports_submitter_and_no_corrections(engine, tmp_path) -> None:
    create_test_user(engine, "listing-submitter", role=UserRole.SUBMITTER)
    create_test_user(engine, "listing-reviewer", role=UserRole.REVIEWER)
    client = upload_client(
        engine,
        tmp_path / "private-documents",
        invoice_extractor=_extractor(),
    )
    login(client, "listing-submitter")
    uploaded = _upload(client)
    login(client, "listing-reviewer")

    response = client.get("/documents")

    assert response.status_code == 200
    documents = response.json()
    assert len(documents) == 1
    entry = documents[0]
    assert entry["document_id"] == uploaded["id"]
    assert entry["submitted_by_username"] == "listing-submitter"
    assert entry["original_filename"] == "invoice.pdf"
    assert entry["has_corrections"] is False
    assert entry["ai_value_modified"] is False
    assert entry["corrections"] == []
    assert entry["run_count"] == 1
    client.close()


def test_document_listing_reports_modified_ai_value(engine, tmp_path) -> None:
    create_test_user(engine, "modified-submitter", role=UserRole.SUBMITTER)
    create_test_user(engine, "modified-reviewer", role=UserRole.REVIEWER)
    client = upload_client(
        engine,
        tmp_path / "private-documents",
        invoice_extractor=_extractor(),
    )
    login(client, "modified-submitter")
    uploaded = _upload(client)
    login(client, "modified-reviewer")
    correction = client.post(
        f"/processing-runs/{uploaded['processing_run_id']}/corrections",
        json={"field": "issuer_name", "value": "Acme Sociedad Anonima"},
        headers=csrf_headers(client),
    )
    assert correction.status_code == 201

    response = client.get("/documents")

    assert response.status_code == 200
    entry = response.json()[0]
    assert entry["has_corrections"] is True
    assert entry["ai_value_modified"] is True
    assert entry["run_count"] == 2
    assert entry["latest_run"]["kind"] == "human_correction"
    corrections = entry["corrections"]
    assert len(corrections) == 1
    item = corrections[0]
    assert item["field"] == "issuer_name"
    assert item["detected_value"] == "Acme SA"
    assert item["corrected_value"] == "Acme Sociedad Anonima"
    assert item["value_changed"] is True
    assert item["corrected_by_username"] == "modified-reviewer"
    client.close()


def test_document_listing_reports_correction_that_kept_the_detected_value(engine, tmp_path) -> None:
    create_test_user(engine, "same-submitter", role=UserRole.SUBMITTER)
    create_test_user(engine, "same-reviewer", role=UserRole.REVIEWER)
    client = upload_client(
        engine,
        tmp_path / "private-documents",
        invoice_extractor=_extractor(),
    )
    login(client, "same-submitter")
    uploaded = _upload(client)
    login(client, "same-reviewer")
    correction = client.post(
        f"/processing-runs/{uploaded['processing_run_id']}/corrections",
        json={"field": "issuer_name", "value": "Acme SA"},
        headers=csrf_headers(client),
    )
    assert correction.status_code == 201

    response = client.get("/documents")

    assert response.status_code == 200
    entry = response.json()[0]
    assert entry["has_corrections"] is True
    assert entry["ai_value_modified"] is False
    assert entry["corrections"][0]["value_changed"] is False
    client.close()


def test_document_listing_reports_missing_field_filled_by_reviewer(engine, tmp_path) -> None:
    create_test_user(engine, "missing-submitter", role=UserRole.SUBMITTER)
    create_test_user(engine, "missing-reviewer", role=UserRole.REVIEWER)
    client = upload_client(
        engine,
        tmp_path / "private-documents",
        invoice_extractor=StaticInvoiceExtractor(
            InvoiceExtractionResponse(
                fields=[
                    InvoiceFieldProposal(field=name, value=value, evidence_refs=["p1:e0"])
                    for name, value in COMPLETE_VALUES.items()
                    if name is not InvoiceFieldName.ISSUER_TAX_ID
                ]
            )
        ),
    )
    login(client, "missing-submitter")
    uploaded = _upload(client)
    login(client, "missing-reviewer")
    correction = client.post(
        f"/processing-runs/{uploaded['processing_run_id']}/corrections",
        json={"field": "issuer_tax_id", "value": "30-99999999-7"},
        headers=csrf_headers(client),
    )
    assert correction.status_code == 201

    response = client.get("/documents")

    assert response.status_code == 200
    item = response.json()[0]["corrections"][0]
    assert item["field"] == "issuer_tax_id"
    assert item["detected_value"] is None
    assert item["corrected_value"] == "30-99999999-7"
    assert item["value_changed"] is True
    client.close()


def test_submitter_cannot_list_processed_documents(engine, tmp_path) -> None:
    create_test_user(engine, "denied-listing-submitter", role=UserRole.SUBMITTER)
    client = upload_client(
        engine,
        tmp_path / "private-documents",
        invoice_extractor=_extractor(),
    )
    login(client, "denied-listing-submitter")

    response = client.get("/documents")

    assert response.status_code == 403
    client.close()


def test_admin_can_list_processed_documents(engine, tmp_path) -> None:
    create_test_user(engine, "admin-listing-submitter", role=UserRole.SUBMITTER)
    create_test_user(engine, "admin-listing-admin", role=UserRole.ADMIN)
    client = upload_client(
        engine,
        tmp_path / "private-documents",
        invoice_extractor=_extractor(),
    )
    login(client, "admin-listing-submitter")
    _upload(client)
    login(client, "admin-listing-admin")

    response = client.get("/documents")

    assert response.status_code == 200
    assert len(response.json()) == 1
    client.close()


def test_document_listing_is_paginated(engine, tmp_path) -> None:
    create_test_user(engine, "paging-submitter", role=UserRole.SUBMITTER)
    create_test_user(engine, "paging-reviewer", role=UserRole.REVIEWER)
    client = upload_client(
        engine,
        tmp_path / "private-documents",
        invoice_extractor=_extractor(),
    )
    login(client, "paging-submitter")
    first = _upload(client)
    second = _upload(client)
    login(client, "paging-reviewer")

    page = client.get("/documents", params={"limit": 1})
    offset_page = client.get("/documents", params={"limit": 1, "offset": 1})

    assert page.status_code == 200
    assert len(page.json()) == 1
    assert len(offset_page.json()) == 1
    returned = {page.json()[0]["document_id"], offset_page.json()[0]["document_id"]}
    assert returned == {first["id"], second["id"]}
    client.close()
