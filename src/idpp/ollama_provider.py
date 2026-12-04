from __future__ import annotations

import json
from http.client import HTTPException
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, ProxyHandler, Request, build_opener

from pydantic import ValidationError

from idpp.invoice_extraction import (
    InvoiceEvidenceContext,
    InvoiceExtractionError,
    InvoiceExtractionResponse,
)


class _RejectRedirectHandler(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise HTTPError(req.full_url, code, "Ollama redirects are disabled.", headers, fp)


class OllamaInvoiceExtractor:
    provider_name = "ollama"

    def __init__(
        self,
        *,
        base_url: str,
        model: str,
        timeout_seconds: int,
    ) -> None:
        parsed_url = urlsplit(base_url)
        if (
            parsed_url.scheme != "http"
            or parsed_url.hostname not in {"localhost", "127.0.0.1", "::1"}
            or parsed_url.username is not None
            or parsed_url.password is not None
            or parsed_url.query
            or parsed_url.fragment
        ):
            raise ValueError("Ollama must use a local HTTP endpoint.")
        if not model.strip() or timeout_seconds <= 0:
            raise ValueError("Ollama model and timeout must be configured.")
        self._endpoint = f"{base_url.rstrip('/')}/api/chat"
        self._model = model
        self._timeout_seconds = timeout_seconds
        self.model_name = model
        self._opener = build_opener(ProxyHandler({}), _RejectRedirectHandler())

    def extract(self, context: InvoiceEvidenceContext) -> InvoiceExtractionResponse:
        context_payload = {
            "partial": context.partial,
            "pages": [page.model_dump(mode="json") for page in context.pages],
            "sources": [
                {
                    "reference_id": source.reference_id,
                    "page_number": source.page_number,
                    "source_text": source.source_text,
                    "method": source.method,
                }
                for source in context.sources
            ],
        }
        context_json = json.dumps(
            context_payload,
            ensure_ascii=False,
            separators=(",", ":"),
        )
        request_body = json.dumps(
            {
                "model": self._model,
                "messages": [
                    {
                        "role": "system",
                        "content": (
                            "Extract only invoice header and total fields explicitly supported "
                            "by the supplied evidence. Do not infer missing values, make fiscal "
                            "decisions, or extract line items. Cite only supplied reference IDs. "
                            "Return values and tax labels as written in the invoice. For "
                            "invoice_type, return only one uppercase letter: A, B, C, E, or T. "
                            "If none is explicitly printed, omit the field. Do not return page "
                            "numbers, coordinates, or source text."
                        ),
                    },
                    {"role": "user", "content": context_json},
                ],
                "format": InvoiceExtractionResponse.model_json_schema(),
                "think": False,
                "stream": False,
                "options": {"temperature": 0, "num_predict": 2048},
            },
            ensure_ascii=False,
            separators=(",", ":"),
        ).encode("utf-8")
        request = Request(
            self._endpoint,
            data=request_body,
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        try:
            with self._opener.open(request, timeout=self._timeout_seconds) as response:
                body = json.loads(response.read())
            content = body["message"]["content"]
            return InvoiceExtractionResponse.model_validate_json(content)
        except (URLError, TimeoutError, OSError, HTTPException):
            raise InvoiceExtractionError(
                "The structured extraction provider is unavailable."
            ) from None
        except (KeyError, TypeError, ValueError, ValidationError):
            raise InvoiceExtractionError(
                "The provider returned invalid structured output.",
                reason_code="invalid_provider_output",
            ) from None
