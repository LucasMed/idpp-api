from __future__ import annotations

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, File, HTTPException, Query, Request, UploadFile, status
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session, sessionmaker

from idpp.auth import (
    AuthenticatedActor,
    CurrentActor,
    permissions_for_actor,
    require_csrf,
    require_permission,
)
from idpp.backoffice import list_processed_documents
from idpp.db import DbSession
from idpp.documents import ingest_document
from idpp.domain.enums import IntakeChannel
from idpp.extraction import ExtractionRuntimeUnavailable
from idpp.extraction_store import ExtractionPersistenceError
from idpp.infrastructure.persistence.unit_of_work import SqlAlchemyUnitOfWork
from idpp.intake import describe_intake_failure
from idpp.interfaces.http.presenters import _stream_document
from idpp.invoice_extraction import invoice_extraction_payload
from idpp.invoice_validation import validation_payload
from idpp.models import Document
from idpp.permissions import PermissionCode
from idpp.storage import (
    DocumentStorage,
    DocumentTooLarge,
    InvalidDocument,
    StorageCollision,
    UnsupportedDocumentType,
)


def build_documents_router(max_upload_bytes: int) -> APIRouter:
    router = APIRouter()

    @router.post(
        "/documents",
        status_code=status.HTTP_201_CREATED,
        max_body_size=max_upload_bytes + 64 * 1024,
    )
    def upload_document(
        request: Request,
        file: Annotated[UploadFile, File()],
        actor: Annotated[
            AuthenticatedActor,
            Depends(require_permission(PermissionCode.DOCUMENTS_UPLOAD)),
        ],
        _csrf: Annotated[None, Depends(require_csrf)],
        channel: Annotated[IntakeChannel, Query()] = IntakeChannel.WEB,
    ) -> dict[str, object]:
        storage: DocumentStorage = request.app.state.document_storage
        session_factory: sessionmaker[Session] = request.app.state.session_factory
        with SqlAlchemyUnitOfWork(session_factory) as attempt_uow:
            attempt_id = attempt_uow.intake_attempts.open(
                submitted_by_user_id=actor.user_id,
                channel=channel,
                original_filename=file.filename,
            )
        try:
            with SqlAlchemyUnitOfWork(session_factory) as uow:
                document, run, invoice_result, validation = ingest_document(
                    uow.session,
                    storage=storage,
                    filename=file.filename,
                    source=file.file,
                    actor=actor,
                    max_upload_bytes=request.app.state.settings.max_upload_bytes,
                    extractor=request.app.state.document_extractor,
                    invoice_extractor=request.app.state.invoice_extractor,
                )
                uow.run_outcomes.record(
                    run_id=run.id,
                    document_id=run.document_id,
                    invoice_result=invoice_result,
                    validation=validation,
                )
                uow.intake_attempts.mark_accepted(attempt_id, document.id)
                response = {
                    "id": str(document.id),
                    "processing_run_id": str(run.id),
                    "run_number": run.run_number,
                    "status": run.status.value,
                    "original_filename": document.original_filename,
                    "byte_size": document.byte_size,
                    "mime_type": document.mime_type,
                    "sha256": document.sha256,
                    "extraction_sha256": run.extraction_sha256,
                    "invoice_extraction": invoice_extraction_payload(invoice_result),
                    "validation": validation_payload(validation),
                    "validation_sha256": run.validation_sha256,
                    "manifest_sha256": run.manifest_sha256,
                    "intake_attempt_id": str(attempt_id),
                }
        except Exception as error:
            with SqlAlchemyUnitOfWork(session_factory) as failure_uow:
                failure_uow.intake_attempts.mark_failed(
                    attempt_id,
                    describe_intake_failure(error),
                )
            if isinstance(error, DocumentTooLarge):
                raise HTTPException(
                    status_code=status.HTTP_413_CONTENT_TOO_LARGE,
                    detail="Document exceeds the configured per-document size limit.",
                ) from error
            if isinstance(error, UnsupportedDocumentType):
                raise HTTPException(
                    status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
                    detail=str(error),
                ) from error
            if isinstance(error, InvalidDocument):
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                    detail=str(error),
                ) from error
            if isinstance(error, StorageCollision):
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail="A storage identifier collision occurred.",
                ) from error
            if isinstance(error, (ExtractionRuntimeUnavailable, ExtractionPersistenceError)):
                raise HTTPException(
                    status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                    detail="Document processing is temporarily unavailable.",
                ) from error
            raise

        return response

    @router.get("/documents")
    def list_documents(
        actor: Annotated[
            AuthenticatedActor,
            Depends(require_permission(PermissionCode.DOCUMENTS_READ_ALL)),
        ],
        db: DbSession,
        limit: Annotated[int, Query(ge=1, le=100)] = 50,
        offset: Annotated[int, Query(ge=0)] = 0,
    ) -> list[dict[str, object]]:
        return list_processed_documents(db, limit=limit, offset=offset)

    @router.get("/documents/{document_id}/content")
    def get_document_content(
        document_id: UUID,
        actor: CurrentActor,
        request: Request,
        db: DbSession,
    ) -> StreamingResponse:
        actor_permissions = permissions_for_actor(db, actor)
        can_read_all = PermissionCode.DOCUMENTS_READ_ALL.value in actor_permissions
        can_read_own = PermissionCode.DOCUMENTS_READ_OWN.value in actor_permissions
        if not can_read_all and not can_read_own:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN)

        document = db.get(Document, document_id)
        if document is None or (not can_read_all and document.uploaded_by_user_id != actor.user_id):
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Document not found.",
            )
        try:
            source = request.app.state.document_storage.open(document.storage_key)
        except (FileNotFoundError, OSError, ValueError):
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Document content is unavailable.",
            ) from None
        filename = (document.original_filename or "document").replace('"', "")
        filename = filename.replace("\r", "").replace("\n", "")
        return StreamingResponse(
            _stream_document(source),
            media_type=document.mime_type,
            headers={"Content-Disposition": f'inline; filename="{filename}"'},
        )

    return router
