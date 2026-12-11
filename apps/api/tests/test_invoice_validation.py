from __future__ import annotations

from decimal import Decimal

import pytest

from idpp.invoice_extraction import (
    ExtractionOutcome,
    InvoiceExtractionResponse,
    InvoiceExtractionResult,
    InvoiceFieldName,
    InvoiceFieldProposal,
    TaxBreakdownProposal,
)
from idpp.invoice_validation import (
    AMOUNT_MISMATCH,
    FUTURE_ISSUE_DATE,
    INVALID_AMOUNT_FORMAT,
    INVALID_INVOICE_TYPE,
    MISSING_REQUIRED_FIELD,
    MISSING_REQUIRED_FIELDS,
    NO_INVOICE_CANDIDATES,
    PARTIAL_PAGE_EVIDENCE,
    TAX_TOTAL_MISMATCH,
    VALIDATION_FAILED,
    FieldSource,
    InvoiceFieldState,
    InvoiceValidation,
    apply_human_correction,
    canonical_amount,
    parse_invoice_amount,
    validate_field_value,
    validate_invoice_result,
    validation_payload,
)

BASE_FIELDS: dict[InvoiceFieldName, str] = {
    InvoiceFieldName.ISSUER_NAME: "Acme SA",
    InvoiceFieldName.ISSUER_TAX_ID: "30-12345678-9",
    InvoiceFieldName.ISSUE_DATE: "2026-12-01",
    InvoiceFieldName.SUBTOTAL: "100.00",
    InvoiceFieldName.TAX_TOTAL: "21.00",
    InvoiceFieldName.TOTAL: "121.00",
}


def _field_proposal(name: InvoiceFieldName, value: str) -> InvoiceFieldProposal:
    return InvoiceFieldProposal(field=name, value=value, evidence_refs=["p1:e0"])


def _result(
    fields: dict[InvoiceFieldName, str] | None = None,
    *,
    taxes: list[TaxBreakdownProposal] | None = None,
    reason_code: str | None = None,
) -> InvoiceExtractionResult:
    selected = BASE_FIELDS if fields is None else fields
    return InvoiceExtractionResult(
        response=InvoiceExtractionResponse(
            fields=[_field_proposal(name, value) for name, value in selected.items()],
            taxes=taxes or [],
        ),
        outcome=ExtractionOutcome.COMPLETED,
        reason_code=reason_code,
        evidence_sources=(),
    )


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("100", Decimal("100")),
        ("1.234,56", Decimal("1234.56")),
        ("1,234.56", Decimal("1234.56")),
        ("1.234.567", Decimal("1234567")),
        ("1,234,567", Decimal("1234567")),
        ("1,50", Decimal("1.50")),
        ("1.500", Decimal("1500")),
        ("$ 1.234,56", Decimal("1234.56")),
        ("ARS 12.345,67", Decimal("12345.67")),
        ("USD 1,234.56", Decimal("1234.56")),
    ],
)
def test_parse_invoice_amount_accepts_argentine_and_us_notation(
    raw: str, expected: Decimal
) -> None:
    assert parse_invoice_amount(raw) == expected


@pytest.mark.parametrize(
    "raw",
    ["", "   ", "abc", "-100", "1.2345", "12.34.56", "1,2,3", "1.2,3", "1.234.56"],
)
def test_parse_invoice_amount_rejects_invalid_values(raw: str) -> None:
    assert parse_invoice_amount(raw) is None


def test_canonical_amount_rounds_half_up_to_two_decimals() -> None:
    assert canonical_amount(Decimal("1234.5")) == "1234.50"
    assert canonical_amount(Decimal("0.005")) == "0.01"


def test_validate_field_value_accepts_valid_invoice_type() -> None:
    validated = validate_field_value(InvoiceFieldName.INVOICE_TYPE, "a", ())

    assert validated.state is InvoiceFieldState.ACCEPTED
    assert validated.validated_value == "A"


def test_validate_field_value_flags_unknown_invoice_type() -> None:
    validated = validate_field_value(InvoiceFieldName.INVOICE_TYPE, "Z", ())

    assert validated.state is InvoiceFieldState.NEEDS_REVIEW
    assert validated.reason_code == INVALID_INVOICE_TYPE


def test_validate_field_value_canonicalizes_money_amount() -> None:
    validated = validate_field_value(InvoiceFieldName.SUBTOTAL, "1.234,56", ("p1:e0",))

    assert validated.state is InvoiceFieldState.ACCEPTED
    assert validated.validated_value == "1234.56"
    assert validated.evidence_refs == ("p1:e0",)


def test_validate_field_value_flags_invalid_amount_format() -> None:
    validated = validate_field_value(InvoiceFieldName.TOTAL, "not-a-number", ())

    assert validated.state is InvoiceFieldState.NEEDS_REVIEW
    assert validated.reason_code == INVALID_AMOUNT_FORMAT


