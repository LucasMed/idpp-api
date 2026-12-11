from __future__ import annotations

import re
from dataclasses import dataclass, replace
from datetime import date, datetime
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from enum import StrEnum

from idpp.invoice_extraction import (
    REQUIRED_INVOICE_FIELDS,
    ExtractionOutcome,
    InvoiceExtractionResult,
    InvoiceFieldName,
    InvoiceFiscalClass,
    TaxBreakdownProposal,
)

VALIDATION_CANONICALIZATION_VERSION = "invoice-validation-v1"

MONEY_FIELDS = frozenset(
    {
        InvoiceFieldName.SUBTOTAL,
        InvoiceFieldName.TAX_TOTAL,
        InvoiceFieldName.TOTAL,
    }
)
INVOICE_TYPE_VALUES = frozenset(member.value for member in InvoiceFiscalClass)
_CURRENCY_PREFIX = re.compile(r"^(?:ARS|USD|EUR|\$)\s*", re.IGNORECASE)

# Reason codes recorded per field or tax proposal.
INVALID_AMOUNT_FORMAT = "invalid_amount_format"
INVALID_INVOICE_TYPE = "invalid_invoice_type"
FUTURE_ISSUE_DATE = "future_issue_date"
AMOUNT_MISMATCH = "amount_mismatch"
TAX_TOTAL_MISMATCH = "tax_total_mismatch"
MISSING_REQUIRED_FIELD = "missing_required_field"

# Document-level reason codes.
NO_INVOICE_CANDIDATES = "no_invoice_candidates"
PARTIAL_PAGE_EVIDENCE = "partial_page_evidence"
MISSING_REQUIRED_FIELDS = "missing_required_fields"
VALIDATION_FAILED = "validation_failed"

# Deterministic derivations used to suggest missing monetary fields.
SUGGESTION_TAXABLE_BASE_SUM = "tax_breakdown_taxable_base_sum"
SUGGESTION_TAX_AMOUNT_SUM = "tax_breakdown_amount_sum"
SUGGESTION_SUBTOTAL_PLUS_TAX_TOTAL = "subtotal_plus_tax_total"

# Extraction outcomes that already block acceptance before field validation.
BLOCKING_EXTRACTION_REASONS = frozenset(
    {
        "no_usable_page_evidence",
        "invalid_provider_output",
        "invalid_evidence_reference",
        "provider_unavailable",
    }
)

# Keep source-extraction blockers while corrected fields still leave validation
# incomplete; a fully validated, reviewer-confirmed correction can clear them.
CORRECTION_PRESERVED_REASONS = frozenset(
    {NO_INVOICE_CANDIDATES, PARTIAL_PAGE_EVIDENCE, *BLOCKING_EXTRACTION_REASONS}
)


class InvoiceFieldState(StrEnum):
    ACCEPTED = "accepted"
    NEEDS_REVIEW = "needs_review"
    NOT_FOUND = "not_found"


class FieldSource(StrEnum):
    PROVIDER = "provider"
    HUMAN = "human"
    DERIVED_ACCEPTED = "derived_accepted"


@dataclass(frozen=True)
class ValidatedInvoiceField:
    field: InvoiceFieldName
    value: str | None
    validated_value: str | None
    state: InvoiceFieldState
    reason_code: str | None
    evidence_refs: tuple[str, ...]
    source: FieldSource = FieldSource.PROVIDER


@dataclass(frozen=True)
class ValidatedTax:
    tax_index: int
    tax_label: str
    taxable_base: str | None
    rate: str | None
    amount: str
    validated_amount: str | None
    state: InvoiceFieldState
    reason_code: str | None
    evidence_refs: tuple[str, ...]
    source: FieldSource = FieldSource.PROVIDER


