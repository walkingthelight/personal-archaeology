#!/usr/bin/env python3
# DEPRECATED 2026-09-30 — Superseded by the ToC/DB pipeline (smi_seed_books.py + smi_extract_works.py, which stay in py scripts/). This was the vision-based Batch API inventory: pilot, full run, apply, dedupe and one-off fixes; Phase 2 executed 2026-07-04 and scripts archived 2026-09-18.
# Moved from: py scripts/smi_fix_choral_conflict.py. Not maintained; may reference paths or services that no longer exist.
"""One-off correction: 'Choral' (category or tag) should not coexist with the
'Vocal Score' tag or 'Musical Theater' category, UNLESS the piece is actually
scored for a vocal ensemble (SATB/TTBB/SSA/SSAA/SAB/etc., or explicitly a
choir/chorus/chorale). Ensemble scoring is judged from the free-text
'voicing' field, not the tags list — several entries carry an ensemble tag
(e.g. TTBB) that contradicts their own voicing text (e.g. 'solo voice +
piano'), so voicing is the more trustworthy signal here.

Edits full_run/full_results.json in place (backup written alongside) and
regenerates full_report.md / needs_review.md via smi_full_run.write_reports.
Does not touch any real sheet-music files.
"""
import json
import re
import shutil
from pathlib import Path

from smi_pilot_inventory import forscore_fields
from smi_full_run import OUT_JSON, write_reports

ENSEMBLE_RE = re.compile(
    r"\b(TTBB|TTB|SATB|SSAA|SSA|SAB|SAT|SA)\b|choir|chorus|chorale|ensemble",
    re.IGNORECASE,
)


def is_ensemble(voicing: str | None) -> bool:
    return bool(voicing) and bool(ENSEMBLE_RE.search(voicing))


def main() -> None:
    data = json.loads(OUT_JSON.read_text())
    backup = OUT_JSON.with_suffix(".json.bak")
    shutil.copy(OUT_JSON, backup)

    changes = []
    for cid, r in data.items():
        if "error" in r:
            continue
        cat = r.get("category")
        tags = r.get("tags", [])
        has_choral = cat == "Choral" or "Choral" in tags
        has_conflict_source = cat == "Musical Theater" or "Vocal Score" in tags
        if not (has_choral and has_conflict_source):
            continue
        if is_ensemble(r.get("voicing")):
            continue  # exception applies — leave as-is

        before = {"category": cat, "tags": list(tags)}
        new_tags = [t for t in tags if t != "Choral"]
        new_cat = cat
        if cat == "Choral":
            # category can't be blank; fall back to Musical Theater when the
            # Vocal Score tag is what triggered the conflict, else Other.
            new_cat = "Musical Theater" if "Vocal Score" in tags else "Other"
        r["tags"] = new_tags
        r["category"] = new_cat
        r["_forscore"] = forscore_fields(r)
        changes.append((r["_path"], before, {"category": new_cat, "tags": new_tags},
                        r.get("voicing")))

    OUT_JSON.write_text(json.dumps(data, indent=1, ensure_ascii=False))
    write_reports(data)

    print(f"\n{len(changes)} entries changed (backup at {backup.name}):\n")
    for path, before, after, voicing in changes:
        print(f"- {path}")
        print(f"    before: category={before['category']!r} tags={before['tags']}")
        print(f"    after:  category={after['category']!r} tags={after['tags']}")
        print(f"    voicing: {voicing!r}")


if __name__ == "__main__":
    main()
