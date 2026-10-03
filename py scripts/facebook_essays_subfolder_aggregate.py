#!/usr/bin/env python3
"""Final aggregation for the Essay Subfolder Classification pass, per §7 of
`Facebook Cataloguing — Essay Subfolder Classification — Spec for Code.md`.

Call A (new Facebook drafts, 5,980 units): applies the misfile_flag
correction mechanically -- where a genuine flag names exactly one of the
other 10 folders, that becomes the unit's final `subfolder`, overriding the
model's original pick (Carlos, 2026-09-20: accept the model's own
determination without manual review). ~32 units where the flag named 2+
folders without committing are left on their original pick and routed to a
review sidecar instead of guessed at. For units whose final subfolder is
Self & Psychology because of a correction *into* it (not originally
Self & Psychology), the sub_label a few of these hint at parenthetically in
their own misfile_flag text (e.g. "Self & Psychology (body-image-size)") is
extracted where present; the rest are flagged as needing one, not silently
left blank.

Call B (existing 1,213 cards): the physical move (418 cards) already
happened via facebook_essays_recategorize_misfiled.py -- this just extracts
the flat uid/sub_label/misfile_flag/rationale deliverable per §7, unchanged
by the move itself.

Both feed the sub-label consolidation step (embedding-clustered, singletons
dropped per Carlos's 2026-09-20 call) -- not run by this script.

Output (Archive Index/):
  facebook_essays_subfolder_new.jsonl       -- uid, subfolder, sub_label, rationale (Call A)
  facebook_essays_subfolder_existing.jsonl  -- uid, sub_label, misfile_flag, rationale (Call B)
Output (this pass's own Excavation Tools dir):
  callA_misfile_ambiguous_review.jsonl      -- ~32 units, flag not actioned
  callA_needs_sub_label_review.jsonl        -- corrected-into-Self&Psych units with no extractable hint

Usage:
    ./facebook_essays_subfolder_aggregate.py

Project: Personal Archaeology — Facebook classification passes
Status: done (re-runnable)
Needs: ANTHROPIC_API_KEY
"""

import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # repo root, for `pa`
from pa.passes import facebook_essays_subfolder as fr  # noqa: E402

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # repo root, for `pa`
from pa import paths  # noqa: E402

ARCHAEOLOGY = paths.ARCHAEOLOGY
ARCHIVE_INDEX = ARCHAEOLOGY / "Archive" / "Archive Index"
OUT_DIR = ARCHAEOLOGY / "Archive" / "Excavation Tools" / "facebook_essays_subfolder"

CALL_A_PARSED = OUT_DIR / "full_callA_v2_parsed.jsonl"
CALL_B_PARSED = OUT_DIR / "full_parsed.jsonl"  # original run -- Call B untouched by the v2 rerun

NEW_OUT = ARCHIVE_INDEX / "facebook_essays_subfolder_new.jsonl"
EXISTING_OUT = ARCHIVE_INDEX / "facebook_essays_subfolder_existing.jsonl"
AMBIGUOUS_OUT = OUT_DIR / "callA_misfile_ambiguous_review.jsonl"
NEEDS_LABEL_OUT = OUT_DIR / "callA_needs_sub_label_review.jsonl"

ALL_FOLDERS = [
    "Family, Grief & Memory", "Media & Pop Culture Criticism", "Philosophy & Frameworks",
    "Politics, Law & Society", "Queer Identity & Bear Culture", "Race, Language & Latino Identity",
    "Relationships & Love", "Self & Psychology", "Sports", "Work, Money & Ambition", "Writing, Voice & Craft",
]
HINT_RE = re.compile(r"Self & Psychology\s*\(([a-z0-9-]+)\)", re.IGNORECASE)


def load_jsonl(path):
    return [json.loads(l) for l in path.open(encoding="utf-8")]


def process_call_a():
    rows = load_jsonl(CALL_A_PARSED)
    new_rows, ambiguous, needs_label = [], [], []

    for r in rows:
        rec = r["record"]
        if not rec or not rec.get("subfolder"):
            continue  # shouldn't happen post-retry, but don't fabricate a row if it does
        original_subfolder = rec["subfolder"]
        final_subfolder = original_subfolder
        sub_label = rec.get("sub_label")

        if fr.is_genuine_misfile(rec.get("misfile_flag")):
            text = rec["misfile_flag"]
            hits = [f for f in ALL_FOLDERS if f in text and f != original_subfolder]
            if len(hits) == 1:
                final_subfolder = hits[0]
                if final_subfolder == "Self & Psychology":
                    m = HINT_RE.search(text)
                    sub_label = m.group(1) if m else None
                else:
                    sub_label = None  # only Self & Psychology carries a sub_label
            else:
                ambiguous.append({
                    "uid": r["uid"], "original_subfolder": original_subfolder,
                    "candidates": hits, "misfile_flag": text,
                })

        if final_subfolder == "Self & Psychology" and not sub_label:
            needs_label.append({"uid": r["uid"], "rationale": rec.get("rationale"), "misfile_flag": rec.get("misfile_flag")})

        new_rows.append({
            "uid": r["uid"], "subfolder": final_subfolder, "sub_label": sub_label,
            "rationale": rec.get("rationale"),
        })

    return new_rows, ambiguous, needs_label


def process_call_b():
    rows = load_jsonl(CALL_B_PARSED)
    call_b = [r for r in rows if r["call"] == "B"]
    out = []
    for r in call_b:
        rec = r["record"]
        if not rec:
            continue
        out.append({
            "uid": r["uid"], "sub_label": rec.get("sub_label"),
            "misfile_flag": rec.get("misfile_flag") if fr.is_genuine_misfile(rec.get("misfile_flag")) else None,
            "rationale": rec.get("rationale"),
        })
    return out


def main():
    new_rows, ambiguous, needs_label = process_call_a()
    existing_rows = process_call_b()

    from collections import Counter
    dist = Counter(r["subfolder"] for r in new_rows)
    print(f"Call A final rows: {len(new_rows)}")
    for f, c in dist.most_common():
        print(f"  {f}: {c}")
    print(f"Call A ambiguous (flag raised, not actioned): {len(ambiguous)}")
    print(f"Call A corrected-into-Self&Psych with no extractable sub_label hint: {len(needs_label)}")
    print(f"Call B final rows: {len(existing_rows)}")

    ARCHIVE_INDEX.mkdir(parents=True, exist_ok=True)
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    with NEW_OUT.open("w", encoding="utf-8") as f:
        for row in new_rows:
            f.write(json.dumps(row, ensure_ascii=False) + "\n")
    with EXISTING_OUT.open("w", encoding="utf-8") as f:
        for row in existing_rows:
            f.write(json.dumps(row, ensure_ascii=False) + "\n")
    with AMBIGUOUS_OUT.open("w", encoding="utf-8") as f:
        for row in ambiguous:
            f.write(json.dumps(row, ensure_ascii=False) + "\n")
    with NEEDS_LABEL_OUT.open("w", encoding="utf-8") as f:
        for row in needs_label:
            f.write(json.dumps(row, ensure_ascii=False) + "\n")

    print(f"\nWrote {len(new_rows)} rows to {NEW_OUT}")
    print(f"Wrote {len(existing_rows)} rows to {EXISTING_OUT}")
    print(f"Wrote {len(ambiguous)} rows to {AMBIGUOUS_OUT}")
    print(f"Wrote {len(needs_label)} rows to {NEEDS_LABEL_OUT}")


if __name__ == "__main__":
    main()