@dataclass(frozen=True)
class InvoiceValidation:
    fields: tuple[ValidatedInvoiceField, ...]
    taxes: tuple[ValidatedTax, ...]
    issue_reason_code: str | None

    @property
    def outcome(self) -> ExtractionOutcome:
        if self.issue_reason_code is None:
            return ExtractionOutcome.COMPLETED
        return ExtractionOutcome.NEEDS_REVIEW


def parse_invoice_amount(value: str) -> Decimal | None:
    """Parse a monetary value written in Argentine or US notation.

    A value with both separators uses the last one as the decimal separator.
    A single separator followed by exactly three digits is read as a thousands
    grouping; one or two trailing digits are read as a decimal fraction. A
    leading currency marker (``$``, ``ARS``, ``USD`` or ``EUR``) and spaces are
    ignored. Negative values are rejected because invoice totals are never
    negative in this flow.
    """

    text = value.strip().replace(" ", "").replace("\u00a0", "")
    text = _CURRENCY_PREFIX.sub("", text)
    if not text or text.startswith("-"):
        return None
    if any(character not in "0123456789.," for character in text):
        return None
    if not any(character.isdigit() for character in text):
        return None

    last_dot = text.rfind(".")
    last_comma = text.rfind(",")
    if last_dot != -1 and last_comma != -1:
        decimal_separator = "." if last_dot > last_comma else ","
        grouping_separator = "," if decimal_separator == "." else "."
        integer_part, _, fraction = text.rpartition(decimal_separator)
        if grouping_separator in fraction:
            return None
        if not _valid_integer_part(integer_part, grouping_separator):
            return None
        if not _is_valid_fraction(fraction, maximum_digits=2):
            return None
        return _decimal_from_parts(integer_part.replace(grouping_separator, ""), fraction)

    if last_dot == -1 and last_comma == -1:
        return Decimal(text) if text.isdigit() else None

    separator = "." if last_dot != -1 else ","
    integer_part, _, fraction = text.rpartition(separator)
    if not fraction.isdigit() or not integer_part:
        return None
    if separator in integer_part:
        # Two or more grouping separators are only unambiguous as an integer
        # amount such as "1.234.567" or "1,234,567".
        if len(fraction) != 3 or not _valid_integer_part(text, separator):
            return None
        return Decimal(text.replace(separator, ""))
    if not integer_part.isdigit():
        return None
    if len(fraction) == 3:
        return Decimal(integer_part + fraction)
    if not _is_valid_fraction(fraction, maximum_digits=2):
        return None
    return _decimal_from_parts(integer_part, fraction)


def canonical_amount(amount: Decimal) -> str | None:
    try:
        rounded = amount.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    except InvalidOperation:
        return None
    return f"{rounded:.2f}"


def validate_field_value(
    field: InvoiceFieldName,
    value: str,
    evidence_refs: tuple[str, ...],
    *,
    source: FieldSource = FieldSource.PROVIDER,
) -> ValidatedInvoiceField:
    text = value.strip()
    if not text:
        return ValidatedInvoiceField(
            field=field,
            value=None,
            validated_value=None,
            state=InvoiceFieldState.NOT_FOUND,
            reason_code=MISSING_REQUIRED_FIELD,
            evidence_refs=evidence_refs,
            source=source,
        )

    if field is InvoiceFieldName.INVOICE_TYPE:
        normalized = text.upper()
        if normalized in INVOICE_TYPE_VALUES:
            return _accepted_field(field, text, normalized, evidence_refs, source)
        return ValidatedInvoiceField(
            field=field,
            value=text,
            validated_value=None,
            state=InvoiceFieldState.NEEDS_REVIEW,
            reason_code=INVALID_INVOICE_TYPE,
            evidence_refs=evidence_refs,
            source=source,
        )

    if field is InvoiceFieldName.ISSUE_DATE:
        parsed_date = _parse_invoice_date(text)
        if parsed_date is not None and parsed_date > date.today():
            return ValidatedInvoiceField(
                field=field,
                value=text,
                validated_value=None,
                state=InvoiceFieldState.NEEDS_REVIEW,
                reason_code=FUTURE_ISSUE_DATE,
                evidence_refs=evidence_refs,
                source=source,
            )
        return _accepted_field(field, text, text, evidence_refs, source)

    if field in MONEY_FIELDS:
        amount = parse_invoice_amount(text)
        validated = canonical_amount(amount) if amount is not None else None
        if validated is None:
            return ValidatedInvoiceField(
                field=field,
                value=text,
                validated_value=None,
                state=InvoiceFieldState.NEEDS_REVIEW,
                reason_code=INVALID_AMOUNT_FORMAT,
                evidence_refs=evidence_refs,
                source=source,
            )
        return _accepted_field(field, text, validated, evidence_refs, source)

    return _accepted_field(field, text, text, evidence_refs, source)


