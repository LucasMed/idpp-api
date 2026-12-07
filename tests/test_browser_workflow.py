from __future__ import annotations

from pathlib import Path

from sqlalchemy.engine import Engine
from starlette.testclient import TestClient

from idpp.models import User

from .conftest import create_test_user, csrf_headers, login

FIXTURE = Path(__file__).parent / "fixtures/documents/synthetic-invoice.pdf"


def test_browser_page_exposes_invoice_workflow(client: TestClient) -> None:
    response = client.get("/")

    assert response.status_code == 200
    assert 'id="login-form"' in response.text
    assert 'id="upload-form"' in response.text
    assert 'id="status-form"' in response.text
    assert "Save corrections" in response.text
    assert "Confirm corrections" in response.text
    assert "Future date" in response.text


def test_authenticated_browser_workflow_can_load_and_correct_run(
    client: TestClient,
    engine: Engine,
) -> None:
    user: User = create_test_user(engine, "reviewer")
    login(client, user.username)

    upload = client.post(
        "/documents",
        files={"file": ("invoice.pdf", FIXTURE.read_bytes(), "application/pdf")},
        headers=csrf_headers(client),
    )
    assert upload.status_code == 201
    run_id = upload.json()["processing_run_id"]

    status_response = client.get(f"/processing-runs/{run_id}")

    assert status_response.status_code == 200
    assert status_response.json()["processing_run_id"] == run_id
    assert status_response.json()["validation"]["outcome"] == "needs_review"

    correction = client.post(
        f"/processing-runs/{run_id}/corrections",
        json={"field": "issuer_name", "value": "Example Supplier"},
        headers=csrf_headers(client),
    )

    assert correction.status_code == 201
    assert correction.json()["parent_run_id"] == run_id
    assert any(
        field["field"] == "issuer_name"
        and field["state"] == "accepted"
        and field["source"] == "human"
        for field in correction.json()["validation"]["fields"]
    )


def test_confirmed_corrections_share_one_versioned_run(
    client: TestClient,
    engine: Engine,
) -> None:
    user: User = create_test_user(engine, "batch-reviewer")
    login(client, user.username)

    upload = client.post(
        "/documents",
        files={"file": ("invoice.pdf", FIXTURE.read_bytes(), "application/pdf")},
        headers=csrf_headers(client),
    )
    run_id = upload.json()["processing_run_id"]

    correction = client.post(
        f"/processing-runs/{run_id}/corrections/batch",
        json={
            "corrections": [
                {"field": "issue_date", "value": "12/12/2023"},
                {"field": "issuer_name", "value": "Factory"},
                {"field": "issuer_tax_id", "value": "20322332007"},
            ]
        },
        headers=csrf_headers(client),
    )

    assert correction.status_code == 201
    body = correction.json()
    assert body["parent_run_id"] == run_id
    fields = {field["field"]: field for field in body["validation"]["fields"]}
    assert fields["issue_date"]["source"] == "human"
    assert fields["issuer_name"]["source"] == "human"
    assert fields["issuer_tax_id"]["source"] == "human"
