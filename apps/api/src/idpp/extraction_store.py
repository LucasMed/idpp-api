from __future__ import annotations

import hashlib
import hmac
import json
from collections import defaultdict
from uuid import uuid4

from sqlalchemy import select
from sqlalchemy.orm import Session

from idpp.domain.enums import ProcessingRunStatus
from idpp.extraction import (
    EvidenceFragmentData,
    ExtractionMethod,
    ExtractionResult,
    PageExtraction,
)
from idpp.models import (
    EvidenceFragment,
    ExtractedPage,
    ProcessingRun,
)

EXTRACTION_CANONICALIZATION_VERSION = "invoice-extraction-v1"


class ExtractionPersistenceError(Exception):
    """Extraction output could not be safely persisted."""


def persist_extraction(
    session: Session,
    processing_run: ProcessingRun,
    result: ExtractionResult,
) -> None:
    try:
        _persist_extraction(session, processing_run, result)
    except (ValueError, ExtractionPersistenceError):
        raise
    except Exception:
        raise ExtractionPersistenceError("Extraction results could not be stored.") from None


def _persist_extraction(
    session: Session,
    processing_run: ProcessingRun,
    result: ExtractionResult,
) -> None:
    if processing_run.extraction_sha256 is not None:
        raise ValueError("An extraction snapshot already exists for this processing run.")

    existing_page = session.scalar(
        select(ExtractedPage.id)
        .where(ExtractedPage.processing_run_id == processing_run.id)
        .limit(1)
    )
    if existing_page is not None:
        raise ValueError("An extraction snapshot already exists for this processing run.")

    page_numbers: set[int] = set()
    for page_result in result.pages:
        if page_result.page_number < 1 or page_result.page_number in page_numbers:
            raise ValueError("Extraction pages must have unique positive page numbers.")
        page_numbers.add(page_result.page_number)

        page = ExtractedPage(
            id=uuid4(),
            processing_run_id=processing_run.id,
            page_number=page_result.page_number,
            text=page_result.text,
            method=page_result.method.value,
            engine=page_result.engine,
            engine_version=page_result.engine_version,
        )
        session.add(page)
        session.flush()
        for fragment_index, fragment in enumerate(page_result.evidence):
            _validate_fragment(page_result.method, fragment)
            left, top, width, height = fragment.coordinates or (None, None, None, None)
            session.add(
                EvidenceFragment(
                    id=uuid4(),
                    processing_run_id=processing_run.id,
                    extracted_page_id=page.id,
                    fragment_index=fragment_index,
                    source_text=fragment.text,
                    method=fragment.method.value,
                    left=left,
                    top=top,
                    width=width,
                    height=height,
                    confidence=fragment.confidence,
                )
            )

    session.flush()
    processing_run.canonicalization_version = EXTRACTION_CANONICALIZATION_VERSION
    processing_run.extraction_sha256 = calculate_extraction_sha256(session, processing_run)
    ocr_versions = sorted(
        {page.engine_version for page in result.pages if page.method is ExtractionMethod.OCR}
    )
    processing_run.ocr_engine_version = ",".join(ocr_versions) or None
    processing_run.status = (
        ProcessingRunStatus.NEEDS_REVIEW if result.needs_review else ProcessingRunStatus.PROCESSING
    )
    session.flush()