def _parse_invoice_date(value: str) -> date | None:
    for pattern in ("%d/%m/%Y", "%Y-%m-%d"):
        try:
            return datetime.strptime(value, pattern).date()
        except ValueError:
            continue
    return None


def validate_tax_proposal(
    proposal: TaxBreakdownProposal,
    tax_index: int,
    *,
    source: FieldSource = FieldSource.PROVIDER,
) -> ValidatedTax:
    amount = parse_invoice_amount(proposal.amount)
    validated_amount = canonical_amount(amount) if amount is not None else None
    reason_code = None if validated_amount is not None else INVALID_AMOUNT_FORMAT

    taxable_base = proposal.taxable_base
    if taxable_base is not None and taxable_base.strip():
        base_amount = parse_invoice_amount(taxable_base)
        canonical_base = canonical_amount(base_amount) if base_amount is not None else None
        if canonical_base is None:
            reason_code = reason_code or INVALID_AMOUNT_FORMAT
        else:
            taxable_base = canonical_base
    else:
        taxable_base = None

    state = InvoiceFieldState.NEEDS_REVIEW if reason_code else InvoiceFieldState.ACCEPTED
    return ValidatedTax(
        tax_index=tax_index,
        tax_label=proposal.tax_label,
        taxable_base=taxable_base,
        rate=proposal.rate,
        amount=proposal.amount,
        validated_amount=validated_amount,
        state=state,
        reason_code=reason_code,
        evidence_refs=tuple(proposal.evidence_refs),
        source=source,
    )


def validate_invoice_result(result: InvoiceExtractionResult) -> InvoiceValidation:
    response = result.response
    fields = [
        validate_field_value(proposal.field, proposal.value, tuple(proposal.evidence_refs))
        for proposal in response.fields
    ]
    present = {validated.field for validated in fields}
    for required in sorted(
        REQUIRED_INVOICE_FIELDS.difference(present), key=lambda name: name.value
    ):
        fields.append(
            ValidatedInvoiceField(
                field=required,
                value=None,
                validated_value=None,
                state=InvoiceFieldState.NOT_FOUND,
                reason_code=MISSING_REQUIRED_FIELD,
                evidence_refs=(),
            )
        )
    taxes = [
        validate_tax_proposal(proposal, index) for index, proposal in enumerate(response.taxes)
    ]
    if result.reason_code in BLOCKING_EXTRACTION_REASONS:
        return InvoiceValidation(
            fields=tuple(fields),
            taxes=tuple(taxes),
            issue_reason_code=result.reason_code,
        )
    return finalize_validation(
        fields,
        taxes,
        partial=result.reason_code == PARTIAL_PAGE_EVIDENCE,
        has_candidates=bool(response.fields or response.taxes),
    )


