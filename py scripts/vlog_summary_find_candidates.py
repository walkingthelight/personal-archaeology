#!/usr/bin/env python3
"""
vlog_summary_find_candidates.py

Resonance step 2 for the Journaling summary cards: shortlist candidate pairs from the local vectors
(`vlog_summary_embeddings.jsonl`, from vlog_summary_embed.py, and the idea cards' `phaseB_embeddings.jsonl`,
same model and space). This script judges nothing; it is recall only, exactly like phaseB_find_candidates.py.
No API call.

Two kinds of pair, kept in one file and labelled:
  part-part   a Part of one vlog summary card against a Part of a DIFFERENT vlog summary card
              (the same theme or claim coming back in separate entries);
  part-card   a Part of a vlog summary card against an existing idea card (Essays / Fiction):
              the vlog passage "orbits" the idea card.
Only Parts are paired (the one-line vectors are not), so a long entry's themes are each matched on their own.
Pairs inside one card are never made. A pair is written once. For part-part pairs, `mutual` marks pairs where
each Part is in the other's top-K.

Modes:
  --stats   print the similarity distribution (each Part's best match, both kinds) so a threshold is chosen from
            this corpus, not guessed; no file written.
  (default) top-K per Part for each kind, keep sim >= the threshold for that kind, write `--out`
            (default `Archive Index/vlog_resonance_candidate_pairs.jsonl`), sorted by similarity. Dry run unless --apply.

Usage:
    python3 "py scripts/vlog_summary_find_candidates.py" --stats
    python3 "py scripts/vlog_summary_find_candidates.py" --top-k 5 --min-part 0.70 --min-card 0.60            # dry run: counts
    python3 "py scripts/vlog_summary_find_candidates.py" --top-k 5 --min-part 0.70 --min-card 0.60 --apply

Project: Personal Archaeology — resonance (Journaling)
Status: active (new 2026-11-29; dry-run default)
Needs: pip: numpy
"""
import argparse
import json
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # repo root, for `pa`
from pa import paths  # noqa: E402

VLOG = paths.ARCHIVE_INDEX / "vlog_summary_embeddings.jsonl"
OUT = paths.ARCHIVE_INDEX / "vlog_resonance_candidate_pairs.jsonl"


def load(path, keep=None):
    keys, rows, mats = [], [], []
    with path.open(encoding="utf-8") as f:
        for line in f:
            r = json.loads(line)
            if keep and not keep(r):
                continue
            keys.append(r["key"])
            mats.append(r["embedding"])
            rows.append({k: v for k, v in r.items() if k != "embedding"})
    m = np.array(mats, dtype=np.float32)
    m /= np.linalg.norm(m, axis=1, keepdims=True)
    return keys, rows, m


def topk(sim, k):
    idx = np.argpartition(-sim, min(k, sim.shape[1] - 1), axis=1)[:, :k]
    return idx


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--stats", action="store_true")
    ap.add_argument("--top-k", type=int, default=5)
    ap.add_argument("--min-part", type=float, default=0.70, help="minimum cosine for part-part pairs")
    ap.add_argument("--min-card", type=float, default=0.60, help="minimum cosine for part-card pairs")
    ap.add_argument("--out", default=str(OUT))
    ap.add_argument("--apply", action="store_true")
    args = ap.parse_args()

    pk, prow, P = load(VLOG, keep=lambda r: r["kind"] == "part")
    ck, crow, C = load(paths.EMBEDDINGS)
    print(f"vlog Parts {len(pk)} ({len({r['card_uid'] for r in prow})} cards); idea cards {len(ck)}")
    card_of = np.array([r["card_uid"] for r in prow])

    # part-part
    S = P @ P.T
    same = card_of[:, None] == card_of[None, :]
    S[same] = -1.0
    best_pp = S.max(axis=1)
    # part-card
    S2 = P @ C.T
    best_pc = S2.max(axis=1)
    if args.stats:
        for name, b in (("part-part", best_pp), ("part-card", best_pc)):
            q = np.percentile(b, [5, 25, 50, 75, 90, 95, 99])
            print(f"{name}: each Part's best match; percentiles 5/25/50/75/90/95/99 = " + " ".join(f"{x:.3f}" for x in q))
        for t in (0.6, 0.65, 0.7, 0.75, 0.8, 0.85):
            idx_pp = topk(S, args.top_k)
            n_pp = int(sum((S[i, idx_pp[i]] >= t).sum() for i in range(len(pk))))
            idx_pc = topk(S2, args.top_k)
            n_pc = int(sum((S2[i, idx_pc[i]] >= t).sum() for i in range(len(pk))))
            print(f"  threshold {t:.2f}: part-part directed pairs {n_pp:>6} (about {n_pp // 2} unique); part-card pairs {n_pc:>6}")
        return

    pairs = {}
    idx = topk(S, args.top_k)
    inK = [set(r.tolist()) for r in idx]
    for i in range(len(pk)):
        for j in idx[i]:
            if S[i, j] < args.min_part:
                continue
            a, b = (i, int(j)) if i < j else (int(j), i)
            pairs[("pp", a, b)] = {"kind": "part-part", "a": pk[a], "b": pk[b], "sim": round(float(S[a, b]), 4),
                                   "mutual": bool(b in inK[a] and a in inK[b]) if a < len(inK) else False}
    idx2 = topk(S2, args.top_k)
    for i in range(len(pk)):
        for j in idx2[i]:
            if S2[i, j] < args.min_card:
                continue
            pairs[("pc", i, int(j))] = {"kind": "part-card", "a": pk[i], "b": ck[int(j)], "sim": round(float(S2[i, j]), 4)}
    rows = sorted(pairs.values(), key=lambda r: -r["sim"])
    pp = [r for r in rows if r["kind"] == "part-part"]
    pc = [r for r in rows if r["kind"] == "part-card"]
    print(f"top-K {args.top_k}; part-part >= {args.min_part}: {len(pp)} pairs ({sum(r['mutual'] for r in pp)} mutual); "
          f"part-card >= {args.min_card}: {len(pc)} pairs")
    print(f"distinct vlog cards in part-part pairs: {len({r['a'].split('#')[0] for r in pp} | {r['b'].split('#')[0] for r in pp})}; "
          f"in part-card pairs: {len({r['a'].split('#')[0] for r in pc})}")
    if not args.apply:
        print("DRY RUN - nothing written. Re-run with --apply.")
        return
    Path(args.out).write_text("\n".join(json.dumps(r) for r in rows) + "\n", encoding="utf-8")
    print(f"wrote {len(rows)} pairs to {args.out}")


if __name__ == "__main__":
    main()
