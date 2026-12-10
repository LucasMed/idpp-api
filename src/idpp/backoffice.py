"""Read-side queries for the backoffice document listing."""

from __future__ import annotations

from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from idpp.models import AuditEvent, Document, ExtractedField, ProcessingRun, User

CORRECTION_EVENT_TYPE = "invoice_field_corrected"


def _field_values(session: Session, run_ids: list[UUID]) -> dict[UUID, dict[str, str | None]]:
    if not run_ids:
        return {}
    rows = session.scalars(
        select(ExtractedField).where(ExtractedField.processing_run_id.in_(run_ids))
    ).all()
    values: dict[UUID, dict[str, str | None]] = {}
    for row in rows:
        values.setdefault(row.processing_run_id, {})[row.field_name] = (
            row.validated_value if row.validated_value is not None else row.raw_value
        )
    return values


def _usernames(session: Session, user_ids: set[UUID]) -> dict[UUID, str]:
    if not user_ids:
        return {}
    users = session.scalars(select(User).where(User.id.in_(user_ids))).all()
    return {user.id: user.username for user in users}


def list_processed_documents(
    session: Session,
    *,
    limit: int = 50,
    offset: int = 0,
) -> list[dict[str, object]]:
    """Return processed documents with submitter and correction detail.

    A correction reports the field, its source, the reviewer who made it, and
    whether the corrected value differs from the value the pipeline detected.
    """
    documents = session.scalars(
        select(Document).order_by(Document.created_at.desc()).limit(limit).offset(offset)
    ).all()
    if not documents:
        return []

    document_ids = [document.id for document in documents]
    runs = session.scalars(
        select(ProcessingRun)
        .where(ProcessingRun.document_id.in_(document_ids))
        .order_by(ProcessingRun.run_number)
    ).all()
    runs_by_document: dict[UUID, list[ProcessingRun]] = {}
    for run in runs:
        runs_by_document.setdefault(run.document_id, []).append(run)

    corrections_by_document = _corrections_by_document(session, runs)

    usernames = _usernames(
        session,
        {document.uploaded_by_user_id for document in documents},
    )

    results: list[dict[str, object]] = []
    for document in documents:
        document_runs = runs_by_document.get(document.id, [])
        latest_run = document_runs[-1] if document_runs else None
        corrections = corrections_by_document.get(document.id, [])
        results.append(
            {
                "document_id": str(document.id),
                "original_filename": document.original_filename,
                "mime_type": document.mime_type,
                "byte_size": document.byte_size,
                "sha256": document.sha256,
                "created_at": document.created_at.isoformat(),
                "submitted_by_user_id": str(document.uploaded_by_user_id),
                "submitted_by_username": usernames.get(document.uploaded_by_user_id),
                "run_count": len(document_runs),
                "latest_run": (
                    {
                        "processing_run_id": str(latest_run.id),
                        "run_number": latest_run.run_number,
                        "kind": latest_run.kind.value,
                        "status": latest_run.status.value,
                        "created_at": latest_run.created_at.isoformat(),
                    }
                    if latest_run is not None
                    else None
                ),
                "has_corrections": bool(corrections),
                "ai_value_modified": any(item["value_changed"] for item in corrections),
                "corrections": corrections,
            }
        )
    return results


def document_run_history(session: Session, document_id: UUID) -> list[dict[str, object]]:
    runs = session.scalars(
        select(ProcessingRun)
        .where(ProcessingRun.document_id == document_id)
        .order_by(ProcessingRun.run_number)
    ).all()
    return [
        {
            "processing_run_id": str(run.id),
            "run_number": run.run_number,
            "kind": run.kind.value,
            "status": run.status.value,
            "parent_run_id": str(run.parent_run_id) if run.parent_run_id else None,
            "created_at": run.created_at.isoformat(),
        }
        for run in runs
    ]


def document_corrections(session: Session, document_id: UUID) -> list[dict[str, object]]:
    runs = session.scalars(
        select(ProcessingRun).where(ProcessingRun.document_id == document_id)
    ).all()
    return _corrections_by_document(session, runs).get(document_id, [])


def _corrections_by_document(
    session: Session,
    runs: list[ProcessingRun],
) -> dict[UUID, list[dict[str, object]]]:
    if not runs:
        return {}
    correction_events = session.scalars(
        select(AuditEvent)
        .where(
            AuditEvent.event_type == CORRECTION_EVENT_TYPE,
            AuditEvent.target_id.in_([run.id for run in runs]),
        )
        .order_by(AuditEvent.occurred_at)
    ).all()

    needed_run_ids: set[UUID] = set()
    for event in correction_events:
        needed_run_ids.add(event.target_id)
        parent_run_id = event.details.get("parent_run_id")
        if isinstance(parent_run_id, str):
            needed_run_ids.add(UUID(parent_run_id))
    values_by_run = _field_values(session, list(needed_run_ids))

    usernames = _usernames(
        session,
        {event.actor_user_id for event in correction_events if event.actor_user_id},
    )

    corrections_by_document: dict[UUID, list[dict[str, object]]] = {}
    for event in correction_events:
        details = event.details
        field = details.get("field")
        document_id = details.get("document_id")
        if not isinstance(field, str) or not isinstance(document_id, str):
            continue
        corrected_value = values_by_run.get(event.target_id, {}).get(field)
        parent_run_id = details.get("parent_run_id")
        detected_value = (
            values_by_run.get(UUID(parent_run_id), {}).get(field)
            if isinstance(parent_run_id, str)
            else None
        )
        corrections_by_document.setdefault(UUID(document_id), []).append(
            {
                "field": field,
                "source": details.get("source"),
                "detected_value": detected_value,
                "corrected_value": corrected_value,
                "value_changed": detected_value != corrected_value,
                "corrected_by_user_id": (str(event.actor_user_id) if event.actor_user_id else None),
                "corrected_by_username": (
                    usernames.get(event.actor_user_id) if event.actor_user_id else None
                ),
                "corrected_at": event.occurred_at.isoformat(),
                "correction_run_id": str(event.target_id),
            }
        )
    return corrections_by_document
