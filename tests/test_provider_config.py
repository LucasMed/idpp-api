from __future__ import annotations

import pytest
from pydantic import ValidationError

from idpp.app import create_app
from idpp.config import Settings
from idpp.ollama_provider import OllamaInvoiceExtractor
from idpp.provider_factory import build_invoice_extractor


def _settings(**overrides: object) -> Settings:
    values: dict[str, object] = {
        "database_url": "postgresql+psycopg://idpp:secret@127.0.0.1:55432/idpp",
        "csrf_secret": "test-only-csrf-secret-with-sufficient-length",
        **overrides,
    }
    return Settings(**values)


def test_default_invoice_provider_is_ollama() -> None:
    assert _settings().invoice_provider == "ollama"


def test_unknown_invoice_provider_is_rejected_at_config_load(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("IDPP_INVOICE_PROVIDER", "bogus")

    with pytest.raises(ValidationError):
        _settings()


def test_factory_builds_ollama_extractor_from_settings() -> None:
    settings = _settings(ollama_model="qwen3.5:4b", ollama_timeout_seconds=90)

    extractor = build_invoice_extractor(settings)

    assert isinstance(extractor, OllamaInvoiceExtractor)
    assert extractor.provider_name == "ollama"
    assert extractor.model_name == "qwen3.5:4b"


def test_create_app_builds_extractor_from_factory() -> None:
    app = create_app(settings=_settings())

    assert isinstance(app.state.invoice_extractor, OllamaInvoiceExtractor)