def test_validate_field_value_rejects_future_issue_date() -> None:
    validated = validate_field_value(InvoiceFieldName.ISSUE_DATE, "31/12/2999", ())

    assert validated.state is InvoiceFieldState.NEEDS_REVIEW
    assert validated.reason_code == FUTURE_ISSUE_DATE


def test_validate_invoice_result_completes_when_coherent_and_complete() -> None:
    validation = validate_invoice_result(_result())

    assert validation.outcome is ExtractionOutcome.COMPLETED
    assert validation.issue_reason_code is None
    assert all(item.state is InvoiceFieldState.ACCEPTED for item in validation.fields)


def test_validate_invoice_result_reports_missing_required_fields() -> None:
    fields = dict(BASE_FIELDS)
    del fields[InvoiceFieldName.ISSUER_TAX_ID]

    validation = validate_invoice_result(_result(fields))

    assert validation.outcome is ExtractionOutcome.NEEDS_REVIEW
    assert validation.issue_reason_code == MISSING_REQUIRED_FIELDS
    missing = next(
        item for item in validation.fields if item.field is InvoiceFieldName.ISSUER_TAX_ID
    )
    assert missing.state is InvoiceFieldState.NOT_FOUND
    assert missing.reason_code == MISSING_REQUIRED_FIELD


def test_validation_payload_summarizes_missing_and_required_fields() -> None:
    fields = dict(BASE_FIELDS)
    del fields[InvoiceFieldName.ISSUER_TAX_ID]
    fields[InvoiceFieldName.CURRENCY] = "ARS"

    payload = validation_payload(validate_invoice_result(_result(fields)))

    assert payload["required_fields"] == [
        "issue_date",
        "issuer_name",
        "issuer_tax_id",
        "subtotal",
        "tax_total",
        "total",
    ]
    assert payload["missing_fields"] == [{"field": "issuer_tax_id", "required": True}]
    assert payload["needs_review_fields"] == []
    field_states = {field["field"]: field for field in payload["fields"]}
    assert field_states["issuer_tax_id"]["required"] is True
    assert field_states["issuer_tax_id"]["state"] == "not_found"
    assert field_states["issuer_name"]["required"] is True
    assert field_states["currency"]["required"] is False


def test_validation_payload_lists_fields_obtained_but_needing_review() -> None:
    fields = dict(BASE_FIELDS)
    fields[InvoiceFieldName.TOTAL] = "130.00"

    payload = validation_payload(validate_invoice_result(_result(fields)))

    review_fields = {item["field"]: item for item in payload["needs_review_fields"]}
    assert review_fields["total"]["reason_code"] == AMOUNT_MISMATCH
    assert review_fields["total"]["required"] is True
    assert payload["missing_fields"] == []


def test_validate_invoice_result_flags_incoherent_amounts() -> None:
    fields = dict(BASE_FIELDS)
    fields[InvoiceFieldName.TOTAL] = "130.00"

    validation = validate_invoice_result(_result(fields))

    assert validation.outcome is ExtractionOutcome.NEEDS_REVIEW
    assert validation.issue_reason_code == VALIDATION_FAILED
    money_fields = [
        item
        for item in validation.fields
        if item.field
        in {
            InvoiceFieldName.SUBTOTAL,
            InvoiceFieldName.TAX_TOTAL,
            InvoiceFieldName.TOTAL,
        }
    ]
    assert all(item.state is InvoiceFieldState.NEEDS_REVIEW for item in money_fields)
    assert all(item.reason_code == AMOUNT_MISMATCH for item in money_fields)


def test_validate_invoice_result_flags_tax_sum_mismatch() -> None:
    taxes = [
        TaxBreakdownProposal(
            tax_label="IVA 21%",
            taxable_base="100.00",
            rate="21",
            amount="19.00",
            evidence_refs=["p1:e0"],
        )
    ]

    validation = validate_invoice_result(_result(taxes=taxes))

    assert validation.outcome is ExtractionOutcome.NEEDS_REVIEW
    assert validation.issue_reason_code == VALIDATION_FAILED
    assert all(item.reason_code == TAX_TOTAL_MISMATCH for item in validation.taxes)


def test_validate_invoice_result_requires_review_without_candidates() -> None:
    validation = validate_invoice_result(_result({}))

    assert validation.outcome is ExtractionOutcome.NEEDS_REVIEW
    assert validation.issue_reason_code == NO_INVOICE_CANDIDATES


def test_validate_invoice_result_passes_through_blocking_extraction_reason() -> None:
    validation = validate_invoice_result(_result({}, reason_code="provider_unavailable"))

    assert validation.outcome is ExtractionOutcome.NEEDS_REVIEW
    assert validation.issue_reason_code == "provider_unavailable"


