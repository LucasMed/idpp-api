from __future__ import annotations

import hashlib
import hmac
import json
from collections.abc import Sequence
from uuid import UUID, uuid4

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from idpp.audit import append_audit_event
from idpp.auth import AuthenticatedActor
from idpp.domain.enums import ProcessingRunKind, ProcessingRunStatus
from idpp.invoice_extraction import ExtractionOutcome, InvoiceFieldName
from idpp.invoice_validation import (
    VALIDATION_CANONICALIZATION_VERSION,
    FieldSource,
    InvoiceFieldState,
    InvoiceValidation,
    ValidatedInvoiceField,
    ValidatedTax,
    apply_human_correction,
)
from idpp.models import (
    ExtractedField,
    ExtractedTax,
    ProcessingRun,
    ValidationResult,
)

MANIFEST_CANONICALIZATION_VERSION = "invoice-manifest-v1"


class ValidationPersistenceError(Exception):
    """Validation output could not be safely persisted."""


def persist_validation(
    session: Session,
    processing_run: ProcessingRun,
    validation: InvoiceValidation,
) -> None:
    try:
        _persist_validation(session, processing_run, validation)
    except (ValueError, ValidationPersistenceError):
        raise
    except Exception:
        raise ValidationPersistenceError("Validation results could not be stored.") from None


def _persist_validation(
    session: Session,
    processing_run: ProcessingRun,
    validation: InvoiceValidation,
) -> None:
    if processing_run.validation_sha256 is not None:
        raise ValueError("A validation snapshot already exists for this processing run.")

    existing = session.scalar(
        select(ValidationResult.id)
        .where(ValidationResult.processing_run_id == processing_run.id)
        .limit(1)
    )
    if existing is not None:
        raise ValueError("A validation snapshot already exists for this processing run.")

    field_names = [item.field for item in validation.fields]
    if len(set(field_names)) != len(field_names):
        raise ValueError("Validated fields must have unique names.")
    tax_indexes = [item.tax_index for item in validation.taxes]
    if len(set(tax_indexes)) != len(tax_indexes):
        raise ValueError("Validated taxes must have unique indexes.")

    for item in validation.fields:
        session.add(
            ExtractedField(
                id=uuid4(),
                processing_run_id=processing_run.id,
                field_name=item.field.value,
                raw_value=item.value,
                validated_value=item.validated_value,
                state=item.state.value,
                reason_code=item.reason_code,
                evidence_refs=list(item.evidence_refs),
                source=item.source.value,
            )
        )
    for item in validation.taxes:
        session.add(
            ExtractedTax(
                id=uuid4(),
                processing_run_id=processing_run.id,
                tax_index=item.tax_index,
                tax_label=item.tax_label,
                taxable_base=item.taxable_base,
                rate=item.rate,
                amount=item.amount,
                validated_amount=item.validated_amount,
                state=item.state.value,
                reason_code=item.reason_code,
                evidence_refs=list(item.evidence_refs),
                source=item.source.value,
            )
        )
    session.flush()

    reason_codes = sorted(
        {
            item.reason_code
            for item in (*validation.fields, *validation.taxes)
            if item.reason_code is not None
        }
    )
    session.add(
        ValidationResult(
            id=uuid4(),
            processing_run_id=processing_run.id,
            outcome=validation.outcome.value,
            issue_reason_code=validation.issue_reason_code,
            validation_version=VALIDATION_CANONICALIZATION_VERSION,
            manifest_version=MANIFEST_CANONICALIZATION_VERSION,
            details={
                "field_count": len(validation.fields),
                "tax_count": len(validation.taxes),
                "reason_codes": reason_codes,
            },
        )
    )
    session.flush()

    processing_run.validation_version = VALIDATION_CANONICALIZATION_VERSION
    processing_run.validation_sha256 = calculate_validation_sha256(session, processing_run)
    processing_run.manifest_sha256 = calculate_manifest_sha256(session, processing_run)
    processing_run.status = (
        ProcessingRunStatus.COMPLETED
        if validation.outcome is ExtractionOutcome.COMPLETED
        else ProcessingRunStatus.NEEDS_REVIEW
    )
    session.flush()


