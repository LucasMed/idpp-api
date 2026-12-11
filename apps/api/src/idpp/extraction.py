from __future__ import annotations

import csv
import io
import math
import re
import subprocess
import warnings
from dataclasses import dataclass
from enum import StrEnum
from importlib.metadata import PackageNotFoundError, version
from typing import Protocol

TESSERACT_REQUIRED_VERSION = "5.5.5"
_TESSERACT_VERSION = re.compile(r"^tesseract\s+(\S+)", re.IGNORECASE)
_PDF_RENDER_SCALE = 300 / 72
_MAX_RENDERED_PIXELS = 12_000_000
# Pillow's default decompression-bomb threshold is roughly 89M pixels, which
# is far looser than the PDF render cap. Direct image uploads are bounded to
# this explicit limit so a small compressed file cannot force a huge decode.
_MAX_DECODABLE_IMAGE_PIXELS = 40_000_000


class ExtractionMethod(StrEnum):
    PDF_TEXT = "pdf_text"
    OCR = "ocr"


class DocumentContentError(Exception):
    """The supported file could not be parsed as a usable document."""


class ExtractionRuntimeUnavailable(Exception):
    """A required extraction runtime is missing or unusable."""


@dataclass(frozen=True)
class EvidenceFragmentData:
    text: str
    method: ExtractionMethod
    coordinates: tuple[float, float, float, float] | None = None
    confidence: float | None = None


@dataclass(frozen=True)
class PageExtraction:
    page_number: int
    text: str
    method: ExtractionMethod
    engine: str
    engine_version: str
    evidence: tuple[EvidenceFragmentData, ...]


@dataclass(frozen=True)
class ExtractionResult:
    pages: tuple[PageExtraction, ...]
    needs_review: bool = False


@dataclass(frozen=True)
class RenderedImage:
    image: bytes
    width: int
    height: int


@dataclass(frozen=True)
class OCRWord:
    text: str
    confidence: float
    left: int
    top: int
    width: int
    height: int


@dataclass(frozen=True)
class OCRResult:
    text: str
    engine_version: str
    image_width: int
    image_height: int
    words: tuple[OCRWord, ...]


class PdfTextExtractor(Protocol):
    def extract_pages(self, content: bytes) -> list[str]: ...


class PdfPageRenderer(Protocol):
    def render_page(self, content: bytes, page_index: int) -> RenderedImage: ...


class OCREngine(Protocol):
    def recognize(self, image: bytes) -> OCRResult: ...


