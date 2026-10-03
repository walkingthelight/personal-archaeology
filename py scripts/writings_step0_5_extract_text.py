#!/usr/bin/env python3
"""
writings_step0_5_extract_text.py

Writings excavation, Step 0.5: turn Step 0's inventory into actual plain
text for every text_convertible file, and cleanly separate out everything
that isn't a real triage candidate -- the out-of-scope non-literary files
and the unresolvable .gdoc placeholders -- so neither silently contaminates
the population a reasoning pass will eventually read (the same reasoning
as keeping Photos-of-the-Days and poetry-lyrics explicitly named and held
out elsewhere in this project, rather than letting them ride along by
default).

Extraction method per format, chosen to minimize new dependencies on a
macOS machine:

  .txt                  read directly (utf-8, errors="replace")
  .doc / .docx / .rtf   macOS's built-in `textutil` CLI via subprocess --
                         zero pip dependencies, handles all three formats
                         reliably, already present on every Mac
  .pdf                  pdfplumber (pip install pdfplumber --break-system-packages
                         if not already present) -- textutil does not
                         handle PDF
  .highland / .fountain read directly as utf-8 text. Highland/Fountain
                         screenplay files are, in the versions this archive
                         predates any bundle-format change, plain text with
                         Fountain markup -- if a given file fails to decode
                         as text (e.g. it turns out to be a zip-bundled
                         newer-format Highland file), it's caught and
                         routed to the failures list rather than crashing
                         the run, since that's a real, not-yet-seen edge
                         case worth a human look rather than a guess.

Every text_convertible row from Step 0 ends up in exactly one of two
output files: writings_step0_5_candidates.jsonl (extraction succeeded,
word count > 0) or writings_step0_5_extraction_failed.jsonl (extraction
raised, or produced empty/whitespace-only text -- e.g. a scanned-image PDF
with no text layer). Failures are not a dead end, just a flag: some of
these (old .doc files especially) may need a manual open-and-resave, or a
different tool, before they can be pulled in -- deliberately surfaced
rather than silently dropped, same principle as every triage step upstream
of this one.

The non_literary and gdoc_placeholder buckets from Step 0 are passed
through unchanged into their own small output files, for the record --
not reprocessed, not silently discarded.

Idempotent: skips any relative_path already present in the candidates or
failures output, so a partial run (e.g. pdfplumber not yet installed) can
be safely re-run after fixing the environment without redoing completed
work.

Usage:
    python3 writings_step0_5_extract_text.py --dry-run
    python3 writings_step0_5_extract_text.py
    python3 writings_step0_5_extract_text.py --limit 10 --dry-run   # smoke test

Project: Personal Archaeology — Writings/Vlog extraction
Status: done
Needs: pip: pdfplumber; programs: textutil
"""

import argparse
import html
import json
import re
import subprocess
import sys
import zipfile
from pathlib import Path

SOURCE_ROOT = Path(
    "/Users/carlosdeleon/_Claude Working Folder/_Personal Archaeology/"
    "Archive/Raw Source Data/Writings"
)
BATCHING_DIR = Path(
    "/Users/carlosdeleon/_Claude Working Folder/_Personal Archaeology/"
    "Archive/Archive Index"
)
INVENTORY_PATH = BATCHING_DIR / "writings_step0_inventory.jsonl"
CANDIDATES_PATH = BATCHING_DIR / "writings_step0_5_candidates.jsonl"
FAILED_PATH = BATCHING_DIR / "writings_step0_5_extraction_failed.jsonl"
OUT_OF_SCOPE_PATH = BATCHING_DIR / "writings_step0_5_out_of_scope.jsonl"
GDOC_PATH = BATCHING_DIR / "writings_step0_5_gdoc_placeholders.jsonl"

TEXTUTIL_EXTS = {".doc", ".docx", ".rtf"}
PLAINTEXT_EXTS = {".txt", ".fountain"}
PDF_EXTS = {".pdf"}
# .highland files are actually zip bundles (*.textbundle/text.fountain inside).
# A rare old one may be flat text -- the handler tries zip first, then plaintext.
HIGHLAND_EXTS = {".highland"}
ABW_EXTS = {".abw"}

# Entry inside a .highland/.textbundle zip that holds the actual screenplay text.
_TEXTBUNDLE_ENTRY = re.compile(r"text\.(fountain|md|markdown|txt)$", re.I)


