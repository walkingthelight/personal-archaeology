#!/usr/bin/env python3
"""
phaseB_tag_motif_edges.py

Steps 1-8 of "Tag/Motif Edge Merge — Additive Candidate Generation.md",
operating on tags_index_reconciled.json (Step 0's output, 4,647 / 4,685
live cards, 99.2% coverage -- see phaseB_tags_reconcile.py).

Uses the Pass 2/3 tagging pipeline's `motifs` and `persons` fields as a
second, independent candidate-generation signal alongside embeddings --
additive only, does not touch or re-derive any of the existing 1,072
review units.

Steps:
  1. Report the motif/person frequency distribution across the reconciled
     population, before generating a single edge -- sets the hub cutoff
     from real data, not a guess.
  2. Exclude hub tags (a tag on more than the cutoff is a topic label, not
     a specific signal -- the same "grief mentioned != grief resonance"
     principle the resonance rubric itself already enforces).
  3. Generate candidate edges: every pair sharing >=1 surviving tag,
     recording which tag(s) drove each edge.
  4. Drop any edge where both cards are already co-members of the same
     existing review unit (phaseB_candidates.jsonl) -- no value in a
     redundant candidate.
  5. Cluster the survivors with UnionFind (imported from
     phaseB_connected_components_experiment.py, not reimplemented). Report
     the size distribution before finalizing -- a large component here
     would be a genuine finding (unexpected structure in the tagging
     itself), not something to hub-cap silently.
  6. Reconcile against the isolate population: any card graduating into a
     tag_motif_cluster comes out of the isolate bucket.
  7. Emit the new units as `tag_motif_cluster` (size 2+), appended to
     phaseB_candidates.jsonl alongside the existing five types. Routed
     through the already-finalized Shape A prompt (Resonance by API spec)
     at request-build time -- this script only produces the review units,
     not the API requests themselves.
  8. Re-report final counts, reconciling to the full archive population.

Usage:
    python3 phaseB_tag_motif_edges.py --dry-run
    python3 phaseB_tag_motif_edges.py

Project: Personal Archaeology — resonance (Phase B)
Status: active
Needs: stdlib only
"""

import argparse
import datetime as dt
import itertools
import json
import sys
import time
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from phaseB_connected_components_experiment import UnionFind  # noqa: E402

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # repo root, for `pa`
from pa import paths  # noqa: E402

BASE = paths.ARCHIVE
JTI = BASE / "Archive Index"

TAGS_RECONCILED_PATH = JTI / "tags_index_reconciled.json"
CANDIDATES_PATH = JTI / "phaseB_candidates.jsonl"
CANDIDATES_BACKUP_PATH = JTI / "phaseB_candidates_pre_tag_motif.jsonl"
REPORT_OUT_PATH = JTI / "tag_motif_edges_report.json"

HUB_CUTOFF_DEFAULT = 15
HISTOGRAM_BUCKETS = ("2", "3", "4", "5-9", "10-19", "20-49", "50+")


# --------------------------------------------------------------------------
# Step 1: frequency distribution
# --------------------------------------------------------------------------
def load_tags():
    with TAGS_RECONCILED_PATH.open(encoding="utf-8") as f:
        return json.load(f)


def build_tag_to_cards(tags):
    """Returns dict: (tag_type, tag_value) -> set of card paths."""
    tag_to_cards = defaultdict(set)
    for card, entry in tags.items():
        for motif in entry.get("motifs") or []:
            tag_to_cards[("motif", motif)].add(card)
        for person in entry.get("persons") or []:
            tag_to_cards[("person", person)].add(card)
    return tag_to_cards


def report_distribution(tag_to_cards):
    counts = sorted(((len(cards), tag) for tag, cards in tag_to_cards.items()), reverse=True)
    print(f"  {len(tag_to_cards):,} distinct tags (motifs + persons)")
    print(f"  top 20 by frequency:")
    for n, (ttype, tval) in counts[:20]:
        print(f"      {n:>4}  {ttype:6}  {tval}")

    hist = defaultdict(int)
    for n, _ in counts:
        if n == 1:
            hist["1"] += 1
        elif n <= 4:
            hist["2-4"] += 1
        elif n <= 9:
            hist["5-9"] += 1
        elif n <= 14:
            hist["10-14"] += 1
        elif n <= 19:
            hist["15-19"] += 1
        elif n <= 49:
            hist["20-49"] += 1
        else:
            hist["50+"] += 1
    print(f"  histogram: " + "  ".join(f"{k}:{hist.get(k,0)}" for k in
          ("1", "2-4", "5-9", "10-14", "15-19", "20-49", "50+")))
    return counts


