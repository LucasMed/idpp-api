from __future__ import annotations

import hashlib
import shutil
import stat
import subprocess
from importlib.util import find_spec
from pathlib import Path
from uuid import UUID

import pytest
from sqlalchemy import select, text
from sqlalchemy.orm import Session
from starlette.testclient import TestClient

from idpp.app import create_app
from idpp.config import Settings
from idpp.extraction import (
    DocumentExtractor,
    EvidenceFragmentData,
    ExtractionMethod,
    ExtractionResult,
    ExtractionRuntimeUnavailable,
    PageExtraction,
)
from idpp.extraction_store import load_extraction, verify_extraction_snapshot
from idpp.invoice_extraction import (
    REQUIRED_INVOICE_FIELDS,
    InvoiceEvidenceContext,
    InvoiceExtractionError,
    InvoiceExtractionResponse,
    InvoiceFieldName,
    InvoiceFieldProposal,
)
from idpp.models import EvidenceFragment, ExtractedPage, ProcessingRun, UserRole
from tests.conftest import create_test_user, csrf_headers, login

FIXTURE_DIRECTORY = Path(__file__).parent / "fixtures" / "documents"
PDF_BYTES = (FIXTURE_DIRECTORY / "synthetic-invoice.pdf").read_bytes()
SCANNED_PDF_BYTES = (FIXTURE_DIRECTORY / "synthetic-scanned-invoice.pdf").read_bytes()
PDF_BYTES_ALTERNATE = PDF_BYTES + b"\n% second stored copy\n"
PNG_BYTES = (FIXTURE_DIRECTORY / "synthetic-invoice.png").read_bytes()
JPEG_BYTES = (FIXTURE_DIRECTORY / "synthetic-invoice.jpg").read_bytes()


class StaticDocumentExtractor:
    def __init__(
        self,
        result: ExtractionResult | None = None,
        error: Exception | None = None,
    ) -> None:
        self.result = result or ExtractionResult(
            pages=(
                PageExtraction(
                    page_number=1,
                    text="Fixture invoice text",
                    method=ExtractionMethod.PDF_TEXT,
                    engine="pypdf",
                    engine_version="test",
                    evidence=(
                        EvidenceFragmentData(
                            text="Fixture invoice text",
                            method=ExtractionMethod.PDF_TEXT,
                        ),
                    ),
                ),
            )
        )
        self.error = error

    def extract(self, mime_type: str, content: bytes) -> ExtractionResult:
        if self.error is not None:
            raise self.error
        assert mime_type in {"application/pdf", "image/jpeg", "image/png"}
        assert content
        return self.result


class StaticInvoiceExtractor:
    provider_name = "test"
    model_name = "test-model"

    def __init__(
        self,
        response: InvoiceExtractionResponse | None = None,
        error: Exception | None = None,
    ) -> None:
        self.response = response or InvoiceExtractionResponse()
        self.error = error
        self.context: InvoiceEvidenceContext | None = None

    def extract(self, context: InvoiceEvidenceContext) -> InvoiceExtractionResponse:
        self.context = context
        if self.error is not None:
            raise self.error
        return self.response


def upload_client(
    engine,
    storage_root: Path,
    *,
    max_upload_bytes: int = 25 * 1024 * 1024,
    raise_server_exceptions: bool = True,
    document_extractor: DocumentExtractor | None = None,
    invoice_extractor: StaticInvoiceExtractor | None = None,
) -> TestClient:
    settings = Settings(
        database_url="unused-by-injected-engine",
        csrf_secret="test-only-csrf-secret-with-sufficient-length",
        storage_root=storage_root,
        max_upload_bytes=max_upload_bytes,
    )
    return TestClient(
        create_app(
            settings=settings,
            engine=engine,
            document_extractor=document_extractor or StaticDocumentExtractor(),
            invoice_extractor=invoice_extractor or StaticInvoiceExtractor(),
        ),
        base_url="https://testserver",
        raise_server_exceptions=raise_server_exceptions,
    )


def document_storage_rows(engine) -> list[tuple]:
    with Session(engine) as session:
        return session.execute(
            text(
                "SELECT id, storage_key, original_filename, byte_size, mime_type, "
                "sha256, uploaded_by_user_id FROM documents ORDER BY id"
            )
        ).all()


