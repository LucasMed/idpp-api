from __future__ import annotations

import json
from http.client import IncompleteRead
from urllib.request import Request

import pytest

from idpp.extraction import (
    EvidenceFragmentData,
    ExtractionMethod,
    ExtractionResult,
    PageExtraction,
)
from idpp.invoice_extraction import (
    ExtractionOutcome,
    InvoiceEvidenceContext,
    InvoiceExtractionError,
    InvoiceExtractionResponse,
    InvoiceFieldName,
    InvoiceFieldProposal,
    extract_invoice,
)
from idpp.ollama_provider import OllamaInvoiceExtractor


class FakeInvoiceExtractor:
    def __init__(self, response: InvoiceExtractionResponse) -> None:
        self.response = response
        self.context: InvoiceEvidenceContext | None = None

    def extract(self, context: InvoiceEvidenceContext) -> InvoiceExtractionResponse:
        self.context = context
        return self.response


def _proposal(reference_id: str = "p1:e0") -> InvoiceExtractionResponse:
    return InvoiceExtractionResponse(
        fields=[
            InvoiceFieldProposal(
                field=InvoiceFieldName.ISSUER_NAME,
                value="Acme",
                evidence_refs=[reference_id],
            )
        ]
    )


def _page(
    number: int,
    text: str,
    *,
    method: ExtractionMethod = ExtractionMethod.PDF_TEXT,
) -> PageExtraction:
    evidence = (EvidenceFragmentData(text=text, method=method),) if text else ()
    return PageExtraction(
        page_number=number,
        text=text,
        method=method,
        engine="test-engine",
        engine_version="1",
        evidence=evidence,
    )


def test_partial_page_evidence_yields_review_outcome_and_keeps_citations() -> None:
    provider = FakeInvoiceExtractor(_proposal())
    extracted = ExtractionResult(
        pages=(_page(1, "Invoice from Acme"), _page(2, "")),
    )

    result = extract_invoice(extracted, provider)

    assert result.outcome is ExtractionOutcome.NEEDS_REVIEW
    assert result.reason_code == "partial_page_evidence"
    assert provider.context is not None
    assert provider.context.partial is True
    assert [page.page_number for page in provider.context.pages] == [1, 2]
    assert result.response.fields[0].evidence_refs == ["p1:e0"]


def test_no_usable_page_evidence_skips_provider_and_returns_review_outcome() -> None:
    provider = FakeInvoiceExtractor(_proposal())

    result = extract_invoice(ExtractionResult(pages=(_page(1, ""),), needs_review=True), provider)

    assert result.outcome is ExtractionOutcome.NEEDS_REVIEW
    assert result.reason_code == "no_usable_page_evidence"
    assert provider.context is None
    assert result.response.fields == []


def test_provider_cannot_cite_evidence_outside_the_processing_run() -> None:
    provider = FakeInvoiceExtractor(_proposal("p9:e0"))
    extracted = ExtractionResult(pages=(_page(1, "Invoice from Acme"),))

    with pytest.raises(InvoiceExtractionError, match="evidence reference"):
        extract_invoice(extracted, provider)


def test_invoice_type_proposal_is_limited_to_supported_classes() -> None:
    with pytest.raises(ValueError, match="A, B, C, E, or T"):
        InvoiceFieldProposal(
            field=InvoiceFieldName.INVOICE_TYPE,
            value="M",
            evidence_refs=["p1:e0"],
        )


def test_empty_provider_output_requires_review() -> None:
    provider = FakeInvoiceExtractor(InvoiceExtractionResponse())

    result = extract_invoice(
        ExtractionResult(pages=(_page(1, "Invoice without readable fields"),)),
        provider,
    )

    assert result.outcome is ExtractionOutcome.NEEDS_REVIEW
    assert result.reason_code == "no_invoice_candidates"


