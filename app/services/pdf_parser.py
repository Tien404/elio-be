"""Extract readable text from uploaded PDFs using pypdf."""

import io

from pypdf import PdfReader

MAX_BYTES = 10 * 1024 * 1024
MAX_PAGES = 30
MAX_TEXT_BYTES = 60_000

MESSAGES = {
    "PDF_TOO_LARGE": "Choose a PDF up to 10 MiB.",
    "PDF_TOO_MANY_PAGES": "Choose a PDF with no more than 30 pages.",
    "PDF_ENCRYPTED": "Remove PDF encryption and upload the file again.",
    "PDF_NO_TEXT": "This PDF has no readable text layer. Scanned PDFs need OCR before upload.",
    "PDF_INVALID": "This PDF could not be read. Check the file and upload it again.",
    "PDF_TOO_MUCH_TEXT": "This PDF contains too much text. Split it into smaller files.",
}


class ExtractionError(Exception):
    def __init__(self, code: str, *, retryable: bool = False):
        self.code = code
        self.retryable = retryable
        super().__init__(code)


def parse_pdf(source: bytes) -> list[str]:
    if len(source) > MAX_BYTES:
        raise ExtractionError("PDF_TOO_LARGE")
    if not source.startswith(b"%PDF-"):
        raise ExtractionError("PDF_INVALID")
    try:
        reader = PdfReader(io.BytesIO(source), strict=True)
        if reader.is_encrypted:
            raise ExtractionError("PDF_ENCRYPTED")
        if len(reader.pages) > MAX_PAGES:
            raise ExtractionError("PDF_TOO_MANY_PAGES")
        pages = []
        byte_count = 0
        for page in reader.pages:
            text = (page.extract_text() or "").strip()
            byte_count += len(text.encode())
            if byte_count > MAX_TEXT_BYTES:
                raise ExtractionError("PDF_TOO_MUCH_TEXT")
            pages.append(text)
    except ExtractionError:
        raise
    except Exception:
        raise ExtractionError("PDF_INVALID") from None
    if not any(pages):
        raise ExtractionError("PDF_NO_TEXT")
    return pages
