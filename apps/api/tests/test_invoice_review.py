from __future__ import annotations

from uuid import UUID

from sqlalchemy import select, text
from sqlalchemy.orm import Session

from idpp.invoice_extraction import (
    InvoiceExtractionResponse,
    InvoiceFieldName,
    InvoiceFieldProposal,
)
from idpp.models import (
    AuditEvent,
    ExtractedField,
    ProcessingRun,
    ProcessingRunKind,
    ProcessingRunStatus,
    UserRole,
)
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


def _candidate(missing: InvoiceFieldName | None = None) -> StaticInvoiceExtractor:
    fields = [
        InvoiceFieldProposal(field=name, value=value, evidence_refs=["p1:e0"])
        for name, value in COMPLETE_VALUES.items()
        if name is not missing
    ]
    return StaticInvoiceExtractor(InvoiceExtractionResponse(fields=fields))


def _upload(client) -> dict:
    response = client.post(
        "/documents",
        files={"file": ("invoice.pdf", PDF_BYTES, "application/pdf")},
        headers=csrf_headers(client),
    )
    assert response.status_code == 201
    return response.json()


def test_upload_persists_per_field_validation_and_hashes(engine, tmp_path) -> None:
    create_test_user(engine, "validation-reviewer", role=UserRole.REVIEWER)
    client = upload_client(
        engine,
        tmp_path / "private-documents",
        invoice_extractor=_candidate(missing=InvoiceFieldName.ISSUER_TAX_ID),
    )
    login(client, "validation-reviewer")

    result = _upload(client)

    assert result["status"] == "needs_review"
    assert result["validation"]["outcome"] == "needs_review"
    assert result["validation"]["reason_code"] == "missing_required_fields"
    fields = {field["field"]: field for field in result["validation"]["fields"]}
    assert fields["issuer_tax_id"]["state"] == "not_found"
    assert fields["issuer_name"]["state"] == "accepted"
    assert fields["total"]["validated_value"] == "121.00"
    assert result["validation"]["missing_fields"] == [{"field": "issuer_tax_id", "required": True}]
    assert result["validation_sha256"]
    assert result["manifest_sha256"]

    with Session(engine) as session:
        run = session.get(ProcessingRun, UUID(result["processing_run_id"]))
        assert run.status is ProcessingRunStatus.NEEDS_REVIEW
        assert len(session.scalars(select(ExtractedField)).all()) == 6

    verification = client.get(
        f"/processing-runs/{result['processing_run_id']}/verification",
        headers=csrf_headers(client),
    )

    assert verification.status_code == 200
    body = verification.json()
    assert body["extraction_verified"] is True
    assert body["validation_verified"] is True
    assert body["manifest_verified"] is True
    client.close()


def test_human_correction_creates_versioned_run_and_audit(engine, tmp_path) -> None:
    reviewer = create_test_user(engine, "correction-reviewer", role=UserRole.REVIEWER)
    client = upload_client(
        engine,
        tmp_path / "private-documents",
        invoice_extractor=_candidate(missing=InvoiceFieldName.ISSUER_TAX_ID),
    )
    login(client, "correction-reviewer")
    parent = _upload(client)

    response = client.post(
        f"/processing-runs/{parent['processing_run_id']}/corrections",
        json={"field": "issuer_tax_id", "value": "30-99999999-9"},
        headers=csrf_headers(client),
    )

    assert response.status_code == 201
    correction = response.json()
    assert correction["parent_run_id"] == parent["processing_run_id"]
    assert correction["run_number"] == 2
    assert correction["status"] == "completed"
    assert correction["validation"]["outcome"] == "completed"
    corrected_fields = {field["field"]: field for field in correction["validation"]["fields"]}
    assert corrected_fields["issuer_tax_id"]["state"] == "accepted"
    assert corrected_fields["issuer_tax_id"]["source"] == "human"

    with Session(engine) as session:
        parent_run = session.get(ProcessingRun, UUID(parent["processing_run_id"]))
        assert parent_run.status is ProcessingRunStatus.NEEDS_REVIEW
        parent_tax_field = session.scalar(
            select(ExtractedField).where(
                ExtractedField.processing_run_id == parent_run.id,
                ExtractedField.field_name == "issuer_tax_id",
            )
        )
        assert parent_tax_field.state == "not_found"

        correction_run = session.get(ProcessingRun, UUID(correction["processing_run_id"]))
        assert correction_run.kind is ProcessingRunKind.HUMAN_CORRECTION
        assert correction_run.parent_run_id == parent_run.id

        audit = session.scalar(
            select(AuditEvent).where(
                AuditEvent.event_type == "invoice_field_corrected",
                AuditEvent.target_id == correction_run.id,
            )
        )
        assert audit is not None
        assert audit.actor_user_id == reviewer.id
        assert audit.details["field"] == "issuer_tax_id"
        assert audit.details["parent_run_id"] == str(parent_run.id)

    correction_verification = client.get(
        f"/processing-runs/{correction['processing_run_id']}/verification",
        headers=csrf_headers(client),
    ).json()
    assert correction_verification["validation_verified"] is True
    assert correction_verification["manifest_verified"] is True
    assert correction_verification["extraction_verified"] is None

    parent_verification = client.get(
        f"/processing-runs/{parent['processing_run_id']}/verification",
        headers=csrf_headers(client),
    ).json()
    assert parent_verification["validation_verified"] is True
    client.close()


