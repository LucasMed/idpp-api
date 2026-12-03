from __future__ import annotations

import hashlib
import stat
from pathlib import Path
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.orm import Session
from starlette.testclient import TestClient

from idpp.app import create_app
from idpp.config import Settings
from idpp.models import UserRole
from tests.conftest import create_test_user, csrf_headers, login

FIXTURE_DIRECTORY = Path(__file__).parent / "fixtures" / "documents"
PDF_BYTES = (FIXTURE_DIRECTORY / "synthetic-invoice.pdf").read_bytes()
PDF_BYTES_ALTERNATE = PDF_BYTES + b"\n% second stored copy\n"
PNG_BYTES = (FIXTURE_DIRECTORY / "synthetic-invoice.png").read_bytes()
JPEG_BYTES = (FIXTURE_DIRECTORY / "synthetic-invoice.jpg").read_bytes()


def upload_client(
    engine,
    storage_root: Path,
    *,
    max_upload_bytes: int = 25 * 1024 * 1024,
    raise_server_exceptions: bool = True,
) -> TestClient:
    settings = Settings(
        database_url="unused-by-injected-engine",
        csrf_secret="test-only-csrf-secret-with-sufficient-length",
        storage_root=storage_root,
        max_upload_bytes=max_upload_bytes,
    )
    return TestClient(
        create_app(settings=settings, engine=engine),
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
    assert run.status == "received"
    assert run.source_document_sha256 == hashlib.sha256(PDF_BYTES).hexdigest()
    assert client.get(f"/storage/{object_key}").status_code == 404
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
