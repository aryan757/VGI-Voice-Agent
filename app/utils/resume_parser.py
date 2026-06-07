import io
from fastapi import UploadFile, HTTPException
import pypdf
import docx


async def extract_resume_text(file: UploadFile) -> str:
    raw_bytes = await file.read()
    content_type = file.content_type or ""
    filename = file.filename or ""

    if "pdf" in content_type or filename.endswith(".pdf"):
        return _extract_pdf(raw_bytes)

    if "wordprocessingml" in content_type or filename.endswith(".docx"):
        return _extract_docx(raw_bytes)

    if "text" in content_type or filename.endswith(".txt"):
        return raw_bytes.decode("utf-8", errors="ignore")

    raise HTTPException(
        status_code=400,
        detail=f"Unsupported file type '{filename}'. Please upload PDF, DOCX, or TXT.",
    )


def _extract_pdf(raw: bytes) -> str:
    reader = pypdf.PdfReader(io.BytesIO(raw))
    return "\n".join(page.extract_text() or "" for page in reader.pages).strip()


def _extract_docx(raw: bytes) -> str:
    doc = docx.Document(io.BytesIO(raw))
    return "\n".join(p.text for p in doc.paragraphs).strip()
