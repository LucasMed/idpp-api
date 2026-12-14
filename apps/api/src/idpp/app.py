from __future__ import annotations

import secrets
from datetime import UTC, datetime, timedelta
from typing import Annotated, BinaryIO
from uuid import NAMESPACE_URL, UUID, uuid5

from fastapi import (
    Depends,
    FastAPI,
    File,
    Header,
    HTTPException,
    Query,
    Request,
    Response,
    UploadFile,
    status,
)
from fastapi.responses import StreamingResponse
from sqlalchemy import select, update
from sqlalchemy.engine import Engine
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker

from idpp.audit import append_audit_event
from idpp.auth import (
    AuthenticatedActor,
    CurrentActor,
    login_csrf_is_valid,
    new_session_record,
    permissions_for_actor,
    permissions_for_role,
    require_csrf,
    require_permission,
)
from idpp.backoffice import document_corrections, document_run_history, list_processed_documents
from idpp.config import Settings
from idpp.db import DbSession, build_engine, build_session_factory
from idpp.documents import ingest_document
from idpp.domain.enums import (
    IntakeChannel,
    ProcessingRunStatus,
    ReviewCaseStatus,
    UserRole,
    role_code,
)
from idpp.extraction import DocumentExtractor, ExtractionRuntimeUnavailable
from idpp.extraction_store import ExtractionPersistenceError, verify_extraction_snapshot
from idpp.intake import (
    describe_intake_failure,
    mark_attempt_accepted,
    mark_attempt_failed,
    open_intake_attempt,
    record_run_outcome,
    sync_review_case,
)
from idpp.invoice_extraction import (
    InvoiceExtractor,
    invoice_extraction_payload,
)
from idpp.invoice_validation import FieldSource, validation_payload
from idpp.models import (
    AuditEvent,
    AuthSession,
    Document,
    IntakeAttempt,
    Permission,
    ProcessingIssue,
    ProcessingRun,
    ReviewCase,
    Role,
    User,
)
from idpp.permissions import PERMISSION_CATALOG, PermissionCode
from idpp.provider_factory import build_invoice_extractor
from idpp.schemas import (
    AdminUserCreateInput,
    InvoiceCorrectionInput,
    InvoiceCorrectionsInput,
    LoginInput,
    PasswordChangeInput,
    PasswordResetInput,
    ReviewCaseReopenInput,
    ReviewCaseResolveInput,
    RoleCreateInput,
    RoleUpdateInput,
    UserCreateInput,
    UserUpdateInput,
)
from idpp.security import (
    csrf_token_for_login,
    csrf_token_for_session,
    dummy_password_hash,
    hash_password,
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
    InactiveRole,
    LastActiveAdministrator,
    RoleAssignmentForbidden,
    RoleNotFound,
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
    latest_processing_run,
    load_validation,
    verify_manifest,
    verify_validation_snapshot,
)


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
            secure=request.url.scheme == "https",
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
            secure=request.url.scheme == "https",
            httponly=True,
            samesite=settings.cookie_samesite,
        )
        response.delete_cookie(
            key=settings.login_nonce_cookie_name,
            path="/",
            secure=request.url.scheme == "https",
            httponly=True,
            samesite="strict",
        )
        return {
            "user": _authenticated_user(user, permissions_for_role(db, user.role)),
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
    def get_current_user(actor: CurrentActor, db: DbSession) -> dict[str, object]:
        user = db.get(User, actor.user_id)
        return _authenticated_user(
            user if user is not None else actor,
            permissions_for_actor(db, actor),
        )

    @app.post(
        "/documents",
        status_code=status.HTTP_201_CREATED,
        max_body_size=app_settings.max_upload_bytes + 64 * 1024,
    )
    def upload_document(
        request: Request,
        file: Annotated[UploadFile, File()],
        actor: Annotated[
            AuthenticatedActor,
            Depends(require_permission(PermissionCode.DOCUMENTS_UPLOAD)),
        ],
        _csrf: Annotated[None, Depends(require_csrf)],
        db: DbSession,
        channel: Annotated[IntakeChannel, Query()] = IntakeChannel.WEB,
    ) -> dict[str, object]:
        storage: DocumentStorage = request.app.state.document_storage
        session_factory: sessionmaker[Session] = request.app.state.session_factory
        attempt_id = open_intake_attempt(
            session_factory,
            submitted_by_user_id=actor.user_id,
            channel=channel,
            original_filename=file.filename,
        )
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
        except Exception as error:
            mark_attempt_failed(session_factory, attempt_id, describe_intake_failure(error))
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

        record_run_outcome(db, run, invoice_result, validation)
        mark_attempt_accepted(db, attempt_id, document.id)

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
            "intake_attempt_id": str(attempt_id),
        }

    @app.post(
        "/processing-runs/{run_id}/corrections",
        status_code=status.HTTP_201_CREATED,
    )
    def correct_invoice_field_endpoint(
        run_id: UUID,
        payload: InvoiceCorrectionInput,
        actor: Annotated[
            AuthenticatedActor,
            Depends(require_permission(PermissionCode.DOCUMENTS_CORRECT)),
        ],
        _csrf: Annotated[None, Depends(require_csrf)],
        db: DbSession,
    ) -> dict[str, object]:
        requested_run = db.get(ProcessingRun, run_id)
        if requested_run is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Processing run not found.",
            )
        run = latest_processing_run(db, requested_run.document_id)
        if payload.expected_run_id is not None and payload.expected_run_id != run.id:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="The document changed since it was loaded. Reload and try again.",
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

        sync_review_case(
            db,
            document_id=correction.document_id,
            run=correction,
            needs_review=correction.status is ProcessingRunStatus.NEEDS_REVIEW,
        )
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
        actor: Annotated[
            AuthenticatedActor,
            Depends(require_permission(PermissionCode.DOCUMENTS_CORRECT)),
        ],
        _csrf: Annotated[None, Depends(require_csrf)],
        db: DbSession,
    ) -> dict[str, object]:
        requested_run = db.get(ProcessingRun, run_id)
        if requested_run is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Processing run not found.",
            )
        run = latest_processing_run(db, requested_run.document_id)
        if payload.expected_run_id is not None and payload.expected_run_id != run.id:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="The document changed since it was loaded. Reload and try again.",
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

        sync_review_case(
            db,
            document_id=correction.document_id,
            run=correction,
            needs_review=correction.status is ProcessingRunStatus.NEEDS_REVIEW,
        )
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
        actor: Annotated[
            AuthenticatedActor,
            Depends(require_permission(PermissionCode.PROCESSING_RUNS_READ)),
        ],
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
        actor: Annotated[
            AuthenticatedActor,
            Depends(require_permission(PermissionCode.PROCESSING_RUNS_VERIFY)),
        ],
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

    @app.post("/auth/change-password")
    def change_password(
        payload: PasswordChangeInput,
        request: Request,
        response: Response,
        actor: CurrentActor,
        _csrf: Annotated[None, Depends(require_csrf)],
        db: DbSession,
    ) -> Response:
        user = db.get(User, actor.user_id)
        if user is None or not verify_password(user.password_hash, payload.current_password):
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="The current password is incorrect.",
            )
        try:
            user.password_hash = hash_password(payload.new_password)
        except ValueError as error:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail=str(error),
            ) from error
        user.must_change_password = False
        now = datetime.now(UTC)
        db.execute(
            update(AuthSession)
            .where(
                AuthSession.user_id == user.id,
                AuthSession.revoked_at.is_(None),
            )
            .values(revoked_at=now)
        )
        append_audit_event(
            db,
            actor=actor,
            event_type="user_password_changed",
            target_type="user",
            target_id=user.id,
            details={"must_change_password": False},
        )
        db.flush()
        settings: Settings = request.app.state.settings
        response.delete_cookie(
            key=settings.session_cookie_name,
            path="/",
            secure=request.url.scheme == "https",
            httponly=True,
            samesite=settings.cookie_samesite,
        )
        response.status_code = status.HTTP_204_NO_CONTENT
        return response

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
            secure=request.url.scheme == "https",
            httponly=True,
            samesite=settings.cookie_samesite,
        )
        response.status_code = status.HTTP_204_NO_CONTENT
        return response

    @app.get("/admin/audit-events")
    def list_audit_events(
        actor: Annotated[
            AuthenticatedActor,
            Depends(require_permission(PermissionCode.AUDIT_READ)),
        ],
        db: DbSession,
        actor_user_id: Annotated[str | None, Query()] = None,
        target_type: Annotated[str | None, Query()] = None,
        target_id: Annotated[str | None, Query()] = None,
        action: Annotated[str | None, Query()] = None,
        from_: Annotated[str | None, Query(alias="from")] = None,
        to: Annotated[str | None, Query(alias="to")] = None,
        limit: Annotated[int, Query(ge=1, le=100)] = 50,
        offset: Annotated[int, Query(ge=0)] = 0,
    ) -> list[dict[str, object]]:
        actor_user_id = actor_user_id.strip() if actor_user_id else None
        target_type = target_type.strip() if target_type else None
        target_id = target_id.strip() if target_id else None
        action = action.strip() if action else None
        from_value = from_.strip() if from_ else None
        to_value = to.strip() if to else None

        try:
            parsed_actor_user_id = UUID(actor_user_id) if actor_user_id else None
            parsed_target_id = UUID(target_id) if target_id else None
        except ValueError as error:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail="actor_user_id and target_id must be valid UUIDs.",
            ) from error

        def parse_datetime(value: str, field: str) -> datetime:
            try:
                parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
            except ValueError as error:
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                    detail=f"{field} must be a valid ISO-8601 date.",
                ) from error
            if parsed.tzinfo is None:
                return parsed.replace(tzinfo=UTC)
            return parsed.astimezone(UTC)

        parsed_from = parse_datetime(from_value, "from") if from_value else None
        parsed_to = parse_datetime(to_value, "to") if to_value else None
        if parsed_from is not None and parsed_to is not None and parsed_from > parsed_to:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail="The from date must be earlier than or equal to the to date.",
            )

        statement = select(AuditEvent)
        if parsed_actor_user_id is not None:
            statement = statement.where(AuditEvent.actor_user_id == parsed_actor_user_id)
        if target_type is not None:
            statement = statement.where(AuditEvent.target_type == target_type)
        if parsed_target_id is not None:
            statement = statement.where(AuditEvent.target_id == parsed_target_id)
        if action is not None:
            statement = statement.where(AuditEvent.event_type == action)
        if parsed_from is not None:
            statement = statement.where(AuditEvent.occurred_at >= parsed_from)
        if parsed_to is not None:
            statement = statement.where(AuditEvent.occurred_at <= parsed_to)

        events = db.scalars(
            statement.order_by(AuditEvent.occurred_at.desc(), AuditEvent.id.desc())
            .limit(limit)
            .offset(offset)
        ).all()
        actor_ids = {event.actor_user_id for event in events if event.actor_user_id is not None}
        users = db.scalars(select(User).where(User.id.in_(actor_ids))).all() if actor_ids else []
        usernames = {user.id: user.username for user in users}
        return [_audit_event_payload(event, usernames) for event in events]

    @app.get("/admin/permissions")
    def list_permissions(
        _actor: Annotated[
            AuthenticatedActor,
            Depends(require_permission(PermissionCode.ROLES_MANAGE)),
        ],
    ) -> list[dict[str, str]]:
        return [
            {
                "code": permission.code.value,
                "name": permission.name,
                "description": permission.description,
            }
            for permission in PERMISSION_CATALOG
        ]

    @app.get("/admin/roles")
    def list_roles(
        _actor: Annotated[
            AuthenticatedActor,
            Depends(require_permission(PermissionCode.ROLES_MANAGE)),
        ],
        db: DbSession,
    ) -> list[dict[str, object]]:
        roles = db.scalars(select(Role).order_by(Role.code)).all()
        return [_role_payload(role) for role in roles]

    @app.post("/admin/roles", status_code=status.HTTP_201_CREATED)
    def create_role(
        payload: RoleCreateInput,
        actor: Annotated[
            AuthenticatedActor,
            Depends(require_permission(PermissionCode.ROLES_MANAGE)),
        ],
        _csrf: Annotated[None, Depends(require_csrf)],
        db: DbSession,
    ) -> dict[str, object]:
        existing_role = db.scalar(
            select(Role).where((Role.code == payload.code) | (Role.name == payload.name))
        )
        if existing_role is not None:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="A role with this code or name already exists.",
            )

        permissions = list(
            db.scalars(
                select(Permission).where(Permission.code.in_(payload.permission_codes))
            ).all()
        )
        if {permission.code for permission in permissions} != set(payload.permission_codes):
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail="One or more permission codes are not in the application catalog.",
            )

        role = Role(
            code=payload.code,
            name=payload.name,
            description=payload.description,
            is_system=False,
            is_active=True,
            permissions=permissions,
        )
        db.add(role)
        try:
            db.flush()
        except IntegrityError as error:
            if _is_role_conflict(error):
                db.rollback()
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail="A role with this code or name already exists.",
                ) from error
            raise

        append_audit_event(
            db,
            actor=actor,
            event_type="role_created",
            target_type="role",
            target_id=_role_audit_target_id(role.code),
            details={
                "code": role.code,
                "name": role.name,
                "permission_codes": sorted(permission.code for permission in role.permissions),
            },
        )
        db.flush()
        return _role_payload(role)

    @app.patch("/admin/roles/{code}")
    def update_role(
        code: str,
        payload: RoleUpdateInput,
        actor: Annotated[
            AuthenticatedActor,
            Depends(require_permission(PermissionCode.ROLES_MANAGE)),
        ],
        _csrf: Annotated[None, Depends(require_csrf)],
        db: DbSession,
    ) -> dict[str, object]:
        role = db.scalar(select(Role).where(Role.code == code).with_for_update())
        if role is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Role not found.",
            )

        changes: dict[str, object] = {}
        if payload.name is not None and payload.name != role.name:
            conflicting_role = db.scalar(
                select(Role.code).where(Role.name == payload.name, Role.code != role.code)
            )
            if conflicting_role is not None:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail="A role with this name already exists.",
                )
            changes["name"] = {"from": role.name, "to": payload.name}
            role.name = payload.name

        if "description" in payload.model_fields_set and payload.description != role.description:
            changes["description"] = {
                "from": role.description,
                "to": payload.description,
            }
            role.description = payload.description

        if payload.permission_codes is not None:
            requested_codes = set(payload.permission_codes)
            if role.code == UserRole.ADMIN.value:
                if PermissionCode.ROLES_MANAGE.value not in requested_codes:
                    raise HTTPException(
                        status_code=status.HTTP_409_CONFLICT,
                        detail="The built-in admin role must retain roles:manage.",
                    )
            elif PermissionCode.ROLES_MANAGE.value in requested_codes:
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                    detail="Only the built-in admin role may have roles:manage.",
                )

            permissions = list(
                db.scalars(
                    select(Permission).where(Permission.code.in_(payload.permission_codes))
                ).all()
            )
            if {permission.code for permission in permissions} != requested_codes:
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                    detail="One or more permission codes are not in the application catalog.",
                )

            current_codes = sorted(permission.code for permission in role.permissions)
            next_codes = sorted(requested_codes)
            if current_codes != next_codes:
                changes["permission_codes"] = {
                    "from": current_codes,
                    "to": next_codes,
                }
                role.permissions = permissions

        if payload.is_active is not None and payload.is_active != role.is_active:
            if role.code == UserRole.ADMIN.value and not payload.is_active:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail="The built-in admin role cannot be deactivated.",
                )
            if not payload.is_active:
                assigned_user_id = db.scalar(
                    select(User.id).where(User.role == role.code, User.is_active.is_(True)).limit(1)
                )
                if assigned_user_id is not None:
                    raise HTTPException(
                        status_code=status.HTTP_409_CONFLICT,
                        detail="Reassign active users before deactivating this role.",
                    )
            changes["is_active"] = {
                "from": role.is_active,
                "to": payload.is_active,
            }
            role.is_active = payload.is_active

        if not changes:
            return _role_payload(role)

        event_type = "role_updated"
        if "is_active" in changes:
            event_type = "role_activated" if role.is_active else "role_deactivated"

        try:
            db.flush()
        except IntegrityError as error:
            if _is_role_conflict(error):
                db.rollback()
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail="A role with this code or name already exists.",
                ) from error
            raise

        append_audit_event(
            db,
            actor=actor,
            event_type=event_type,
            target_type="role",
            target_id=_role_audit_target_id(role.code),
            details={"code": role.code, "changes": changes},
        )
        db.flush()
        return _role_payload(role)

    @app.get("/admin/users")
    def list_users(
        actor: Annotated[
            AuthenticatedActor,
            Depends(require_permission(PermissionCode.USERS_READ)),
        ],
        db: DbSession,
    ) -> list[dict[str, object]]:
        users = db.scalars(select(User).order_by(User.username_normalized)).all()
        return [_public_user(user) for user in users]

    @app.post("/admin/users", status_code=status.HTTP_201_CREATED)
    def create_account(
        payload: AdminUserCreateInput,
        actor: Annotated[
            AuthenticatedActor,
            Depends(require_permission(PermissionCode.USERS_MANAGE)),
        ],
        _csrf: Annotated[None, Depends(require_csrf)],
        db: DbSession,
    ) -> dict[str, object]:
        temporary_password = None
        if payload.role == UserRole.ADMIN:
            if payload.password is None:
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                    detail="Administrator accounts require a password.",
                )
            password = payload.password
        else:
            temporary_password = payload.password or secrets.token_urlsafe(18)
            password = temporary_password

        try:
            user = create_user(
                db,
                data=UserCreateInput(
                    username=payload.username,
                    password=password,
                    role=payload.role,
                ),
                actor=actor,
            )
        except RoleNotFound as error:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail="Role not found.",
            ) from error
        except InactiveRole as error:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail="Role is inactive.",
            ) from error
        except RoleAssignmentForbidden as error:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Cannot assign a role that grants permissions you do not hold.",
            ) from error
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
        response = _public_user(user)
        if temporary_password is not None:
            response["temporary_password"] = temporary_password
        return response

    @app.patch("/admin/users/{user_id}")
    def modify_account(
        user_id: UUID,
        payload: UserUpdateInput,
        actor: Annotated[
            AuthenticatedActor,
            Depends(require_permission(PermissionCode.USERS_MANAGE)),
        ],
        _csrf: Annotated[None, Depends(require_csrf)],
        db: DbSession,
    ) -> dict[str, object]:
        try:
            user = update_user(db, user_id=user_id, data=payload, actor=actor)
        except RoleNotFound as error:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail="Role not found.",
            ) from error
        except InactiveRole as error:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail="Role is inactive.",
            ) from error
        except UserNotFound as error:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="User not found.",
            ) from error
        except RoleAssignmentForbidden as error:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Cannot assign a role that grants permissions you do not hold.",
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

    @app.post("/admin/users/{user_id}/revoke-sessions")
    def revoke_user_sessions(
        user_id: UUID,
        actor: Annotated[
            AuthenticatedActor,
            Depends(require_permission(PermissionCode.USERS_MANAGE)),
        ],
        _csrf: Annotated[None, Depends(require_csrf)],
        db: DbSession,
    ) -> dict[str, object]:
        user = db.get(User, user_id)
        if user is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="User not found.",
            )
        now = datetime.now(UTC)
        db.execute(
            update(AuthSession)
            .where(
                AuthSession.user_id == user.id,
                AuthSession.revoked_at.is_(None),
            )
            .values(revoked_at=now)
        )
        append_audit_event(
            db,
            actor=actor,
            event_type="user_sessions_revoked",
            target_type="user",
            target_id=user.id,
            details={"revoked_at": now.isoformat()},
        )
        db.flush()
        return _public_user(user)

    @app.post("/admin/users/{user_id}/reset-password")
    def reset_user_password(
        user_id: UUID,
        payload: PasswordResetInput,
        actor: Annotated[
            AuthenticatedActor,
            Depends(require_permission(PermissionCode.USERS_MANAGE)),
        ],
        _csrf: Annotated[None, Depends(require_csrf)],
        db: DbSession,
    ) -> dict[str, object]:
        user = db.get(User, user_id)
        if user is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="User not found.",
            )
        try:
            user.password_hash = hash_password(payload.temporary_password)
        except ValueError as error:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail=str(error),
            ) from error
        user.must_change_password = True
        now = datetime.now(UTC)
        db.execute(
            update(AuthSession)
            .where(
                AuthSession.user_id == user.id,
                AuthSession.revoked_at.is_(None),
            )
            .values(revoked_at=now)
        )
        append_audit_event(
            db,
            actor=actor,
            event_type="user_password_reset",
            target_type="user",
            target_id=user.id,
            details={"must_change_password": True},
        )
        db.flush()
        return _public_user(user)

    @app.get("/documents")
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

    @app.get("/documents/{document_id}/content")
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

    @app.get("/intake-attempts")
    def list_intake_attempts(
        actor: CurrentActor,
        db: DbSession,
        status_filter: Annotated[str | None, Query(alias="status")] = None,
        limit: Annotated[int, Query(ge=1, le=100)] = 50,
    ) -> list[dict[str, object]]:
        actor_permissions = permissions_for_actor(db, actor)
        can_read_all = PermissionCode.INTAKE_ATTEMPTS_READ_ALL.value in actor_permissions
        can_read_own = PermissionCode.INTAKE_ATTEMPTS_READ_OWN.value in actor_permissions
        if not can_read_all and not can_read_own:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN)

        statement = select(IntakeAttempt)
        if not can_read_all:
            statement = statement.where(IntakeAttempt.submitted_by_user_id == actor.user_id)
        if status_filter is not None:
            statement = statement.where(IntakeAttempt.status == status_filter)
        attempts = db.scalars(
            statement.order_by(IntakeAttempt.created_at.desc()).limit(limit)
        ).all()
        return [_intake_attempt_payload(attempt) for attempt in attempts]

    @app.get("/intake-attempts/{attempt_id}")
    def get_intake_attempt(
        attempt_id: UUID,
        actor: CurrentActor,
        db: DbSession,
    ) -> dict[str, object]:
        actor_permissions = permissions_for_actor(db, actor)
        can_read_all = PermissionCode.INTAKE_ATTEMPTS_READ_ALL.value in actor_permissions
        can_read_own = PermissionCode.INTAKE_ATTEMPTS_READ_OWN.value in actor_permissions
        if not can_read_all and not can_read_own:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN)

        attempt = db.get(IntakeAttempt, attempt_id)
        if attempt is None or (not can_read_all and attempt.submitted_by_user_id != actor.user_id):
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Intake attempt not found.",
            )
        return _intake_attempt_payload(attempt)

    @app.get("/processing-runs/{run_id}/issues")
    def list_processing_issues(
        run_id: UUID,
        actor: Annotated[
            AuthenticatedActor,
            Depends(require_permission(PermissionCode.PROCESSING_ISSUES_READ)),
        ],
        db: DbSession,
    ) -> list[dict[str, object]]:
        if db.get(ProcessingRun, run_id) is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Processing run not found.",
            )
        issues = db.scalars(
            select(ProcessingIssue)
            .where(ProcessingIssue.processing_run_id == run_id)
            .order_by(ProcessingIssue.created_at)
        ).all()
        return [_processing_issue_payload(issue) for issue in issues]

    @app.get("/review-cases")
    def list_review_cases(
        actor: Annotated[
            AuthenticatedActor,
            Depends(require_permission(PermissionCode.REVIEW_CASES_READ)),
        ],
        db: DbSession,
        status_filter: Annotated[str | None, Query(alias="status")] = None,
        assigned_to_me: Annotated[bool, Query()] = False,
        limit: Annotated[int, Query(ge=1, le=100)] = 50,
    ) -> list[dict[str, object]]:
        statement = select(ReviewCase)
        if status_filter is not None:
            statement = statement.where(ReviewCase.status == status_filter)
        if assigned_to_me:
            statement = statement.where(ReviewCase.assigned_reviewer_user_id == actor.user_id)
        cases = db.scalars(statement.order_by(ReviewCase.created_at.desc()).limit(limit)).all()
        return [_review_case_payload(case) for case in cases]

    @app.get("/review-cases/{case_id}")
    def get_review_case(
        case_id: UUID,
        actor: Annotated[
            AuthenticatedActor,
            Depends(require_permission(PermissionCode.REVIEW_CASES_READ)),
        ],
        db: DbSession,
    ) -> dict[str, object]:
        case = db.get(ReviewCase, case_id)
        if case is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Review case not found.",
            )
        document = db.get(Document, case.document_id)
        run = db.get(ProcessingRun, case.current_run_id)
        issues = db.scalars(
            select(ProcessingIssue)
            .where(ProcessingIssue.processing_run_id == case.current_run_id)
            .order_by(ProcessingIssue.created_at)
        ).all()
        submitter = db.get(User, document.uploaded_by_user_id) if document else None
        validation = None
        if run is not None:
            try:
                validation = validation_payload(load_validation(db, run.id))
            except LookupError:
                validation = None
        payload = _review_case_payload(case)
        payload["document"] = (
            {
                "document_id": str(document.id),
                "original_filename": document.original_filename,
                "mime_type": document.mime_type,
                "byte_size": document.byte_size,
                "sha256": document.sha256,
                "created_at": document.created_at.isoformat(),
                "submitted_by_username": submitter.username if submitter else None,
            }
            if document
            else None
        )
        payload["current_run"] = (
            {
                "processing_run_id": str(run.id),
                "run_number": run.run_number,
                "kind": run.kind.value,
                "status": run.status.value,
                "created_at": run.created_at.isoformat(),
                "validation": validation,
            }
            if run
            else None
        )
        payload["run_history"] = document_run_history(db, case.document_id)
        payload["corrections"] = document_corrections(db, case.document_id)
        payload["issues"] = [_processing_issue_payload(issue) for issue in issues]
        return payload

    @app.post("/review-cases/{case_id}/assign", status_code=status.HTTP_200_OK)
    def assign_review_case(
        case_id: UUID,
        actor: Annotated[
            AuthenticatedActor,
            Depends(require_permission(PermissionCode.REVIEW_CASES_ASSIGN)),
        ],
        _csrf: Annotated[None, Depends(require_csrf)],
        db: DbSession,
    ) -> dict[str, object]:
        case = db.get(ReviewCase, case_id)
        if case is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Review case not found.",
            )
        if case.status is ReviewCaseStatus.RESOLVED or case.status is ReviewCaseStatus.CANCELLED:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="A closed review case cannot be assigned.",
            )
        case.assigned_reviewer_user_id = actor.user_id
        if case.status is ReviewCaseStatus.OPEN:
            case.status = ReviewCaseStatus.IN_REVIEW
        append_audit_event(
            db,
            actor=actor,
            event_type="review_case_assigned",
            target_type="review_case",
            target_id=case.id,
            details={
                "document_id": str(case.document_id),
                "assigned_reviewer_user_id": str(actor.user_id),
            },
        )
        db.flush()
        return _review_case_payload(case)

    @app.post("/review-cases/{case_id}/resolve", status_code=status.HTTP_200_OK)
    def resolve_review_case(
        case_id: UUID,
        payload: ReviewCaseResolveInput,
        actor: Annotated[
            AuthenticatedActor,
            Depends(require_permission(PermissionCode.REVIEW_CASES_RESOLVE)),
        ],
        _csrf: Annotated[None, Depends(require_csrf)],
        db: DbSession,
    ) -> dict[str, object]:
        case = db.get(ReviewCase, case_id)
        if case is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Review case not found.",
            )
        if (
            payload.expected_run_id != case.current_run_id
            or payload.expected_updated_at != case.updated_at
        ):
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="The review case changed since it was loaded. Reload and try again.",
            )
        if case.status not in {ReviewCaseStatus.OPEN, ReviewCaseStatus.IN_REVIEW}:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Only open or in-review cases can be resolved.",
            )

        case.status = ReviewCaseStatus.RESOLVED
        case.resolution_code = payload.resolution_code
        case.resolution_note = payload.note.strip() if payload.note else None
        case.reopen_reason = None
        case.reopen_note = None
        case.resolved_at = datetime.now(UTC)
        append_audit_event(
            db,
            actor=actor,
            event_type="review_case_resolved",
            target_type="review_case",
            target_id=case.id,
            details={
                "document_id": str(case.document_id),
                "current_run_id": str(case.current_run_id),
                "resolution_code": case.resolution_code,
                "note": case.resolution_note,
            },
        )
        db.flush()
        return _review_case_payload(case)

    @app.post("/review-cases/{case_id}/reopen", status_code=status.HTTP_200_OK)
    def reopen_review_case(
        case_id: UUID,
        payload: ReviewCaseReopenInput,
        actor: Annotated[
            AuthenticatedActor,
            Depends(require_permission(PermissionCode.REVIEW_CASES_REOPEN)),
        ],
        _csrf: Annotated[None, Depends(require_csrf)],
        db: DbSession,
    ) -> dict[str, object]:
        case = db.get(ReviewCase, case_id)
        if case is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Review case not found.",
            )
        if (
            payload.expected_run_id != case.current_run_id
            or payload.expected_updated_at != case.updated_at
        ):
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="The review case changed since it was loaded. Reload and try again.",
            )
        if case.status is not ReviewCaseStatus.RESOLVED:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Only resolved cases can be reopened.",
            )

        case.status = ReviewCaseStatus.OPEN
        case.resolution_code = None
        case.resolution_note = None
        case.resolved_at = None
        case.reopen_reason = payload.reason
        case.reopen_note = payload.note.strip() if payload.note else None
        append_audit_event(
            db,
            actor=actor,
            event_type="review_case_reopened",
            target_type="review_case",
            target_id=case.id,
            details={
                "document_id": str(case.document_id),
                "current_run_id": str(case.current_run_id),
                "reason": case.reopen_reason,
                "note": case.reopen_note,
            },
        )
        db.flush()
        return _review_case_payload(case)

    @app.post("/review-cases/{case_id}/cancel", status_code=status.HTTP_200_OK)
    def cancel_review_case(
        case_id: UUID,
        actor: Annotated[
            AuthenticatedActor,
            Depends(require_permission(PermissionCode.REVIEW_CASES_CANCEL)),
        ],
        _csrf: Annotated[None, Depends(require_csrf)],
        db: DbSession,
    ) -> dict[str, object]:
        case = db.get(ReviewCase, case_id)
        if case is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Review case not found.",
            )
        if case.status is ReviewCaseStatus.RESOLVED or case.status is ReviewCaseStatus.CANCELLED:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="The review case is already closed.",
            )
        case.status = ReviewCaseStatus.CANCELLED
        case.resolution_code = "cancelled_by_reviewer"
        case.resolution_note = None
        case.reopen_reason = None
        case.reopen_note = None
        append_audit_event(
            db,
            actor=actor,
            event_type="review_case_cancelled",
            target_type="review_case",
            target_id=case.id,
            details={"document_id": str(case.document_id)},
        )
        db.flush()
        return _review_case_payload(case)

    return app


