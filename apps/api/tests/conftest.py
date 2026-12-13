from __future__ import annotations

import os
from collections.abc import Iterator
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import Engine, create_engine
from sqlalchemy.orm import Session
from starlette.testclient import TestClient

from idpp.app import create_app
from idpp.config import Settings
from idpp.db import Base
from idpp.invoice_extraction import InvoiceEvidenceContext, InvoiceExtractionResponse
from idpp.models import User, UserRole
from idpp.security import hash_password


class EmptyInvoiceExtractor:
    provider_name = "test"
    model_name = "test-model"

    def extract(self, context: InvoiceEvidenceContext) -> InvoiceExtractionResponse:
        return InvoiceExtractionResponse()


@pytest.fixture(scope="session")
def engine() -> Iterator[Engine]:
    database_url = os.environ.get("TEST_DATABASE_URL")
    if not database_url:
        pytest.fail("Set TEST_DATABASE_URL to a disposable PostgreSQL database.")

    os.environ["IDPP_DATABASE_URL"] = database_url
    os.environ.setdefault(
        "IDPP_CSRF_SECRET",
        "test-only-csrf-secret-with-sufficient-length",
    )
    command.upgrade(Config(Path(__file__).resolve().parents[1] / "alembic.ini"), "head")
    test_engine = create_engine(database_url)
    yield test_engine
    test_engine.dispose()


@pytest.fixture(autouse=True)
def clear_tables(engine: Engine) -> Iterator[None]:
    with engine.begin() as connection:
        for table in reversed(Base.metadata.sorted_tables):
            if table.name in {"permissions", "role_permissions", "roles"}:
                continue
            connection.execute(table.delete())
    yield


@pytest.fixture
def client(engine: Engine) -> Iterator[TestClient]:
    settings = Settings(
        database_url=os.environ["TEST_DATABASE_URL"],
        csrf_secret="test-only-csrf-secret-with-sufficient-length",
    )
    app = create_app(
        settings=settings,
        engine=engine,
        invoice_extractor=EmptyInvoiceExtractor(),
    )
    with TestClient(app, base_url="https://testserver") as test_client:
        yield test_client


def create_test_user(
    engine: Engine,
    username: str,
    password: str = "correct horse battery staple",
    role: UserRole = UserRole.REVIEWER,
) -> User:
    with Session(engine) as session:
        user = User(
            username=username,
            username_normalized=username.strip().casefold(),
            password_hash=hash_password(password),
            role=role,
            is_active=True,
        )
        session.add(user)
        session.commit()
        session.refresh(user)
        return user


@pytest.fixture
def admin_user(engine: Engine) -> User:
    return create_test_user(engine, "admin", role=UserRole.ADMIN)


def login(
    client: TestClient,
    username: str,
    password: str = "correct horse battery staple",
) -> None:
    csrf_response = client.get("/auth/login-csrf")
    assert csrf_response.status_code == 200
    response = client.post(
        "/auth/login",
        json={"username": username, "password": password},
        headers={"X-CSRF-Token": csrf_response.json()["csrf_token"]},
    )
    assert response.status_code == 200


def csrf_headers(client: TestClient) -> dict[str, str]:
    response = client.get("/auth/csrf")
    assert response.status_code == 200
    return {"X-CSRF-Token": response.json()["csrf_token"]}
