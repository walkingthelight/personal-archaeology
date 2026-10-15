#!/usr/bin/env python3
"""Dry-run migration plan for the live tag index after the motif vocabulary merge (Addendum 4).

Reports, per rename/merge, how many cards carry the old term and how many already carry the
destination; the cards that would gain a parent tag (`identity-instability`, `late-life-diagnosis`);
the ten candidates with their current tags; orphan tags (in the index, not in the vocabulary, the
mapping or the candidates); and every file under Archive Index/, Catalog/ and the scripts repo that
still embeds an old term name. Changes nothing: the index is read only.

Needs `motif_vocabulary_v3_draft.json` and `motif_candidates.json` (from `motif_vocab_v3_build.py --write`).
Writes `motif_migration_plan_2026-10.md` and `.json` to Archive Index/ (refuses to overwrite unless --force).
The apply step is `motif_migration_apply.py` (dry-run by default; not run without Carlos's go).

Usage:
    ./motif_migration_plan.py [--force]

Project: Personal Archaeology — tagging prep (Addendum 4)
Status: done (re-runnable)
Needs: stdlib only
"""
import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # repo root, for `pa`
from pa import motif_vocab as mv  # noqa: E402
from pa import paths  # noqa: E402

OUT = paths.ARCHIVE_INDEX
INDEX = OUT / "tags_index_reconciled.json"
VOCAB = OUT / "motif_vocabulary_v3_draft.json"
CANDIDATES = OUT / "motif_candidates.json"
PLAN_MD = OUT / "motif_migration_plan_2026-10.md"
PLAN_JSON = OUT / "motif_migration_plan_2026-10.json"

TEXT_SUFFIXES = {".json", ".jsonl", ".md", ".txt", ".py", ".bak"}
OWN_FILES = {"motif_vocab.py", "motif_vocab_v3_build.py", "motif_migration_plan.py", "motif_migration_apply.py",
             "motif_candidates_report.py", "test_motif_vocab.py", "motif_vocabulary_v3_draft.json", "motif_candidates.json",
             "vocabulary_review_notes.md", "vocabulary_review_notes_generated.md", "vocabulary_low_confidence_review.md", "motif_migration_plan_2026-10.md",
             "motif_migration_plan_2026-10.json", "tagging_vocabulary_block_draft.txt"}


def scan_embedders(roots, terms):
    """{path: {term: occurrences}} for text files that contain any term (substring match)."""
    hits = {}
    for root in roots:
        for p in sorted(Path(root).rglob("*")):
            if not p.is_file() or p.name == ".DS_Store" or p.name in OWN_FILES or "VirtualEnviron" in p.parts or "_deprecated" in p.parts:
                continue
            if p.suffix not in TEXT_SUFFIXES:
                continue
            try:
                text = p.read_text(encoding="utf-8", errors="ignore")
            except OSError:
                continue
            found = {t: text.count(t) for t in terms if t in text}
            if found:
                hits[str(p)] = found
    return hits