def test_upload_persists_exact_bytes_hash_and_private_metadata(engine, tmp_path: Path) -> None:
    reviewer = create_test_user(engine, "upload-reviewer", role=UserRole.REVIEWER)
    storage_root = tmp_path / "private-documents"
    client = upload_client(engine, storage_root)
    login(client, "upload-reviewer")

    response = client.post(
        "/documents",
        files={"file": ("../../invoice.pdf", PDF_BYTES, "text/plain")},
        headers=csrf_headers(client),
    )

    assert response.status_code == 201
    result = response.json()
    assert result["original_filename"] == "../../invoice.pdf"
    assert result["byte_size"] == len(PDF_BYTES)
    assert result["mime_type"] == "application/pdf"
    assert result["sha256"] == hashlib.sha256(PDF_BYTES).hexdigest()

    document_id = UUID(result["id"])
    rows = document_storage_rows(engine)
    assert len(rows) == 1
    stored_id, object_key, filename, size, mime_type, digest, uploader_id = rows[0]
    stored_path = storage_root / object_key
    assert stored_id == document_id
    assert stored_path.read_bytes() == PDF_BYTES
    assert stored_path.resolve().is_relative_to(storage_root.resolve())
    assert stat.S_IMODE(storage_root.stat().st_mode) == 0o700
    assert stat.S_IMODE(stored_path.stat().st_mode) == 0o600
    assert object_key != filename
    assert not (tmp_path / "invoice.pdf").exists()
    assert filename == "../../invoice.pdf"
    assert size == len(PDF_BYTES)
    assert mime_type == "application/pdf"
    assert digest == hashlib.sha256(PDF_BYTES).hexdigest()
    assert uploader_id == reviewer.id
    with Session(engine) as session:
        run = session.execute(
            text(
                "SELECT run_number, status, source_document_sha256 "
                "FROM processing_runs WHERE document_id = :document_id"
            ),
            {"document_id": document_id},
        ).one()
    assert run.run_number == 1
    assert run.status == "needs_review"
    assert run.source_document_sha256 == hashlib.sha256(PDF_BYTES).hexdigest()
    assert client.get(f"/storage/{object_key}").status_code == 404
    client.close()


def test_upload_persists_extraction_and_hash_per_processing_run(engine, tmp_path: Path) -> None:
    create_test_user(engine, "extraction-upload-reviewer", role=UserRole.REVIEWER)
    storage_root = tmp_path / "private-documents"
    source_text = "Sensitive invoice text 1001"
    extractor = StaticDocumentExtractor(
        ExtractionResult(
            pages=(
                PageExtraction(
                    page_number=1,
                    text=source_text,
                    method=ExtractionMethod.PDF_TEXT,
                    engine="pypdf",
                    engine_version="test",
                    evidence=(
                        EvidenceFragmentData(
                            text=source_text,
                            method=ExtractionMethod.PDF_TEXT,
                        ),
                    ),
                ),
            )
        )
    )
    client = upload_client(
        engine,
        storage_root,
        document_extractor=extractor,
    )
    login(client, "extraction-upload-reviewer")

    response = client.post(
        "/documents",
        files={"file": ("invoice.pdf", PDF_BYTES, "application/pdf")},
        headers=csrf_headers(client),
    )

    assert response.status_code == 201
    result = response.json()
    assert result["status"] == "needs_review"
    assert len(result["extraction_sha256"]) == 64
    assert result["invoice_extraction"]["outcome"] == "needs_review"
    assert result["invoice_extraction"]["reason_code"] == "no_invoice_candidates"
    run_id = UUID(result["processing_run_id"])
    with Session(engine) as session:
        run = session.get(ProcessingRun, run_id)
        page = session.scalar(
            select(ExtractedPage).where(ExtractedPage.processing_run_id == run_id)
        )
        fragment = session.scalar(
            select(EvidenceFragment).where(EvidenceFragment.processing_run_id == run_id)
        )
        assert run is not None
        assert run.llm_provider == "test"
        assert run.llm_model == "test-model"
        assert page is not None
        assert fragment is not None
        assert page.text == source_text
        assert page.method == "pdf_text"
        assert page.engine == "pypdf"
        assert fragment.source_text == source_text
        assert fragment.left is None
        assert fragment.top is None
        assert run.extraction_sha256 == result["extraction_sha256"]
        assert verify_extraction_snapshot(session, run_id)
    client.close()


