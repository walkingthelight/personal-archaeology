#!/usr/bin/env python3
"""
resonance_spotcheck_build_sample.py

Builds the blinded precision spot-check for the `cards_considered` rule (Tagging and Resonance
Prep — Spec for Code, Part 5; Decision 5). Question: are the links in the 31 units of the
2026-09-24 small/medium rerun that the strict count-mismatch rule flagged as precise as links
in unflagged units? Desktop judges; this script only builds the sample (scoring is
resonance_spotcheck_score.py). Read-only on cards and results; new files only. No API calls.

Step 1 facts, reported before sampling and checked against the spec (478 units, 31 flagged,
213 links in flagged units); any difference stops the script without writing: the
disposition of the flagged links (looked up in the post-cleanup write-back file and the live
registry by identical shared-mechanism text) and, per flagged unit, the direction of the
mismatch (model count below / above the unit size). "Flagged" means a `cards_considered`
mismatch. One further unit is flagged for a different reason (a link-count parse mismatch,
unit_531); it is in neither pool.

Step 2 sample: 60 links from the flagged units and 60 from unflagged units. Each group is
stratified by confidence in proportion to its own mix. The unflagged group is drawn to match the
flagged sample's unit-size distribution (buckets 2-4, 5-9, 10-19, 20-49), cell by cell
(bucket x confidence, using the unflagged population's own confidence mix inside each bucket),
because mismatch probability probably rises with unit size. Fixed seed, recorded in the key.
The two groups are shuffled together, card order within a link is randomised, and items get
neutral ids sc_001...

Step 3 item: both cards' Title, Summary, Detailed Description, Open Questions numbered 1-5 only
(Fix 5), plus the model's shared_mechanism and confidence. Card text is the current card text
(a link whose card can no longer be found is skipped and reported).

Outputs (Archive Index/): spotcheck_sample_part_1..N.json (30 links each, <= ~250KB; split
smaller if a part would exceed that, with the count reported) carrying no flag, unit id, unit
size or unit type; spotcheck_key.json (id -> group, unit, size, direction, cards_considered;
Desktop does not open it until its verdicts file exists).

Usage:
    python3 resonance_spotcheck_build_sample.py --dry-run
    python3 resonance_spotcheck_build_sample.py

Project: Personal Archaeology — tagging prep (2026-10)
Status: paused (Part 5 dropped by Carlos 2026-10-04; revisit the cards_considered rule when a Shape A run is next planned)
Needs: stdlib only
"""
import argparse
import json
import os
import random
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # repo root, for `pa`
from pa import cardtext, paths  # noqa: E402

AI = paths.ARCHIVE_INDEX
PARSED = AI / "smallmed_production_parsed.json"
POSTCLEANUP_WRITEBACK = AI / "postcleanup_resonance_writeback.jsonl"
SEED = 20261004
N_PER_GROUP = 60
PART_MAX_BYTES = 250_000
EXPECTED = {"units": 478, "flagged_units": 31, "flagged_links": 213}
BUCKETS = [("2-4", 2, 4), ("5-9", 5, 9), ("10-19", 10, 19), ("20-49", 20, 49)]


def bucket_of(size):
    for name, lo, hi in BUCKETS:
        if lo <= size <= hi:
            return name
    raise ValueError(f"unit size {size} outside the 2-49 buckets")


def norm(s):
    return re.sub(r"\s+", " ", s or "").strip()


def largest_remainder(weights, total):
    """Integer allocation of `total` proportional to weights (dict key -> weight)."""
    s = sum(weights.values())
    if s == 0:
        return {k: 0 for k in weights}
    raw = {k: total * w / s for k, w in weights.items()}
    alloc = {k: int(v) for k, v in raw.items()}
    for k in sorted(raw, key=lambda k: (-(raw[k] - alloc[k]), str(k)))[: total - sum(alloc.values())]:
        alloc[k] += 1
    return alloc


def current_path_resolver():
    names = defaultdict(list)
    slugs = defaultdict(list)
    exist = set()
    for top in ("Essays", "Fiction"):
        for p in (paths.CATALOG / top).rglob("*.md"):
            rel = str(p.relative_to(paths.CATALOG))
            exist.add(rel)
            names[os.path.basename(rel)].append(rel)
            slugs[re.sub(r"[^a-z0-9]+", "-", p.stem.lower()).strip("-")].append(rel)

    def resolve(old):
        if old in exist:
            return old
        c = names.get(os.path.basename(old), [])
        if len(c) == 1:
            return c[0]
        stem = os.path.basename(old)[:-3]
        if re.fullmatch(r"[a-z0-9]+(-[a-z0-9]+)+", stem):
            c = slugs.get(stem, [])
            if len(c) == 1:
                return c[0]
        return None
    return resolve