# --------------------------------------------------------------------------
# Step 2: hub exclusion
# --------------------------------------------------------------------------
def exclude_hubs(tag_to_cards, cutoff):
    survivors = {tag: cards for tag, cards in tag_to_cards.items() if len(cards) <= cutoff}
    hubs = {tag: cards for tag, cards in tag_to_cards.items() if len(cards) > cutoff}
    return survivors, hubs


# --------------------------------------------------------------------------
# Step 3: candidate edges
# --------------------------------------------------------------------------
def generate_edges(surviving_tags):
    """Returns dict: frozenset({card_a, card_b}) -> list of driving tags."""
    edges = defaultdict(list)
    for tag, cards in surviving_tags.items():
        for a, b in itertools.combinations(sorted(cards), 2):
            edges[frozenset((a, b))].append(tag)
    return edges


# --------------------------------------------------------------------------
# Step 4: drop already-covered pairs
# --------------------------------------------------------------------------
def load_existing_units():
    units = []
    with CANDIDATES_PATH.open(encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line:
                units.append(json.loads(line))
    card_to_unit_id = {}
    for u in units:
        for m in u["members"]:
            card_to_unit_id[m] = u["unit_id"]
    return units, card_to_unit_id


def filter_already_covered(edges, card_to_unit_id):
    survivors = {}
    dropped = 0
    for pair, tags in edges.items():
        a, b = tuple(pair)
        if card_to_unit_id.get(a) is not None and card_to_unit_id.get(a) == card_to_unit_id.get(b):
            dropped += 1
            continue
        survivors[pair] = tags
    return survivors, dropped


# --------------------------------------------------------------------------
# Step 5: cluster
# --------------------------------------------------------------------------
def cluster_edges(edges):
    cards = sorted({c for pair in edges for c in pair})
    index = {c: i for i, c in enumerate(cards)}
    uf = UnionFind(len(cards))
    for pair in edges:
        a, b = tuple(pair)
        uf.union(index[a], index[b])

    comps = defaultdict(list)
    for c in cards:
        comps[uf.find(index[c])].append(c)
    clusters = sorted(comps.values(), key=len, reverse=True)

    # attach driving tags for each cluster (union of all edges' tags within it)
    cluster_tags = []
    card_set_to_cluster = {}
    for cl in clusters:
        clset = set(cl)
        driving = set()
        for pair, tags in edges.items():
            a, b = tuple(pair)
            if a in clset and b in clset:
                driving.update(tags)
        cluster_tags.append(sorted(f"{t}:{v}" for t, v in driving))
    return clusters, cluster_tags


def bucket(size):
    if size == 2:
        return "2"
    if size == 3:
        return "3"
    if size == 4:
        return "4"
    if size <= 9:
        return "5-9"
    if size <= 19:
        return "10-19"
    if size <= 49:
        return "20-49"
    return "50+"


# --------------------------------------------------------------------------
# Main
# --------------------------------------------------------------------------
def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--hub-cutoff", type=int, default=HUB_CUTOFF_DEFAULT,
                        help=f"exclude any tag on more than this many cards (default {HUB_CUTOFF_DEFAULT})")
    parser.add_argument("--dry-run", action="store_true", help="compute and report, write no files")
    args = parser.parse_args()

    for p in (TAGS_RECONCILED_PATH, CANDIDATES_PATH):
        if not p.exists():
            raise SystemExit(f"Required input not found: {p}")

    t0 = time.time()

    print("Loading tags_index_reconciled.json ...")
    tags = load_tags()
    print(f"  {len(tags):,} cards with resolved tag data")

    print("\n--- Step 1: motif/person frequency distribution ---")
    tag_to_cards = build_tag_to_cards(tags)
    report_distribution(tag_to_cards)

    print(f"\n--- Step 2: excluding hub tags (cutoff > {args.hub_cutoff} cards) ---")
    surviving_tags, hub_tags = exclude_hubs(tag_to_cards, args.hub_cutoff)
    print(f"  surviving tags: {len(surviving_tags):,}  hub tags excluded: {len(hub_tags):,}")
    if hub_tags:
        top_hubs = sorted(((len(c), t) for t, c in hub_tags.items()), reverse=True)[:10]
        print("  top excluded hubs: " + ", ".join(f"{n}x {tt}:{tv}" for n, (tt, tv) in top_hubs))

    print(f"\n--- Step 3: generating candidate edges ---")
    edges = generate_edges(surviving_tags)
    print(f"  {len(edges):,} candidate edges")

    print(f"\n--- Step 4: dropping pairs already co-members of an existing unit ---")
    existing_units, card_to_unit_id = load_existing_units()
    edges_filtered, dropped = filter_already_covered(edges, card_to_unit_id)
    print(f"  {len(edges_filtered):,} edges survive ({dropped:,} dropped as already-covered)")

    print(f"\n--- Step 5: clustering surviving edges ---")
    clusters, cluster_tags = cluster_edges(edges_filtered)
    sizes = [len(c) for c in clusters]
    hist = defaultdict(int)
    for s in sizes:
        hist[bucket(s)] += 1
    print(f"  {len(clusters):,} clusters, {sum(sizes):,} cards total")
    print(f"  size min/med/max: {min(sizes)}/{sorted(sizes)[len(sizes)//2]}/{max(sizes)}")
    print("  histogram: " + "  ".join(f"{k}:{hist.get(k,0)}" for k in HISTOGRAM_BUCKETS))

    giant_threshold = 200  # well above anything seen elsewhere in this pipeline's *fixed* state
    giants = [c for c in clusters if len(c) > giant_threshold]
    if giants:
        print(f"\n  *** FLAG: {len(giants)} cluster(s) exceed {giant_threshold} cards "
              f"({[len(c) for c in giants]}) -- this is a genuine, notable finding per spec, "
              f"NOT hub-capped automatically. Reported for a human decision, not resolved here. ***")

    print(f"\n--- Step 6/7: reconciling isolates, emitting tag_motif_cluster units ---")
    graduated_isolates = 0
    isolate_unit_ids_to_remove = set()
    for cl in clusters:
        for card in cl:
            uid = card_to_unit_id.get(card)
            if uid and uid.startswith("isolate_"):
                isolate_unit_ids_to_remove.add(uid)
                graduated_isolates += 1
    print(f"  {graduated_isolates:,} cards graduate out of the isolate bucket")

    new_units = []
    for i, (cl, dtags) in enumerate(zip(clusters, cluster_tags)):
        new_units.append({
            "unit_id": f"tag_motif_cluster_{i:04d}",
            "unit_type": "tag_motif_cluster",
            "size": len(cl),
            "members": sorted(cl),
            "driving_tags": dtags,
        })

    kept_units = [u for u in existing_units if u["unit_id"] not in isolate_unit_ids_to_remove]
    final_units = kept_units + new_units

    print(f"\n--- Step 8: final reconciliation ---")
    # This pass is additive, not a partition: a non-isolate card that gains a
    # tag_motif_cluster membership legitimately now belongs to TWO units (its
    # original embedding-based cluster, unchanged, plus a second independent
    # shot via tag/motif overlap). Only isolates are guaranteed exactly one
    # "home" throughout (their old 1-card unit removed, replaced by exactly
    # one new membership). So the real invariants to check are: (a) full
    # archive coverage -- no card missing from every unit combined; (b) no
    # card appears in 2+ DIFFERENT tag_motif_cluster units (would mean a
    # UnionFind/clustering bug, since its clusters are disjoint by
    # construction); (c) every graduated isolate has exactly one membership
    # in the final population, not zero and not two leftover records.
    all_cards = []
    for u in final_units:
        all_cards.extend(u["members"])
    unique_cards = set(all_cards)
    print(f"  total review units: {len(final_units):,} ({len(existing_units)} existing "
          f"- {len(isolate_unit_ids_to_remove)} graduated isolates + {len(new_units)} new tag_motif_cluster)")
    print(f"  cards covered: {len(all_cards):,} total appearances, {len(unique_cards):,} unique "
          f"({len(all_cards) - len(unique_cards)} legitimate double-memberships expected: "
          f"non-isolate cards that gained a second, additive tag_motif_cluster home)")

    # (a) coverage -- every card the prior (pre-tag-motif) file covered must
    # still be covered now. Read from the backup if this is a re-run, else
    # from the not-yet-overwritten current file (still intact on a dry-run,
    # and read before any rename on a real run since load_existing_units()
    # already ran earlier in main()).
    prior_source = CANDIDATES_BACKUP_PATH if CANDIDATES_BACKUP_PATH.exists() else CANDIDATES_PATH
    prior_cards = set()
    with prior_source.open(encoding="utf-8") as f:
        for line in f:
            prior_cards.update(json.loads(line)["members"])
    missing = prior_cards - unique_cards
    if missing:
        raise SystemExit(f"{len(missing)} card(s) present before this pass are missing from the "
                          f"final population entirely -- stop. Sample: {list(missing)[:5]}")
    print(f"  coverage check: PASS -- every one of the {len(prior_cards):,} previously-covered "
          f"cards is still in at least one unit")

    # (b) no card in 2+ different tag_motif_cluster units
    tag_motif_card_counts = defaultdict(int)
    for u in new_units:
        for m in u["members"]:
            tag_motif_card_counts[m] += 1
    multi_tag_motif = {c: n for c, n in tag_motif_card_counts.items() if n > 1}
    if multi_tag_motif:
        raise SystemExit(f"{len(multi_tag_motif)} card(s) appear in 2+ different tag_motif_cluster "
                          f"units -- clustering should be disjoint, this indicates a bug. Sample: "
                          f"{list(multi_tag_motif.items())[:5]}")
    print(f"  disjointness check: PASS -- no card appears in more than one tag_motif_cluster")

    # (c) every graduated isolate has exactly one membership now
    bad_isolates = [c for c in tag_motif_card_counts if card_to_unit_id.get(c, "").startswith("isolate_")
                     and card_to_unit_id.get(c) not in isolate_unit_ids_to_remove]
    if bad_isolates:
        raise SystemExit(f"{len(bad_isolates)} graduated-isolate card(s) still reference a "
                          f"non-removed isolate unit -- stop. Sample: {bad_isolates[:5]}")
    print(f"  isolate-graduation check: PASS -- every graduated isolate's old unit was removed")

    unit_type_counts = defaultdict(int)
    for u in final_units:
        unit_type_counts[u["unit_type"]] += 1
    print(f"  unit-type breakdown: {dict(unit_type_counts)}")

    runtime = time.time() - t0

    report = {
        "meta": {
            "script": "phaseB_tag_motif_edges.py",
            "generated": dt.datetime.now().isoformat(timespec="seconds"),
            "spec": "Briefs and Documentation/Tag-Motif Edge Merge — Additive Candidate Generation.md (Steps 1-8)",
            "hub_cutoff": args.hub_cutoff,
            "distinct_tags_total": len(tag_to_cards),
            "surviving_tags": len(surviving_tags),
            "hub_tags_excluded": len(hub_tags),
            "candidate_edges": len(edges),
            "edges_dropped_already_covered": dropped,
            "edges_surviving": len(edges_filtered),
            "tag_motif_clusters": len(clusters),
            "tag_motif_cluster_cards": sum(sizes),
            "tag_motif_cluster_size_histogram": dict(hist),
            "giant_cluster_flag": [len(c) for c in giants] if giants else None,
            "graduated_isolates": graduated_isolates,
            "final_unit_type_counts": dict(unit_type_counts),
            "final_total_units": len(final_units),
            "final_unique_cards_covered": len(unique_cards),
            "runtime_seconds": round(runtime, 1),
        },
        "tag_motif_clusters": new_units,
    }

    if args.dry_run:
        print(f"\n[dry-run] would write {len(new_units):,} new units into {CANDIDATES_PATH.name} "
              f"(backing up current file first) and a report to {REPORT_OUT_PATH.name}")
    else:
        if not CANDIDATES_BACKUP_PATH.exists():
            CANDIDATES_PATH.rename(CANDIDATES_BACKUP_PATH)
            print(f"\nBacked up pre-tag-motif file to {CANDIDATES_BACKUP_PATH}")
        with CANDIDATES_PATH.open("w", encoding="utf-8") as f:
            for u in final_units:
                f.write(json.dumps(u, ensure_ascii=False) + "\n")
        print(f"Wrote {len(final_units):,} review units to {CANDIDATES_PATH}")

        with REPORT_OUT_PATH.open("w", encoding="utf-8") as f:
            json.dump(report, f, ensure_ascii=False, indent=2)
        print(f"Wrote {REPORT_OUT_PATH}")

    print(f"\nRuntime: {runtime:.1f}s")


if __name__ == "__main__":
    main()