def load_extraction(session: Session, processing_run_id) -> ExtractionResult:
    processing_run = session.get(ProcessingRun, processing_run_id)
    if processing_run is None:
        raise LookupError("Processing run was not found.")

    pages = session.scalars(
        select(ExtractedPage)
        .where(ExtractedPage.processing_run_id == processing_run_id)
        .order_by(ExtractedPage.page_number)
    ).all()
    fragments = session.scalars(
        select(EvidenceFragment)
        .where(EvidenceFragment.processing_run_id == processing_run_id)
        .order_by(EvidenceFragment.extracted_page_id, EvidenceFragment.fragment_index)
    ).all()
    fragments_by_page: dict[object, list[EvidenceFragment]] = defaultdict(list)
    for fragment in fragments:
        fragments_by_page[fragment.extracted_page_id].append(fragment)

    return ExtractionResult(
        pages=tuple(
            PageExtraction(
                page_number=page.page_number,
                text=page.text,
                method=ExtractionMethod(page.method),
                engine=page.engine,
                engine_version=page.engine_version,
                evidence=tuple(
                    EvidenceFragmentData(
                        text=fragment.source_text,
                        method=ExtractionMethod(fragment.method),
                        coordinates=_coordinates(fragment),
                        confidence=fragment.confidence,
                    )
                    for fragment in fragments_by_page[page.id]
                ),
            )
            for page in pages
        ),
        needs_review=processing_run.status is ProcessingRunStatus.NEEDS_REVIEW,
    )


def calculate_extraction_sha256(
    session: Session,
    processing_run: ProcessingRun,
) -> str:
    pages = session.scalars(
        select(ExtractedPage)
        .where(ExtractedPage.processing_run_id == processing_run.id)
        .order_by(ExtractedPage.page_number)
    ).all()
    fragments = session.scalars(
        select(EvidenceFragment)
        .where(EvidenceFragment.processing_run_id == processing_run.id)
        .order_by(
            EvidenceFragment.extracted_page_id,
            EvidenceFragment.fragment_index,
        )
    ).all()
    fragments_by_page: dict[object, list[EvidenceFragment]] = defaultdict(list)
    for fragment in fragments:
        fragments_by_page[fragment.extracted_page_id].append(fragment)

    snapshot = {
        "canonicalization_version": EXTRACTION_CANONICALIZATION_VERSION,
        "processing_run_id": str(processing_run.id),
        "source_document_sha256": processing_run.source_document_sha256,
        "pages": [
            {
                "page_number": page.page_number,
                "text": page.text,
                "method": page.method,
                "engine": page.engine,
                "engine_version": page.engine_version,
                "evidence": [
                    {
                        "fragment_index": fragment.fragment_index,
                        "source_text": fragment.source_text,
                        "method": fragment.method,
                        "coordinates": [_canonical_float(value) for value in _coordinates(fragment)]
                        if fragment.left is not None
                        else None,
                        "confidence": _canonical_float(fragment.confidence),
                    }
                    for fragment in fragments_by_page[page.id]
                ],
            }
            for page in pages
        ],
    }
    canonical_bytes = json.dumps(
        snapshot,
        ensure_ascii=False,
        allow_nan=False,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")
    return hashlib.sha256(canonical_bytes).hexdigest()


def verify_extraction_snapshot(session: Session, processing_run_id) -> bool:
    processing_run = session.get(ProcessingRun, processing_run_id)
    if (
        processing_run is None
        or processing_run.extraction_sha256 is None
        or processing_run.canonicalization_version != EXTRACTION_CANONICALIZATION_VERSION
    ):
        return False
    actual = calculate_extraction_sha256(session, processing_run)
    return hmac.compare_digest(processing_run.extraction_sha256, actual)


def _validate_fragment(
    page_method: ExtractionMethod,
    fragment: EvidenceFragmentData,
) -> None:
    if fragment.method is not page_method:
        raise ValueError("Evidence extraction method must match its page.")
    if fragment.coordinates is not None:
        left, top, width, height = fragment.coordinates
        if left < 0 or top < 0 or width <= 0 or height <= 0 or left + width > 1 or top + height > 1:
            raise ValueError("Evidence coordinates must be normalized to the page.")
    if fragment.confidence is not None and not 0 <= fragment.confidence <= 1:
        raise ValueError("Evidence confidence must be between zero and one.")


def _coordinates(
    fragment: EvidenceFragment,
) -> tuple[float, float, float, float] | None:
    values = (fragment.left, fragment.top, fragment.width, fragment.height)
    if any(value is None for value in values):
        return None
    return values  # type: ignore[return-value]


def _canonical_float(value: float | None) -> str | None:
    if value is None:
        return None
    return format(value, ".10f")