def card_block(path):
    parsed = cardtext.parse_card((paths.CATALOG / path).read_text(encoding="utf-8"))
    return {"title": parsed["title"], "summary": parsed["summary"],
            "detailed_description": parsed["detail"],
            "open_questions": [line for n, line in parsed["open_questions"] if n <= 5]}


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    parsed = json.loads(PARSED.read_text(encoding="utf-8"))["parsed"]
    flagged = {u: v for u, v in parsed.items() if any(p.startswith("cards_considered") for p in v["problems"])}
    other_flagged = [u for u, v in parsed.items() if v["problems"] and u not in flagged]
    flagged_links = sum(len(v["confirmed_links"]) for v in flagged.values())
    actual = {"units": len(parsed), "flagged_units": len(flagged), "flagged_links": flagged_links}
    print("Step 1 reconciliation:", actual, "expected:", EXPECTED)
    if actual != EXPECTED:
        raise SystemExit(f"STOP: figures differ from the spec. Nothing written.")
    print(f"unit also flagged for a different reason (excluded from both pools): {other_flagged}")

    # direction of mismatch
    direction = {}
    for u, v in flagged.items():
        cc, size = v["completion"]["cards_considered"], v["size"]
        direction[u] = "below" if cc < size else "above"
    print("mismatch direction:", dict(Counter(direction.values())), "  shapes:", dict(Counter(v["shape"] for v in flagged.values())))
    for u, v in sorted(flagged.items(), key=lambda kv: kv[1]["size"]):
        print(f"  {u:10s} size {v['size']:2d} model counted {v['completion']['cards_considered']:2d}  {direction[u]}  links {len(v['confirmed_links'])}")

    # disposition
    notes = set()
    for line in POSTCLEANUP_WRITEBACK.read_text(encoding="utf-8").splitlines():
        if line.strip():
            notes.add(norm(re.sub(r"^\*\*Connection to .*?:\*\*\s*", "", json.loads(line)["note"])))
    in_wb = sum(norm(l["shared_mechanism"]) in notes for v in flagged.values() for l in v["confirmed_links"])
    reg_expl = set()
    for line in paths.RESONANCE_LINKS_REGISTRY.read_text(encoding="utf-8").splitlines():
        if line.strip():
            for c in json.loads(line)["connections"]:
                reg_expl.add(norm(c.get("explanation")))
    in_reg = sum(norm(l["shared_mechanism"]) in reg_expl for v in flagged.values() for l in v["confirmed_links"])
    unfl_total = sum(len(v["confirmed_links"]) for u, v in parsed.items() if u not in flagged and u not in other_flagged)
    unfl_reg = sum(norm(l["shared_mechanism"]) in reg_expl for u, v in parsed.items()
                   if u not in flagged and u not in other_flagged for l in v["confirmed_links"])
    print(f"disposition of the {flagged_links} flagged links: in postcleanup_resonance_writeback.jsonl {in_wb}/{flagged_links} "
          f"(by identical mechanism text); in live resonance_links_registry {in_reg}/{flagged_links} "
          f"(unflagged: {unfl_reg}/{unfl_total})")

    resolve = current_path_resolver()
    pop = {"flagged": [], "unflagged": []}
    skipped = Counter()
    for u, v in parsed.items():
        if u in other_flagged:
            continue
        group = "flagged" if u in flagged else "unflagged"
        for l in v["confirmed_links"]:
            ra, rb = resolve(l["card_a"]), resolve(l["card_b"])
            if not (ra and rb):
                skipped[group] += 1
                continue
            pop[group].append({"unit": u, "size": v["size"], "bucket": bucket_of(v["size"]), "shape": v["shape"],
                               "a": ra, "b": rb, "mech": l["shared_mechanism"], "conf": l["confidence"],
                               "direction": direction.get(u), "cards_considered": v["completion"]["cards_considered"]})
    print("links skipped (card not found):", dict(skipped), "  pools:", {g: len(x) for g, x in pop.items()})

    # Feasibility of the size-matched design, before any sampling.
    table = {g: Counter((x["bucket"], x["conf"]) for x in pop[g]) for g in pop}
    print("population links by unit-size bucket (flagged | unflagged):")
    for name, _, _ in BUCKETS:
        f_n = sum(c for (b, _), c in table["flagged"].items() if b == name)
        u_n = sum(c for (b, _), c in table["unflagged"].items() if b == name)
        u_units = len({x["unit"] for x in pop["unflagged"] if x["bucket"] == name})
        f_units = len({x["unit"] for x in pop["flagged"] if x["bucket"] == name})
        print(f"  {name:6s} flagged {f_n:3d} links / {f_units:2d} units   unflagged {u_n:3d} links / {u_units:3d} units")
    f_share = Counter(x["bucket"] for x in pop["flagged"])
    infeasible = [(name, round(N_PER_GROUP * f_share[name] / len(pop["flagged"])),
                   sum(1 for x in pop["unflagged"] if x["bucket"] == name))
                  for name, _, _ in BUCKETS
                  if round(N_PER_GROUP * f_share[name] / len(pop["flagged"])) >
                  sum(1 for x in pop["unflagged"] if x["bucket"] == name)]
    if infeasible:
        raise SystemExit(
            "STOP: the size-matched design is not feasible. Flagged units are mostly large, and the unflagged "
            "population is too thin there. Bucket, links the flagged-proportional sample would need, unflagged links "
            f"available: {infeasible}. Nothing written; report to Desktop/Carlos for a design decision.")

    rng = random.Random(SEED)
    # flagged group: stratified by confidence, own mix
    f_conf = Counter(x["conf"] for x in pop["flagged"])
    f_alloc = largest_remainder(f_conf, N_PER_GROUP)
    f_sample = []
    for conf, k in sorted(f_alloc.items()):
        f_sample += rng.sample([x for x in pop["flagged"] if x["conf"] == conf], k)
    f_bucket = Counter(x["bucket"] for x in f_sample)
    print("flagged sample: confidence", dict(f_alloc), " size buckets", dict(f_bucket))

    # unflagged: match flagged sample's bucket counts, confidence by the unflagged bucket's own mix
    g_sample = []
    for bname, n_b in sorted(f_bucket.items()):
        pool_b = [x for x in pop["unflagged"] if x["bucket"] == bname]
        alloc = largest_remainder(Counter(x["conf"] for x in pool_b), n_b)
        for conf, k in sorted(alloc.items()):
            cell = [x for x in pool_b if x["conf"] == conf]
            if len(cell) < k:
                raise SystemExit(f"STOP: unflagged cell {bname}/{conf} has {len(cell)} < {k}")
            g_sample += rng.sample(cell, k)
    print("unflagged sample: confidence", dict(Counter(x["conf"] for x in g_sample)),
          " size buckets", dict(Counter(x["bucket"] for x in g_sample)))

    items = [("flagged", x) for x in f_sample] + [("unflagged", x) for x in g_sample]
    rng.shuffle(items)
    sample, key = [], {}
    for i, (group, x) in enumerate(items, 1):
        sid = f"sc_{i:03d}"
        a, b = (x["a"], x["b"]) if rng.random() < 0.5 else (x["b"], x["a"])
        sample.append({"id": sid, "card_a": {"path": a, **card_block(a)}, "card_b": {"path": b, **card_block(b)},
                       "shared_mechanism": x["mech"], "confidence": x["conf"]})
        key[sid] = {"group": group, "unit": x["unit"], "unit_size": x["size"], "size_bucket": x["bucket"],
                    "shape": x["shape"], "mismatch_direction": x["direction"],
                    "cards_considered": x["cards_considered"], "confidence": x["conf"]}

    # parts: 30 links each, split smaller if a part would exceed the size cap
    per = 30
    while True:
        parts = [sample[i:i + per] for i in range(0, len(sample), per)]
        sizes = [len(json.dumps(p, ensure_ascii=False, indent=1).encode("utf-8")) for p in parts]
        if max(sizes) <= PART_MAX_BYTES or per <= 5:
            break
        per -= 5
    print(f"parts: {len(parts)} x {per} links; sizes KB {[s // 1024 for s in sizes]}")

    leak = [k for it in sample for k in it if k in ("group", "unit", "unit_size", "flag", "unit_type")]
    assert not leak
    meta = {"seed": SEED, "n_per_group": N_PER_GROUP, "links_per_part": per,
            "disposition_of_flagged_links": {"in_postcleanup_writeback": in_wb, "in_live_registry": in_reg, "total": flagged_links},
            "excluded_unit_other_flag": other_flagged}
    if args.dry_run:
        print("(dry run — nothing written)")
        return
    for i, p in enumerate(parts, 1):
        (AI / f"spotcheck_sample_part_{i}.json").write_text(json.dumps(p, ensure_ascii=False, indent=1), encoding="utf-8")
    (AI / "spotcheck_key.json").write_text(json.dumps({"meta": meta, "key": key}, ensure_ascii=False, indent=1), encoding="utf-8")
    print("wrote", len(parts), "sample parts and spotcheck_key.json")


if __name__ == "__main__":
    main()
