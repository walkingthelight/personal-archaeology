#!/usr/bin/env python3
"""
resonance_new75_widen_pairs.py

Reports how many candidate pairs a lower similarity floor adds for the 75 new orphan-essay cards,
and writes the widened pair set to a NEW file (Tagging and Resonance Prep — Spec for Code,
Addendum 1, Part 7). Report only: nothing is built or submitted, and no existing candidate file
is touched (the 2026-09-22 overwrite incident).

Pair rule is the one `phaseB_find_candidates.py` uses: top-K nearest neighbours per card over
all live cards (self excluded), a pair survives when its similarity is at or above the floor, and
`mutual_nn` means each card is in the other's top-K. A pair touches a new card when either
direction's top-K contains the other. Before widening, the rule is run at the existing 0.60 floor
and must reproduce the existing file's 334 pairs touching the 75 (same pairs, same mutual flags);
otherwise the script stops.

Inputs: phaseB_embeddings.jsonl, essay_print_orphans_2026-10-03.jsonl (the 75),
phaseB_candidate_pairs_2026-10-03_with-orphan-essays.jsonl (the existing 334 for the check),
card_uid_index.jsonl.

Outputs (Archive Index/):
  phaseB_candidate_pairs_new75_floor050_<date>.jsonl   widened pairs (same schema + "band")
  resonance_new75_widened_pairs_report_<date>.md       pair-count tables, pair-less cards, token estimate
Guardrail: if the floor-0.50 set exceeds --max-pairs (default 1,500) the report is written and
the pairs file is not.

Usage:
    python3 resonance_new75_widen_pairs.py [--floor 0.50] [--top-k 15] [--max-pairs 1500] [--dry-run]

Project: Personal Archaeology — resonance batch runs
Status: active
Needs: pip: numpy
"""
import argparse
import datetime as dt
import json
import statistics
import sys
from collections import defaultdict
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # repo root, for `pa`
from pa import paths  # noqa: E402

AI = paths.ARCHIVE_INDEX
PRINT_FILE = AI / "essay_print_orphans_2026-10-03.jsonl"
EXISTING_PAIRS = AI / "phaseB_candidate_pairs_2026-10-03_with-orphan-essays.jsonl"
BASE_FLOOR = 0.60
MEDIAN_TOKENS_PER_PAIR = 2559  # Part 6 dry run


def load_embeddings(path=None):
    keys, vecs = [], []
    with Path(path or paths.EMBEDDINGS).open(encoding="utf-8") as f:
        for line in f:
            r = json.loads(line)
            keys.append(r["key"])
            vecs.append(r["embedding"])
    m = np.array(vecs, dtype=np.float32)
    m /= np.linalg.norm(m, axis=1, keepdims=True)
    return keys, m


def top_k_all(m, k):
    """(top-k column indices, similarities) per row, self excluded, descending. Chunked."""
    n = m.shape[0]
    idx = np.empty((n, k), dtype=np.int32)
    sims = np.empty((n, k), dtype=np.float32)
    for s in range(0, n, 1000):
        block = m[s:s + 1000] @ m.T
        block[np.arange(block.shape[0]), np.arange(s, s + block.shape[0])] = -1
        part = np.argpartition(-block, kth=k, axis=1)[:, :k]
        rows = np.arange(block.shape[0])[:, None]
        order = np.argsort(-block[rows, part], axis=1)
        idx[s:s + 1000] = part[rows, order]
        sims[s:s + 1000] = block[rows, part[rows, order]]
    return idx, sims