def test_derived_correction_records_source_and_rejects_unknown_source(engine, tmp_path) -> None:
    create_test_user(engine, "derived-reviewer", role=UserRole.REVIEWER)
    client = upload_client(
        engine,
        tmp_path / "derived-documents",
        invoice_extractor=_candidate(missing=InvoiceFieldName.SUBTOTAL),
    )
    login(client, "derived-reviewer")
    parent = _upload(client)

    rejected = client.post(
        f"/processing-runs/{parent['processing_run_id']}/corrections",
        json={"field": "subtotal", "value": "100.00", "source": "made_up"},
        headers=csrf_headers(client),
    )
    assert rejected.status_code == 422

    response = client.post(
        f"/processing-runs/{parent['processing_run_id']}/corrections",
        json={"field": "subtotal", "value": "100.00", "source": "derived_accepted"},
        headers=csrf_headers(client),
    )

    assert response.status_code == 201
    correction = response.json()
    corrected_fields = {field["field"]: field for field in correction["validation"]["fields"]}
    assert corrected_fields["subtotal"]["source"] == "derived_accepted"
    assert corrected_fields["subtotal"]["state"] == "accepted"

    with Session(engine) as session:
        correction_run = session.get(ProcessingRun, UUID(correction["processing_run_id"]))
        audit = session.scalar(
            select(AuditEvent).where(
                AuditEvent.event_type == "invoice_field_corrected",
                AuditEvent.target_id == correction_run.id,
            )
        )
        assert audit is not None
        assert audit.details["source"] == "derived_accepted"
    client.close()


def test_verification_detects_tampered_validation(engine, tmp_path) -> None:
    create_test_user(engine, "tamper-reviewer", role=UserRole.REVIEWER)
    client = upload_client(
        engine,
        tmp_path / "private-documents",
        invoice_extractor=_candidate(),
    )
    login(client, "tamper-reviewer")
    uploaded = _upload(client)
    run_id = UUID(uploaded["processing_run_id"])

    with Session(engine) as session:
        session.execute(
            text(
                "UPDATE extracted_fields SET validated_value = '999.99' "
                "WHERE processing_run_id = :run_id AND field_name = 'total'"
            ),
            {"run_id": run_id},
        )
        session.commit()

    verification = client.get(
        f"/processing-runs/{run_id}/verification",
        headers=csrf_headers(client),
    ).json()

    assert verification["validation_verified"] is False
    assert verification["manifest_verified"] is False
    client.close()


def test_correction_unknown_run_returns_404(engine, tmp_path) -> None:
    create_test_user(engine, "missing-run-reviewer", role=UserRole.REVIEWER)
    client = upload_client(engine, tmp_path / "private-documents")
    login(client, "missing-run-reviewer")

    response = client.post(
        "/processing-runs/00000000-0000-0000-0000-000000000000/corrections",
        json={"field": "issuer_name", "value": "Acme SA"},
        headers=csrf_headers(client),
    )

    assert response.status_code == 404
    client.close()
