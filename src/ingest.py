"""PDF/DOCX -> plain text conversion, hashing, and contract archival."""

import hashlib
from pathlib import Path

import docx
import pdfplumber


class IngestError(RuntimeError):
    """Raised when a contract file can't be read or has no extractable text."""


def compute_sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def extract_text_from_docx(path: Path) -> str:
    try:
        document = docx.Document(str(path))
    except Exception as e:
        raise IngestError(f"Couldn't read {path.name} as a .docx file: {e}") from e
    parts = [p.text for p in document.paragraphs if p.text.strip()]
    for table in document.tables:
        for row in table.rows:
            parts.append(" | ".join(cell.text for cell in row.cells))
    return "\n".join(parts)


def extract_text_from_pdf(path: Path) -> str:
    parts = []
    try:
        with pdfplumber.open(str(path)) as pdf:
            for page in pdf.pages:
                text = page.extract_text()
                if text:
                    parts.append(text)
    except Exception as e:
        raise IngestError(f"Couldn't read {path.name} as a .pdf file: {e}") from e
    return "\n".join(parts)


def extract_text(path: Path) -> str:
    suffix = path.suffix.lower()
    if suffix == ".docx":
        text = extract_text_from_docx(path)
    elif suffix == ".pdf":
        text = extract_text_from_pdf(path)
    else:
        raise IngestError(f"Unsupported contract file type: {suffix}")
    if not text.strip():
        raise IngestError(
            f"No text could be extracted from {path.name} — it may be a scanned "
            "image with no text layer. Fill in the fields manually below."
        )
    return text


def archive_contract(data: bytes, filename: str, contracts_dir: Path) -> Path:
    contracts_dir.mkdir(parents=True, exist_ok=True)
    stem = Path(filename).stem
    suffix = Path(filename).suffix
    candidate = contracts_dir / filename
    version = 2
    while candidate.exists():
        candidate = contracts_dir / f"{stem}-v{version}{suffix}"
        version += 1
    candidate.write_bytes(data)
    return candidate
