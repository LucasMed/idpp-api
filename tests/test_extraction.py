from __future__ import annotations

import io
from dataclasses import dataclass
from types import SimpleNamespace

from PIL import Image
from sqlalchemy import select
from sqlalchemy.orm import Session

from idpp.extraction import (
    DocumentContentError,
    DocumentExtractor,
    EvidenceFragmentData,
    ExtractionMethod,
    ExtractionResult,
    OCRResult,
    OCRWord,
    PageExtraction,
    RenderedImage,
    TesseractOCREngine,
    _is_decodable_image,
)
from idpp.extraction_store import (
    load_extraction,
    persist_extraction,
    verify_extraction_snapshot,
)
from idpp.models import (
    Document,
    EvidenceFragment,
    ExtractedPage,
    ProcessingRun,
    ProcessingRunKind,
    ProcessingRunStatus,
    UserRole,
)
from tests.conftest import create_test_user


def build_test_image() -> bytes:
    output = io.BytesIO()
    with Image.new("RGB", (200, 100), "white") as image:
        image.save(output, format="PNG")
    return output.getvalue()


TEST_PNG = build_test_image()


@dataclass
class FakePdfTextExtractor:
    pages: list[str]

    def extract_pages(self, content: bytes) -> list[str]:
        assert content == b"%PDF-test"
        return self.pages


@dataclass
class FakePdfRenderer:
    rendered_page: RenderedImage
    calls: list[int]

    def render_page(self, content: bytes, page_index: int) -> RenderedImage:
        self.calls.append(page_index)
        return self.rendered_page


@dataclass
class FakeOCREngine:
    result: OCRResult
    calls: list[bytes]

    def recognize(self, image: bytes) -> OCRResult:
        self.calls.append(image)
        return self.result


def build_ocr_result() -> OCRResult:
    return OCRResult(
        text="Factura A 0001",
        engine_version="5.5.5",
        image_width=200,
        image_height=100,
        words=(
            OCRWord(
                text="Factura",
                confidence=96.0,
                left=20,
                top=10,
                width=70,
                height=15,
            ),
            OCRWord(
                text="A",
                confidence=91.0,
                left=96,
                top=10,
                width=12,
                height=15,
            ),
        ),
    )


def test_native_text_pdf_uses_pdf_text_without_calling_ocr() -> None:
    renderer = FakePdfRenderer(RenderedImage(TEST_PNG, width=200, height=100), [])
    ocr = FakeOCREngine(build_ocr_result(), [])
    extractor = DocumentExtractor(
        pdf_text_extractor=FakePdfTextExtractor(["Factura A 0001"]),
        pdf_renderer=renderer,
        ocr_engine=ocr,
    )

    result = extractor.extract("application/pdf", b"%PDF-test")

    assert len(result.pages) == 1
    page = result.pages[0]
    assert page.page_number == 1
    assert page.text == "Factura A 0001"
    assert page.method is ExtractionMethod.PDF_TEXT
    assert page.engine == "pypdf"
    assert page.evidence
    assert all(fragment.coordinates is None for fragment in page.evidence)
    assert renderer.calls == []
    assert ocr.calls == []


def test_scanned_pdf_page_is_rendered_then_ocr_evidence_is_normalized() -> None:
    rendered = RenderedImage(TEST_PNG, width=200, height=100)
    renderer = FakePdfRenderer(rendered, [])
    ocr = FakeOCREngine(build_ocr_result(), [])
    extractor = DocumentExtractor(
        pdf_text_extractor=FakePdfTextExtractor([" \n\t"]),
        pdf_renderer=renderer,
        ocr_engine=ocr,
    )

    result = extractor.extract("application/pdf", b"%PDF-test")

    page = result.pages[0]
    assert page.page_number == 1
    assert page.text == "Factura A 0001"
    assert page.method is ExtractionMethod.OCR
    assert page.engine == "tesseract"
    assert renderer.calls == [0]
    assert ocr.calls == [TEST_PNG]
    assert page.evidence[0].text == "Factura"
    assert page.evidence[0].coordinates == (0.1, 0.1, 0.35, 0.15)
    assert page.evidence[0].confidence == 0.96


def test_image_upload_uses_ocr_without_pdf_rendering() -> None:
    renderer = FakePdfRenderer(RenderedImage(TEST_PNG, width=200, height=100), [])
    ocr = FakeOCREngine(build_ocr_result(), [])
    extractor = DocumentExtractor(
        pdf_text_extractor=FakePdfTextExtractor([]),
        pdf_renderer=renderer,
        ocr_engine=ocr,
    )

    result = extractor.extract("image/png", TEST_PNG)

    assert len(result.pages) == 1
    assert result.pages[0].page_number == 1
    assert result.pages[0].method is ExtractionMethod.OCR
    assert result.pages[0].text == "Factura A 0001"
    assert ocr.calls == [TEST_PNG]
    assert renderer.calls == []


