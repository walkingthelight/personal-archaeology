"""
text_extract.py — Multi-format text extraction with optional windowing.

Supported formats:
  .txt, .md    — plain read
  .docx        — python-docx (paragraph text)
  .abw         — AbiWord XML (strip tags)
  .pdf         — pdfplumber (text layer only; no OCR)

Usage:
    from lib.text_extract import extract_text

    text = extract_text(path)
    text = extract_text(path, max_pages=3)
    text = extract_text(path, max_chars=4000)

Project: Shared library (lib/)
Status: dormant (no active script imports lib/; seed of the shared library)
Needs: pip: pdfplumber, python-docx
"""
from __future__ import annotations

from pathlib import Path


def extract_text(
    path: Path,
    *,
    max_pages: int | None = None,
    max_chars: int | None = None,
) -> str:
    """
    Extract plain text from a file, dispatching on extension.

    max_pages — for .pdf and .docx, limit to the first N pages/sections.
                Ignored for .txt, .md, .abw.
    max_chars — truncate the final string to this many characters.
                Applied after all other extraction and joining.

    Raises ValueError for unsupported extensions.
    Raises ImportError with an install hint if a required library is missing.
    """
    suffix = path.suffix.lower()

    if suffix in (".txt", ".md"):
        text = _read_plain(path)
    elif suffix == ".docx":
        text = _read_docx(path, max_pages=max_pages)
    elif suffix == ".abw":
        text = _read_abw(path)
    elif suffix == ".pdf":
        text = _read_pdf(path, max_pages=max_pages)
    else:
        raise ValueError(f"Unsupported file type: {suffix!r} ({path.name})")

    if max_chars and len(text) > max_chars:
        text = text[:max_chars]

    return text


# ---------------------------------------------------------------------------
# Format handlers
# ---------------------------------------------------------------------------

def _read_plain(path: Path) -> str:
    return path.read_text(encoding="utf-8-sig", errors="replace")


def _read_docx(path: Path, *, max_pages: int | None = None) -> str:
    try:
        from docx import Document
    except ImportError:
        raise ImportError("python-docx is required for .docx files: pip install python-docx")

    doc = Document(path)
    paragraphs = [p.text for p in doc.paragraphs if p.text.strip()]

    # python-docx has no native page concept; use paragraph count as a rough proxy
    # when max_pages is set (each "page" ≈ a fixed block of paragraphs).
    if max_pages is not None:
        # Heuristic: ~15 paragraphs per page for typical sheet music / scores
        paragraphs = paragraphs[: max_pages * 15]

    return "\n".join(paragraphs)


def _read_abw(path: Path) -> str:
    import xml.etree.ElementTree as ET

    tree = ET.parse(path)
    root = tree.getroot()

    # AbiWord XML: text lives in <p> elements inside <section> inside <abiword>
    # itertext() walks all text nodes, stripping tags automatically.
    chunks = []
    for elem in root.iter():
        if elem.text and elem.text.strip():
            chunks.append(elem.text.strip())
        if elem.tail and elem.tail.strip():
            chunks.append(elem.tail.strip())

    return "\n".join(chunks)


def _read_pdf(path: Path, *, max_pages: int | None = None) -> str:
    try:
        import pdfplumber
    except ImportError:
        raise ImportError("pdfplumber is required for .pdf files: pip install pdfplumber")

    pages_text: list[str] = []

    with pdfplumber.open(path) as pdf:
        pages = pdf.pages[:max_pages] if max_pages is not None else pdf.pages
        for page in pages:
            text = page.extract_text()
            if text and text.strip():
                pages_text.append(text.strip())

    return "\n\n".join(pages_text)