def _intake_attempt_payload(attempt: IntakeAttempt) -> dict[str, object]:
    return {
        "id": str(attempt.id),
        "submitted_by_user_id": str(attempt.submitted_by_user_id),
        "document_id": str(attempt.document_id) if attempt.document_id else None,
        "channel": attempt.channel.value,
        "status": attempt.status.value,
        "failed_stage": attempt.failed_stage.value if attempt.failed_stage else None,
        "error_code": attempt.error_code,
        "display_message": attempt.display_message,
        "retryable": attempt.retryable,
        "original_filename": attempt.original_filename,
        "created_at": attempt.created_at.isoformat(),
        "completed_at": attempt.completed_at.isoformat() if attempt.completed_at else None,
    }


def _safe_audit_details(details: dict[str, object]) -> dict[str, object]:
    sensitive_names = ("password", "session", "token", "secret", "credential")

    def _safe_value(value: object) -> object:
        if isinstance(value, dict):
            return _safe_audit_details(value)
        if isinstance(value, list):
            return [_safe_value(item) for item in value]
        return value

    return {
        key: _safe_value(value)
        for key, value in details.items()
        if not any(name in key.casefold() for name in sensitive_names)
    }


def _is_role_conflict(error: IntegrityError) -> bool:
    diagnostic = getattr(error.orig, "diag", None)
    return getattr(diagnostic, "constraint_name", None) in {
        "roles_pkey",
        "uq_roles_name",
    }