def test_upload_returns_candidate_values_with_resolved_persisted_evidence(
    engine, tmp_path: Path
) -> None:
    create_test_user(engine, "invoice-candidate-reviewer", role=UserRole.REVIEWER)
    candidate = StaticInvoiceExtractor(
        InvoiceExtractionResponse(
            fields=[
                InvoiceFieldProposal(
                    field=InvoiceFieldName.ISSUER_NAME,
                    value="Fixture invoice text",
                    evidence_refs=["p1:e0"],
                )
            ]
        )
    )
    client = upload_client(
        engine,
        tmp_path / "private-documents",
        invoice_extractor=candidate,
    )
    login(client, "invoice-candidate-reviewer")

    response = client.post(
        "/documents",
        files={"file": ("invoice.pdf", PDF_BYTES, "application/pdf")},
        headers=csrf_headers(client),
    )

    assert response.status_code == 201
    result = response.json()
    assert result["status"] == "needs_review"
    assert result["invoice_extraction"]["reason_code"] == "missing_required_fields"
    assert result["invoice_extraction"]["fields"] == [
        {
            "field": "issuer_name",
            "value": "Fixture invoice text",
            "evidence_refs": ["p1:e0"],
        }
    ]
    assert result["invoice_extraction"]["evidence"] == [
        {
            "reference_id": "p1:e0",
            "page_number": 1,
            "source_text": "Fixture invoice text",
            "method": "pdf_text",
            "coordinates": None,
        }
    ]
    assert candidate.context is not None
    assert candidate.context.pages[0].text == "Fixture invoice text"
    client.close()


def test_upload_completes_when_required_fields_are_present(engine, tmp_path: Path) -> None:
    create_test_user(engine, "invoice-complete-reviewer", role=UserRole.REVIEWER)
    coherent_values = {
        InvoiceFieldName.SUBTOTAL: "100.00",
        InvoiceFieldName.TAX_TOTAL: "21.00",
        InvoiceFieldName.TOTAL: "121.00",
    }
    candidate = StaticInvoiceExtractor(
        InvoiceExtractionResponse(
            fields=[
                InvoiceFieldProposal(
                    field=name,
                    value=coherent_values.get(name, "1"),
                    evidence_refs=["p1:e0"],
                )
                for name in REQUIRED_INVOICE_FIELDS
            ]
        )
    )
    client = upload_client(
        engine,
        tmp_path / "private-documents",
        invoice_extractor=candidate,
    )
    login(client, "invoice-complete-reviewer")

    response = client.post(
        "/documents",
        files={"file": ("invoice.pdf", PDF_BYTES, "application/pdf")},
        headers=csrf_headers(client),
    )

    assert response.status_code == 201
    result = response.json()
    assert result["status"] == "completed"
    assert result["invoice_extraction"]["outcome"] == "completed"
    assert result["invoice_extraction"]["reason_code"] is None
    client.close()


def test_provider_failure_keeps_upload_reviewable_without_exposing_provider_details(
    engine, tmp_path: Path, caplog
) -> None:
    create_test_user(engine, "invoice-provider-failure-reviewer", role=UserRole.REVIEWER)
    client = upload_client(
        engine,
        tmp_path / "private-documents",
        invoice_extractor=StaticInvoiceExtractor(
            error=InvoiceExtractionError("Sensitive model response must not escape.")
        ),
    )
    login(client, "invoice-provider-failure-reviewer")

    response = client.post(
        "/documents",
        files={"file": ("invoice.pdf", PDF_BYTES, "application/pdf")},
        headers=csrf_headers(client),
    )

    assert response.status_code == 201
    assert response.json()["status"] == "needs_review"
    assert response.json()["invoice_extraction"]["reason_code"] == ("provider_unavailable")
    assert "Sensitive model response" not in response.text
    assert "Sensitive model response" not in caplog.text
    assert len(document_storage_rows(engine)) == 1
    client.close()


