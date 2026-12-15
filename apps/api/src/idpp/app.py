from __future__ import annotations

from fastapi import FastAPI
from sqlalchemy.engine import Engine

from idpp.config import Settings
from idpp.db import build_engine, build_session_factory
from idpp.extraction import DocumentExtractor
from idpp.interfaces.http.routers.admin_audit import router as admin_audit_router
from idpp.interfaces.http.routers.admin_roles import router as admin_roles_router
from idpp.interfaces.http.routers.admin_users import router as admin_users_router
from idpp.interfaces.http.routers.auth import router as auth_router
from idpp.interfaces.http.routers.documents import build_documents_router
from idpp.interfaces.http.routers.health import router as health_router
from idpp.interfaces.http.routers.intake_attempts import router as intake_attempts_router
from idpp.interfaces.http.routers.processing_runs import router as processing_runs_router
from idpp.interfaces.http.routers.review_cases import router as review_cases_router
from idpp.invoice_extraction import InvoiceExtractor
from idpp.provider_factory import build_invoice_extractor
from idpp.storage import LocalFilesystemDocumentStore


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

    app.include_router(health_router)
    app.include_router(auth_router)
    app.include_router(build_documents_router(app_settings.max_upload_bytes))
    app.include_router(processing_runs_router)
    app.include_router(admin_audit_router)
    app.include_router(admin_roles_router)
    app.include_router(admin_users_router)
    app.include_router(intake_attempts_router)
    app.include_router(review_cases_router)

    return app