def test_validation_payload_suggests_missing_money_fields_from_tax_breakdown() -> None:
    taxes = [
        TaxBreakdownProposal(
            tax_label="IVA 21%",
            taxable_base="1.000.000,00",
            rate="21%",
            amount="210.000,00",
            evidence_refs=["p1:e20", "p1:e21"],
        )
    ]

    payload = validation_payload(validate_invoice_result(_result({}, taxes=taxes)))

    suggestions = {item["field"]: item.get("suggestion") for item in payload["missing_fields"]}
    assert suggestions["subtotal"] == {
        "value": "1000000.00",
        "basis": "tax_breakdown_taxable_base_sum",
        "based_on": ["tax:0"],
        "evidence_refs": ["p1:e20", "p1:e21"],
    }
    assert suggestions["tax_total"] == {
        "value": "210000.00",
        "basis": "tax_breakdown_amount_sum",
        "based_on": ["tax:0"],
        "evidence_refs": ["p1:e20", "p1:e21"],
    }
    assert suggestions["total"] == {
        "value": "1210000.00",
        "basis": "subtotal_plus_tax_total",
        "based_on": ["subtotal", "tax_total"],
        "evidence_refs": ["p1:e20", "p1:e21"],
    }
    assert suggestions["issuer_name"] is None
    assert suggestions["issuer_tax_id"] is None
    assert suggestions["issue_date"] is None


def test_validation_payload_withholds_suggestions_when_tax_needs_review() -> None:
    taxes = [
        TaxBreakdownProposal(
            tax_label="IVA 21%",
            taxable_base="1.000.000,00",
            rate="21%",
            amount="no-es-un-monto",
            evidence_refs=["p1:e20"],
        )
    ]

    payload = validation_payload(validate_invoice_result(_result({}, taxes=taxes)))

    assert all("suggestion" not in item for item in payload["missing_fields"])


def test_apply_human_correction_can_record_derived_source() -> None:
    fields = dict(BASE_FIELDS)
    del fields[InvoiceFieldName.SUBTOTAL]
    validation = validate_invoice_result(_result(fields))

    corrected = apply_human_correction(
        validation,
        InvoiceFieldName.SUBTOTAL,
        "100.00",
        source=FieldSource.DERIVED_ACCEPTED,
    )

    field = next(item for item in corrected.fields if item.field is InvoiceFieldName.SUBTOTAL)
    assert field.state is InvoiceFieldState.ACCEPTED
    assert field.source is FieldSource.DERIVED_ACCEPTED


def test_apply_human_correction_updates_state_and_source() -> None:
    fields = dict(BASE_FIELDS)
    del fields[InvoiceFieldName.ISSUER_TAX_ID]
    validation = validate_invoice_result(_result(fields))

    corrected = apply_human_correction(validation, InvoiceFieldName.ISSUER_TAX_ID, "30-99999999-9")

    assert corrected.outcome is ExtractionOutcome.COMPLETED
    field = next(item for item in corrected.fields if item.field is InvoiceFieldName.ISSUER_TAX_ID)
    assert field.state is InvoiceFieldState.ACCEPTED
    assert field.validated_value == "30-99999999-9"
    assert field.source is FieldSource.HUMAN


@pytest.mark.parametrize("reason_code", [PARTIAL_PAGE_EVIDENCE, NO_INVOICE_CANDIDATES])
def test_apply_human_correction_clears_document_reason_when_validation_completes(
    reason_code: str,
) -> None:
    fields = dict(BASE_FIELDS)
    del fields[InvoiceFieldName.ISSUER_TAX_ID]
    extracted = validate_invoice_result(_result(fields))
    parent = InvoiceValidation(
        fields=extracted.fields,
        taxes=extracted.taxes,
        issue_reason_code=reason_code,
    )

    corrected = apply_human_correction(parent, InvoiceFieldName.ISSUER_TAX_ID, "30-99999999-9")

    assert corrected.issue_reason_code is None
    assert corrected.outcome is ExtractionOutcome.COMPLETED


@pytest.mark.parametrize("reason_code", [PARTIAL_PAGE_EVIDENCE, NO_INVOICE_CANDIDATES])
def test_apply_human_correction_keeps_document_reason_while_required_fields_are_missing(
    reason_code: str,
) -> None:
    fields = dict(BASE_FIELDS)
    del fields[InvoiceFieldName.ISSUER_TAX_ID]
    del fields[InvoiceFieldName.ISSUE_DATE]
    extracted = validate_invoice_result(_result(fields))
    parent = InvoiceValidation(
        fields=extracted.fields,
        taxes=extracted.taxes,
        issue_reason_code=reason_code,
    )

    corrected = apply_human_correction(parent, InvoiceFieldName.ISSUER_TAX_ID, "30-99999999-9")

    assert corrected.issue_reason_code == reason_code
    assert corrected.outcome is ExtractionOutcome.NEEDS_REVIEW


def test_apply_human_correction_requires_a_value() -> None:
    validation = validate_invoice_result(_result())

    with pytest.raises(ValueError):
        apply_human_correction(validation, InvoiceFieldName.ISSUER_NAME, "   ")