def test_real_pdf_and_ocr_extractors_process_supported_document_routes(
    engine,
    tmp_path: Path,
) -> None:
    executable = shutil.which("tesseract")
    if executable is None or any(
        find_spec(module) is None for module in ("pypdf", "pypdfium2", "PIL")
    ):
        pytest.skip("The PDF/OCR runtime is not installed.")
    version_result = subprocess.run(
        [executable, "--version"],
        capture_output=True,
        check=False,
        text=True,
        timeout=5,
    )
    if version_result.returncode != 0 or not version_result.stdout.startswith("tesseract 5.5.5"):
        pytest.skip("Tesseract 5.5.5 is required for the real OCR integration test.")
    language_result = subprocess.run(
        [executable, "--list-langs"],
        capture_output=True,
        check=False,
        text=True,
        timeout=5,
    )
    if language_result.returncode != 0 or not all(
        language in language_result.stdout.splitlines() for language in ("spa", "eng")
    ):
        pytest.skip("The Spanish and English Tesseract language data is required.")

    create_test_user(engine, "real-extraction-reviewer", role=UserRole.REVIEWER)
    client = upload_client(
        engine,
        tmp_path / "private-documents",
        document_extractor=DocumentExtractor(),
    )
    login(client, "real-extraction-reviewer")
    documents = (
        ("native.pdf", PDF_BYTES, "application/pdf", ExtractionMethod.PDF_TEXT),
        ("scanned.pdf", SCANNED_PDF_BYTES, "application/pdf", ExtractionMethod.OCR),
        ("scanned.png", PNG_BYTES, "image/png", ExtractionMethod.OCR),
        ("scanned.jpg", JPEG_BYTES, "image/jpeg", ExtractionMethod.OCR),
    )

    for filename, content, mime_type, expected_method in documents:
        response = client.post(
            "/documents",
            files={"file": (filename, content, mime_type)},
            headers=csrf_headers(client),
        )

        assert response.status_code == 201
        run_id = UUID(response.json()["processing_run_id"])
        with Session(engine) as session:
            run = session.get(ProcessingRun, run_id)
            assert run is not None
            extraction = load_extraction(session, run_id)
            assert verify_extraction_snapshot(session, run_id)
            assert len(extraction.pages) == 1
            page = extraction.pages[0]
            assert page.method is expected_method
            assert page.text
            if expected_method is ExtractionMethod.PDF_TEXT:
                assert page.engine == "pypdf"
                assert all(fragment.coordinates is None for fragment in page.evidence)
            else:
                assert page.engine == "tesseract"
                assert page.engine_version == "5.5.5"
                assert page.evidence
                assert all(fragment.coordinates is not None for fragment in page.evidence)
                assert all(fragment.confidence is not None for fragment in page.evidence)
    client.close()


def test_corrupt_signature_valid_image_is_persisted_for_review(
    engine,
    tmp_path: Path,
) -> None:
    executable = shutil.which("tesseract")
    if executable is None or any(
        find_spec(module) is None for module in ("pypdf", "pypdfium2", "PIL")
    ):
        pytest.skip("The PDF/OCR runtime is not installed.")
    version_result = subprocess.run(
        [executable, "--version"],
        capture_output=True,
        check=False,
        text=True,
        timeout=5,
    )
    if version_result.returncode != 0 or not version_result.stdout.startswith("tesseract 5.5.5"):
        pytest.skip("Tesseract 5.5.5 is required for the image decode regression test.")
    language_result = subprocess.run(
        [executable, "--list-langs"],
        capture_output=True,
        check=False,
        text=True,
        timeout=5,
    )
    if language_result.returncode != 0 or not all(
        language in language_result.stdout.splitlines() for language in ("spa", "eng")
    ):
        pytest.skip("The Spanish and English Tesseract language data is required.")

    create_test_user(engine, "corrupt-image-reviewer", role=UserRole.REVIEWER)
    storage_root = tmp_path / "private-documents"
    client = upload_client(
        engine,
        storage_root,
        document_extractor=DocumentExtractor(),
    )
    login(client, "corrupt-image-reviewer")

    response = client.post(
        "/documents",
        files={"file": ("broken.png", PNG_BYTES[:1000], "image/png")},
        headers=csrf_headers(client),
    )

    assert response.status_code == 201
    result = response.json()
    assert result["status"] == "needs_review"
    run_id = UUID(result["processing_run_id"])
    with Session(engine) as session:
        run = session.get(ProcessingRun, run_id)
        page = session.scalar(
            select(ExtractedPage).where(ExtractedPage.processing_run_id == run_id)
        )
        assert run is not None
        assert page is not None
        assert page.page_number == 1
        assert page.text == ""
        assert page.method == "ocr"
        assert page.engine == "tesseract"
        assert page.engine_version == "5.5.5"
        assert run.status.value == "needs_review"
        assert verify_extraction_snapshot(session, run_id)

    rows = document_storage_rows(engine)
    assert len(rows) == 1
    object_key = rows[0].storage_key
    assert (storage_root / object_key).read_bytes() == PNG_BYTES[:1000]
    client.close()


