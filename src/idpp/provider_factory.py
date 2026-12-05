from __future__ import annotations

from idpp.config import Settings
from idpp.invoice_extraction import InvoiceExtractor
from idpp.ollama_provider import OllamaInvoiceExtractor


def build_invoice_extractor(settings: Settings) -> InvoiceExtractor:
    """Build the invoice extraction provider selected by configuration.

    ``Settings.invoice_provider`` is a closed literal, so an unsupported value is
    rejected when the settings load instead of at request time.
    """
    if settings.invoice_provider == "ollama":
        return OllamaInvoiceExtractor(
            base_url=settings.ollama_base_url,
            model=settings.ollama_model,
            timeout_seconds=settings.ollama_timeout_seconds,
        )
    raise ValueError(f"Unsupported invoice provider: {settings.invoice_provider!r}")
