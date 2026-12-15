from __future__ import annotations

import ast
import hashlib
import io
from pathlib import Path
from typing import BinaryIO
from uuid import UUID, uuid4

from sqlalchemy.orm import Session

from idpp.application.actors import AuthenticatedActor
from idpp.documents import ingest_document
from idpp.extraction import DocumentExtractor
from idpp.invoice_extraction import InvoiceEvidenceContext, InvoiceExtractionResponse
from idpp.models import Document, ProcessingRun, UserRole
from idpp.storage import StoredObject
from tests.conftest import create_test_user


class InMemoryDocumentStore:
    def __init__(self) -> None:
        self.objects: dict[str, bytes] = {}
        self.put_calls: list[tuple[UUID, str | None, int]] = []

    def put(
        self,
        document_id: UUID,
        original_filename: str | None,
        source: BinaryIO,
        max_bytes: int,
    ) -> StoredObject:
        content = source.read()
        self.put_calls.append((document_id, original_filename, max_bytes))
        storage_key = f"{document_id.hex[:2]}/{document_id.hex}"
        self.objects[storage_key] = content
        return StoredObject(
            storage_key=storage_key,
            byte_size=len(content),
            mime_type="application/pdf",
            sha256=hashlib.sha256(content).hexdigest(),
        )

    def open(self, storage_key: str) -> BinaryIO:
        return io.BytesIO(self.objects[storage_key])

    def delete(self, storage_key: str) -> None:
        self.objects.pop(storage_key, None)


class InMemoryPdfTextExtractor:
    def __init__(self) -> None:
        self.contents: list[bytes] = []

    def extract_pages(self, content: bytes) -> list[str]:
        self.contents.append(content)
        return ["Invoice from in-memory stream"]


class InMemoryInvoiceExtractor:
    provider_name: str = "test"
    model_name: str = "test-model"

    def extract(self, context: InvoiceEvidenceContext) -> InvoiceExtractionResponse:
        return InvoiceExtractionResponse()


def test_ingest_document_accepts_in_memory_stream_and_fake_storage(engine) -> None:
    user = create_test_user(engine, "ingest-stream-user", role=UserRole.REVIEWER)
    actor = AuthenticatedActor(
        user_id=user.id,
        username=user.username,
        role=UserRole.REVIEWER,
        session_id=uuid4(),
        session_token="raw-token",
    )
    storage = InMemoryDocumentStore()
    pdf_text_extractor = InMemoryPdfTextExtractor()
    extractor = DocumentExtractor(pdf_text_extractor=pdf_text_extractor)
    invoice_extractor = InMemoryInvoiceExtractor()
    content = b"%PDF-1.4 in-memory invoice content"

    with Session(engine) as session, session.begin():
        document, run, _invoice_result, _validation = ingest_document(
            session,
            storage=storage,
            filename="invoice.pdf",
            source=io.BytesIO(content),
            actor=actor,
            max_upload_bytes=2048,
            extractor=extractor,
            invoice_extractor=invoice_extractor,
        )
        assert document.original_filename == "invoice.pdf"
        assert document.byte_size == len(content)
        assert document.sha256 == hashlib.sha256(content).hexdigest()
        assert storage.put_calls == [(document.id, "invoice.pdf", 2048)]
        assert storage.objects[document.storage_key] == content
        assert pdf_text_extractor.contents == [content]
        assert run.run_number == 1
        document_id = document.id
        run_id = run.id

    with Session(engine) as session:
        stored_document = session.get(Document, document_id)
        assert stored_document is not None
        assert stored_document.original_filename == "invoice.pdf"
        stored_run = session.get(ProcessingRun, run_id)
        assert stored_run is not None
        assert stored_run.document_id == document_id


def test_documents_module_does_not_import_fastapi() -> None:
    source_path = Path(__file__).resolve().parents[1] / "src" / "idpp" / "documents.py"
    tree = ast.parse(source_path.read_text(encoding="utf-8"))
    imported_roots: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            imported_roots.update(alias.name.split(".")[0] for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module is not None:
            imported_roots.add(node.module.split(".")[0])
    assert "fastapi" not in imported_roots