def test_extraction_runtime_failure_rolls_back_without_exposing_source_text(
    engine,
    tmp_path: Path,
    caplog,
) -> None:
    create_test_user(engine, "extraction-failure-reviewer", role=UserRole.REVIEWER)
    storage_root = tmp_path / "private-documents"
    extractor = StaticDocumentExtractor(
        error=ExtractionRuntimeUnavailable("Sensitive invoice text must not be logged.")
    )
    client = upload_client(
        engine,
        storage_root,
        raise_server_exceptions=False,
        document_extractor=extractor,
    )
    login(client, "extraction-failure-reviewer")

    response = client.post(
        "/documents",
        files={"file": ("invoice.pdf", PDF_BYTES, "application/pdf")},
        headers=csrf_headers(client),
    )

    assert response.status_code == 503
    assert "Sensitive invoice text" not in response.text
    assert "Sensitive invoice text" not in caplog.text
    assert document_storage_rows(engine) == []
    assert not [path for path in storage_root.rglob("*") if path.is_file()]
    client.close()


def test_extraction_persistence_failure_is_sanitized_and_rolled_back(
    engine,
    tmp_path: Path,
    monkeypatch,
    caplog,
) -> None:
    create_test_user(engine, "extraction-persistence-failure", role=UserRole.REVIEWER)
    storage_root = tmp_path / "private-documents"
    source_text = "Confidential invoice total 9876.54"
    extractor = StaticDocumentExtractor(
        ExtractionResult(
            pages=(
                PageExtraction(
                    page_number=1,
                    text=source_text,
                    method=ExtractionMethod.PDF_TEXT,
                    engine="pypdf",
                    engine_version="test",
                    evidence=(
                        EvidenceFragmentData(
                            text=source_text,
                            method=ExtractionMethod.PDF_TEXT,
                        ),
                    ),
                ),
            )
        )
    )
    client = upload_client(
        engine,
        storage_root,
        raise_server_exceptions=False,
        document_extractor=extractor,
    )
    login(client, "extraction-persistence-failure")

    def fail_snapshot(*args, **kwargs):
        raise RuntimeError(f"Database diagnostic leaked {source_text}")

    monkeypatch.setattr("idpp.extraction_store.calculate_extraction_sha256", fail_snapshot)
    response = client.post(
        "/documents",
        files={"file": ("invoice.pdf", PDF_BYTES, "application/pdf")},
        headers=csrf_headers(client),
    )

    assert response.status_code == 503
    assert source_text not in response.text
    assert source_text not in caplog.text
    assert document_storage_rows(engine) == []
    with Session(engine) as session:
        assert session.scalar(select(ExtractedPage.id)) is None
        assert session.scalar(select(EvidenceFragment.id)) is None
    assert not [path for path in storage_root.rglob("*") if path.is_file()]
    client.close()