def load_validation(session: Session, processing_run_id: UUID) -> InvoiceValidation:
    processing_run = session.get(ProcessingRun, processing_run_id)
    if processing_run is None:
        raise LookupError("Processing run was not found.")
    result = session.scalar(
        select(ValidationResult).where(ValidationResult.processing_run_id == processing_run_id)
    )
    if result is None:
        raise LookupError("Validation results were not found.")

    fields = session.scalars(
        select(ExtractedField)
        .where(ExtractedField.processing_run_id == processing_run_id)
        .order_by(ExtractedField.field_name)
    ).all()
    taxes = session.scalars(
        select(ExtractedTax)
        .where(ExtractedTax.processing_run_id == processing_run_id)
        .order_by(ExtractedTax.tax_index)
    ).all()

    return InvoiceValidation(
        fields=tuple(
            ValidatedInvoiceField(
                field=InvoiceFieldName(row.field_name),
                value=row.raw_value,
                validated_value=row.validated_value,
                state=InvoiceFieldState(row.state),
                reason_code=row.reason_code,
                evidence_refs=tuple(row.evidence_refs or ()),
                source=FieldSource(row.source),
            )
            for row in fields
        ),
        taxes=tuple(
            ValidatedTax(
                tax_index=row.tax_index,
                tax_label=row.tax_label,
                taxable_base=row.taxable_base,
                rate=row.rate,
                amount=row.amount,
                validated_amount=row.validated_amount,
                state=InvoiceFieldState(row.state),
                reason_code=row.reason_code,
                evidence_refs=tuple(row.evidence_refs or ()),
                source=FieldSource(row.source),
            )
            for row in taxes
        ),
        issue_reason_code=result.issue_reason_code,
    )


def latest_processing_run(session: Session, document_id: UUID) -> ProcessingRun:
    """Return the highest-numbered run of a document, the current state."""
    run = session.scalar(
        select(ProcessingRun)
        .where(ProcessingRun.document_id == document_id)
        .order_by(ProcessingRun.run_number.desc())
        .limit(1)
    )
    if run is None:
        raise LookupError("Processing run was not found.")
    return run


def correct_invoice_field(
    session: Session,
    *,
    parent_run: ProcessingRun,
    field: InvoiceFieldName,
    value: str,
    actor: AuthenticatedActor,
    source: FieldSource = FieldSource.HUMAN,
) -> ProcessingRun:
    """Create a linked human-correction run and preserve the parent run.

    ``source`` records whether the reviewer typed the value or confirmed a
    deterministic suggestion derived from accepted evidence.
    """
    return correct_invoice_fields(
        session,
        parent_run=parent_run,
        corrections=((field, value, source),),
        actor=actor,
    )


def correct_invoice_fields(
    session: Session,
    *,
    parent_run: ProcessingRun,
    corrections: Sequence[tuple[InvoiceFieldName, str, FieldSource]],
    actor: AuthenticatedActor,
) -> ProcessingRun:
    """Create one linked correction run containing all confirmed field values."""
    parent_validation = load_validation(session, parent_run.id)
    validation = parent_validation
    previous_fields = {}
    for field, value, source in corrections:
        previous = next((item for item in validation.fields if item.field is field), None)
        previous_fields[field] = previous
        validation = apply_human_correction(validation, field, value, source=source)

    next_number = (
        session.scalar(
            select(func.max(ProcessingRun.run_number)).where(
                ProcessingRun.document_id == parent_run.document_id
            )
        )
        or 0
    ) + 1
    run = ProcessingRun(
        document_id=parent_run.document_id,
        run_number=next_number,
        kind=ProcessingRunKind.HUMAN_CORRECTION,
        status=ProcessingRunStatus.RECEIVED,
        parent_run_id=parent_run.id,
        source_document_sha256=parent_run.source_document_sha256,
    )
    session.add(run)
    session.flush()
    persist_validation(session, run, validation)

    for field, _value, source in corrections:
        previous = previous_fields[field]
        append_audit_event(
            session,
            actor=actor,
            event_type="invoice_field_corrected",
            target_type="processing_run",
            target_id=run.id,
            details={
                "document_id": str(parent_run.document_id),
                "parent_run_id": str(parent_run.id),
                "run_number": run.run_number,
                "field": field.value,
                "source": source.value,
                "previous_state": previous.state.value if previous is not None else None,
                "resulting_status": run.status.value,
                "validation_sha256": run.validation_sha256,
                "manifest_sha256": run.manifest_sha256,
            },
        )
    session.flush()
    return run


