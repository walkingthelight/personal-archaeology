#!/usr/bin/env python3
# DEPRECATED 2026-09-30 — Superseded by the ToC/DB pipeline (smi_seed_books.py + smi_extract_works.py, which stay in py scripts/). This was the vision-based Batch API inventory: pilot, full run, apply, dedupe and one-off fixes; Phase 2 executed 2026-07-04 and scripts archived 2026-09-18.
# Moved from: py scripts/smi_fix_hallucinated_tags.py. Not maintained; may reference paths or services that no longer exist.
"""One-off correction for the "grab-bag" tag hallucination bug: a batch of
files got most/all of the 12-tag closed vocabulary dumped onto them at once
(e.g. Choral+TTBB+SATB+Rock/Pop+FakeBook+Classical+Opera+Film Scores on a
single file), which is never actually correct for one piece. Several of these
entries even self-diagnosed the corruption in their own 'notes' field and
named the intended tags; those are trusted verbatim below. The rest were
resolved by hand from voicing/notes/title plus the file's folder path (e.g.
'_Vocal Scores' folders = full/complete show scores -> 'Vocal Score' alone;
a single-song excerpt from a Musical Theater show -> 'Vocal Score' +
'Rock/Pop', matching the pattern the model itself gave for "On My Own",
"The Sound of Music", and "I'm Here").

Two entries (Man of La Mancha "script", In the Heights "audition sides") are
not actually sheet music — libretto/dialogue documents — so their tags are
cleared to empty rather than guessed at; category is left as-is for now.

Edits full_run/full_results.json in place (backup written alongside) and
regenerates full_report.md / needs_review.md via smi_full_run.write_reports.
Does not touch any real sheet-music files.
"""
import json
import shutil

from smi_pilot_inventory import forscore_fields
from smi_full_run import OUT_JSON, write_reports

# path (relative to library root, matches r["_path"]) -> corrected tags
CORRECTIONS: dict[str, list[str]] = {
    "Musical Theater/_Vocal Scores/K&e Kiss of the Spider Woman (pc).pdf": ["Vocal Score"],
    "Musical Theater/_Vocal Scores/Berger Starmania.pdf": ["Vocal Score", "Rock/Pop"],
    "Musical Theater/_Composers/_Sondheim, Stephen/Sondheim - the Ballad of Guiteau.pdf":
        ["Vocal Score", "Rock/Pop"],
    "_listed/Musical Theater/Man of La Mancha Script.pdf": [],  # libretto, not a score
    "Musical Theater/_Vocal Scores/Bernstein West Side Story Vs.pdf": ["Vocal Score"],
    "Musical Theater/_Composers/_B & S/Les Mis - on My Own.pdf": ["Vocal Score", "Rock/Pop"],
    "Musical Theater/_Vocal Scores/Brooks Young Frankenstein.pdf": ["Vocal Score"],
    "Pop or Rock/The Sound of Music.pdf": ["Rock/Pop", "Songbook"],
    "Musical Theater/_Vocal Scores/Lmm in the Heights Sides.pdf": [],  # dialogue sides, not notation
    "Musical Theater/_Vocal Scores/Sondheim - Forum Score.pdf": ["Vocal Score"],
    "Musical Theater/_Composers/_Jackson, Michael R/Mrj a Strange Loop B Flat.pdf":
        ["Vocal Score", "Rock/Pop"],
    "Musical Theater/_Vocal Scores/Holman Urinetown.pdf": ["Vocal Score"],
    "Musical Theater/_Composers/_Ahrens & Flaherty/A&f - Some Girls (1).pdf":
        ["Vocal Score", "Rock/Pop"],
    "_listed/Musical Theater/Good Night My Someone.pdf": ["Vocal Score", "Rock/Pop"],
    "Musical Theater/_Vocal Scores/S&c Annie.pdf": ["Vocal Score"],
    "Musical Theater/_Composers/_Webber, Andrew Lloyd/Alw Memory.pdf": ["Vocal Score", "Rock/Pop"],
    "Choral/Tin - Calling All Dawns.pdf": ["Choral", "Vocal Score"],
    "_listed/Pop/James Bond for Your Eyes Only.pdf": ["Rock/Pop", "Film Scores"],
    "_listed/Musical Theater/Finn - I - D Rather Be Sailing.pdf": ["Vocal Score", "Rock/Pop"],
    "Musical Theater/_Vocal Scores/Finn Falsettos Act 1.pdf": ["Vocal Score"],
    "Musical Theater/_Composers/_Sondheim, Stephen/Sondheim - Like It Was.pdf":
        ["Vocal Score", "Rock/Pop"],
    "Musical Theater/_Composers/_Jackson, Michael R/Mrj Inwood Daddy.pdf":
        ["Vocal Score", "Rock/Pop"],
    "Musical Theater/_Vocal Scores/Alw Phantom of the Opera Pvs.pdf": ["Vocal Score"],
    "Musical Theater/_Composers/_Schwartz, Stephen/Schwartz - Close to Home.pdf":
        ["Vocal Score", "Rock/Pop"],
    "_listed/Musical Theater/Im Here.pdf": ["Vocal Score", "Rock/Pop"],
}


def main() -> None:
    data = json.loads(OUT_JSON.read_text())
    backup = OUT_JSON.with_suffix(".json.bak3")
    shutil.copy(OUT_JSON, backup)

    by_path = {r["_path"]: (cid, r) for cid, r in data.items() if "error" not in r}
    changes = []
    missing = []
    for path, new_tags in CORRECTIONS.items():
        hit = by_path.get(path)
        if not hit:
            missing.append(path)
            continue
        cid, r = hit
        before = list(r.get("tags", []))
        if before == new_tags:
            continue
        r["tags"] = new_tags
        r["_forscore"] = forscore_fields(r)
        changes.append((path, before, new_tags))

    OUT_JSON.write_text(json.dumps(data, indent=1, ensure_ascii=False))
    write_reports(data)

    print(f"\n{len(changes)} entries changed (backup at {backup.name}):\n")
    for path, before, after in changes:
        print(f"- {path}\n    before: {before}\n    after:  {after}")
    if missing:
        print(f"\nWARNING - paths not found in results ({len(missing)}):")
        for p in missing:
            print(f"  {p}")


if __name__ == "__main__":
    main()