def _role_payload(role: Role) -> dict[str, object]:
    return {
        "code": role.code,
        "name": role.name,
        "description": role.description,
        "is_system": role.is_system,
        "is_active": role.is_active,
        "permission_codes": sorted(permission.code for permission in role.permissions),
    }


def _role_audit_target_id(code: str) -> UUID:
    return uuid5(NAMESPACE_URL, f"idpp:role:{code}")


def _audit_event_payload(
    event: AuditEvent,
    usernames: dict[UUID, str],
) -> dict[str, object]:
    return {
        "id": str(event.id),
        "actor_type": event.actor_type.value,
        "actor_user_id": str(event.actor_user_id) if event.actor_user_id else None,
        "actor_username": (
            usernames.get(event.actor_user_id) if event.actor_user_id is not None else None
        ),
        "actor_system": event.actor_system,
        "action": event.event_type,
        "target_type": event.target_type,
        "target_id": str(event.target_id),
        "details": _safe_audit_details(event.details),
        "occurred_at": event.occurred_at.isoformat(),
    }


def _processing_issue_payload(issue: ProcessingIssue) -> dict[str, object]:
    return {
        "id": str(issue.id),
        "processing_run_id": str(issue.processing_run_id),
        "stage": issue.stage.value,
        "severity": issue.severity.value,
        "code": issue.code,
        "message": issue.message,
        "retryable": issue.retryable,
        "created_at": issue.created_at.isoformat(),
    }


