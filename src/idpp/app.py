from __future__ import annotations

import secrets
from datetime import UTC, datetime, timedelta
from typing import Annotated
from uuid import UUID

from fastapi import (
    Depends,
    FastAPI,
    File,
    Header,
    HTTPException,
    Request,
    Response,
    UploadFile,
    status,
)
from fastapi.responses import HTMLResponse
from sqlalchemy import select
from sqlalchemy.engine import Engine

from idpp.auth import (
    AdminActor,
    AuthenticatedActor,
    CurrentActor,
    login_csrf_is_valid,
    new_session_record,
    require_csrf,
)
from idpp.config import Settings
from idpp.db import DbSession, build_engine, build_session_factory
from idpp.documents import ingest_document
from idpp.extraction import DocumentExtractor, ExtractionRuntimeUnavailable
from idpp.extraction_store import ExtractionPersistenceError, verify_extraction_snapshot
from idpp.invoice_extraction import (
    InvoiceExtractor,
    invoice_extraction_payload,
)
from idpp.invoice_validation import FieldSource, validation_payload
from idpp.models import AuthSession, Document, ProcessingRun, User
from idpp.provider_factory import build_invoice_extractor
from idpp.schemas import (
    InvoiceCorrectionInput,
    InvoiceCorrectionsInput,
    LoginInput,
    UserCreateInput,
    UserUpdateInput,
)
from idpp.security import (
    csrf_token_for_login,
    csrf_token_for_session,
    dummy_password_hash,
    hash_session_token,
    new_session_token,
    verify_password,
)
from idpp.storage import (
    DocumentStorage,
    DocumentTooLarge,
    InvalidDocument,
    LocalFilesystemDocumentStore,
    StorageCollision,
    UnsupportedDocumentType,
)
from idpp.users import (
    LastActiveAdministrator,
    UsernameAlreadyExists,
    UserNotFound,
    create_user,
    normalize_username,
    update_user,
)
from idpp.validation_store import (
    ValidationPersistenceError,
    correct_invoice_field,
    correct_invoice_fields,
    load_validation,
    verify_manifest,
    verify_validation_snapshot,
)
from idpp.web import APP_HTML