class DocumentExtractor:
    def __init__(
        self,
        *,
        pdf_text_extractor: PdfTextExtractor | None = None,
        pdf_renderer: PdfPageRenderer | None = None,
        ocr_engine: OCREngine | None = None,
    ) -> None:
        self._pdf_text_extractor = pdf_text_extractor or PyPDFTextExtractor()
        self._pdf_renderer = pdf_renderer or PdfiumPageRenderer()
        self._ocr_engine = ocr_engine or TesseractOCREngine()

    def extract(self, mime_type: str, content: bytes) -> ExtractionResult:
        if mime_type == "application/pdf":
            return self._extract_pdf(content)
        if mime_type in {"image/jpeg", "image/png"}:
            page = self._extract_ocr_page(content, page_number=1)
            return ExtractionResult(
                pages=(page,),
                needs_review=not _has_usable_text(page.text),
            )
        raise DocumentContentError("The document type cannot be processed.")

    def _extract_pdf(self, content: bytes) -> ExtractionResult:
        try:
            native_pages = self._pdf_text_extractor.extract_pages(content)
        except DocumentContentError:
            return ExtractionResult(pages=(), needs_review=True)

        if not native_pages:
            return ExtractionResult(pages=(), needs_review=True)

        pages: list[PageExtraction] = []
        needs_review = False
        for page_index, extracted_text in enumerate(native_pages):
            page_number = page_index + 1
            if _has_usable_text(extracted_text):
                text = extracted_text.strip()
                pages.append(
                    PageExtraction(
                        page_number=page_number,
                        text=text,
                        method=ExtractionMethod.PDF_TEXT,
                        engine="pypdf",
                        engine_version=_package_version("pypdf"),
                        evidence=(
                            EvidenceFragmentData(
                                text=text,
                                method=ExtractionMethod.PDF_TEXT,
                            ),
                        ),
                    )
                )
                continue

            try:
                rendered = self._pdf_renderer.render_page(content, page_index)
            except DocumentContentError:
                pages.append(
                    PageExtraction(
                        page_number=page_number,
                        text="",
                        method=ExtractionMethod.PDF_TEXT,
                        engine="pypdf",
                        engine_version=_package_version("pypdf"),
                        evidence=(),
                    )
                )
                needs_review = True
                continue
            pages.append(
                self._extract_ocr_page(
                    rendered.image,
                    page_number=page_number,
                    image_width=rendered.width,
                    image_height=rendered.height,
                )
            )

        return ExtractionResult(
            pages=tuple(pages),
            needs_review=(
                needs_review
                or not any(_has_usable_text(page.text) for page in pages)
                or any(not _has_usable_text(page.text) for page in pages)
            ),
        )

    def _extract_ocr_page(
        self,
        image: bytes,
        *,
        page_number: int,
        image_width: int | None = None,
        image_height: int | None = None,
    ) -> PageExtraction:
        if not _is_decodable_image(image):
            return PageExtraction(
                page_number=page_number,
                text="",
                method=ExtractionMethod.OCR,
                engine="tesseract",
                engine_version=getattr(self._ocr_engine, "engine_version", "unknown"),
                evidence=(),
            )
        result = self._ocr_engine.recognize(image)
        width = image_width or result.image_width
        height = image_height or result.image_height
        if width <= 0 or height <= 0:
            raise ExtractionRuntimeUnavailable("The OCR engine returned invalid page dimensions.")

        evidence = tuple(
            EvidenceFragmentData(
                text=word.text,
                method=ExtractionMethod.OCR,
                coordinates=_normalized_coordinates(word, width, height),
                confidence=word.confidence / 100,
            )
            for word in result.words
            if word.text.strip()
        )
        text = result.text.strip()
        return PageExtraction(
            page_number=page_number,
            text=text,
            method=ExtractionMethod.OCR,
            engine="tesseract",
            engine_version=result.engine_version,
            evidence=evidence,
        )


class PyPDFTextExtractor:
    def extract_pages(self, content: bytes) -> list[str]:
        try:
            from pypdf import PdfReader
        except ImportError:
            raise ExtractionRuntimeUnavailable("PDF text extraction is not installed.") from None

        try:
            reader = PdfReader(io.BytesIO(content), strict=False)
            return [page.extract_text() or "" for page in reader.pages]
        except Exception:
            raise DocumentContentError("The PDF could not be read.") from None


class PdfiumPageRenderer:
    def render_page(self, content: bytes, page_index: int) -> RenderedImage:
        try:
            import pypdfium2 as pdfium
        except ImportError:
            raise ExtractionRuntimeUnavailable("PDF page rendering is not installed.") from None

        try:
            document = pdfium.PdfDocument(content)
            try:
                page = document[page_index]
                try:
                    page_width, page_height = page.get_size()
                    page_area = page_width * page_height
                    if not math.isfinite(page_area) or page_width <= 0 or page_height <= 0:
                        raise DocumentContentError("The PDF page dimensions are invalid.")
                    scale = min(
                        _PDF_RENDER_SCALE,
                        math.sqrt(_MAX_RENDERED_PIXELS / page_area),
                    )
                    bitmap = page.render(scale=scale, rotation=0, grayscale=True)
                    try:
                        image = bitmap.to_pil()
                        try:
                            output = io.BytesIO()
                            image.save(output, format="PNG")
                            return RenderedImage(
                                image=output.getvalue(),
                                width=image.width,
                                height=image.height,
                            )
                        finally:
                            image.close()
                    finally:
                        bitmap.close()
                finally:
                    page.close()
            finally:
                document.close()
        except ExtractionRuntimeUnavailable:
            raise
        except ModuleNotFoundError:
            raise ExtractionRuntimeUnavailable(
                "PDF page rendering requires the Pillow image adapter."
            ) from None
        except Exception:
            raise DocumentContentError("The PDF page could not be rendered.") from None


