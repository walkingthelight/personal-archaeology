#!/usr/bin/env python3
"""
motif_exemplars_repick.py

Re-picks motif exemplars (v2) so Desktop can write each motif's definition from cards that show
where the motif's actual centre of use sits (Tagging and Resonance Prep — Spec for Code,
Addendum 2, Part 1b). v1 favoured single-tag cards, which are mostly thin premises; v2 ranks
substantial cards by closeness to the motif's centroid. v1 files are never touched. Read-only on
cards and indexes; new files only. No API call.

Inputs: tags_index_reconciled.json, phaseB_embeddings.jsonl, the card .md files, card_uid_index.jsonl,
and (for the overlap report) the v1 motif_exemplars_index.json.

Per motif with N carrying cards:
  * Eligible: carries the motif, has a Summary and a Detailed Description (`## Description` counts),
    Detailed Description >= 800 characters; relaxed to 400, then any length, if too few exist
    (the relaxation used is recorded per motif).
  * Centroid: from ALL N carrying cards that have an embedding, after subtracting the mean embedding
    of all cards (raw cosines all sit at 0.95-0.99). Ranking uses the centered cosine to it.
  * Core exemplars: 3 if N < 50, else 5, taken greedily in rank order, skipping a card that shares a
    source-uid with one already chosen or whose subfolder already holds two chosen. If the core cannot
    be filled, the subfolder rule is dropped, then the source rule (recorded).
  * Breadth exemplar (N >= 50): the eligible, unchosen card whose rank is nearest the 50th percentile.
  * N <= core count: all N carrying cards, flag `few-cards`.
  * Ties broken by SHA-256 of card_uid.
Coherence: core_coherence = mean pairwise centered cosine among the core exemplars; baseline = the same
statistic for 200 random same-size sets of tagged cards (fixed seed); `weak-core` when core_coherence is at
or below the baseline's 75th percentile value. `centroid_spread` = mean centered cosine of all N carrying
cards to the centroid. Flags are data, not verdicts: nothing is dropped or merged.

Outputs (Archive Index/): motif_exemplars_v2_index.json, motif_exemplars_v2_part_NN.json (<= ~230KB each),
motif_vocabulary_skeleton_v2.json (definition: null), motif_exemplars_v2_report.md.

Usage:
    python3 motif_exemplars_repick.py [--dry-run]

Project: Personal Archaeology — tagging prep (2026-10)
Status: active
Needs: pip: numpy
"""
import argparse
import datetime as dt
import hashlib
import json
import re
import sys
from collections import defaultdict
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # repo root, for `pa`
from pa import cardtext, paths  # noqa: E402

AI = paths.ARCHIVE_INDEX
TAGS = AI / "tags_index_reconciled.json"
V1_INDEX = AI / "motif_exemplars_index.json"
EXPECTED_MOTIFS, EXPECTED_CARDS = 199, 4646
THRESHOLDS = (800, 400, 0)
DETAIL_CHARS = 1500
CHUNK_BYTES = 230_000
SEED = 20261004
BASELINE_SETS = 200
SOURCE_UID_RE = re.compile(r"source-uid:(\S+)")


def sha(uid):
    return hashlib.sha256(uid.encode("utf-8")).hexdigest()


def subfolder_of(path):
    return "/".join(path.split("/")[:2])


def source_uids(text):
    m = re.search(r"^## Source Files\s*\n(.*?)(?=^## |\Z)", text, re.M | re.S)
    return set(SOURCE_UID_RE.findall(m.group(1))) if m else set()


def mean_pairwise(V):
    k = V.shape[0]
    if k < 2:
        return None
    S = V @ V.T
    return float((S.sum() - np.trace(S)) / (k * (k - 1)))


