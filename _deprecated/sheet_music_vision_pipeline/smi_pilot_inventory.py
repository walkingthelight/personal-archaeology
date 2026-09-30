#!/usr/bin/env python3
# DEPRECATED 2026-09-30 — Superseded by the ToC/DB pipeline (smi_seed_books.py + smi_extract_works.py, which stay in py scripts/). This was the vision-based Batch API inventory: pilot, full run, apply, dedupe and one-off fixes; Phase 2 executed 2026-07-04 and scripts archived 2026-09-18.
# Moved from: py scripts/smi_pilot_inventory.py. Not maintained; may reference paths or services that no longer exist.
"""Sheet music inventory pilot — DRY RUN ONLY.

Reads each PDF in sample_pdfs/, sends cover pages + context to the Claude API,
and writes a proposed-changes report (pilot_report.md + pilot_results.json).
No files are renamed or modified.
"""

import base64
import json
import re
import subprocess
import sys
import tempfile
from pathlib import Path

import anthropic

PROJECT_DIR = Path(
    "/Users/carlosdeleon/_Claude Working Folder/projects in work/sheet_music_inventory"
)
SAMPLE_DIR = PROJECT_DIR / "sample_pdfs"
OUT_JSON = PROJECT_DIR / "pilot_results.json"
OUT_REPORT = PROJECT_DIR / "pilot_report.md"
MODEL = "claude-opus-4-8"
RENDER_DPI = 100

TAG_VOCABULARY = """\
Choral       — music written for a choir (multiple voice parts with lyrics under the staves).
TTBB         — men's chorus voicing (Tenor I, Tenor II, Baritone, Bass). Implies Choral.
SATB         — mixed chorus voicing (Soprano, Alto, Tenor, Bass). Implies Choral.
Rock/Pop     — popular music: rock, pop, R&B, country, jazz standards, singer-songwriter.
Vocal Score  — the complete continuous score of a stage show (musical/opera), usually long,
               often labeled "Vocal Score" or "Piano/Vocal Score" on the cover.
Songbook     — a collection/anthology that is NOT a continuous score: musical-theater
               "Vocal Selections" books and artist-specific collections ("The Best of ...").
FakeBook     — books whose title contains "fake book" or "real book"; all-lead-sheet books;
               ALSO any single-song lead sheet (melody line + chord symbols + lyrics, no
               written-out accompaniment) — the format matters, not whether it's a book.
Practice     — instructional/method books (Alfred, "Easy Piano", leveled/graded books).
Disney       — Disney music. Strongest signal: copyright lines such as
               "(c) Walt Disney Music Company" or "Wonderland Music Company" on the first
               music page; also well-known Disney titles.
Classical    — Western classical repertoire (recognized classical composers, art music).
Opera        — operatic repertoire (arias, opera vocal scores, recognized opera titles).
Film Scores  — INSTRUMENTAL music from films only (themes, suites, underscore). If the
               piece has a vocal line or lyrics, it is NOT a Film Score even if it comes
               from or appears in a movie ("Come What May" from Moulin Rouge is Rock/Pop,
               not Film Scores; a John Williams instrumental theme IS Film Scores).\
"""

RULES = """\
- Apply EVERY tag that fits; multiple tags are encouraged. Do not pick a single best tag.
- TTBB or SATB automatically also gets Choral.
- The file's folder path and current filename are hints, but page content overrides them.
  In particular, a sung movie song filed under a "Film Scores" folder is NOT tagged
  Film Scores (that tag requires instrumental-only music).
- Any file located in a "Books" folder is definitely a book: decide WHICH book tag applies
  (Vocal Score, Songbook, FakeBook, or Practice). Books elsewhere: use page count, cover
  text, and table of contents to decide.
- "Vocal Selections" on a cover means Songbook, not Vocal Score.
- For a Vocal Score or book, the title is the show/collection title, not the first song.
- Composers list: individual people. Include lyricists here too if credited as
  words-and-music; put an arranger only in the arranger field.
- difficulty: your 1-3 estimate (1 easy, 2 medium, 3 hard) of playing/singing difficulty,
  or null if you cannot judge.
- confidence: 0-1 for the metadata as a whole; use < 0.7 when the title, composer, or
  book type is a real guess.
- Do not repeat a tag. Notes are for musical/content observations a human should see
  (extra songs in the file, mismatched titles, unusual editions) — never commentary
  about the JSON schema, enums, or your formatting choices.\
"""