def test_punctuation_only_page_has_no_citable_evidence() -> None:
    provider = FakeInvoiceExtractor(_proposal())
    extracted = ExtractionResult(
        pages=(_page(1, "Invoice from Acme"), _page(2, "---")),
    )

    result = extract_invoice(extracted, provider)

    assert result.outcome is ExtractionOutcome.NEEDS_REVIEW
    assert provider.context is not None
    assert provider.context.pages[1].text == ""
    assert provider.context.pages[1].evidence_refs == []


def test_ollama_provider_uses_pydantic_schema_and_validates_model_json(monkeypatch) -> None:
    response_content = _proposal().model_dump_json()
    captured: dict[str, object] = {}

    class FakeResponse:
        def __enter__(self) -> FakeResponse:
            return self

        def __exit__(self, *args: object) -> None:
            return None

        def read(self) -> bytes:
            return json.dumps({"message": {"content": response_content}}).encode()

    class FakeOpener:
        def open(self, request: Request, *, timeout: float) -> FakeResponse:
            captured["request"] = request
            captured["timeout"] = timeout
            return FakeResponse()

    def fake_build_opener(proxy_handler) -> FakeOpener:
        captured["proxies"] = proxy_handler.proxies
        return FakeOpener()

    monkeypatch.setattr("idpp.ollama_provider.build_opener", fake_build_opener)
    provider = OllamaInvoiceExtractor(
        base_url="http://localhost:11434",
        model="qwen3.5:4b",
        timeout_seconds=30,
    )

    result = provider.extract(
        InvoiceEvidenceContext(
            pages=[],
            partial=False,
            sources=[
                {
                    "reference_id": "p1:e0",
                    "page_number": 1,
                    "source_text": "invoice",
                    "method": "ocr",
                    "coordinates": (0.1, 0.2, 0.3, 0.4),
                }
            ],
        )
    )

    request = captured["request"]
    assert isinstance(request, Request)
    payload = json.loads(request.data)
    assert request.full_url == "http://localhost:11434/api/chat"
    assert payload["model"] == "qwen3.5:4b"
    assert payload["stream"] is False
    assert payload["format"] == InvoiceExtractionResponse.model_json_schema()
    user_context = json.loads(payload["messages"][1]["content"])
    assert user_context["sources"] == [
        {
            "reference_id": "p1:e0",
            "page_number": 1,
            "source_text": "invoice",
            "method": "ocr",
        }
    ]
    assert captured["timeout"] == 30
    assert captured["proxies"] == {}
    assert result == _proposal()


def test_ollama_provider_sanitizes_invalid_response(monkeypatch) -> None:
    class FakeResponse:
        def __enter__(self) -> FakeResponse:
            return self

        def __exit__(self, *args: object) -> None:
            return None

        def read(self) -> bytes:
            return b'{"message":{"content":"not-json"}}'

    class FakeOpener:
        def open(self, *args, **kwargs) -> FakeResponse:
            return FakeResponse()

    monkeypatch.setattr("idpp.ollama_provider.build_opener", lambda *args: FakeOpener())
    provider = OllamaInvoiceExtractor(
        base_url="http://localhost:11434",
        model="qwen3.5:4b",
        timeout_seconds=30,
    )

    with pytest.raises(InvoiceExtractionError, match="structured output"):
        provider.extract(InvoiceEvidenceContext(pages=(), partial=False))


def test_ollama_provider_sanitizes_truncated_http_response(monkeypatch) -> None:
    class FakeOpener:
        def open(self, *args, **kwargs):
            raise IncompleteRead(b"partial", 10)

    monkeypatch.setattr("idpp.ollama_provider.build_opener", lambda *args: FakeOpener())
    provider = OllamaInvoiceExtractor(
        base_url="http://localhost:11434",
        model="qwen3.5:4b",
        timeout_seconds=30,
    )

    with pytest.raises(InvoiceExtractionError, match="provider is unavailable"):
        provider.extract(InvoiceEvidenceContext(pages=(), partial=False))


def test_ollama_provider_rejects_non_loopback_endpoints() -> None:
    with pytest.raises(ValueError, match="local HTTP endpoint"):
        OllamaInvoiceExtractor(
            base_url="http://model-service.internal:11434",
            model="qwen3.5:4b",
            timeout_seconds=30,
        )
