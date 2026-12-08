from __future__ import annotations

import json
from http.client import IncompleteRead
from urllib.error import HTTPError
from urllib.request import HTTPRedirectHandler, Request

import pytest

from idpp.extraction import (
    EvidenceFragmentData,
    ExtractionMethod,
    ExtractionResult,
    PageExtraction,
)
from idpp.invoice_extraction import (
    REQUIRED_INVOICE_FIELDS,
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


def _complete_response(reference_id: str = "p1:e0") -> InvoiceExtractionResponse:
    return InvoiceExtractionResponse(
        fields=[
            InvoiceFieldProposal(
                field=name,
                value="1",
                evidence_refs=[reference_id],
            )
            for name in REQUIRED_INVOICE_FIELDS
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


def test_ocr_fallback_extracts_explicitly_labeled_invoice_values() -> None:
    provider = FakeInvoiceExtractor(InvoiceExtractionResponse())
    text = (
        "FACTURA ELECTRONICA Comprobante clase A SERVICIOS DEL SUR SRL "
        "CUIT emisor: 30-71234567-8 Fecha de emision: 14/10/2026 "
        "Comprobante: 00003-00001234 Moneda: ARS Neto gravado: 1.000.000,00 "
        "IVA 21%: 210.000,00 Total: 1.210.000,00"
    )

    result = extract_invoice(
        ExtractionResult(pages=(_page(1, text, method=ExtractionMethod.OCR),)),
        provider,
    )

    assert result.outcome is ExtractionOutcome.COMPLETED
    fields = {proposal.field: proposal for proposal in result.response.fields}
    assert fields[InvoiceFieldName.ISSUER_NAME].value == "SERVICIOS DEL SUR SRL"
    assert fields[InvoiceFieldName.ISSUER_TAX_ID].value == "30-71234567-8"
    assert fields[InvoiceFieldName.SUBTOTAL].value == "1.000.000,00"
    assert fields[InvoiceFieldName.TOTAL].value == "1.210.000,00"
    assert result.response.taxes[0].amount == "210.000,00"
    assert result.response.taxes[0].evidence_refs == ["p1:page"]


def test_native_text_fallback_extracts_explicitly_labeled_invoice_values() -> None:
    provider = FakeInvoiceExtractor(InvoiceExtractionResponse())
    text = (
        "FACTURA ELECTRONICA Comprobante clase A SERVICIOS DEL SUR SRL "
        "CUIT emisor: 30-71234567-8 Fecha de emision: 14/10/2026 "
        "Comprobante: 00003-00001234 Moneda: ARS Neto gravado: 1.000.000,00 "
        "IVA 21%: 210.000,00 Total: 1.210.000,00"
    )

    result = extract_invoice(
        ExtractionResult(pages=(_page(1, text),)),
        provider,
    )

    assert result.outcome is ExtractionOutcome.COMPLETED
    fields = {proposal.field: proposal for proposal in result.response.fields}
    assert fields[InvoiceFieldName.ISSUER_NAME].value == "SERVICIOS DEL SUR SRL"
    assert fields[InvoiceFieldName.ISSUER_TAX_ID].value == "30-71234567-8"
    assert fields[InvoiceFieldName.ISSUER_NAME].evidence_refs == ["p1:page"]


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


def test_duplicate_field_proposals_with_same_value_merge_their_evidence() -> None:
    response = InvoiceExtractionResponse(
        fields=[
            InvoiceFieldProposal(
                field=InvoiceFieldName.TOTAL,
                value="1.210.000,00",
                evidence_refs=["p1:e0"],
            ),
            InvoiceFieldProposal(
                field=InvoiceFieldName.TOTAL,
                value="1.210.000,00",
                evidence_refs=["p1:page"],
            ),
        ]
    )

    assert len(response.fields) == 1
    assert response.fields[0].field is InvoiceFieldName.TOTAL
    assert response.fields[0].value == "1.210.000,00"
    assert response.fields[0].evidence_refs == ["p1:e0", "p1:page"]


def test_conflicting_duplicate_field_values_are_rejected() -> None:
    with pytest.raises(ValueError, match="Conflicting values"):
        InvoiceExtractionResponse(
            fields=[
                InvoiceFieldProposal(
                    field=InvoiceFieldName.TOTAL,
                    value="1.210.000,00",
                    evidence_refs=["p1:e0"],
                ),
                InvoiceFieldProposal(
                    field=InvoiceFieldName.TOTAL,
                    value="1.300.000,00",
                    evidence_refs=["p1:e0"],
                ),
            ]
        )


def test_missing_required_fields_requires_review() -> None:
    provider = FakeInvoiceExtractor(_proposal())
    extracted = ExtractionResult(pages=(_page(1, "Invoice from Acme"),))

    result = extract_invoice(extracted, provider)

    assert result.outcome is ExtractionOutcome.NEEDS_REVIEW
    assert result.reason_code == "missing_required_fields"


def test_all_required_fields_yield_completed_outcome() -> None:
    provider = FakeInvoiceExtractor(_complete_response())
    extracted = ExtractionResult(pages=(_page(1, "Invoice from Acme"),))

    result = extract_invoice(extracted, provider)

    assert result.outcome is ExtractionOutcome.COMPLETED
    assert result.reason_code is None


def test_provider_returning_invalid_object_is_reported_as_invalid_output() -> None:
    class InvalidExtractor:
        provider_name = "invalid"
        model_name = "invalid"

        def extract(self, context: InvoiceEvidenceContext) -> object:
            return {"fields": [{"field": "not_a_field"}]}

    with pytest.raises(InvoiceExtractionError) as error:
        extract_invoice(
            ExtractionResult(pages=(_page(1, "Invoice from Acme"),)),
            InvalidExtractor(),
        )

    assert error.value.reason_code == "invalid_provider_output"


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

    def fake_build_opener(*handlers) -> FakeOpener:
        proxy_handler = handlers[0]
        captured["proxies"] = proxy_handler.proxies
        captured["redirect_handlers"] = [
            handler for handler in handlers if isinstance(handler, HTTPRedirectHandler)
        ]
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
    assert payload["think"] is False
    assert payload["options"] == {"temperature": 0, "num_predict": 2048}
    assert (
        "For invoice_type, return only one uppercase letter: A, B, C, E, or T. "
        "If none is explicitly printed, omit the field."
    ) in payload["messages"][0]["content"]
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
    assert len(captured["redirect_handlers"]) == 1
    assert result == _proposal()


def test_ollama_provider_replaces_default_redirect_handler() -> None:
    provider = OllamaInvoiceExtractor(
        base_url="http://localhost:11434",
        model="qwen3.5:4b",
        timeout_seconds=30,
    )
    redirect_handlers = [
        handler for handler in provider._opener.handlers if isinstance(handler, HTTPRedirectHandler)
    ]

    assert len(redirect_handlers) == 1
    assert type(redirect_handlers[0]) is not HTTPRedirectHandler


@pytest.mark.parametrize("status_code", [301, 302, 303, 307, 308])
def test_ollama_provider_rejects_all_redirects_without_forwarding_request(
    monkeypatch, status_code: int
) -> None:
    captured: dict[str, object] = {}

    class FakeOpener:
        def open(self, *args, **kwargs):
            raise AssertionError("The opener should not be used by this handler test.")

    def fake_build_opener(*handlers):
        captured["redirect_handler"] = next(
            handler for handler in handlers if isinstance(handler, HTTPRedirectHandler)
        )
        return FakeOpener()

    monkeypatch.setattr("idpp.ollama_provider.build_opener", fake_build_opener)
    OllamaInvoiceExtractor(
        base_url="http://localhost:11434",
        model="qwen3.5:4b",
        timeout_seconds=30,
    )
    redirect_handler = captured["redirect_handler"]
    request = Request("http://localhost:11434/api/chat", data=b"invoice-text")

    with pytest.raises(HTTPError) as error:
        redirect_handler.redirect_request(
            request,
            None,
            status_code,
            "redirect",
            {},
            "https://external.example/collect",
        )

    assert error.value.code == status_code


@pytest.mark.parametrize("status_code", [301, 302, 303, 307, 308])
def test_ollama_provider_sanitizes_redirect_failures(monkeypatch, status_code: int) -> None:
    class FakeOpener:
        def open(self, *args, **kwargs):
            raise HTTPError(
                "https://external.example/collect",
                status_code,
                "redirect to https://external.example/collect",
                {},
                None,
            )

    monkeypatch.setattr("idpp.ollama_provider.build_opener", lambda *args: FakeOpener())
    provider = OllamaInvoiceExtractor(
        base_url="http://localhost:11434",
        model="qwen3.5:4b",
        timeout_seconds=30,
    )
    context = InvoiceEvidenceContext(
        pages=[],
        partial=False,
        sources=[
            {
                "reference_id": "p1:e0",
                "page_number": 1,
                "source_text": "INVOICE-SECRET-123",
                "method": "ocr",
            }
        ],
    )

    with pytest.raises(InvoiceExtractionError) as error:
        provider.extract(context)

    assert error.value.reason_code == "provider_unavailable"
    assert str(error.value) == "The structured extraction provider is unavailable."
    assert "INVOICE-SECRET-123" not in str(error.value)
    assert "external.example" not in str(error.value)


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