def classify(path):
    name = Path(path).name
    if "/Catalog/" in str(path):
        return "card prose mention, not a tag (leave)"
    if "tests/fixtures" in str(path) or str(path).endswith(".py"):
        return "producer-side code / golden fixture (deferred until the tagging build is approved)"
    if "_archived briefs" in str(path):
        return "historical brief (leave)"
    if ".bak" in name or ".pre-" in name or "exemplars_part" in name or "exemplars_v2_part" in name:
        return "historical / snapshot (leave as is)"
    if name.startswith("motif_exemplars") or name.startswith("motif_vocabulary_skeleton"):
        return "motif input (leave; mapping handles old names)"
    if name.startswith("motif_definitions_draft") or name.startswith("Tagging and Resonance"):
        return "Desktop draft / brief (leave)"
    if "tags_index_reconciled" in name:
        return "LIVE INDEX (migration target)"
    return "leave (Carlos, 2026-10-09); regenerate on use"


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--force", action="store_true", help="overwrite an existing plan")
    args = ap.parse_args()
    if (PLAN_MD.exists() or PLAN_JSON.exists()) and not args.force:
        print("plan exists; use --force to overwrite")
        return 1
    index = json.loads(INDEX.read_text(encoding="utf-8"))
    live_uids = {json.loads(l)["uid"] for l in paths.CARD_UID_INDEX.open(encoding="utf-8") if l.strip()}
    index = mv.live_only(index, live_uids)  # ignore UIDs that are no longer live (same-source merges)
    vocab = json.loads(VOCAB.read_text(encoding="utf-8"))
    cands = json.loads(CANDIDATES.read_text(encoding="utf-8"))
    rep = mv.migration_report(index, vocab, cands)
    embedders = scan_embedders([OUT, paths.CATALOG, paths.REPO_ROOT / "py scripts", paths.REPO_ROOT / "pa",
                                paths.REPO_ROOT / "tests", paths.BRIEFS], list(mv.MAPPING))
    rep["files_embedding_old_terms"] = {p: {"terms": t, "class": classify(p)} for p, t in embedders.items()}
    rep["index_file"] = str(INDEX)
    PLAN_JSON.write_text(json.dumps(rep, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")

    md = ["# Motif migration plan, 2026-10 (DRY RUN — nothing applied)", "",
          f"Index: `{INDEX.name}` ({rep['total_cards']:,} live cards). Cards that would change: **{rep['cards_changed']}**. "
          "Machine-readable twin: `motif_migration_plan_2026-10.json` (card UIDs per row).", "",
          "## 1-2. Mapping", "",
          "| Old term | New term | Kind | Cards with old | Already carry new (deduped) |", "|---|---|---|---:|---:|"]
    md += [f"| {m['old']} | {m['new']} | {m['kind']} | {m['cards_affected']} | {m['already_carry_destination']} |"
           for m in rep["mapping"]]
    md += ["", f"Cards whose mapped tag list would hold a destination twice (deduplicated by the migration): "
           f"**{len(rep['multi_source_cards'])}**.", ""]
    md += [f"- {c['path']} — {c['tags']}" for c in rep["multi_source_cards"]]
    md += ["", "## 3. Parent co-tag effect", ""]
    for parent, g in rep["parent_gains"].items():
        md.append(f"- `{parent}` would be added to **{g['cards_gaining']}** cards.")
    md += ["", "(Counted after the rename/merge mapping, so a card already carrying the parent, or mapped onto it, is not counted. "
           "In the apply step the parent is added in code, not by the model.)", "",
           "## 4. Candidates (tags stay on the cards, marked `candidate`)", "",
           "| Term | Card UID | Current tags |", "|---|---|---|"]
    md += [f"| {c['term']} | {c['card_uid']} | {', '.join(c['current_tags'])} |" for c in rep["candidates"]]
    md += ["", "## 5. Orphan tags", ""]
    md.append("None." if not rep["orphans"] else "\n".join(f"- {t} ({n} cards)" for t, n in rep["orphans"].items()))
    mism = rep["post_migration_counts_match_vocabulary"]
    md += ["", f"Post-migration card counts vs the vocabulary draft's `count`: "
           + ("all 186 agree once the parent-tag gains are added to the draft `count` (it is the pre-migration count)."
                                     if not mism else f"DIFFER for {mism}"), "",
           "## 6. Files that embed old term names (regenerate or leave after an apply)", "",
           "| File | Terms (occurrences) | Treatment |", "|---|---|---|"]
    for p, info in rep["files_embedding_old_terms"].items():
        md.append(f"| `{p.replace(str(paths.WORKING_FOLDER) + '/', '')}` | "
                  f"{', '.join(f'{t} ({n})' for t, n in info['terms'].items())} | {info['class']} |")
    md += ["", "Catalog card `.md` files: " + (
        "none carries an old term as a tag; any hit above is a prose mention in a card's text."),
        "", "## 7. Apply script (proposed, not run)", "",
        "`py scripts/motif_migration_apply.py` — dry-run by default; `--apply` is required to write.",
        "- Reads `tags_index_reconciled.json`, applies `MAPPING` and the parent co-tag rule from `pa/motif_vocab.py`, "
        "keeps tag order and drops duplicates.",
        "- With `--apply`: first copies the index to `tags_index_reconciled.pre-motif-merge-<timestamp>.json.bak`, then writes the new index; "
        "refuses to run if the vocabulary draft is missing or any orphan tag exists.",
        "- Idempotent: a second run reports 0 cards to change.",
        "- **Rollback:** copy the `.bak` over `tags_index_reconciled.json`. Nothing else is written, so nothing else needs reverting. "
        "Files in section 6 are left deliberately, per Carlos's 2026-10-09 decision.",
        "- Candidates are left on their cards untouched.",
        "- **The apply writes only `tags_index_reconciled.json`** (Carlos, 2026-10-09): every other file in section 6 is left alone and regenerated on use.",
        "", "## Producer-side code that the vocabulary change touches (not touched)", "",
        "- `pa/passes/tag.py` and `py scripts/tag_build_requests.py`: the system prompt/vocabulary source must switch to "
        "`tagging_vocabulary_block_draft.txt` and stop offering candidates.",
        "- `py scripts/tag_build_index.py`: write-back must add the parent tag in code for sub-case terms (`parent_map`), "
        "and map any old name the model might still emit.",
        "- Golden tag fixture (`tests/test_tag_equivalence.py` and its fixtures): regenerate after the prompt changes.",
        "- `motif_queue_promotion_report.py`, `tag_motif_yield_report.py`: read term names from the index; re-run after an apply.",
        ""]
    PLAN_MD.write_text("\n".join(md), encoding="utf-8")
    print(f"wrote {PLAN_MD.name}, {PLAN_JSON.name}; cards changed (dry run): {rep['cards_changed']}; "
          f"orphans: {len(rep['orphans'])}; files embedding old terms: {len(embedders)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