def finalize_validation(
    fields: list[ValidatedInvoiceField],
    taxes: list[ValidatedTax],
    *,
    partial: bool,
    has_candidates: bool,
) -> InvoiceValidation:
    validated_fields = _apply_amount_coherence(fields)
    validated_taxes = _apply_tax_coherence(validated_fields, taxes)

    if not has_candidates:
        issue_reason_code = NO_INVOICE_CANDIDATES
    elif partial:
        issue_reason_code = PARTIAL_PAGE_EVIDENCE
    elif any(
        validated.state is InvoiceFieldState.NOT_FOUND
        for validated in validated_fields
        if validated.field in REQUIRED_INVOICE_FIELDS
    ):
        issue_reason_code = MISSING_REQUIRED_FIELDS
    elif any(
        validated.state is InvoiceFieldState.NEEDS_REVIEW for validated in validated_fields
    ) or any(validated.state is InvoiceFieldState.NEEDS_REVIEW for validated in validated_taxes):
        issue_reason_code = VALIDATION_FAILED
    else:
        issue_reason_code = None

    return InvoiceValidation(
        fields=tuple(validated_fields),
        taxes=tuple(validated_taxes),
        issue_reason_code=issue_reason_code,
    )


def apply_human_correction(
    validation: InvoiceValidation,
    field: InvoiceFieldName,
    value: str,
    *,
    source: FieldSource = FieldSource.HUMAN,
) -> InvoiceValidation:
    """Return a new validation with one field replaced by a confirmed value.

    The previously extracted value stays untouched in the parent processing
    run; this only builds the validation for the linked correction run. ``source``
    records whether the reviewer typed the value or accepted a derived suggestion.
    """

    original = next((item for item in validation.fields if item.field is field), None)
    evidence_refs = original.evidence_refs if original is not None else ()
    corrected = validate_field_value(field, value, evidence_refs, source=source)
    if corrected.state is InvoiceFieldState.NOT_FOUND:
        raise ValueError("A corrected field value is required.")

    fields = [item for item in validation.fields if item.field is not field]
    fields.append(corrected)
    fields.sort(key=lambda item: item.field.value)
    finalized = finalize_validation(
        fields,
        list(validation.taxes),
        partial=False,
        has_candidates=True,
    )
    if (
        validation.issue_reason_code in CORRECTION_PRESERVED_REASONS
        and finalized.outcome is ExtractionOutcome.NEEDS_REVIEW
    ):
        return InvoiceValidation(
            fields=finalized.fields,
            taxes=finalized.taxes,
            issue_reason_code=validation.issue_reason_code,
        )
    return finalized


def derive_field_suggestions(
    validation: InvoiceValidation,
) -> dict[InvoiceFieldName, dict[str, object]]:
    """Suggest values for missing monetary fields from accepted evidence.

    Suggestions are deterministic and advisory. They are derived only from the
    arithmetic identity between the header totals and an accepted tax breakdown,
    are never persisted, and never change the validation outcome on their own.
    """
    fields = {item.field: item for item in validation.fields}
    suggestions: dict[InvoiceFieldName, dict[str, object]] = {}

    def is_missing(name: InvoiceFieldName) -> bool:
        item = fields.get(name)
        return item is None or item.state is InvoiceFieldState.NOT_FOUND

    accepted_taxes = [tax for tax in validation.taxes if tax.state is InvoiceFieldState.ACCEPTED]
    taxes_are_usable = bool(accepted_taxes) and len(accepted_taxes) == len(validation.taxes)
    if taxes_are_usable:
        based_on = [f"tax:{tax.tax_index}" for tax in accepted_taxes]
        evidence_refs = _dedupe_refs([ref for tax in accepted_taxes for ref in tax.evidence_refs])
        if is_missing(InvoiceFieldName.SUBTOTAL) and all(
            tax.taxable_base is not None for tax in accepted_taxes
        ):
            subtotal = sum((Decimal(tax.taxable_base) for tax in accepted_taxes), Decimal("0.00"))
            suggestions[InvoiceFieldName.SUBTOTAL] = _field_suggestion(
                subtotal, SUGGESTION_TAXABLE_BASE_SUM, based_on, evidence_refs
            )
        if is_missing(InvoiceFieldName.TAX_TOTAL) and all(
            tax.validated_amount is not None for tax in accepted_taxes
        ):
            tax_total = sum(
                (Decimal(tax.validated_amount) for tax in accepted_taxes),
                Decimal("0.00"),
            )
            suggestions[InvoiceFieldName.TAX_TOTAL] = _field_suggestion(
                tax_total, SUGGESTION_TAX_AMOUNT_SUM, based_on, evidence_refs
            )

    if is_missing(InvoiceFieldName.TOTAL):
        subtotal = _resolved_amount(fields, suggestions, InvoiceFieldName.SUBTOTAL)
        tax_total = _resolved_amount(fields, suggestions, InvoiceFieldName.TAX_TOTAL)
        if subtotal is not None and tax_total is not None:
            evidence_refs = _dedupe_refs(
                _resolved_evidence(fields, suggestions, InvoiceFieldName.SUBTOTAL)
                + _resolved_evidence(fields, suggestions, InvoiceFieldName.TAX_TOTAL)
            )
            suggestions[InvoiceFieldName.TOTAL] = _field_suggestion(
                subtotal + tax_total,
                SUGGESTION_SUBTOTAL_PLUS_TAX_TOTAL,
                ["subtotal", "tax_total"],
                evidence_refs,
            )

    return suggestions