OUTPUT_SCHEMA = {
    "type": "object",
    "properties": {
        "title": {"type": "string", "description": "Piece/show/collection title as printed"},
        "composers": {"type": "array", "items": {"type": "string"}},
        "arranger": {"type": ["string", "null"]},
        "source": {
            "type": ["string", "null"],
            "description": "Show, film, album, or commission the piece comes from",
        },
        "voicing": {
            "type": ["string", "null"],
            "description": "e.g. TTBB, SATB, solo voice + piano, lead sheet, piano solo",
        },
        "category": {
            "type": "string",
            "enum": [
                "Choral", "Classical", "Film Scores", "Musical Theater",
                "Opera", "Pop or Rock", "Traditional", "Books", "Other",
            ],
            "description": "Single top-level category (becomes forScore Genre)",
        },
        "tags": {
            "type": "array",
            "items": {
                "type": "string",
                "enum": [
                    "Choral", "TTBB", "SATB", "Rock/Pop", "Vocal Score",
                    "Songbook", "FakeBook", "Practice", "Disney",
                    "Classical", "Opera", "Film Scores",
                ],
            },
        },
        "difficulty": {
            "type": ["integer", "null"],
            "description": "1, 2, or 3 only (1 easy, 3 hard); null if unjudgeable",
        },
        "confidence": {"type": "number"},
        "notes": {
            "type": "string",
            "description": "Anything ambiguous or worth a human look; empty if none",
        },
    },
    "required": [
        "title", "composers", "arranger", "source", "voicing",
        "category", "tags", "difficulty", "confidence", "notes",
    ],
    "additionalProperties": False,
}


def page_count(pdf: Path) -> int:
    out = subprocess.run(
        ["pdfinfo", str(pdf)], capture_output=True, text=True
    ).stdout
    m = re.search(r"^Pages:\s+(\d+)", out, re.M)
    return int(m.group(1)) if m else 0


def extract_text(pdf: Path, last_page: int = 2) -> str:
    out = subprocess.run(
        ["pdftotext", "-f", "1", "-l", str(last_page), str(pdf), "-"],
        capture_output=True, text=True,
    ).stdout
    return out.strip()[:4000]


def render_pages(pdf: Path, pages: list[int]) -> list[bytes]:
    images = []
    with tempfile.TemporaryDirectory() as td:
        for p in pages:
            subprocess.run(
                ["pdftoppm", "-jpeg", "-r", str(RENDER_DPI),
                 "-f", str(p), "-l", str(p), str(pdf), f"{td}/pg{p}"],
                capture_output=True,
            )
            hits = sorted(Path(td).glob(f"pg{p}*.jpg"))
            if hits:
                images.append(hits[0].read_bytes())
    return images


def sanitize_filename(title: str) -> str:
    name = re.sub(r'[/\\:*?"<>|]', "-", title).strip().rstrip(".")
    return (name[:120] or "Untitled") + ".pdf"


def analyze(client: anthropic.Anthropic, pdf: Path) -> dict:
    pages = page_count(pdf)
    look_at = [1, 2] if pages >= 2 else [1]
    if pages >= 20:
        look_at.append(3)  # likely TOC / front matter in books
    images = render_pages(pdf, look_at)
    text = extract_text(pdf)

    content = []
    for img in images:
        content.append({
            "type": "image",
            "source": {
                "type": "base64",
                "media_type": "image/jpeg",
                "data": base64.standard_b64encode(img).decode(),
            },
        })
    context_lines = [
        f"Current filename: {pdf.name}",
        f"Folder path hint: {pdf.parent.name}",
        f"Total pages in PDF: {pages}",
    ]
    if text:
        context_lines.append(f"Embedded text from pages 1-2:\n{text}")
    content.append({
        "type": "text",
        "text": (
            "Identify this piece of sheet music from the page images and context "
            "above, and fill in the metadata JSON.\n\n"
            "TAG VOCABULARY (closed list — use only these):\n"
            f"{TAG_VOCABULARY}\n\nRULES:\n{RULES}\n\nCONTEXT:\n"
            + "\n".join(context_lines)
        ),
    })

    response = client.messages.create(
        model=MODEL,
        max_tokens=2000,
        messages=[{"role": "user", "content": content}],
        extra_body={"output_config": {"format": {
            "type": "json_schema", "schema": OUTPUT_SCHEMA,
        }}},
    )
    if response.stop_reason == "refusal":
        return {"error": "refused"}
    raw = next(b.text for b in response.content if b.type == "text")
    result = json.loads(raw)
    result["_usage"] = {
        "input_tokens": response.usage.input_tokens,
        "output_tokens": response.usage.output_tokens,
    }
    return result


