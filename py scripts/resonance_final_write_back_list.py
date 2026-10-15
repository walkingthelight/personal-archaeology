#!/usr/bin/env python3
"""Final resonance write-back list (close-out brief, Step 4) and the record file for the Phase B apply tool (Step 5, plan only). Reads only: changes no card.

  final list = eligible full-run confirms - pairs already written (the applied ledger) - open pair holds - likely duplicates + Desktop-approved extras (`--extras FILE`, a JSON list; empty until Steps 3a/3b are read)

Writes (with --write; Archive Index/): resonance_final_write_back_list_2026-10.json (every pair, its mechanism, titles, paths, UIDs, and how the list was reached),
resonance_final_write_back_records_2026-10.jsonl (two reciprocal records per pair, `{"target_file", "note", "pair_id"}`, the input of `step2_apply_reciprocal_edits.py`), and
resonance_write_back_plan_2026-10.md (counts, notes per card, cards that would hold more than 8 notes, cards that cannot take a note, and the exact commands to run).
NOTHING IS WRITTEN TO ANY CARD. The write is `step2_apply_reciprocal_edits.py --apply`, which needs Desktop's go on this list and a fresh snapshot (pa/snapshot_gate.py).

Usage:
    python3 resonance_final_write_back_list.py [--extras extras.json]            # dry run: counts
    python3 resonance_final_write_back_list.py --write [--extras extras.json]

Project: Personal Archaeology — resonance close-out
Status: active
Needs: stdlib only (imports pa; ANTHROPIC_API_KEY is not used, no API call)
"""
import argparse
import collections
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # repo root, for `pa`
from pa import holds, likely_duplicates, paths, writeback as wb  # noqa: E402

AI = paths.ARCHIVE_INDEX
OUT_LIST = AI / "resonance_final_write_back_list_2026-10.json"
OUT_REC = AI / "resonance_final_write_back_records_2026-10.jsonl"
OUT_PLAN = AI / "resonance_write_back_plan_2026-10.md"
LEDGER = AI / "resonance_write_back_applied_2026-10.jsonl"  # one line per pair written to the cards (appended after an apply)


def title(p):
    return p.rsplit("/", 1)[-1][:-3]


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--extras", help="JSON list of Desktop-approved extra pairs (custom_id, members, card_uids, similarity, band, shared_mechanism, source)")
    ap.add_argument("--write", action="store_true")
    args = ap.parse_args()
    res = json.loads((AI / "resonance_new75_full_results_v41_sonnet55_high_2026-10.json").read_text(encoding="utf-8"))["requests"]
    man = json.loads((AI / "resonance_new75_full_manifest_v41.json").read_text(encoding="utf-8"))
    for c, r in res.items():
        r["card_uids"] = man[c]["card_uids"]
    extras = json.loads(Path(args.extras).read_text(encoding="utf-8")) if args.extras else []
    pairs, deriv = wb.assemble(res, holds.held_keys("pair"), likely_duplicates.load_pairs(), extras, written=wb.load_written(LEDGER))

    titles, contents, no_header, bad_title = {}, {}, [], []
    for p in pairs:
        for m in p["members"]:
            if m not in contents:
                contents[m] = (paths.CATALOG / m).read_text(encoding="utf-8")
                titles[m] = wb.extract_title(contents[m])
                prob = wb.oq_structure_problem(contents[m])
                if prob:
                    no_header.append((m, prob))
    # a pair whose card cannot take a note is not written (and is reported), never half-written
    blocked_cards = {m for m, _ in no_header}
    writable = [p for p in pairs if not (set(p["members"]) & blocked_cards)]
    records, build_problems = wb.build_records(writable, titles)
    existing = {m: len(re.findall(r"^\s*\d+\.\s", contents[m].split("## Open Questions", 1)[1], re.M)) for m in contents if m not in blocked_cards}
    over = wb.cards_over(records, existing_items=existing)
    per_card = wb.notes_per_card(records)
    print(f"derivation: {deriv}")
    print(f"pairs {len(pairs)}; writable {len(writable)}; cards that cannot take a note {len(blocked_cards)}; records {len(records)} (2 per pair); cards touched {len(per_card)}; "
          f"cards that would hold more than {wb.NOTE_CAP_REPORT} Open Questions after the write {len(over)}")
    if not args.write:
        print("(dry run: nothing written; use --write for the list, the records and the plan)")
        return 0
    OUT_LIST.write_text(json.dumps({"derivation": deriv, "pairs": [{**p, "titles": [titles[m] for m in p["members"]]} for p in pairs]}, ensure_ascii=False, indent=1), encoding="utf-8")
    OUT_REC.write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in records) + ("\n" if records else ""), encoding="utf-8")
    L = ["# Resonance write-back plan (close-out brief, Step 5): DRY RUN, nothing written to any card", "",
         f"**Final list: {deriv['final']} pairs** ({deriv['eligible_full_run_confirms']} eligible full-run confirms, minus {deriv['minus_already_written']} already written, minus {deriv['minus_open_pair_holds']} with an open hold, minus {deriv['minus_likely_duplicates']} likely duplicates, "
         f"plus {deriv['plus_desktop_approved_extras']} Desktop-approved extras). **Records: {len(records)}** ({len(writable)} writable pairs x 2); cards touched {len(per_card)}. "
         "Archive count unchanged. Only each card's Open Questions list changes (one new item per note) and its `Card Modified Date`.", ""]
    if no_header or build_problems:
        L += ["## Cards or pairs that cannot be written", ""] + [f"- `{m}`: {why}" for m, why in no_header] + [f"- {x}" for x in build_problems] + [""]
    L += [f"## Cards that would hold more than {wb.NOTE_CAP_REPORT} Open Questions after the write (reported for Desktop; NO cap is applied)", ""]
    L += [f"- {title(c)}: {n}" for c, n in sorted(over.items(), key=lambda kv: -kv[1])] or ["None."]
    L += ["", "## Notes per card", ""] + [f"- {title(c)}: +{n}" for c, n in sorted(per_card.items(), key=lambda kv: (-kv[1], kv[0]))]
    L += ["", "## Pairs", ""] + [f"- `{p['custom_id']}` | {p['band']} | {p['similarity']} | {' / '.join(titles[m] or title(m) for m in p['members'])}\n  - {p['shared_mechanism']}" for p in writable]
    L += ["", "## Runbook (each step waits for the one before it)", "",
          "1. Desktop reads this plan and the pairs above and says go (Step 4 gate).",
          "2. Fresh snapshot: `python3 \"py scripts/project_archive_snapshot.py\"` (the apply refuses without one that includes Catalog/ and is newer than every card change).",
          "3. Dry run (the default): `python3 \"py scripts/step2_apply_reciprocal_edits.py\" --input \"" + str(OUT_REC) + "\" --check-holds --bump-modified today`",
          "4. Apply: the same command plus `--apply --backup-dir \"" + str(AI / "resonance_write_back_backup_2026-10") + "\"`. It is idempotent: a second run adds nothing.",
          "5. Rebuild the registry: `python3 \"py scripts/build_resonance_registry.py\"` and report the counts.",
          "6. Refresh `not_ready_report.md`; mark the written pairs in the Project Log."]
    OUT_PLAN.write_text("\n".join(L) + "\n", encoding="utf-8")
    print(f"wrote {OUT_LIST.name}, {OUT_REC.name}, {OUT_PLAN.name}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