def calculate_validation_sha256(session: Session, processing_run: ProcessingRun) -> str:
    result = session.scalar(
        select(ValidationResult).where(ValidationResult.processing_run_id == processing_run.id)
    )
    if result is None:
        raise ValueError("Validation results were not found.")

    fields = session.scalars(
        select(ExtractedField)
        .where(ExtractedField.processing_run_id == processing_run.id)
        .order_by(ExtractedField.field_name)
    ).all()
    taxes = session.scalars(
        select(ExtractedTax)
        .where(ExtractedTax.processing_run_id == processing_run.id)
        .order_by(ExtractedTax.tax_index)
    ).all()

    snapshot = {
        "canonicalization_version": VALIDATION_CANONICALIZATION_VERSION,
        "processing_run_id": str(processing_run.id),
        "outcome": result.outcome,
        "issue_reason_code": result.issue_reason_code,
        "fields": [
            {
                "field": row.field_name,
                "raw_value": row.raw_value,
                "validated_value": row.validated_value,
                "state": row.state,
                "reason_code": row.reason_code,
                "evidence_refs": list(row.evidence_refs or []),
                "source": row.source,
            }
            for row in fields
        ],
        "taxes": [
            {
                "tax_index": row.tax_index,
                "tax_label": row.tax_label,
                "taxable_base": row.taxable_base,
                "rate": row.rate,
                "amount": row.amount,
                "validated_amount": row.validated_amount,
                "state": row.state,
                "reason_code": row.reason_code,
                "evidence_refs": list(row.evidence_refs or []),
                "source": row.source,
            }
            for row in taxes
        ],
    }
    return _canonical_sha256(snapshot)


def calculate_manifest_sha256(session: Session, processing_run: ProcessingRun) -> str:
    if processing_run.validation_sha256 is None:
        raise ValueError("The validation snapshot must exist before the manifest.")
    snapshot = {
        "canonicalization_version": MANIFEST_CANONICALIZATION_VERSION,
        "processing_run_id": str(processing_run.id),
        "document_id": str(processing_run.document_id),
        "run_number": processing_run.run_number,
        "kind": processing_run.kind.value,
        "parent_run_id": (
            str(processing_run.parent_run_id) if processing_run.parent_run_id is not None else None
        ),
        "source_document_sha256": processing_run.source_document_sha256,
        "extraction_sha256": processing_run.extraction_sha256,
        "validation_sha256": processing_run.validation_sha256,
        "llm_provider": processing_run.llm_provider,
        "llm_model": processing_run.llm_model,
        "ocr_engine_version": processing_run.ocr_engine_version,
    }
    return _canonical_sha256(snapshot)


def verify_validation_snapshot(session: Session, processing_run_id: UUID) -> bool:
    processing_run = session.get(ProcessingRun, processing_run_id)
    if processing_run is None or processing_run.validation_sha256 is None:
        return False
    result = session.scalar(
        select(ValidationResult).where(ValidationResult.processing_run_id == processing_run_id)
    )
    if result is None or result.validation_version != VALIDATION_CANONICALIZATION_VERSION:
        return False
    actual = calculate_validation_sha256(session, processing_run)
    return hmac.compare_digest(processing_run.validation_sha256, actual)


def verify_manifest(session: Session, processing_run_id: UUID) -> bool:
    processing_run = session.get(ProcessingRun, processing_run_id)
    if processing_run is None or processing_run.manifest_sha256 is None:
        return False
    result = session.scalar(
        select(ValidationResult).where(ValidationResult.processing_run_id == processing_run_id)
    )
    if result is None or result.manifest_version != MANIFEST_CANONICALIZATION_VERSION:
        return False
    if not verify_validation_snapshot(session, processing_run_id):
        return False
    actual = calculate_manifest_sha256(session, processing_run)
    return hmac.compare_digest(processing_run.manifest_sha256, actual)


def _canonical_sha256(snapshot: dict[str, object]) -> str:
    canonical_bytes = json.dumps(
        snapshot,
        ensure_ascii=False,
        allow_nan=False,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")
    return hashlib.sha256(canonical_bytes).hexdigest()