def pairs_touching(new_idx, idx, sims, floor, capped=True, m=None):
    """{(a, b) with a < b: (similarity, mutual)} for pairs touching a new card at >= floor.
    capped=False: a new card's neighbours are every card at or above the floor, not just its top-K."""
    n_sets = [set(row.tolist()) for row in idx]
    found = {}

    def add(i, j, s):
        a, b = (i, j) if i < j else (j, i)
        mutual = j in n_sets[i] and i in n_sets[j]
        if (a, b) not in found or mutual:
            found[(a, b)] = (float(s), mutual)

    new_set = set(new_idx)
    for i in new_idx:
        if capped:
            for j, s in zip(idx[i], sims[i]):
                if s >= floor - 1e-9:
                    add(i, int(j), s)
        else:
            row = m @ m[i]
            row[i] = -1
            for j in np.nonzero(row >= floor - 1e-9)[0]:
                add(i, int(j), row[j])
    for j in range(idx.shape[0]):  # other direction: a card whose top-K contains a new card
        for i, s in zip(idx[j], sims[j]):
            if int(i) in new_set and s >= floor - 1e-9:
                add(int(i), j, s)
    return found


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--floor", type=float, default=0.50)
    ap.add_argument("--top-k", type=int, default=15)
    ap.add_argument("--max-pairs", type=int, default=1500)
    ap.add_argument("--dry-run", action="store_true", help="print the tables, write nothing")
    ap.add_argument("--baseline-embeddings", default=None,
                    help="embeddings from before the same-source merges (the apply's backup): the 334-pair reproduction check "
                         "runs on these, because the existing pairs file predates the merges; the widening itself uses the live embeddings")
    ap.add_argument("--suffix", default="", help="appended to the dated output file names (so a same-day rebuild does not collide with an earlier file)")
    args = ap.parse_args()

    keys, m = load_embeddings()
    pos = {k: i for i, k in enumerate(keys)}
    uid_of = {}
    for line in paths.CARD_UID_INDEX.read_text(encoding="utf-8").splitlines():
        if line.strip():
            r = json.loads(line)
            uid_of[r["path"]] = r["uid"]
    new_paths = []
    for line in PRINT_FILE.read_text(encoding="utf-8").splitlines():
        if line.strip():
            r = json.loads(line)
            new_paths.append(f"Essays/{r['target_subfolder']}/{r['filename']}")
    missing = [p for p in new_paths if p not in pos]
    if len(new_paths) != 75 or missing:
        raise SystemExit(f"STOP: expected 75 new cards with embeddings; got {len(new_paths)}, missing {missing[:3]}")
    new_idx = [pos[p] for p in new_paths]
    print(f"live cards with embeddings: {len(keys):,}; new cards: {len(new_idx)}")

    idx, sims = top_k_all(m, args.top_k)

    # reproduction check at the existing floor (on the baseline embeddings when given: the existing file predates the merges)
    def reproduce(pos_, idx_, sims_, new_idx_):
        base_ = pairs_touching(new_idx_, idx_, sims_, BASE_FLOOR)
        existing_ = {}
        for line in EXISTING_PAIRS.read_text(encoding="utf-8").splitlines():
            r = json.loads(line)
            if r["card_a"] in set(new_paths) or r["card_b"] in set(new_paths):
                a_, b_ = sorted((pos_[r["card_a"]], pos_[r["card_b"]]))
                existing_[(a_, b_)] = (r["similarity"], r["mutual_nn"])
        same_keys_ = set(base_) == set(existing_)
        same_mutual_ = same_keys_ and all(base_[k][1] == existing_[k][1] for k in base_)
        print(f"reproduction at floor {BASE_FLOOR}: {len(base_)} pairs (existing {len(existing_)}); same pairs {same_keys_}; same mutual flags {same_mutual_}")
        if len(existing_) != 334 or not (same_keys_ and same_mutual_):
            only_new = sorted(set(base_) - set(existing_))[:3]
            only_old = sorted(set(existing_) - set(base_))[:3]
            raise SystemExit(f"STOP: cannot reproduce the existing 334 pairs (extra {only_new}, missing {only_old}). Nothing written.")
        return base_

    if args.baseline_embeddings:
        bkeys, bm = load_embeddings(args.baseline_embeddings)
        bpos = {k: i for i, k in enumerate(bkeys)}
        bidx, bsims = top_k_all(bm, args.top_k)
        reproduce(bpos, bidx, bsims, [bpos[p] for p in new_paths])
        print(f"(method check ran on the baseline embeddings: {len(bkeys):,} cards)")
        del bm
    base = pairs_touching(new_idx, idx, sims, BASE_FLOOR) if args.baseline_embeddings else reproduce(pos, idx, sims, new_idx)

    # tables
    stages = {}
    for fl in (0.60, 0.55, 0.50):
        capped = pairs_touching(new_idx, idx, sims, fl)
        uncapped = pairs_touching(new_idx, idx, sims, fl, capped=False, m=m)
        stages[fl] = (capped, uncapped)
    wide = stages[args.floor][0]
    new_set = set(new_idx)

    def per_card(pairs):
        c = defaultdict(int)
        for a, b in pairs:
            for x in (a, b):
                if x in new_set:
                    c[x] += 1
        return [c.get(i, 0) for i in new_idx]

    def band(s):
        return "0.60+" if s >= 0.60 - 1e-9 else "0.55-0.60" if s >= 0.55 - 1e-9 else "0.50-0.55"

    pairless = [i for i in new_idx if not any(i in k for k in base)]
    today = dt.date.today().isoformat()
    L = [f"# Widened candidate pairs for the 75 — report ({today})", "",
         "**By:** Claude Code (Tagging and Resonance Prep, Addendum 1, Part 7). Report only; nothing built or submitted; no API call.", "",
         f"Pair rule: top-{args.top_k} per card over {len(keys):,} live cards, floor on similarity, mutual_nn = in each other's top-{args.top_k} "
         f"(`phaseB_find_candidates.py`). " + (f"Reproduced the existing file first on the pre-merge embeddings (334 pairs, same pairs and mutual flags); on the post-merge embeddings {len(base)} pairs touch the 75 at {BASE_FLOOR}." if args.baseline_embeddings else f"Reproduced the existing file first: {len(base)} pairs touching the 75 at {BASE_FLOOR}, same pairs and mutual flags as the existing 334."), "",
         "## Pair counts by floor", "",
         "| Floor | Pairs (top-15 cap) | Added vs 0.60 | Mutual-NN | New-to-new | Pairs per card min / median / max | Pairs without the cap | Cap binds? |",
         "|---|---|---|---|---|---|---|---|"]
    for fl in (0.60, 0.55, 0.50):
        cap, unc = stages[fl]
        pc = per_card(cap)
        nn = sum(1 for a, b in cap if a in new_set and b in new_set)
        L.append(f"| {fl:.2f} | {len(cap)} | {len(cap) - len(stages[0.60][0])} | {sum(1 for v in cap.values() if v[1])} | {nn} | "
                 f"{min(pc)} / {statistics.median(pc):g} / {max(pc)} | {len(unc)} | {'yes (+%d)' % (len(unc) - len(cap)) if len(unc) > len(cap) else 'no'} |")
    c60, c55, c50 = (stages[f][0] for f in (0.60, 0.55, 0.50))
    L += ["", f"Added in [0.55, 0.60): **{len(c55) - len(c60)}**. Added in [0.50, 0.55): **{len(c50) - len(c55)}**. "
          f"Cumulative at 0.55: **{len(c55)}**; at 0.50: **{len(c50)}**.", "",
          "## The pair-less cards", "",
          f"Cards among the 75 with no pair at {BASE_FLOOR}: **{len(pairless)}** (spec says 15)."]
    r55 = [i for i in pairless if any(i in k for k in c55)]
    r50 = [i for i in pairless if any(i in k for k in c50)]
    L += [f"- At least one pair at 0.55 or above: **{len(r55)}**",
          f"- At least one pair at 0.50 or above: **{len(r50)}**",
          f"- Still none at 0.50: **{len(pairless) - len(r50)}**"
          + (": " + "; ".join(keys[i] for i in pairless if i not in set(r50)) if len(pairless) > len(r50) else ""), "",
          "(Rescues that come only through a same-source pair do not count; Part 8 reports that.)", "",
          "## Request and token estimate", "",
          f"At about {MEDIAN_TOKENS_PER_PAIR:,} input tokens per pair (Part 6 median):", "",
          "| Floor | Requests | Estimated input tokens |", "|---|---|---|"]
    for fl, cap in ((0.60, c60), (0.55, c55), (0.50, c50)):
        L.append(f"| {fl:.2f} | {len(cap)} | {len(cap) * MEDIAN_TOKENS_PER_PAIR:,} |")
    guard = len(wide) > args.max_pairs
    L += ["", f"## Guardrail", "", f"Floor {args.floor:.2f} set: {len(wide)} pairs; limit {args.max_pairs:,}. "
          + ("**EXCEEDED: pairs file not written; stop and report to Carlos.**" if guard else "Not exceeded.")]

    out_pairs = AI / f"phaseB_candidate_pairs_new75_floor{int(round(args.floor * 100)):03d}_{today}{args.suffix}.jsonl"
    rows = [{"card_a": keys[a], "card_b": keys[b], "similarity": round(s, 4), "mutual_nn": mu, "band": band(s)}
            for (a, b), (s, mu) in sorted(wide.items(), key=lambda kv: -kv[1][0])]
    report = AI / f"resonance_new75_widened_pairs_report_{today}{args.suffix}.md"
    print("\n".join(L))
    if args.dry_run:
        print("(dry run — nothing written)")
        return
    report.write_text("\n".join(L) + "\n", encoding="utf-8")
    if not guard:
        if out_pairs.exists():
            raise SystemExit(f"refusing to overwrite {out_pairs.name}")
        out_pairs.write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in rows) + "\n", encoding="utf-8")
    print(f"wrote {report.name}" + ("" if guard else f", {out_pairs.name} ({len(rows)} pairs)"))


if __name__ == "__main__":
    main()