def _review_case_payload(case: ReviewCase) -> dict[str, object]:
    return {
        "id": str(case.id),
        "document_id": str(case.document_id),
        "current_run_id": str(case.current_run_id),
        "status": case.status.value,
        "priority": case.priority.value,
        "assigned_reviewer_user_id": (
            str(case.assigned_reviewer_user_id) if case.assigned_reviewer_user_id else None
        ),
        "resolution_code": case.resolution_code,
        "resolution_note": case.resolution_note,
        "reopen_reason": case.reopen_reason,
        "reopen_note": case.reopen_note,
        "created_at": case.created_at.isoformat(),
        "updated_at": case.updated_at.isoformat(),
        "resolved_at": case.resolved_at.isoformat() if case.resolved_at else None,
    }


def _public_user(user: User | AuthenticatedActor) -> dict[str, object]:
    return {
        "id": str(user.id if isinstance(user, User) else user.user_id),
        "username": user.username,
        "role": role_code(user.role),
        "is_active": user.is_active if isinstance(user, User) else True,
        "must_change_password": (user.must_change_password if isinstance(user, User) else False),
    }


def _authenticated_user(
    user: User | AuthenticatedActor,
    permissions: frozenset[str],
) -> dict[str, object]:
    return {
        **_public_user(user),
        "permissions": sorted(permissions),
    }


def _stream_document(source: BinaryIO):
    try:
        while chunk := source.read(64 * 1024):
            yield chunk
    finally:
        source.close()