def test_empty_extraction_is_saved_for_human_review(engine, tmp_path: Path) -> None:
    create_test_user(engine, "empty-extraction-reviewer", role=UserRole.REVIEWER)
    storage_root = tmp_path / "private-documents"
    extractor = StaticDocumentExtractor(
        ExtractionResult(
            pages=(
                PageExtraction(
                    page_number=1,
                    text="",
                    method=ExtractionMethod.OCR,
                    engine="tesseract",
                    engine_version="5.5.5",
                    evidence=(),
                ),
            ),
            needs_review=True,
        )
    )
    client = upload_client(
        engine,
        storage_root,
        document_extractor=extractor,
    )
    login(client, "empty-extraction-reviewer")

    response = client.post(
        "/documents",
        files={"file": ("invoice.pdf", PDF_BYTES, "application/pdf")},
        headers=csrf_headers(client),
    )

    assert response.status_code == 201
    assert response.json()["status"] == "needs_review"
    with Session(engine) as session:
        run = session.get(ProcessingRun, UUID(response.json()["processing_run_id"]))
        assert run is not None
        assert verify_extraction_snapshot(session, run.id)
    client.close()


def test_declared_mime_is_not_trusted_and_same_filename_does_not_overwrite(
    engine, tmp_path: Path
) -> None:
    create_test_user(engine, "same-name-reviewer", role=UserRole.REVIEWER)
    storage_root = tmp_path / "private-documents"
    client = upload_client(engine, storage_root)
    login(client, "same-name-reviewer")

    first = client.post(
        "/documents",
        files={"file": ("same-name.pdf", PDF_BYTES, "image/png")},
        headers=csrf_headers(client),
    )
    second = client.post(
        "/documents",
        files={"file": ("same-name.pdf", PDF_BYTES_ALTERNATE, "application/pdf")},
        headers=csrf_headers(client),
    )

    assert first.status_code == 201
    assert second.status_code == 201
    assert first.json()["mime_type"] == "application/pdf"
    assert first.json()["sha256"] == hashlib.sha256(PDF_BYTES).hexdigest()
    assert second.json()["sha256"] == hashlib.sha256(PDF_BYTES_ALTERNATE).hexdigest()
    rows = document_storage_rows(engine)
    assert len(rows) == 2
    object_keys = {row.storage_key for row in rows}
    assert len(object_keys) == 2
    assert {(storage_root / key).read_bytes() for key in object_keys} == {
        PDF_BYTES,
        PDF_BYTES_ALTERNATE,
    }
    client.close()


def test_png_jpg_and_jpeg_extensions_use_detected_content_type(engine, tmp_path: Path) -> None:
    create_test_user(engine, "image-reviewer", role=UserRole.REVIEWER)
    storage_root = tmp_path / "private-documents"
    client = upload_client(engine, storage_root)
    login(client, "image-reviewer")
    image_samples = (
        ("synthetic.png", PNG_BYTES, "image/png"),
        ("synthetic.jpg", JPEG_BYTES, "image/jpeg"),
        ("synthetic.jpeg", JPEG_BYTES, "image/jpeg"),
    )

    responses = [
        client.post(
            "/documents",
            files={"file": (filename, payload, "application/octet-stream")},
            headers=csrf_headers(client),
        )
        for filename, payload, _ in image_samples
    ]

    assert [response.status_code for response in responses] == [201, 201, 201]
    assert [response.json()["mime_type"] for response in responses] == [
        expected_mime for _, _, expected_mime in image_samples
    ]
    assert [response.json()["sha256"] for response in responses] == [
        hashlib.sha256(payload).hexdigest() for _, payload, _ in image_samples
    ]
    client.close()


def test_extension_content_mismatch_rejects_without_database_or_file_changes(
    engine, tmp_path: Path
) -> None:
    create_test_user(engine, "mismatch-reviewer", role=UserRole.REVIEWER)
    storage_root = tmp_path / "private-documents"
    client = upload_client(engine, storage_root)
    login(client, "mismatch-reviewer")

    response = client.post(
        "/documents",
        files={"file": ("invoice.png", PDF_BYTES, "image/png")},
        headers=csrf_headers(client),
    )

    assert response.status_code == 415
    assert document_storage_rows(engine) == []
    with Session(engine) as session:
        assert (
            session.scalar(
                text("SELECT count(*) FROM audit_events WHERE event_type = 'document_received'")
            )
            == 0
        )
    assert not [path for path in storage_root.rglob("*") if path.is_file()]
    client.close()