def load_jsonl(path):
    if not path.exists():
        return []
    rows = []
    with path.open(encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line:
                rows.append(json.loads(line))
    return rows


def load_existing_paths(*paths):
    done = set()
    for path in paths:
        for row in load_jsonl(path):
            done.add(row["relative_path"])
    return done


def extract_via_textutil(full_path: Path) -> str:
    result = subprocess.run(
        ["textutil", "-convert", "txt", "-stdout", str(full_path)],
        capture_output=True, timeout=60,
    )
    if result.returncode != 0:
        raise RuntimeError(
            f"textutil exit {result.returncode}: "
            f"{result.stderr.decode('utf-8', errors='replace').strip()}"
        )
    return result.stdout.decode("utf-8", errors="replace")


def extract_via_docx_xml(full_path: Path) -> str:
    """Dependency-free .docx fallback: read word/document.xml straight out of
    the zip and pull the <w:t> run text. Added 2026-08-31 -- a large batch of
    this archive's .docx files (the _Rhymes / RB Exports sets especially) are
    valid OOXML that `textutil` rejects outright with "not in the correct
    format"; their text comes out cleanly this way."""
    with zipfile.ZipFile(full_path) as z:
        xml = z.read("word/document.xml").decode("utf-8", errors="replace")
    body = re.search(r"<w:body[^>]*>(.*)</w:body>", xml, re.S)
    xml = body.group(1) if body else xml
    lines = []
    for para in re.split(r"</w:p>", xml):
        para = re.sub(r"<w:br\s*/?>", "\n", para)
        runs = re.findall(r"<w:t[^>]*>(.*?)</w:t>", para, re.S)
        if runs:
            lines.append(html.unescape("".join(runs)))
    return "\n".join(lines)


def extract_via_highland(full_path: Path) -> str:
    """.highland files are zip bundles containing <name>.textbundle/text.fountain
    (or .md/.txt). Extract that entry. Falls back to a plain-text read for the
    rare pre-bundle flat-text .highland file."""
    try:
        with zipfile.ZipFile(full_path) as z:
            entries = [n for n in z.namelist() if _TEXTBUNDLE_ENTRY.search(n)]
            if not entries:
                raise RuntimeError(
                    "zip .highland bundle with no text.fountain/.md/.txt entry "
                    f"-- entries: {z.namelist()[:10]}"
                )
            # If somehow more than one, take the longest (the real draft).
            best = max(entries, key=lambda n: z.getinfo(n).file_size)
            return z.read(best).decode("utf-8", errors="replace")
    except zipfile.BadZipFile:
        text = extract_via_plaintext(full_path)
        if looks_like_binary_garbage(text):
            raise RuntimeError(
                "not a zip bundle and not decodable as plain text -- needs a "
                "manual look"
            )
        return text


def extract_via_abw(full_path: Path) -> str:
    """AbiWord .abw is plain AWML/XML; paragraph text sits in <p>...</p>."""
    raw = full_path.read_text(encoding="utf-8", errors="replace")
    paras = re.findall(r"<p[^>]*>(.*?)</p>", raw, re.S)
    if not paras:
        # No <p> structure -- strip all tags as a last resort.
        body = re.sub(r"<[^>]+>", " ", raw)
        return html.unescape(re.sub(r"\s+", " ", body)).strip()
    return "\n".join(
        html.unescape(re.sub(r"<[^>]+>", "", p)).strip() for p in paras
    )


def extract_via_plaintext(full_path: Path) -> str:
    raw = full_path.read_bytes()
    try:
        return raw.decode("utf-8")
    except UnicodeDecodeError:
        # Fall back to latin-1 (never raises) but flag it's a fallback --
        # a genuinely binary/bundled file will still decode "successfully"
        # here as garbage, so the caller checks for suspicious content
        # separately rather than trusting decode success alone.
        return raw.decode("latin-1")


def looks_like_binary_garbage(text: str) -> bool:
    """Cheap heuristic: a real Fountain/plaintext file should be almost
    entirely printable characters and newlines. A mis-decoded binary/zip
    file will have a lot of control characters or the replacement
    character. Used only to route suspicious .highland/.fountain reads to
    the failures list instead of trusting a bad decode as real text."""
    if not text:
        return True
    sample = text[:5000]
    printable = sum(1 for c in sample if c.isprintable() or c in "\n\r\t")
    return (printable / len(sample)) < 0.85


def extract_via_pdfplumber(full_path: Path) -> str:
    try:
        import pdfplumber
    except ImportError:
        raise RuntimeError(
            "pdfplumber not installed -- run: "
            "pip install pdfplumber --break-system-packages"
        )
    text_parts = []
    with pdfplumber.open(full_path) as pdf:
        for page in pdf.pages:
            page_text = page.extract_text()
            if page_text:
                text_parts.append(page_text)
    return "\n\n".join(text_parts)


def _method_for_ext(ext: str) -> str:
    if ext in TEXTUTIL_EXTS:
        return "textutil"
    if ext in PDF_EXTS:
        return "pdfplumber"
    if ext in HIGHLAND_EXTS:
        return "highland_bundle"
    if ext in ABW_EXTS:
        return "abw_xml"
    return "plaintext"


def extract_text(full_path: Path, ext: str) -> str:
    if ext in TEXTUTIL_EXTS:
        try:
            text = extract_via_textutil(full_path)
        except RuntimeError:
            text = ""
        if text.strip():
            return text
        if ext == ".docx":
            # textutil rejected or emptied it -- try reading the OOXML directly.
            return extract_via_docx_xml(full_path)
        raise RuntimeError(
            "textutil produced no text and no fallback available for this format"
        )
    if ext in PDF_EXTS:
        return extract_via_pdfplumber(full_path)
    if ext in HIGHLAND_EXTS:
        return extract_via_highland(full_path)
    if ext in ABW_EXTS:
        return extract_via_abw(full_path)
    if ext in PLAINTEXT_EXTS:
        text = extract_via_plaintext(full_path)
        if looks_like_binary_garbage(text):
            raise RuntimeError(
                "decoded but looks like binary/bundle content, not plain "
                "text -- needs a manual look, not a guessed re-decode"
            )
        return text
    raise RuntimeError(f"no extraction method registered for extension {ext!r}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--limit", type=int, default=None,
        help="only process the first N not-yet-attempted candidates (smoke testing)",
    )
    parser.add_argument(
        "--dry-run", action="store_true",
        help="report what would be attempted without extracting or writing output",
    )
    args = parser.parse_args()

    if not INVENTORY_PATH.exists():
        raise SystemExit(
            f"Inventory not found: {INVENTORY_PATH}\n"
            "Run writings_step0_inventory.py first."
        )

    inventory = load_jsonl(INVENTORY_PATH)
    by_bucket = {"text_convertible": [], "non_literary": [], "gdoc_placeholder": [], "stat_error": []}
    for row in inventory:
        by_bucket.setdefault(row["bucket"], []).append(row)

    already_done = load_existing_paths(CANDIDATES_PATH, FAILED_PATH)
    todo = [r for r in by_bucket["text_convertible"] if r["relative_path"] not in already_done]

    print(f"Inventory: {len(inventory)} total rows")
    print(f"  text_convertible: {len(by_bucket['text_convertible'])} "
          f"({len(already_done)} already attempted, {len(todo)} remaining)")
    print(f"  non_literary:     {len(by_bucket['non_literary'])} (pass-through, out of scope)")
    print(f"  gdoc_placeholder: {len(by_bucket['gdoc_placeholder'])} (pass-through, unresolved)")
    if by_bucket["stat_error"]:
        print(f"  stat_error:       {len(by_bucket['stat_error'])} (see inventory for detail)")

    if args.limit is not None:
        todo = todo[: args.limit]
        print(f"\n--limit applied: processing {len(todo)} candidates this run.")

    if args.dry_run:
        print("\nDRY RUN -- would attempt extraction on:")
        for row in todo[:20]:
            print(f"  + [{row['extension']}] {row['relative_path']}")
        if len(todo) > 20:
            print(f"  ... and {len(todo) - 20} more")
        print("\nNo output written (including pass-through files).")
        return

    BATCHING_DIR.mkdir(parents=True, exist_ok=True)

    # Pass-through buckets: only write rows not already present, so this
    # script stays safely re-runnable.
    already_out_of_scope = {r["relative_path"] for r in load_jsonl(OUT_OF_SCOPE_PATH)}
    already_gdoc = {r["relative_path"] for r in load_jsonl(GDOC_PATH)}
    with OUT_OF_SCOPE_PATH.open("a", encoding="utf-8") as f:
        for row in by_bucket["non_literary"]:
            if row["relative_path"] not in already_out_of_scope:
                f.write(json.dumps(row, ensure_ascii=False) + "\n")
    with GDOC_PATH.open("a", encoding="utf-8") as f:
        for row in by_bucket["gdoc_placeholder"]:
            if row["relative_path"] not in already_gdoc:
                f.write(json.dumps(row, ensure_ascii=False) + "\n")

    extracted, failed = 0, 0
    with CANDIDATES_PATH.open("a", encoding="utf-8") as cand_out, \
         FAILED_PATH.open("a", encoding="utf-8") as fail_out:
        for i, row in enumerate(todo, 1):
            full_path = SOURCE_ROOT / row["relative_path"]
            ext = row["extension"]
            try:
                text = extract_text(full_path, ext)
                word_count = len(text.split())
                if word_count == 0:
                    raise RuntimeError("extraction succeeded but produced no text (empty or image-only)")
                record = {
                    "relative_path": row["relative_path"],
                    "extension": ext,
                    "extraction_method": _method_for_ext(ext),
                    "word_count": word_count,
                    "text": text,
                }
                cand_out.write(json.dumps(record, ensure_ascii=False) + "\n")
                extracted += 1
            except Exception as e:
                fail_out.write(json.dumps({
                    "relative_path": row["relative_path"],
                    "extension": ext,
                    "error": str(e),
                }, ensure_ascii=False) + "\n")
                failed += 1
            print(f"  {i}/{len(todo)}  extracted={extracted}  failed={failed}", end="\r")

    print()
    print(f"\n{'=' * 70}")
    print(f"Extracted: {extracted}  ->  {CANDIDATES_PATH}")
    print(f"Failed:    {failed}  ->  {FAILED_PATH}")
    print(f"Out of scope (pass-through): {len(by_bucket['non_literary'])}  ->  {OUT_OF_SCOPE_PATH}")
    print(f"Gdoc placeholders (pass-through): {len(by_bucket['gdoc_placeholder'])}  ->  {GDOC_PATH}")
    if failed:
        print(f"\n{failed} file(s) need a manual look before Step 1 -- see {FAILED_PATH.name}.")
    print("\nNext: writings_step1_dedup_check.py, which embeds every successful")
    print("candidate and checks it against the live archive before anything gets drafted.")


if __name__ == "__main__":
    main()
