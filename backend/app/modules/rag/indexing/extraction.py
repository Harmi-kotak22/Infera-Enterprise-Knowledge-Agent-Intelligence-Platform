from dataclasses import dataclass
from pathlib import Path
from typing import Any


class ExtractionError(Exception):
    def __init__(self, code: str, message: str):
        self.code = code
        self.message = message
        super().__init__(message)


@dataclass(frozen=True)
class ExtractedPage:
    page_number: int
    raw_text: str
    extraction_status: str
    extraction_metadata: dict[str, Any]


@dataclass(frozen=True)
class PageText:
    page_number: int
    raw_text: str
    cleaned_text: str
    character_count: int
    token_count: int
    extraction_status: str
    extraction_metadata: dict[str, Any]


def extract_pdf_pages(file_path: Path) -> list[ExtractedPage]:
    try:
        import fitz
    except ImportError as exc:
        raise ExtractionError(
            "PDF_ENGINE_UNAVAILABLE",
            "PyMuPDF could not be loaded. Install its supported wheel and runtime.",
        ) from exc

    try:
        document = fitz.open(file_path)
    except (fitz.FileDataError, OSError, ValueError) as exc:
        raise ExtractionError(
            "INVALID_PDF",
            "The stored PDF is corrupted or unreadable.",
        ) from exc

    try:
        if document.is_encrypted:
            raise ExtractionError(
                "ENCRYPTED_PDF",
                "Password-protected PDFs cannot be indexed.",
            )
        if document.page_count < 1:
            raise ExtractionError(
                "EMPTY_PDF",
                "The PDF does not contain any pages.",
            )

        pages = []
        for page_index in range(document.page_count):
            page_number = page_index + 1
            page = document.load_page(page_index)
            try:
                raw_text = page.get_text("text", sort=True)
                image_count = len(page.get_images(full=True))
                extraction_status = (
                    "EXTRACTED"
                    if raw_text.strip()
                    else "IMAGE_ONLY"
                    if image_count
                    else "EMPTY"
                )
                metadata = {
                    "engine": "PyMuPDF",
                    "engine_version": fitz.VersionBind,
                    "image_count": image_count,
                    "rotation": page.rotation,
                    "scanned_or_image_only": not bool(raw_text.strip())
                    and image_count > 0,
                }
            except (fitz.FileDataError, RuntimeError, ValueError):
                raw_text = ""
                extraction_status = "FAILED"
                metadata = {
                    "engine": "PyMuPDF",
                    "engine_version": fitz.VersionBind,
                    "image_count": 0,
                    "scanned_or_image_only": False,
                }
            pages.append(
                ExtractedPage(
                    page_number=page_number,
                    raw_text=raw_text,
                    extraction_status=extraction_status,
                    extraction_metadata=metadata,
                )
            )
        return pages
    finally:
        document.close()