class TesseractOCREngine:
    def __init__(
        self,
        *,
        executable: str = "tesseract",
        language: str = "spa+eng",
        timeout_seconds: float = 30,
    ) -> None:
        self._executable = executable
        self._language = language
        self._timeout_seconds = timeout_seconds
        self._engine_version: str | None = None

    @property
    def engine_version(self) -> str:
        return self._version()

    def recognize(self, image: bytes) -> OCRResult:
        engine_version = self._version()
        try:
            completed = subprocess.run(
                [self._executable, "stdin", "stdout", "-l", self._language, "tsv"],
                input=image,
                capture_output=True,
                check=False,
                timeout=self._timeout_seconds,
            )
        except (OSError, subprocess.TimeoutExpired):
            raise ExtractionRuntimeUnavailable(
                "The OCR engine could not process the page."
            ) from None
        if completed.returncode != 0:
            raise ExtractionRuntimeUnavailable("The OCR engine could not process the page.")

        try:
            text = completed.stdout.decode("utf-8")
            return _parse_tesseract_tsv(text, engine_version)
        except (UnicodeDecodeError, KeyError, TypeError, ValueError, csv.Error):
            raise ExtractionRuntimeUnavailable(
                "The OCR engine returned invalid page data."
            ) from None

    def _version(self) -> str:
        if self._engine_version is not None:
            return self._engine_version
        try:
            completed = subprocess.run(
                [self._executable, "--version"],
                capture_output=True,
                check=False,
                text=True,
                timeout=5,
            )
        except (OSError, subprocess.TimeoutExpired):
            raise ExtractionRuntimeUnavailable("The required OCR engine is unavailable.") from None
        if completed.returncode != 0:
            raise ExtractionRuntimeUnavailable("The required OCR engine is unavailable.")

        first_line = completed.stdout.splitlines()[0] if completed.stdout else ""
        match = _TESSERACT_VERSION.match(first_line)
        if match is None or match.group(1) != TESSERACT_REQUIRED_VERSION:
            raise ExtractionRuntimeUnavailable(
                f"Tesseract {TESSERACT_REQUIRED_VERSION} is required."
            )
        self._engine_version = match.group(1)
        return self._engine_version


def _package_version(package: str) -> str:
    try:
        return version(package)
    except PackageNotFoundError:
        return "unknown"


def _has_usable_text(text: str) -> bool:
    return any(character.isalnum() for character in text)


def _is_decodable_image(content: bytes) -> bool:
    try:
        from PIL import Image
    except ImportError:
        raise ExtractionRuntimeUnavailable("Image validation is not installed.") from None

    current_limit = Image.MAX_IMAGE_PIXELS
    if current_limit is None or current_limit > _MAX_DECODABLE_IMAGE_PIXELS:
        Image.MAX_IMAGE_PIXELS = _MAX_DECODABLE_IMAGE_PIXELS

    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            with Image.open(io.BytesIO(content)) as image:
                image.load()
    except (
        EOFError,
        Image.DecompressionBombError,
        Image.DecompressionBombWarning,
        OSError,
        SyntaxError,
        ValueError,
    ):
        return False
    return True


def _normalized_coordinates(
    word: OCRWord,
    image_width: int,
    image_height: int,
) -> tuple[float, float, float, float] | None:
    if (
        word.left < 0
        or word.top < 0
        or word.width <= 0
        or word.height <= 0
        or word.left + word.width > image_width
        or word.top + word.height > image_height
    ):
        return None
    return (
        word.left / image_width,
        word.top / image_height,
        word.width / image_width,
        word.height / image_height,
    )


def _parse_tesseract_tsv(tsv: str, engine_version: str) -> OCRResult:
    reader = csv.DictReader(io.StringIO(tsv), delimiter="\t")
    image_width = 0
    image_height = 0
    words: list[OCRWord] = []
    for row in reader:
        if row.get("level") == "1":
            image_width = int(row["width"])
            image_height = int(row["height"])
        if row.get("level") != "5":
            continue
        text = (row.get("text") or "").strip()
        confidence = float(row["conf"])
        if not text or confidence < 0:
            continue
        words.append(
            OCRWord(
                text=text,
                confidence=confidence,
                left=int(row["left"]),
                top=int(row["top"]),
                width=int(row["width"]),
                height=int(row["height"]),
            )
        )

    if image_width <= 0 or image_height <= 0:
        raise ValueError("Missing OCR page dimensions.")
    return OCRResult(
        text=" ".join(word.text for word in words),
        engine_version=engine_version,
        image_width=image_width,
        image_height=image_height,
        words=tuple(words),
    )