def validation_payload(validation: InvoiceValidation) -> dict[str, object]:
    suggestions = derive_field_suggestions(validation)
    return {
        "outcome": validation.outcome.value,
        "reason_code": validation.issue_reason_code,
        "required_fields": sorted(field.value for field in REQUIRED_INVOICE_FIELDS),
        "missing_fields": [
            _missing_field_payload(item, suggestions.get(item.field))
            for item in validation.fields
            if item.state is InvoiceFieldState.NOT_FOUND
        ],
        "needs_review_fields": [
            {
                "field": item.field.value,
                "required": item.field in REQUIRED_INVOICE_FIELDS,
                "reason_code": item.reason_code,
            }
            for item in validation.fields
            if item.state is InvoiceFieldState.NEEDS_REVIEW
        ],
        "fields": [
            {
                "field": item.field.value,
                "required": item.field in REQUIRED_INVOICE_FIELDS,
                "value": item.value,
                "validated_value": item.validated_value,
                "state": item.state.value,
                "reason_code": item.reason_code,
                "evidence_refs": list(item.evidence_refs),
                "source": item.source.value,
            }
            for item in validation.fields
        ],
        "taxes": [
            {
                "tax_index": item.tax_index,
                "tax_label": item.tax_label,
                "taxable_base": item.taxable_base,
                "rate": item.rate,
                "amount": item.amount,
                "validated_amount": item.validated_amount,
                "state": item.state.value,
                "reason_code": item.reason_code,
                "evidence_refs": list(item.evidence_refs),
                "source": item.source.value,
            }
            for item in validation.taxes
        ],
    }


def _missing_field_payload(
    item: ValidatedInvoiceField,
    suggestion: dict[str, object] | None,
) -> dict[str, object]:
    payload: dict[str, object] = {
        "field": item.field.value,
        "required": item.field in REQUIRED_INVOICE_FIELDS,
    }
    if suggestion is not None:
        payload["suggestion"] = suggestion
    return payload


def _field_suggestion(
    value: Decimal,
    basis: str,
    based_on: list[str],
    evidence_refs: list[str],
) -> dict[str, object]:
    return {
        "value": canonical_amount(value),
        "basis": basis,
        "based_on": based_on,
        "evidence_refs": evidence_refs,
    }


def _resolved_amount(
    fields: dict[InvoiceFieldName, ValidatedInvoiceField],
    suggestions: dict[InvoiceFieldName, dict[str, object]],
    name: InvoiceFieldName,
) -> Decimal | None:
    item = fields.get(name)
    if (
        item is not None
        and item.state is InvoiceFieldState.ACCEPTED
        and item.validated_value is not None
    ):
        return Decimal(item.validated_value)
    suggestion = suggestions.get(name)
    if suggestion is not None and suggestion["value"] is not None:
        return Decimal(str(suggestion["value"]))
    return None