def pick_core(ranked, n_core, srcs, subf):
    """ranked: eligible paths best-first. Returns (core paths, rules dropped)."""
    dropped = []
    for use_sub, use_src in ((True, True), (False, True), (False, False)):
        chosen = []
        for p in ranked:
            if len(chosen) == n_core:
                break
            if use_src and any(srcs[p] & srcs[c] for c in chosen):
                continue
            if use_sub and sum(subf[c] == subf[p] for c in chosen) >= 2:
                continue
            chosen.append(p)
        if len(chosen) == n_core or (use_sub, use_src) == (False, False):
            return chosen, dropped
        dropped.append("subfolder rule" if use_sub else "source rule")
    return chosen, dropped


def exemplar_record(path, tags, parsed, role, rank, cos):
    e = tags[path]
    return {"card_uid": e["card_uid"], "path": path, "title": parsed["title"], "subfolder": subfolder_of(path),
            "motifs": e["motifs"], "summary": parsed["summary"],
            "detailed_description": cardtext.cut_at_sentence(parsed["detail"], DETAIL_CHARS) if parsed["detail"] else None,
            "role": role, "rank": rank, "centered_cosine": round(cos, 4)}


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    tags = json.loads(TAGS.read_text(encoding="utf-8"))
    motif_cards = defaultdict(list)
    for path, e in tags.items():
        for m in e["motifs"]:
            motif_cards[m].append(path)
    print(f"cards {len(tags):,} (expected {EXPECTED_CARDS:,}); motifs {len(motif_cards)} (expected {EXPECTED_MOTIFS})")
    if len(tags) != EXPECTED_CARDS or len(motif_cards) != EXPECTED_MOTIFS:
        raise SystemExit("STOP: figures differ from the spec. Nothing written.")

    # embeddings: global mean over all cards, then centered + normalised vectors for tagged cards
    keys, vecs = [], []
    with paths.EMBEDDINGS.open(encoding="utf-8") as f:
        for line in f:
            r = json.loads(line)
            keys.append(r["key"])
            vecs.append(r["embedding"])
    M = np.array(vecs, dtype=np.float32)
    M /= np.linalg.norm(M, axis=1, keepdims=True)
    gmean = M.mean(axis=0)
    pos = {k: i for i, k in enumerate(keys)}
    tagged_with_emb = [p for p in tags if p in pos]
    no_emb = sorted(p for p in tags if p not in pos)
    C = {}
    for p in tagged_with_emb:
        v = M[pos[p]] - gmean
        C[p] = v / np.linalg.norm(v)
    print(f"all-card mean over {len(keys):,} embeddings; tagged cards without an embedding: {len(no_emb)}")
    del M

    # card facts
    parsed, srcs, subf, stats = {}, {}, {}, {"resolver": []}
    for p in tags:
        f = paths.CATALOG / p
        if not f.exists():
            raise SystemExit(f"STOP: tagged card file missing: {p}")
        text = f.read_text(encoding="utf-8")
        parsed[p] = cardtext.parse_card(text)
        if parsed[p]["uid"] != tags[p]["card_uid"]:
            raise SystemExit(f"STOP: card_uid mismatch for {p}")
        srcs[p] = source_uids(text)
        subf[p] = subfolder_of(p)
    structured = {p: bool(parsed[p]["summary"] and parsed[p]["detail"]) for p in tags}
    dlen = {p: len(parsed[p]["detail"] or "") for p in tags}

    # baseline: 200 random same-size sets of tagged cards, per size, fixed seed
    rng = np.random.default_rng(SEED)
    pool = np.array([C[p] for p in tagged_with_emb])
    baseline = {}

    def baseline_for(k):
        if k not in baseline:
            vals = sorted(mean_pairwise(pool[rng.choice(len(pool), size=k, replace=False)]) for _ in range(BASELINE_SETS))
            baseline[k] = vals
        return baseline[k]

    order = sorted(motif_cards, key=lambda m: (-len(motif_cards[m]), m))
    records, index, skeleton, rows = [], {}, [], []
    for m in order:
        carriers = motif_cards[m]
        N = len(carriers)
        n_core = 3 if N < 50 else 5
        breadth = N >= 50
        emb_carriers = [p for p in carriers if p in C]
        centroid = np.mean([C[p] for p in emb_carriers], axis=0)
        centroid /= np.linalg.norm(centroid)
        cos = {p: float(C[p] @ centroid) for p in emb_carriers}
        spread = float(np.mean(list(cos.values())))
        flags, relax = [], "none"
        needed = n_core + (1 if breadth else 0)

        if N <= n_core:
            core = sorted(carriers, key=lambda p: sha(tags[p]["card_uid"]))
            ranked_all = core
            flags.append("few-cards")
            bread = []
        else:
            for th in THRESHOLDS:
                eligible = [p for p in emb_carriers if structured[p] and dlen[p] >= th]
                if len(eligible) >= needed:
                    relax = "none" if th == 800 else f">={th}" if th else "any length"
                    break
            else:
                relax = "any length"
            ranked_all = sorted(eligible, key=lambda p: (-cos[p], sha(tags[p]["card_uid"])))
            core, dropped = pick_core(ranked_all, n_core, srcs, subf)
            if dropped:
                relax = ("" if relax == "none" else relax + " + ") + "dropped " + ", ".join(dropped)
                flags.append("constraints-relaxed")
            bread = []
            if breadth:
                rest = [p for p in ranked_all if p not in core]
                if rest:
                    target = (len(ranked_all) - 1) / 2
                    bread = [min(rest, key=lambda p: (abs(ranked_all.index(p) - target), sha(tags[p]["card_uid"])))]
        rank_of = {p: i + 1 for i, p in enumerate(ranked_all)}

        core_coh = mean_pairwise(np.array([C[p] for p in core if p in C])) if len([p for p in core if p in C]) >= 2 else None
        pct = None
        if core_coh is not None:
            base = baseline_for(len([p for p in core if p in C]))
            pct = sum(v < core_coh for v in base) / len(base)
            if core_coh <= base[int(np.ceil(0.75 * len(base))) - 1]:
                flags.append("weak-core")

        exemplars = [exemplar_record(p, tags, parsed[p], "core", rank_of.get(p), cos.get(p, 0.0)) for p in core]
        exemplars += [exemplar_record(p, tags, parsed[p], "breadth", rank_of.get(p), cos.get(p, 0.0)) for p in bread]
        records.append({"motif": m, "usage_count": N, "exemplars": exemplars})
        meta = {"usage_count": N, "core_count": len(core), "breadth_added": bool(bread), "relaxations": relax,
                "core_coherence": None if core_coh is None else round(core_coh, 4),
                "baseline_percentile": None if pct is None else round(pct, 3),
                "centroid_spread": round(spread, 4), "flags": flags}
        index[m] = meta
        skeleton.append({"term": m, "count": N, "definition": None,
                         "exemplar_card_uids": [x["card_uid"] for x in exemplars], "flags": flags})
        rows.append((m, meta))

    # chunk
    chunks, cur, cur_bytes = [], [], 0
    for r in records:
        size = len(json.dumps(r, ensure_ascii=False).encode("utf-8"))
        if cur and cur_bytes + size > CHUNK_BYTES:
            chunks.append(cur)
            cur, cur_bytes = [], 0
        cur.append(r)
        cur_bytes += size
    if cur:
        chunks.append(cur)
    sizes = {}
    for i, ch in enumerate(chunks, 1):
        name = f"motif_exemplars_v2_part_{i:02d}.json"
        data = json.dumps(ch, ensure_ascii=False, indent=1)
        sizes[name] = len(data.encode("utf-8"))
        for r in ch:
            index[r["motif"]]["chunk_file"] = name
        if not args.dry_run:
            (AI / name).write_text(data, encoding="utf-8")

    # validation
    live = {json.loads(l)["uid"] for l in paths.CARD_UID_INDEX.read_text(encoding="utf-8").splitlines() if l.strip()}
    assert all(x["card_uid"] in live for r in records for x in r["exemplars"])
    assert len(index) == len(skeleton) == EXPECTED_MOTIFS == len({s["term"] for s in skeleton})
    assert all(x["summary"] for r in records for x in r["exemplars"]), "an exemplar lacks a Summary"
    assert max(sizes.values()) <= 250_000, sizes
    blob = " ".join(json.dumps(r) for r in records)
    assert "Open Questions" not in blob
    print(f"chunks: {len(sizes)}; sizes KB: {[round(s / 1024) for s in sizes.values()]}")

    # report
    v1 = json.loads(V1_INDEX.read_text(encoding="utf-8"))
    ov_rows, ov_tot, v2_tot = {}, 0, 0
    for m, meta in rows:
        v2c = {x["card_uid"] for r in records if r["motif"] == m for x in r["exemplars"] if x["role"] == "core"}
        ov = len(v2c & set(v1[m]["exemplar_card_uids"]))
        ov_rows[m] = ov
        ov_tot += ov
        v2_tot += len(v2c)
    weak = [m for m, x in rows if "weak-core" in x["flags"]]
    few = [m for m, x in rows if "few-cards" in x["flags"]]
    relaxed = [m for m, x in rows if x["relaxations"] != "none"]
    L = [f"# Motif exemplars v2 — report ({dt.date.today().isoformat()})", "",
         f"Reconciled: {len(tags):,} cards, {len(motif_cards)} motifs (match). Global mean over {len(keys):,} embeddings; baseline {BASELINE_SETS} random same-size sets of tagged cards, seed {SEED}.", "",
         f"- `weak-core` motifs: **{len(weak)}**; `few-cards` motifs: **{len(few)}**; motifs with any relaxation: **{len(relaxed)}**",
         f"- Overlap with v1: **{ov_tot} of {v2_tot}** v2 core exemplars were also v1 exemplars ({ov_tot / v2_tot:.0%})",
         f"- Tagged cards with no embedding (excluded from centroid and ranking): {len(no_emb)}" + (f" — {no_emb}" if no_emb else ""),
         f"- Paths needing the resolver: 0 (every index path resolved to a file whose Card UID matches)", "",
         "`weak-core`: " + (", ".join(f"`{m}`" for m in weak) or "none"), "",
         "`few-cards`: " + (", ".join(f"`{m}`" for m in few) or "none"), "",
         "## All motifs, weakest first (baseline percentile ascending)", "",
         "| Motif | N | Core | Relaxations | Core coherence | Baseline pct | Centroid spread | v1 overlap | Flags |", "|---|---|---|---|---|---|---|---|---|"]
    for m, x in sorted(rows, key=lambda r: (r[1]["baseline_percentile"] is None, r[1]["baseline_percentile"] or 0, r[0])):
        L.append(f"| `{m}` | {x['usage_count']} | {x['core_count']}{'+1' if x['breadth_added'] else ''} | {x['relaxations']} | "
                 f"{x['core_coherence']} | {x['baseline_percentile']} | {x['centroid_spread']} | {ov_rows[m]} | {', '.join(x['flags'])} |")
    print(f"weak-core {len(weak)}, few-cards {len(few)}, relaxed {len(relaxed)}, v1 overlap {ov_tot}/{v2_tot}")
    if args.dry_run:
        print("(dry run — nothing written)")
        return
    (AI / "motif_exemplars_v2_index.json").write_text(json.dumps(index, ensure_ascii=False, indent=1), encoding="utf-8")
    (AI / "motif_vocabulary_skeleton_v2.json").write_text(json.dumps(skeleton, ensure_ascii=False, indent=1), encoding="utf-8")
    (AI / "motif_exemplars_v2_report.md").write_text("\n".join(L) + "\n", encoding="utf-8")
    print("wrote v2 index, parts, skeleton, report")


if __name__ == "__main__":
    main()
