from __future__ import annotations

from typing import BinaryIO
from uuid import uuid4

from sqlalchemy.orm import Session

from idpp.application.actors import AuthenticatedActor
from idpp.audit import append_audit_event
from idpp.db import register_rollback_cleanup
from idpp.domain.enums import ProcessingRunKind, ProcessingRunStatus
from idpp.extraction import DocumentExtractor
from idpp.extraction_store import load_extraction, persist_extraction
from idpp.invoice_extraction import (
    InvoiceExtractionError,
    InvoiceExtractionResult,
    InvoiceExtractor,
    extract_invoice,
    review_invoice_extraction,
)
from idpp.invoice_validation import InvoiceValidation, validate_invoice_result
from idpp.models import Document, ProcessingRun
from idpp.storage import DocumentStorage
from idpp.validation_store import persist_validation


def ingest_document(
    session: Session,
    *,
    storage: DocumentStorage,
    filename: str | None,
    source: BinaryIO,
    actor: AuthenticatedActor,
    max_upload_bytes: int,
    extractor: DocumentExtractor,
    invoice_extractor: InvoiceExtractor,
) -> tuple[Document, ProcessingRun, InvoiceExtractionResult, InvoiceValidation]:
    document_id = uuid4()
    stored = storage.put(
        document_id=document_id,
        original_filename=filename,
        source=source,
        max_bytes=max_upload_bytes,
    )
    register_rollback_cleanup(
        session,
        lambda: storage.delete(stored.storage_key),
    )

    document = Document(
        id=document_id,
        storage_key=stored.storage_key,
        original_filename=filename or "",
        byte_size=stored.byte_size,
        mime_type=stored.mime_type,
        sha256=stored.sha256,
        uploaded_by_user_id=actor.user_id,
    )
    session.add(document)
    session.flush()

    run = ProcessingRun(
        document_id=document.id,
        run_number=1,
        kind=ProcessingRunKind.AUTOMATED,
        status=ProcessingRunStatus.RECEIVED,
        source_document_sha256=document.sha256,
        llm_provider=invoice_extractor.provider_name,
        llm_model=invoice_extractor.model_name,
    )
    session.add(run)
    session.flush()

    with storage.open(stored.storage_key) as original:
        extraction = extractor.extract(stored.mime_type, original.read())
    persist_extraction(session, run, extraction)
    persisted_extraction = load_extraction(session, run.id)
    try:
        invoice_result = extract_invoice(persisted_extraction, invoice_extractor)
    except InvoiceExtractionError as error:
        invoice_result = review_invoice_extraction(
            persisted_extraction,
            reason_code=error.reason_code,
        )
    validation = validate_invoice_result(invoice_result)
    persist_validation(session, run, validation)

    append_audit_event(
        session,
        actor=actor,
        event_type="document_received",
        target_type="document",
        target_id=document.id,
        details={
            "sha256": document.sha256,
            "byte_size": document.byte_size,
            "mime_type": document.mime_type,
            "processing_run_id": str(run.id),
        },
    )
    append_audit_event(
        session,
        actor=actor,
        event_type="processing_run_created",
        target_type="processing_run",
        target_id=run.id,
        details={
            "document_id": str(document.id),
            "run_number": run.run_number,
            "status": run.status.value,
            "extraction_sha256": run.extraction_sha256,
            "page_count": len(extraction.pages),
            "evidence_fragment_count": sum(len(page.evidence) for page in extraction.pages),
            "invoice_extraction_outcome": invoice_result.outcome.value,
            "invoice_extraction_reason_code": invoice_result.reason_code,
            "invoice_field_count": len(invoice_result.response.fields),
            "invoice_tax_count": len(invoice_result.response.taxes),
            "validation_outcome": validation.outcome.value,
            "validation_reason_code": validation.issue_reason_code,
            "validation_sha256": run.validation_sha256,
            "manifest_sha256": run.manifest_sha256,
            "llm_provider": run.llm_provider,
            "llm_model": run.llm_model,
        },
    )
    return document, run, invoice_result, validation