def forscore_fields(r: dict) -> dict:
    authors = list(r["composers"])
    if r.get("arranger"):
        authors.append(f"arr. {r['arranger']}")
    keywords = list(r["tags"])
    if r.get("_key"):
        note, is_minor = r["_key"]
        from smi_keysig import key_to_forscore
        sf, mi = key_to_forscore(note, is_minor)
        keywords.append(f"keysf:{sf}")
        keywords.append(f"keymi:{mi}")
    return {
        "Title": r["title"],
        "Author": ", ".join(authors),
        "Subject": r["category"],
        "Keywords": ", ".join(keywords),
    }


def main() -> None:
    client = anthropic.Anthropic()
    pdfs = sorted(SAMPLE_DIR.glob("*.pdf"))
    if not pdfs:
        sys.exit(f"No PDFs found in {SAMPLE_DIR}")

    results, proposed_names = [], {}
    for pdf in pdfs:
        print(f"Analyzing: {pdf.name} ...", flush=True)
        try:
            r = analyze(client, pdf)
        except Exception as e:
            r = {"error": f"{type(e).__name__}: {e}"}
        r["_file"] = pdf.name
        if "error" not in r:
            r["tags"] = list(dict.fromkeys(r["tags"]))
            name = sanitize_filename(r["title"])
            if name.lower() in proposed_names:
                comp = r["composers"][0] if r["composers"] else "Unknown"
                name = sanitize_filename(f"{r['title']} ({comp})")
                r["_collision_with"] = proposed_names[name.lower()] if name.lower() in proposed_names else proposed_names.get(sanitize_filename(r['title']).lower())
            proposed_names.setdefault(name.lower(), pdf.name)
            r["_proposed_name"] = name
            r["_forscore"] = forscore_fields(r)
        results.append(r)

    OUT_JSON.write_text(json.dumps(results, indent=2, ensure_ascii=False))

    lines = ["# Sheet Music Inventory — Pilot Dry Run\n",
             "No files were modified. Review proposed changes below.\n"]
    total_in = total_out = 0
    for r in results:
        lines.append(f"\n## {r['_file']}")
        if "error" in r:
            lines.append(f"- **ERROR:** {r['error']}")
            continue
        fs = r["_forscore"]
        lines.append(f"- **Proposed filename:** `{r['_proposed_name']}`")
        lines.append(f"- **Title:** {fs['Title']}")
        lines.append(f"- **Author (composers):** {fs['Author'] or '—'}")
        lines.append(f"- **Subject (genre):** {fs['Subject']}")
        lines.append(f"- **Keywords (tags):** {fs['Keywords'] or '—'}")
        if r.get("source"):
            lines.append(f"- **Source:** {r['source']}")
        if r.get("voicing"):
            lines.append(f"- **Voicing:** {r['voicing']}")
        flag = " ⚠️ LOW" if r["confidence"] < 0.7 else ""
        lines.append(f"- **Confidence:** {r['confidence']:.2f}{flag}")
        if r.get("notes"):
            lines.append(f"- **Notes:** {r['notes']}")
        u = r.get("_usage", {})
        total_in += u.get("input_tokens", 0)
        total_out += u.get("output_tokens", 0)
    cost = total_in / 1e6 * 5 + total_out / 1e6 * 25  # Opus 4.8 $5/$25 per MTok
    lines.append(f"\n---\nTokens: {total_in:,} in / {total_out:,} out — approx cost ${cost:.2f}")
    OUT_REPORT.write_text("\n".join(lines))
    print(f"\nDone. Report: {OUT_REPORT}\nRaw results: {OUT_JSON}")


if __name__ == "__main__":
    main()
