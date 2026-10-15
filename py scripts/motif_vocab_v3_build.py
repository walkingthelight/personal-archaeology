#!/usr/bin/env python3
"""Assemble the eight Desktop motif-definition drafts into the v3 vocabulary draft (Addendum 4).

Validates the drafts against the v2 skeleton, applies the Carlos decisions D1-D7 (renames, the
three merges, ten single-card motifs demoted to candidates), recomputes counts from the live tag
index, and renders the alphabetical vocabulary block for the tagging prompt. Stops and reports
if the active count is not 186. Local only: no API call, no write to any existing index.

Reads (Archive Index/): motif_definitions_draft_chunk01..08.json, motif_vocabulary_skeleton_v2.json,
tags_index_reconciled.json (the live index; its counts reproduce the skeleton's exactly).
Writes (Archive Index/, refuses to overwrite unless --force): motif_vocabulary_v3_draft.json,
motif_candidates.json, tagging_vocabulary_block_draft.txt, and `vocabulary_review_notes_generated.md`.
`vocabulary_review_notes.md` is hand-maintained since 2026-10-09 and `vocabulary_low_confidence_review.md`
waits on Carlos's decision; this script never writes either one. Definition overrides (Addendum 5) come
from `pa.motif_vocab.OVERRIDES`.

Usage:
    ./motif_vocab_v3_build.py             # validate, report, write nothing
    ./motif_vocab_v3_build.py --write     # also write the five files

Project: Personal Archaeology — tagging prep (Addendum 4)
Status: done (re-runnable)
Needs: stdlib only
"""
import argparse
import glob
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # repo root, for `pa`
from pa import motif_vocab as mv  # noqa: E402
from pa import paths  # noqa: E402

OUT = paths.ARCHIVE_INDEX
INDEX = OUT / "tags_index_reconciled.json"
SKELETON = OUT / "motif_vocabulary_skeleton_v2.json"
VOCAB = OUT / "motif_vocabulary_v3_draft.json"
CANDIDATES = OUT / "motif_candidates.json"
REVIEW_NOTES = OUT / "vocabulary_review_notes_generated.md"
BLOCK = OUT / "tagging_vocabulary_block_draft.txt"


def review_notes_md(files):
    out = ["# Vocabulary review notes (documentation only)", "",
           "Family flags and Desktop's draft notes, by chunk, copied from the eight drafts. "
           "Not part of the vocabulary and never in the prompt block. Flags and notes are as drafted "
           "(2026-10-06); several were resolved by the 2026-10-09 decisions (D2, D5, D6, D7).", ""]
    for fname, hdr, ents in files:
        out += [f"## {fname}", "", f"Status: {hdr.get('status')}", ""]
        if hdr.get("family_flags"):
            out += ["### Family flags", ""]
            for f in hdr["family_flags"]:
                out.append(f"- {f if isinstance(f, str) else json.dumps(f, ensure_ascii=False)}")
            out.append("")
        out += ["### Notes by term", ""]
        out += [f"- **{e['term']}** ({e['confidence']}): {e.get('notes', '')}" for e in ents]
        out.append("")
    return "\n".join(out)


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--write", action="store_true", help="write the output files (default: report only)")
    ap.add_argument("--force", action="store_true", help="overwrite existing outputs")
    args = ap.parse_args()

    files = mv.load_drafts(glob.glob(str(OUT / "motif_definitions_draft_chunk0*.json")))
    skeleton_terms = [e["term"] for e in json.loads(SKELETON.read_text(encoding="utf-8"))]
    entries, problems = mv.validate_drafts(files, skeleton_terms)
    print(f"drafts: {len(files)} files, {len(entries)} entries; skeleton: {len(skeleton_terms)} terms")
    if problems:
        print("VALIDATION PROBLEMS:", *problems, sep="\n  ")
        return 1
    index = json.loads(INDEX.read_text(encoding="utf-8"))
    live_uids = {json.loads(l)["uid"] for l in paths.CARD_UID_INDEX.open(encoding="utf-8")}
    dead = [p for p, v in index.items() if v["card_uid"] not in live_uids]
    print(f"index: {len(index)} cards, {len(dead)} without a live card_uid")
    try:
        result = mv.assemble(entries, index)
    except mv.VocabError as e:
        print(f"STOP: {e}")
        return 1
    vocab = result["vocabulary"]
    print(f"active motifs: {len(vocab)} = 199 - 1 (crowd-of-selves) - 2 (D5, D6) - {len(result['candidates']) - len(mv.NEW_CANDIDATES)} candidates ({len(result['candidates'])} candidate records incl. {len(mv.NEW_CANDIDATES)} new with no tagged cards)")
    for s, c in result["survivors"].items():
        print(f"  survivor {s}: old counts {c['old_counts']} -> union {c['union']} (overlap {c['overlap']})")
    for a in result["anomalies"]:
        print("  ANOMALY:", a)
    block = mv.render_block(vocab)
    low, mid, high = mv.estimate_tokens(block)
    print(f"block: {len(vocab)} entries, {len(block):,} chars, ~{mid:,} tokens (range {low:,}-{high:,})"
          + ("  ** upper estimate is over ~12,000 tokens **" if high > 12000 else ""))
    if not args.write:
        print("(report only; use --write to write files)")
        return 0
    targets = [VOCAB, CANDIDATES, REVIEW_NOTES, BLOCK]
    existing = [t.name for t in targets if t.exists()]
    if existing and not args.force:
        print("refusing to overwrite:", ", ".join(existing), "(use --force)")
        return 1
    VOCAB.write_text(json.dumps(vocab, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    CANDIDATES.write_text(json.dumps(result["candidates"], indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    REVIEW_NOTES.write_text(review_notes_md(files), encoding="utf-8")
    BLOCK.write_text(block, encoding="utf-8")
    print("wrote:", *[t.name for t in targets], sep="\n  ")
    print("sha256 vocabulary:", mv.sha256_file(VOCAB))
    print("sha256 block:     ", mv.sha256_file(BLOCK))
    return 0


if __name__ == "__main__":
    sys.exit(main())
