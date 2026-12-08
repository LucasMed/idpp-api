from __future__ import annotations

import re
from dataclasses import dataclass
from enum import StrEnum
from typing import Protocol

from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

from idpp.extraction import ExtractionResult


class InvoiceFieldName(StrEnum):
    ISSUER_NAME = "issuer_name"
    ISSUER_TAX_ID = "issuer_tax_id"
    INVOICE_TYPE = "invoice_type"
    INVOICE_VARIANT = "invoice_variant"
    POINT_OF_SALE = "point_of_sale"
    INVOICE_NUMBER = "invoice_number"
    ISSUE_DATE = "issue_date"
    SERVICE_DATE = "service_date"
    DUE_DATE = "due_date"
    CURRENCY = "currency"
    SUBTOTAL = "subtotal"
    TAX_TOTAL = "tax_total"
    TOTAL = "total"
    LEGEND = "legend"


class InvoiceFiscalClass(StrEnum):
    A = "A"
    B = "B"
    C = "C"
    E = "E"
    T = "T"


class InvoiceFieldProposal(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    field: InvoiceFieldName
    value: str = Field(min_length=1, max_length=500)
    evidence_refs: list[str] = Field(min_length=1, max_length=16)

    @model_validator(mode="after")
    def evidence_references_are_unique(self) -> InvoiceFieldProposal:
        if len(set(self.evidence_refs)) != len(self.evidence_refs):
            raise ValueError("Evidence references must be unique.")
        if self.field is InvoiceFieldName.INVOICE_TYPE and self.value not in {
            member.value for member in InvoiceFiscalClass
        }:
            raise ValueError("Invoice type must be A, B, C, E, or T.")
        return self


class TaxBreakdownProposal(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    tax_label: str = Field(min_length=1, max_length=120)
    taxable_base: str | None = Field(default=None, max_length=80)
    rate: str | None = Field(default=None, max_length=40)
    amount: str = Field(min_length=1, max_length=80)
    evidence_refs: list[str] = Field(min_length=1, max_length=16)

    @model_validator(mode="after")
    def evidence_references_are_unique(self) -> TaxBreakdownProposal:
        if len(set(self.evidence_refs)) != len(self.evidence_refs):
            raise ValueError("Evidence references must be unique.")
        return self


class InvoiceExtractionResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    fields: list[InvoiceFieldProposal] = Field(default_factory=list, max_length=14)
    taxes: list[TaxBreakdownProposal] = Field(default_factory=list, max_length=20)

    @model_validator(mode="after")
    def merge_duplicate_field_names(self) -> InvoiceExtractionResponse:
        """Merge repeated proposals for the same field name.

        Small local models can emit the same field more than once even though a
        valid response holds a field name at most once. When repeated proposals
        agree on the value we keep a single proposal and union their cited
        evidence. A genuine disagreement is unsafe to resolve automatically, so
        it is rejected and surfaces as invalid provider output.
        """
        merged: dict[InvoiceFieldName, InvoiceFieldProposal] = {}
        for proposal in self.fields:
            existing = merged.get(proposal.field)
            if existing is None:
                merged[proposal.field] = proposal
                continue
            if existing.value != proposal.value:
                raise ValueError("Conflicting values were returned for the same invoice field.")
            references = list(dict.fromkeys([*existing.evidence_refs, *proposal.evidence_refs]))
            merged[proposal.field] = existing.model_copy(update={"evidence_refs": references[:16]})
        if len(merged) != len(self.fields):
            self.fields = list(merged.values())
        return self


class InvoiceEvidenceSource(BaseModel):
    model_config = ConfigDict(extra="forbid")

    reference_id: str
    page_number: int = Field(ge=1)
    source_text: str
    method: str
    coordinates: tuple[float, float, float, float] | None = None


class InvoiceEvidencePage(BaseModel):
    model_config = ConfigDict(extra="forbid")

    page_number: int = Field(ge=1)
    text: str
    method: str
    evidence_refs: list[str]


class InvoiceEvidenceContext(BaseModel):
    model_config = ConfigDict(extra="forbid")

    pages: list[InvoiceEvidencePage]
    sources: list[InvoiceEvidenceSource] = Field(default_factory=list)
    partial: bool


class InvoiceExtractor(Protocol):
    provider_name: str
    model_name: str

    def extract(self, context: InvoiceEvidenceContext) -> InvoiceExtractionResponse: ...


class InvoiceExtractionError(Exception):
    """Structured invoice extraction could not produce a safe result."""

    def __init__(self, message: str, *, reason_code: str = "provider_unavailable") -> None:
        super().__init__(message)
        self.reason_code = reason_code


class ExtractionOutcome(StrEnum):
    COMPLETED = "completed"
    NEEDS_REVIEW = "needs_review"


# Fields an invoice header extraction must contain before it can be considered
# complete without human review. Tune this set for the invoices you process
# (for example, monotributo invoices may legitimately omit subtotal/tax_total).
REQUIRED_INVOICE_FIELDS: frozenset[InvoiceFieldName] = frozenset(
    {
        InvoiceFieldName.ISSUER_NAME,
        InvoiceFieldName.ISSUER_TAX_ID,
        InvoiceFieldName.ISSUE_DATE,
        InvoiceFieldName.SUBTOTAL,
        InvoiceFieldName.TAX_TOTAL,
        InvoiceFieldName.TOTAL,
    }
)


@dataclass(frozen=True)
class InvoiceExtractionResult:
    response: InvoiceExtractionResponse
    outcome: ExtractionOutcome
    reason_code: str | None
    evidence_sources: tuple[InvoiceEvidenceSource, ...]


def extract_invoice(
    extraction: ExtractionResult,
    provider: InvoiceExtractor,
) -> InvoiceExtractionResult:
    context = _build_evidence_context(extraction)
    has_usable_page = any(page.evidence_refs for page in context.pages)
    if not has_usable_page:
        return InvoiceExtractionResult(
            response=InvoiceExtractionResponse(),
            outcome=ExtractionOutcome.NEEDS_REVIEW,
            reason_code="no_usable_page_evidence",
            evidence_sources=tuple(context.sources),
        )

    try:
        response = InvoiceExtractionResponse.model_validate(provider.extract(context))
    except (TypeError, ValidationError):
        raise InvoiceExtractionError(
            "The provider returned invalid structured output.",
            reason_code="invalid_provider_output",
        ) from None
    response = _merge_explicit_labeled_candidates(response, context)
    available_references = {source.reference_id for source in context.sources}
    for proposal in [*response.fields, *response.taxes]:
        if not set(proposal.evidence_refs).issubset(available_references):
            raise InvoiceExtractionError(
                "The provider returned an unknown evidence reference.",
                reason_code="invalid_evidence_reference",
            )

    partial = context.partial or any(not _has_usable_text(page.text) for page in context.pages)
    if not response.fields and not response.taxes:
        return InvoiceExtractionResult(
            response=response,
            outcome=ExtractionOutcome.NEEDS_REVIEW,
            reason_code="no_invoice_candidates",
            evidence_sources=tuple(context.sources),
        )
    if partial:
        return InvoiceExtractionResult(
            response=response,
            outcome=ExtractionOutcome.NEEDS_REVIEW,
            reason_code="partial_page_evidence",
            evidence_sources=tuple(context.sources),
        )
    missing_fields = REQUIRED_INVOICE_FIELDS.difference(
        proposal.field for proposal in response.fields
    )
    if missing_fields:
        return InvoiceExtractionResult(
            response=response,
            outcome=ExtractionOutcome.NEEDS_REVIEW,
            reason_code="missing_required_fields",
            evidence_sources=tuple(context.sources),
        )
    return InvoiceExtractionResult(
        response=response,
        outcome=ExtractionOutcome.COMPLETED,
        reason_code=None,
        evidence_sources=tuple(context.sources),
    )


def _merge_explicit_labeled_candidates(
    response: InvoiceExtractionResponse,
    context: InvoiceEvidenceContext,
) -> InvoiceExtractionResponse:
    """Fill absent fields that are explicitly labeled in extracted page text."""
    field_proposals = {proposal.field: proposal for proposal in response.fields}
    conflicting_fields: set[InvoiceFieldName] = set()
    tax_proposals = list(response.taxes)
    for page in context.pages:
        if not _has_usable_text(page.text):
            continue
        page_reference = f"p{page.page_number}:page"
        for field, value in _explicit_labeled_fields(page.text):
            proposal = InvoiceFieldProposal(
                field=field,
                value=value,
                evidence_refs=[page_reference],
            )
            existing = field_proposals.get(field)
            if existing is not None and existing.value != value:
                conflicting_fields.add(field)
            elif existing is None and field not in conflicting_fields:
                field_proposals[field] = proposal
        for tax in _explicit_labeled_taxes(page.text, page_reference):
            if not any(
                existing.tax_label == tax.tax_label and existing.amount == tax.amount
                for existing in tax_proposals
            ):
                tax_proposals.append(tax)

    for field in conflicting_fields:
        field_proposals.pop(field, None)
    return response.model_copy(
        update={
            "fields": list(field_proposals.values()),
            "taxes": tax_proposals,
        }
    )


def _explicit_labeled_fields(text: str) -> list[tuple[InvoiceFieldName, str]]:
    patterns = (
        (InvoiceFieldName.INVOICE_TYPE, r"\bclase\s+([A-E])\b"),
        (
            InvoiceFieldName.ISSUER_NAME,
            r"\bComprobante\s+clase\s+[A-E]\s+(.+?)\s+CUIT(?:\s+emisor)?\s*:",
        ),
        (
            InvoiceFieldName.ISSUER_TAX_ID,
            r"\bCUIT\s+emisor\s*:\s*([0-9][0-9-]{6,})",
        ),
        (
            InvoiceFieldName.ISSUE_DATE,
            r"\bFecha\s+de\s+emisi[oó]n\s*:\s*(\d{2}/\d{2}/\d{4})",
        ),
        (
            InvoiceFieldName.INVOICE_NUMBER,
            r"\bComprobante\s*:\s*([0-9]{4,5}-[0-9]{4,8})",
        ),
        (InvoiceFieldName.CURRENCY, r"\bMoneda\s*:\s*([A-Z]{3})\b"),
        (InvoiceFieldName.SUBTOTAL, r"\bNeto\s+gravado\s*:\s*([0-9][0-9.,]*)"),
        (
            InvoiceFieldName.TAX_TOTAL,
            r"\bIVA\s*(?:\d{1,2})?\s*%\s*:\s*([0-9][0-9.,]*)",
        ),
        (InvoiceFieldName.TOTAL, r"\bTotal\s*:\s*([0-9][0-9.,]*)"),
    )
    fields = []
    for field, pattern in patterns:
        match = re.search(pattern, text, flags=re.IGNORECASE)
        if match:
            fields.append((field, match.group(1).strip()))
    return fields


def _explicit_labeled_taxes(text: str, page_reference: str) -> list[TaxBreakdownProposal]:
    taxes = []
    for match in re.finditer(
        r"\bIVA\s*(?P<rate>\d{1,2})?\s*%\s*:\s*(?P<amount>[0-9][0-9.,]*)",
        text,
        flags=re.IGNORECASE,
    ):
        rate = match.group("rate")
        taxes.append(
            TaxBreakdownProposal(
                tax_label=f"IVA {rate}%" if rate else "IVA",
                rate=f"{rate}%" if rate else None,
                amount=match.group("amount"),
                evidence_refs=[page_reference],
            )
        )
    return taxes


def review_invoice_extraction(
    extraction: ExtractionResult,
    *,
    reason_code: str,
) -> InvoiceExtractionResult:
    context = _build_evidence_context(extraction)
    return InvoiceExtractionResult(
        response=InvoiceExtractionResponse(),
        outcome=ExtractionOutcome.NEEDS_REVIEW,
        reason_code=reason_code,
        evidence_sources=tuple(context.sources),
    )


def invoice_extraction_payload(result: InvoiceExtractionResult) -> dict[str, object]:
    proposals = [*result.response.fields, *result.response.taxes]
    cited_ids = {reference for proposal in proposals for reference in proposal.evidence_refs}
    return {
        "outcome": result.outcome.value,
        "reason_code": result.reason_code,
        "fields": [proposal.model_dump(mode="json") for proposal in result.response.fields],
        "taxes": [proposal.model_dump(mode="json") for proposal in result.response.taxes],
        "evidence": [
            source.model_dump(mode="json")
            for source in result.evidence_sources
            if source.reference_id in cited_ids
        ],
    }


def _build_evidence_context(extraction: ExtractionResult) -> InvoiceEvidenceContext:
    pages: list[InvoiceEvidencePage] = []
    sources: list[InvoiceEvidenceSource] = []
    for page in extraction.pages:
        page_refs: list[str] = []
        page_text = page.text if _has_usable_text(page.text) else ""
        if page_text:
            page_reference = f"p{page.page_number}:page"
            page_refs.append(page_reference)
            sources.append(
                InvoiceEvidenceSource(
                    reference_id=page_reference,
                    page_number=page.page_number,
                    source_text=page_text,
                    method=page.method.value,
                )
            )
        for index, fragment in enumerate(page.evidence):
            if not _has_usable_text(fragment.text):
                continue
            reference = f"p{page.page_number}:e{index}"
            page_refs.append(reference)
            sources.append(
                InvoiceEvidenceSource(
                    reference_id=reference,
                    page_number=page.page_number,
                    source_text=fragment.text,
                    method=fragment.method.value,
                    coordinates=fragment.coordinates,
                )
            )
        pages.append(
            InvoiceEvidencePage(
                page_number=page.page_number,
                text=page_text,
                method=page.method.value,
                evidence_refs=page_refs,
            )
        )
    return InvoiceEvidenceContext(
        pages=pages,
        sources=sources,
        partial=(
            extraction.needs_review
            or any(not _has_usable_text(page.text) for page in extraction.pages)
        ),
    )


def _has_usable_text(text: str) -> bool:
    return any(character.isalnum() for character in text)