def _resolved_evidence(
    fields: dict[InvoiceFieldName, ValidatedInvoiceField],
    suggestions: dict[InvoiceFieldName, dict[str, object]],
    name: InvoiceFieldName,
) -> list[str]:
    item = fields.get(name)
    if item is not None and item.state is InvoiceFieldState.ACCEPTED:
        return list(item.evidence_refs)
    suggestion = suggestions.get(name)
    if suggestion is not None:
        return list(suggestion["evidence_refs"])
    return []


def _dedupe_refs(refs: list[str]) -> list[str]:
    return list(dict.fromkeys(refs))


def _accepted_field(
    field: InvoiceFieldName,
    value: str,
    validated_value: str,
    evidence_refs: tuple[str, ...],
    source: FieldSource,
) -> ValidatedInvoiceField:
    return ValidatedInvoiceField(
        field=field,
        value=value,
        validated_value=validated_value,
        state=InvoiceFieldState.ACCEPTED,
        reason_code=None,
        evidence_refs=evidence_refs,
        source=source,
    )


def _apply_amount_coherence(
    fields: list[ValidatedInvoiceField],
) -> list[ValidatedInvoiceField]:
    amounts: dict[InvoiceFieldName, Decimal] = {}
    for validated in fields:
        if (
            validated.field in MONEY_FIELDS
            and validated.state is InvoiceFieldState.ACCEPTED
            and validated.validated_value is not None
        ):
            amounts[validated.field] = Decimal(validated.validated_value)

    if set(amounts) != MONEY_FIELDS:
        return fields
    expected = amounts[InvoiceFieldName.SUBTOTAL] + amounts[InvoiceFieldName.TAX_TOTAL]
    if expected == amounts[InvoiceFieldName.TOTAL]:
        return fields
    return [
        replace(
            validated,
            state=InvoiceFieldState.NEEDS_REVIEW,
            reason_code=AMOUNT_MISMATCH,
        )
        if validated.field in MONEY_FIELDS
        else validated
        for validated in fields
    ]


def _apply_tax_coherence(
    fields: list[ValidatedInvoiceField],
    taxes: list[ValidatedTax],
) -> list[ValidatedTax]:
    if not taxes or any(validated.state is not InvoiceFieldState.ACCEPTED for validated in taxes):
        return taxes
    tax_total = next(
        (
            validated
            for validated in fields
            if validated.field is InvoiceFieldName.TAX_TOTAL
            and validated.state is InvoiceFieldState.ACCEPTED
            and validated.validated_value is not None
        ),
        None,
    )
    if tax_total is None:
        return taxes
    total_tax = sum(
        (Decimal(validated.validated_amount) for validated in taxes),
        Decimal("0.00"),
    )
    if total_tax == Decimal(tax_total.validated_value):
        return taxes
    return [
        replace(
            validated,
            state=InvoiceFieldState.NEEDS_REVIEW,
            reason_code=TAX_TOTAL_MISMATCH,
        )
        for validated in taxes
    ]


def _valid_integer_part(integer_part: str, grouping_separator: str) -> bool:
    if grouping_separator not in integer_part:
        return integer_part.isdigit()
    groups = integer_part.split(grouping_separator)
    if not all(group.isdigit() for group in groups):
        return False
    if not 1 <= len(groups[0]) <= 3:
        return False
    return all(len(group) == 3 for group in groups[1:])


def _is_valid_fraction(fraction: str, *, maximum_digits: int) -> bool:
    return fraction.isdigit() and 1 <= len(fraction) <= maximum_digits


def _decimal_from_parts(integer_part: str, fraction: str) -> Decimal | None:
    if not integer_part.isdigit():
        return None
    return Decimal(f"{integer_part}.{fraction}")