def test_tesseract_cli_requires_pinned_version_and_reads_tsv_word_regions(monkeypatch) -> None:
    calls: list[tuple[list[str], dict[str, object]]] = []
    tsv = (
        "level\tpage_num\tblock_num\tpar_num\tline_num\tword_num\tleft\ttop\twidth\theight"
        "\tconf\ttext\n"
        "1\t1\t0\t0\t0\t0\t0\t0\t200\t100\t-1\t\n"
        "5\t1\t1\t1\t1\t1\t20\t10\t70\t15\t96.0\tFactura\n"
    )

    def fake_run(command: list[str], **kwargs: object) -> SimpleNamespace:
        calls.append((command, kwargs))
        if command[-1] == "--version":
            return SimpleNamespace(returncode=0, stdout="tesseract 5.5.5\n", stderr="")
        return SimpleNamespace(returncode=0, stdout=tsv.encode(), stderr=b"")

    monkeypatch.setattr("idpp.extraction.subprocess.run", fake_run)
    engine = TesseractOCREngine(executable="fake-tesseract")

    result = engine.recognize(b"image-bytes")

    assert result.engine_version == "5.5.5"
    assert result.text == "Factura"
    assert result.image_width == 200
    assert result.image_height == 100
    assert result.words[0] == OCRWord(
        text="Factura",
        confidence=96.0,
        left=20,
        top=10,
        width=70,
        height=15,
    )
    assert calls[0][0] == ["fake-tesseract", "--version"]
    assert calls[1][0] == ["fake-tesseract", "stdin", "stdout", "-l", "spa+eng", "tsv"]
    assert calls[1][1]["input"] == b"image-bytes"


def test_mixed_pdf_routes_only_pages_without_native_text_to_ocr() -> None:
    renderer = FakePdfRenderer(RenderedImage(TEST_PNG, width=200, height=100), [])
    ocr = FakeOCREngine(build_ocr_result(), [])
    extractor = DocumentExtractor(
        pdf_text_extractor=FakePdfTextExtractor(["Factura nativa", ""]),
        pdf_renderer=renderer,
        ocr_engine=ocr,
    )

    result = extractor.extract("application/pdf", b"%PDF-test")

    assert [page.method for page in result.pages] == [
        ExtractionMethod.PDF_TEXT,
        ExtractionMethod.OCR,
    ]
    assert [page.page_number for page in result.pages] == [1, 2]
    assert renderer.calls == [1]
    assert ocr.calls == [TEST_PNG]


def test_mixed_pdf_with_empty_ocr_page_is_flagged_for_human_review() -> None:
    renderer = FakePdfRenderer(RenderedImage(TEST_PNG, width=200, height=100), [])
    ocr = FakeOCREngine(
        OCRResult(text="", engine_version="5.5.5", image_width=200, image_height=100, words=()),
        [],
    )
    extractor = DocumentExtractor(
        pdf_text_extractor=FakePdfTextExtractor(["Factura nativa", ""]),
        pdf_renderer=renderer,
        ocr_engine=ocr,
    )

    result = extractor.extract("application/pdf", b"%PDF-test")

    assert result.needs_review
    assert result.pages[0].text == "Factura nativa"
    assert result.pages[1].page_number == 2
    assert result.pages[1].text == ""


def test_unrenderable_scanned_pdf_page_is_retained_for_human_review() -> None:
    class FailedRenderer:
        def render_page(self, content: bytes, page_index: int) -> RenderedImage:
            raise DocumentContentError("Document details must not escape.")

    extractor = DocumentExtractor(
        pdf_text_extractor=FakePdfTextExtractor([""]),
        pdf_renderer=FailedRenderer(),
        ocr_engine=FakeOCREngine(build_ocr_result(), []),
    )

    result = extractor.extract("application/pdf", b"%PDF-test")

    assert result.needs_review
    assert len(result.pages) == 1
    assert result.pages[0].page_number == 1
    assert result.pages[0].text == ""
    assert result.pages[0].method is ExtractionMethod.PDF_TEXT


