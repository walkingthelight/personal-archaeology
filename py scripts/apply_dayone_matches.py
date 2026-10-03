#!/usr/bin/env python3
"""
apply_dayone_matches.py

Writes the confirmed Day One source matches (from match_cards_to_dayone.py)
onto the no-citation cards:
  - replaces the `## Source Files` `- (unresolved) | ...` line with a resolved
    `- Day One `<uuid>` | dayone | whole | matched to `Just The Ideas` journal ...`
  - adds a `Last Modified: 2026-09-06` header line after `Category:` (§7a.1)

Threshold 0.71 (excludes `First Language.md` at 0.696 -- verified a false
positive: its top match is an unrelated "won a billion dollars" entry).

Usage:
    python3 apply_dayone_matches.py --dry-run
    python3 apply_dayone_matches.py

Project: Personal Archaeology — one-shot corrections
Status: done (one-shot, executed)
Needs: stdlib only
"""

import argparse
import json
import re
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # repo root, for `pa`
from pa import paths  # noqa: E402

BASE = paths.ARCHIVE
IDEAS = BASE / "Catalog"
JTI = BASE / "Archive Index"
CANDS = JTI / "nocitation_dayone_match_candidates.jsonl"

THRESHOLD = 0.71
TODAY = "2026-09-06"


def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    rows = [json.loads(l) for l in CANDS.read_text(encoding="utf-8").splitlines() if l.strip()]
    todo = [r for r in rows if r["best_similarity"] >= THRESHOLD]
    print(f"candidates >= {THRESHOLD}: {len(todo)}  "
          f"(of {sum(1 for r in rows if r['best_similarity'] >= 0.68)} at >=0.68)")

    applied, skipped = [], []
    for r in todo:
        p = IDEAS / r["card_path"]
        if not p.exists():
            skipped.append((r["card_path"], "file missing"))
            continue
        m = r["matches"][0]
        text = p.read_text(encoding="utf-8")

        sf_line = (f"- Day One `{m['uuid']}` | dayone | whole | matched to "
                   f"`Just The Ideas, sir.` journal, {m['date']}, by semantic "
                   f"similarity {m['similarity']:.3f} ({TODAY})")

        if re.search(r"^##\s+Source Files\s*$", text, re.M):
            new = re.sub(r"^##\s+Source Files\s*\n.*?(?=\n##\s|\Z)",
                         f"## Source Files\n{sf_line}\n", text, count=1,
                         flags=re.S | re.M)
        else:
            mo = re.search(r"^##\s+(Open Questions|Questions)\s*$", text, re.M)
            block = f"## Source Files\n{sf_line}\n\n"
            new = (text[:mo.start()] + block + text[mo.start():]) if mo \
                else text.rstrip("\n") + "\n\n" + block

        # modified-date header: `Last Modified:` (pre-2026-09-08) or the
        # §7a.1 block's `Card Modified Date:` — bump whichever exists.
        if re.search(r"^Card Modified Date:", new, re.M):
            new = re.sub(r"^Card Modified Date:.*$",
                         f"Card Modified Date: {TODAY}", new, count=1, flags=re.M)
        elif re.search(r"^Last Modified:", new, re.M):
            new = re.sub(r"^Last Modified:.*$", f"Last Modified: {TODAY}",
                         new, count=1, flags=re.M)
        else:
            new = re.sub(r"^(Category:[^\n]*\n)",
                         rf"\1Card Modified Date: {TODAY}\n",
                         new, count=1, flags=re.M)

        if new != text:
            if not args.dry_run:
                p.write_text(new, encoding="utf-8")
            applied.append((r["card_path"], m["uuid"], m["date"], r["best_similarity"]))

    print(f"\n{'[DRY RUN] would update' if args.dry_run else 'updated'}: {len(applied)} cards")
    for cp, u, d, s in applied:
        print(f"  {s:.3f}  {cp}  ->  Day One {u} ({d})")
    for cp, why in skipped:
        print(f"  SKIP {cp}: {why}")
    print(f"\nExcluded below {THRESHOLD}: "
          + ", ".join(f"{r['card_path'].split('/')[-1]} ({r['best_similarity']:.3f})"
                      for r in rows if 0.68 <= r["best_similarity"] < THRESHOLD))


if __name__ == "__main__":
    main()