def test_spoofed_pdf_signature_is_rejected_without_storage(engine, tmp_path: Path) -> None:
    create_test_user(engine, "spoof-reviewer", role=UserRole.REVIEWER)
    storage_root = tmp_path / "private-documents"
    client = upload_client(engine, storage_root)
    login(client, "spoof-reviewer")

    response = client.post(
        "/documents",
        files={"file": ("spoofed.pdf", b"not a pdf file", "application/pdf")},
        headers=csrf_headers(client),
    )

    assert response.status_code == 415
    assert document_storage_rows(engine) == []
    assert not [path for path in storage_root.rglob("*") if path.is_file()]
    client.close()


def test_pdf_signature_is_detected_with_leading_padding_or_trailing_bytes(
    engine, tmp_path: Path
) -> None:
    create_test_user(engine, "pdf-signature-reviewer", role=UserRole.REVIEWER)
    storage_root = tmp_path / "private-documents"
    client = upload_client(engine, storage_root)
    login(client, "pdf-signature-reviewer")
    samples = (
        ("leading.pdf", b" " * 10 + PDF_BYTES),
        ("trailing.pdf", PDF_BYTES + b" " * 4096),
    )

    responses = [
        client.post(
            "/documents",
            files={"file": (filename, payload, "application/pdf")},
            headers=csrf_headers(client),
        )
        for filename, payload in samples
    ]

    assert [response.status_code for response in responses] == [201, 201]
    assert [response.json()["mime_type"] for response in responses] == [
        "application/pdf",
        "application/pdf",
    ]
    client.close()


def test_per_document_and_request_body_limits_return_413(engine, tmp_path: Path) -> None:
    create_test_user(engine, "size-reviewer", role=UserRole.REVIEWER)
    storage_root = tmp_path / "private-documents"
    client = upload_client(engine, storage_root, max_upload_bytes=32)
    login(client, "size-reviewer")
    headers = csrf_headers(client)
    oversized_file = b"%PDF-1.7\n" + b"x" * 24 + b"\n%%EOF\n"

    file_response = client.post(
        "/documents",
        files={"file": ("oversized.pdf", oversized_file, "application/pdf")},
        headers=headers,
    )
    body_response = client.post(
        "/documents",
        content=b"x" * (32 + 64 * 1024 + 1),
        headers={"Content-Type": "multipart/form-data; boundary=invalid"},
    )
    oversized_login_payload = (
        b'{"username":"size-reviewer","password":"' + b"x" * (32 + 64 * 1024 + 1) + b'"}'
    )
    non_upload_response = client.post(
        "/auth/login",
        content=oversized_login_payload,
        headers={"Content-Type": "application/json"},
    )

    assert file_response.status_code == 413
    assert body_response.status_code == 413
    assert non_upload_response.status_code == 422
    assert document_storage_rows(engine) == []
    assert not [path for path in storage_root.rglob("*") if path.is_file()]
    client.close()


def test_upload_limit_defaults_to_25_mib_and_is_environment_configurable(
    monkeypatch,
) -> None:
    monkeypatch.setenv("IDPP_DATABASE_URL", "postgresql+psycopg://user:pass@localhost/idpp")
    monkeypatch.setenv("IDPP_CSRF_SECRET", "test-only-csrf-secret-with-sufficient-length")
    monkeypatch.delenv("IDPP_MAX_UPLOAD_BYTES", raising=False)
    assert Settings().max_upload_bytes == 25 * 1024 * 1024

    monkeypatch.setenv("IDPP_MAX_UPLOAD_BYTES", "12345")
    assert Settings().max_upload_bytes == 12345


def test_database_failure_removes_stored_object_and_document_row(
    engine, tmp_path: Path, monkeypatch
) -> None:
    create_test_user(engine, "rollback-reviewer", role=UserRole.REVIEWER)
    storage_root = tmp_path / "private-documents"
    client = upload_client(
        engine,
        storage_root,
        raise_server_exceptions=False,
    )
    login(client, "rollback-reviewer")

    def fail_audit(*args, **kwargs):
        raise RuntimeError("simulated audit failure")

    monkeypatch.setattr("idpp.documents.append_audit_event", fail_audit)
    response = client.post(
        "/documents",
        files={"file": ("invoice.pdf", PDF_BYTES, "application/pdf")},
        headers=csrf_headers(client),
    )

    assert response.status_code == 500
    assert document_storage_rows(engine) == []
    assert not [path for path in storage_root.rglob("*") if path.is_file()]
    client.close()