def test_extraction_pages_and_evidence_are_versioned_and_hash_verified(engine) -> None:
    user = create_test_user(engine, "extraction-owner", role=UserRole.REVIEWER)
    with Session(engine) as session:
        document = Document(
            storage_key="aa/aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa",
            original_filename="invoice.pdf",
            byte_size=10,
            mime_type="application/pdf",
            sha256="a" * 64,
            uploaded_by_user_id=user.id,
        )
        session.add(document)
        session.flush()
        first_run = ProcessingRun(
            document_id=document.id,
            run_number=1,
            kind=ProcessingRunKind.AUTOMATED,
            status=ProcessingRunStatus.PROCESSING,
            source_document_sha256=document.sha256,
        )
        session.add(first_run)
        session.flush()
        document_id = document.id
        first_run_id = first_run.id

        first_result = ExtractionResult(
            pages=(
                PageExtraction(
                    page_number=1,
                    text="Invoice 100",
                    method=ExtractionMethod.PDF_TEXT,
                    engine="pypdf",
                    engine_version="6.0.0",
                    evidence=(),
                ),
            )
        )
        persist_extraction(session, first_run, first_result)
        first_hash = first_run.extraction_sha256
        session.commit()

    with Session(engine) as session:
        saved_first_run = session.get(ProcessingRun, first_run_id)
        assert saved_first_run is not None
        assert verify_extraction_snapshot(session, saved_first_run.id)
        loaded = load_extraction(session, saved_first_run.id)
        assert loaded.pages[0].page_number == 1
        assert loaded.pages[0].text == "Invoice 100"
        assert loaded.pages[0].method is ExtractionMethod.PDF_TEXT

        document = session.get(Document, document_id)
        assert document is not None
        second_run = ProcessingRun(
            document_id=document.id,
            run_number=2,
            kind=ProcessingRunKind.AUTOMATED,
            status=ProcessingRunStatus.PROCESSING,
            parent_run_id=saved_first_run.id,
            source_document_sha256=document.sha256,
        )
        session.add(second_run)
        session.flush()
        second_run_id = second_run.id
        second_result = ExtractionResult(
            pages=(
                PageExtraction(
                    page_number=1,
                    text="Invoice 101",
                    method=ExtractionMethod.PDF_TEXT,
                    engine="pypdf",
                    engine_version="6.0.0",
                    evidence=(),
                ),
            )
        )
        persist_extraction(session, second_run, second_result)
        session.commit()

    with Session(engine) as session:
        saved_first_run = session.get(ProcessingRun, first_run_id)
        saved_second_run = session.get(ProcessingRun, second_run_id)
        assert saved_first_run is not None
        assert saved_second_run is not None
        assert saved_first_run.extraction_sha256 == first_hash
        assert load_extraction(session, saved_first_run.id).pages[0].text == "Invoice 100"
        assert load_extraction(session, saved_second_run.id).pages[0].text == "Invoice 101"
        assert verify_extraction_snapshot(session, saved_first_run.id)
        assert verify_extraction_snapshot(session, saved_second_run.id)

        page = session.scalar(
            select(ExtractedPage).where(ExtractedPage.processing_run_id == saved_first_run.id)
        )
        assert page is not None
        page.text = "tampered invoice"
        session.commit()
        assert not verify_extraction_snapshot(session, saved_first_run.id)


def test_ocr_fragments_keep_normalized_regions_and_confidence(engine) -> None:
    user = create_test_user(engine, "ocr-evidence-owner", role=UserRole.REVIEWER)
    with Session(engine) as session:
        document = Document(
            storage_key="bb/bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb",
            original_filename="invoice.jpg",
            byte_size=10,
            mime_type="image/jpeg",
            sha256="b" * 64,
            uploaded_by_user_id=user.id,
        )
        session.add(document)
        session.flush()
        run = ProcessingRun(
            document_id=document.id,
            run_number=1,
            kind=ProcessingRunKind.AUTOMATED,
            status=ProcessingRunStatus.PROCESSING,
            source_document_sha256=document.sha256,
        )
        session.add(run)
        session.flush()
        result = ExtractionResult(
            pages=(
                PageExtraction(
                    page_number=1,
                    text="Factura",
                    method=ExtractionMethod.OCR,
                    engine="tesseract",
                    engine_version="5.5.5",
                    evidence=(
                        # The source raster is 200x100; this box is 20,10 to 90,25.
                        EvidenceFragmentData(
                            text="Factura",
                            method=ExtractionMethod.OCR,
                            coordinates=(0.1, 0.1, 0.35, 0.15),
                            confidence=0.96,
                        ),
                    ),
                ),
            )
        )
        persist_extraction(session, run, result)
        session.flush()

        fragment = session.scalar(
            select(EvidenceFragment).where(EvidenceFragment.processing_run_id == run.id)
        )
        assert fragment is not None
        assert fragment.source_text == "Factura"
        assert fragment.left == 0.1
        assert fragment.top == 0.1
        assert fragment.width == 0.35
        assert fragment.height == 0.15
        assert fragment.confidence == 0.96


def test_decompression_bomb_sized_image_is_rejected_before_ocr() -> None:
    output = io.BytesIO()
    with Image.new("L", (6400, 6400), 0) as image:
        image.save(output, format="PNG")

    assert _is_decodable_image(output.getvalue()) is False


def test_normal_sized_image_remains_decodable() -> None:
    assert _is_decodable_image(TEST_PNG) is True
