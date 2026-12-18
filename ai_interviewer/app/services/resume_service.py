from pathlib import Path
from uuid import uuid4

import fitz
from fastapi import UploadFile

from app.config import settings


class ResumeValidationError(ValueError):
    pass


def _validate_pdf_metadata(filename: str | None, content_type: str | None) -> None:
    if content_type != "application/pdf":
        raise ResumeValidationError("Only PDF files are accepted.")
    if not filename or not filename.lower().endswith(".pdf"):
        raise ResumeValidationError("The uploaded file must have a .pdf extension.")


def extract_resume_text_from_bytes(
    filename: str | None,
    content_type: str | None,
    data: bytes,
) -> tuple[Path, str]:
    """Validate PDF bytes, extract readable text, and persist to private uploads."""
    _validate_pdf_metadata(filename, content_type)
    if not data:
        raise ResumeValidationError("The uploaded PDF is empty.")
    if len(data) > settings.max_upload_bytes:
        raise ResumeValidationError(
            f"The PDF exceeds the {settings.max_upload_bytes // (1024 * 1024)} MB limit."
        )
    if data[:4] != b"%PDF":
        raise ResumeValidationError("The uploaded file is not a valid PDF.")

    destination = settings.upload_dir / f"{uuid4().hex}.pdf"
    try:
        document = fitz.open(stream=data, filetype="pdf")
        text = "\n".join(page.get_text("text") for page in document)
        document.close()
    except (fitz.FileDataError, RuntimeError) as exc:
        raise ResumeValidationError("The PDF could not be read.") from exc
    if len(text.strip()) < 50:
        raise ResumeValidationError("The PDF contains no readable text.")

    destination.write_bytes(data)
    return destination, text.strip()


def extract_resume_text(upload: UploadFile) -> tuple[Path, str]:
    _validate_pdf_metadata(upload.filename, upload.content_type)
    data = upload.file.read(settings.max_upload_bytes + 1)
    return extract_resume_text_from_bytes(upload.filename, upload.content_type, data)