def create_app(
    settings: Settings | None = None,
    engine: Engine | None = None,
    document_extractor: DocumentExtractor | None = None,
    invoice_extractor: InvoiceExtractor | None = None,
) -> FastAPI:
    app_settings = settings or Settings()
    app_engine = engine or build_engine(app_settings.database_url)
    app = FastAPI(title="IDPP")
    app.state.settings = app_settings
    app.state.engine = app_engine
    app.state.session_factory = build_session_factory(app_engine)
    app.state.document_storage = LocalFilesystemDocumentStore(app_settings.storage_root)
    app.state.document_extractor = document_extractor or DocumentExtractor()
    app.state.invoice_extractor = invoice_extractor or build_invoice_extractor(app_settings)

    @app.get("/", response_class=HTMLResponse)
    def invoice_review_page() -> HTMLResponse:
        return HTMLResponse(APP_HTML)

    @app.get("/healthz")
    def health() -> dict[str, str]:
        return {"status": "ok"}

    @app.get("/auth/login-csrf")
    def issue_login_csrf(request: Request, response: Response) -> dict[str, str]:
        settings: Settings = request.app.state.settings
        nonce = secrets.token_urlsafe(32)
        response.set_cookie(
            key=settings.login_nonce_cookie_name,
            value=nonce,
            max_age=300,
            path="/",
            secure=True,
            httponly=True,
            samesite="strict",
        )
        return {"csrf_token": csrf_token_for_login(nonce, settings.csrf_secret.get_secret_value())}

    @app.post("/auth/login")
    def login(
        payload: LoginInput,
        request: Request,
        response: Response,
        db: DbSession,
        x_csrf_token: Annotated[str | None, Header(alias="X-CSRF-Token")] = None,
    ) -> dict[str, object]:
        settings: Settings = request.app.state.settings
        if not login_csrf_is_valid(request, x_csrf_token, settings):
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN)

        try:
            _, username_normalized = normalize_username(payload.username)
        except ValueError:
            username_normalized = ""
        user = db.scalar(select(User).where(User.username_normalized == username_normalized))
        valid_password = verify_password(
            user.password_hash if user is not None else dummy_password_hash(),
            payload.password,
        )
        if user is None or not user.is_active or not valid_password:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid username or password.",
            )

        raw_token = new_session_token()
        new_session_record(
            db,
            user,
            hash_session_token(raw_token),
            settings.session_ttl_seconds,
        )
        response.set_cookie(
            key=settings.session_cookie_name,
            value=raw_token,
            max_age=settings.session_ttl_seconds,
            expires=datetime.now(UTC) + timedelta(seconds=settings.session_ttl_seconds),
            path="/",
            secure=True,
            httponly=True,
            samesite=settings.cookie_samesite,
        )
        response.delete_cookie(
            key=settings.login_nonce_cookie_name,
            path="/",
            secure=True,
            httponly=True,
            samesite="strict",
        )
        return {
            "user": _public_user(user),
            "csrf_token": csrf_token_for_session(
                raw_token, settings.csrf_secret.get_secret_value()
            ),
        }

    @app.get("/auth/csrf")
    def get_csrf_token(request: Request, actor: CurrentActor) -> dict[str, str]:
        settings: Settings = request.app.state.settings
        return {
            "csrf_token": csrf_token_for_session(
                actor.session_token, settings.csrf_secret.get_secret_value()
            )
        }

    @app.get("/auth/me")
    def get_current_user(actor: CurrentActor) -> dict[str, object]:
        return _public_user(actor)

    @app.post(
        "/documents",
        status_code=status.HTTP_201_CREATED,
        max_body_size=app_settings.max_upload_bytes + 64 * 1024,
    )
    def upload_document(
        request: Request,
        file: Annotated[UploadFile, File()],
        actor: CurrentActor,
        _csrf: Annotated[None, Depends(require_csrf)],
        db: DbSession,
    ) -> dict[str, object]:
        storage: DocumentStorage = request.app.state.document_storage
        try:
            document, run, invoice_result, validation = ingest_document(
                db,
                storage=storage,
                upload=file,
                actor=actor,
                max_upload_bytes=request.app.state.settings.max_upload_bytes,
                extractor=request.app.state.document_extractor,
                invoice_extractor=request.app.state.invoice_extractor,
            )
        except DocumentTooLarge as error:
            raise HTTPException(
                status_code=status.HTTP_413_CONTENT_TOO_LARGE,
                detail="Document exceeds the configured per-document size limit.",
            ) from error
        except UnsupportedDocumentType as error:
            raise HTTPException(
                status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
                detail=str(error),
            ) from error
        except InvalidDocument as error:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail=str(error),
            ) from error
        except StorageCollision as error:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="A storage identifier collision occurred.",
            ) from error
        except (ExtractionRuntimeUnavailable, ExtractionPersistenceError) as error:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Document processing is temporarily unavailable.",
            ) from error

        return {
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
        }

    @app.post(
        "/processing-runs/{run_id}/corrections",
        status_code=status.HTTP_201_CREATED,
    )
    def correct_invoice_field_endpoint(
        run_id: UUID,
        payload: InvoiceCorrectionInput,
        actor: CurrentActor,
        _csrf: Annotated[None, Depends(require_csrf)],
        db: DbSession,
    ) -> dict[str, object]:
        run = db.get(ProcessingRun, run_id)
        if run is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Processing run not found.",
            )
        try:
            correction = correct_invoice_field(
                db,
                parent_run=run,
                field=payload.field,
                value=payload.value,
                actor=actor,
                source=FieldSource(payload.source),
            )
        except LookupError as error:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Validation results were not found for this run.",
            ) from error
        except ValueError as error:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail=str(error),
            ) from error
        except ValidationPersistenceError as error:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Validation results could not be stored.",
            ) from error

        validation = load_validation(db, correction.id)
        return {
            "processing_run_id": str(correction.id),
            "parent_run_id": (str(correction.parent_run_id) if correction.parent_run_id else None),
            "document_id": str(correction.document_id),
            "run_number": correction.run_number,
            "status": correction.status.value,
            "validation": validation_payload(validation),
            "validation_sha256": correction.validation_sha256,
            "manifest_sha256": correction.manifest_sha256,
        }

    @app.post(
        "/processing-runs/{run_id}/corrections/batch",
        status_code=status.HTTP_201_CREATED,
    )
    def correct_invoice_fields_endpoint(
        run_id: UUID,
        payload: InvoiceCorrectionsInput,
        actor: CurrentActor,
        _csrf: Annotated[None, Depends(require_csrf)],
        db: DbSession,
    ) -> dict[str, object]:
        run = db.get(ProcessingRun, run_id)
        if run is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Processing run not found.",
            )
        try:
            correction = correct_invoice_fields(
                db,
                parent_run=run,
                corrections=tuple(
                    (item.field, item.value, FieldSource(item.source))
                    for item in payload.corrections
                ),
                actor=actor,
            )
        except LookupError as error:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Validation results were not found for this run.",
            ) from error
        except ValueError as error:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail=str(error),
            ) from error
        except ValidationPersistenceError as error:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Validation results could not be stored.",
            ) from error

        validation = load_validation(db, correction.id)
        return {
            "processing_run_id": str(correction.id),
            "parent_run_id": str(correction.parent_run_id) if correction.parent_run_id else None,
            "document_id": str(correction.document_id),
            "run_number": correction.run_number,
            "status": correction.status.value,
            "validation": validation_payload(validation),
            "validation_sha256": correction.validation_sha256,
            "manifest_sha256": correction.manifest_sha256,
        }

    @app.get("/processing-runs/{run_id}")
    def get_processing_run(
        run_id: UUID,
        actor: CurrentActor,
        db: DbSession,
    ) -> dict[str, object]:
        run = db.get(ProcessingRun, run_id)
        if run is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Processing run not found.",
            )
        document = db.get(Document, run.document_id)
        try:
            validation = load_validation(db, run.id)
        except LookupError as error:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Validation results were not found for this run.",
            ) from error
        return {
            "processing_run_id": str(run.id),
            "document_id": str(run.document_id),
            "parent_run_id": str(run.parent_run_id) if run.parent_run_id else None,
            "run_number": run.run_number,
            "kind": run.kind.value,
            "status": run.status.value,
            "original_filename": document.original_filename if document else None,
            "validation": validation_payload(validation),
            "validation_sha256": run.validation_sha256,
            "manifest_sha256": run.manifest_sha256,
        }

    @app.get("/processing-runs/{run_id}/verification")
    def verify_processing_run(
        run_id: UUID,
        actor: CurrentActor,
        db: DbSession,
    ) -> dict[str, object]:
        run = db.get(ProcessingRun, run_id)
        if run is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Processing run not found.",
            )
        return {
            "processing_run_id": str(run.id),
            "extraction_sha256": run.extraction_sha256,
            "validation_sha256": run.validation_sha256,
            "manifest_sha256": run.manifest_sha256,
            "extraction_verified": (
                verify_extraction_snapshot(db, run.id)
                if run.extraction_sha256 is not None
                else None
            ),
            "validation_verified": verify_validation_snapshot(db, run.id),
            "manifest_verified": verify_manifest(db, run.id),
        }

    @app.post("/auth/logout", status_code=status.HTTP_204_NO_CONTENT)
    def logout(
        request: Request,
        response: Response,
        actor: CurrentActor,
        _csrf: Annotated[None, Depends(require_csrf)],
        db: DbSession,
    ) -> Response:
        auth_session = db.get(AuthSession, actor.session_id)
        if auth_session is not None and auth_session.revoked_at is None:
            auth_session.revoked_at = datetime.now(UTC)

        settings: Settings = request.app.state.settings
        response.delete_cookie(
            key=settings.session_cookie_name,
            path="/",
            secure=True,
            httponly=True,
            samesite=settings.cookie_samesite,
        )
        response.status_code = status.HTTP_204_NO_CONTENT
        return response

    @app.get("/admin/users")
    def list_users(
        actor: AdminActor,
        db: DbSession,
    ) -> list[dict[str, object]]:
        users = db.scalars(select(User).order_by(User.username_normalized)).all()
        return [_public_user(user) for user in users]

    @app.post("/admin/users", status_code=status.HTTP_201_CREATED)
    def create_account(
        payload: UserCreateInput,
        actor: AdminActor,
        _csrf: Annotated[None, Depends(require_csrf)],
        db: DbSession,
    ) -> dict[str, object]:
        try:
            user = create_user(db, data=payload, actor=actor)
        except UsernameAlreadyExists as error:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Username already exists.",
            ) from error
        except ValueError as error:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail=str(error),
            ) from error
        return _public_user(user)

    @app.patch("/admin/users/{user_id}")
    def modify_account(
        user_id: UUID,
        payload: UserUpdateInput,
        actor: AdminActor,
        _csrf: Annotated[None, Depends(require_csrf)],
        db: DbSession,
    ) -> dict[str, object]:
        try:
            user = update_user(db, user_id=user_id, data=payload, actor=actor)
        except UserNotFound as error:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="User not found.",
            ) from error
        except UsernameAlreadyExists as error:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Username already exists.",
            ) from error
        except LastActiveAdministrator as error:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="The last active administrator cannot be disabled or demoted.",
            ) from error
        except ValueError as error:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail=str(error),
            ) from error
        return _public_user(user)

    return app


def _public_user(user: User | AuthenticatedActor) -> dict[str, object]:
    return {
        "id": str(user.id if isinstance(user, User) else user.user_id),
        "username": user.username,
        "role": user.role.value,
        "is_active": user.is_active if isinstance(user, User) else True,
    }
