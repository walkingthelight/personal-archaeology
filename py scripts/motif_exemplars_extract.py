#!/usr/bin/env python3
"""
motif_exemplars_extract.py

Picks 2-3 representative already-tagged cards per motif so Desktop can write each motif's
one-line definition from examples instead of from scratch (Tagging and Resonance Prep — Spec
for Code, Part 1; Decision 1). Read-only on cards and indexes; new files only.

Input: tags_index_reconciled.json (motif -> carrying cards) and the card .md files it points to.
First reports motif strings that differ only by case, whitespace or trailing punctuation
(nothing is normalized silently; the index's strings are used as they are), and the distinct
motif count against the expected 199.

Exemplar choice for a motif carried by N cards: N <= 3 takes them all; otherwise 3 are picked
one at a time, each time taking the remaining card that sorts first on
  (a) fewest total motifs on the card (a card with 8 motifs is a poor exemplar of any one),
  (b) subfolder not yet used by an exemplar already picked for this motif,
  (c) provenance value not yet used by one already picked,
  (d) SHA-256 of card_uid, so a rerun reproduces the same picks.
Preference (a) outranks (b) and (c), as the spec orders them. Ahead of all of these, a card with
neither a Summary nor a (Detailed) Description section (a nonstandard long-form card) ranks last,
since it cannot show Desktop what the motif looks like; it is used only when nothing else carries
the motif. Older cards using "## Description" are read as Detailed Description.

Per exemplar: card_uid, path, title, subfolder, all motifs on the card, Summary, and Detailed
Description cut to about 1,500 characters at a sentence boundary. Open Questions are not
included at all. Per motif: usage count, distinct subfolders, 3 most frequent co-occurring
motifs.

Outputs (Archive Index/):
  motif_exemplars_index.json          motif -> count, chunk file, exemplar uids; usage-descending
  motif_exemplars_part_NN.json        chunked by size (<= ~230KB, <= 40 motifs) for Desktop
  motif_vocabulary_skeleton.json      [{term, count, definition: null, exemplar_card_uids}]
  motif_pair_similarity_<date>.md     optional: 15 most similar motif pairs by mean card embedding
Aborts without writing if any exemplar card cannot be resolved.

Usage:
    python3 motif_exemplars_extract.py --dry-run
    python3 motif_exemplars_extract.py

Project: Personal Archaeology — tagging prep (2026-10)
Status: done (re-runnable)
Needs: pip: numpy
"""
import argparse
import datetime as dt
import hashlib
import json
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # repo root, for `pa`
from pa import cardtext, paths  # noqa: E402

AI = paths.ARCHIVE_INDEX
TAGS = AI / "tags_index_reconciled.json"
EXPECTED_MOTIFS = 199
DETAIL_CHARS = 1500
CHUNK_BYTES = 230_000
CHUNK_MAX_MOTIFS = 40
PER_MOTIF = 3


def sha(uid):
    return hashlib.sha256(uid.encode("utf-8")).hexdigest()


def variant_key(s):
    return re.sub(r"[\s\W_]+$", "", re.sub(r"\s+", " ", s.strip().lower()))


def subfolder_of(path):
    return "/".join(path.split("/")[:2])


def pick_exemplars(cards, tags, structured):
    """cards: list of paths carrying the motif; structured: {path: has Summary/Description}.
    Returns up to PER_MOTIF paths."""
    if len(cards) <= PER_MOTIF:
        return sorted(cards, key=lambda p: sha(tags[p]["card_uid"]))
    chosen, used_sub, used_prov = [], set(), set()
    remaining = list(cards)
    while len(chosen) < PER_MOTIF:
        def key(p):
            e = tags[p]
            prov = set(e.get("provenance") or [])
            return (not structured[p], len(e["motifs"]), subfolder_of(p) in used_sub, bool(prov) and prov <= used_prov,
                    sha(e["card_uid"]))
        best = min(remaining, key=key)
        remaining.remove(best)
        chosen.append(best)
        used_sub.add(subfolder_of(best))
        used_prov |= set(tags[best].get("provenance") or [])
    return chosen


def exemplar_record(path, tags):
    e = tags[path]
    card = paths.CATALOG / path
    if not card.exists():
        raise SystemExit(f"STOP: exemplar card file missing: {path}")
    parsed = cardtext.parse_card(card.read_text(encoding="utf-8"))
    if parsed["uid"] != e["card_uid"]:
        raise SystemExit(f"STOP: card_uid mismatch for {path}: index {e['card_uid']} vs file {parsed['uid']}")
    detail = parsed["detail"]
    return {
        "card_uid": e["card_uid"],
        "path": path,
        "title": parsed["title"],
        "subfolder": subfolder_of(path),
        "motifs": e["motifs"],
        "summary": parsed["summary"],
        "detailed_description": cardtext.cut_at_sentence(detail, DETAIL_CHARS) if detail else None,
    }


def write_chunks(records, dry):
    """records: ordered list of motif dicts. Returns {motif: chunk filename}."""
    chunks, cur, cur_bytes = [], [], 0
    for r in records:
        size = len(json.dumps(r, ensure_ascii=False).encode("utf-8"))
        if cur and (cur_bytes + size > CHUNK_BYTES or len(cur) >= CHUNK_MAX_MOTIFS):
            chunks.append(cur)
            cur, cur_bytes = [], 0
        cur.append(r)
        cur_bytes += size
    if cur:
        chunks.append(cur)
    where, sizes = {}, {}
    for i, ch in enumerate(chunks, 1):
        name = f"motif_exemplars_part_{i:02d}.json"
        for r in ch:
            where[r["motif"]] = name
        data = json.dumps(ch, ensure_ascii=False, indent=1)
        sizes[name] = len(data.encode("utf-8"))
        if not dry:
            (AI / name).write_text(data, encoding="utf-8")
    return where, sizes


def pair_similarity(motif_cards, tags):
    """Top-15 motif pairs by cosine of mean carrying-card embeddings. Raw means share a large
    common component (all cards are alike to some degree), so each pair also gets a cosine
    after subtracting the mean over all tagged cards' embeddings; pairs are ranked by the
    centered score."""
    wanted = {p for ps in motif_cards.values() for p in ps}
    vecs = {}
    with paths.EMBEDDINGS.open(encoding="utf-8") as f:
        for line in f:
            r = json.loads(line)
            if r["key"] in wanted:
                vecs[r["key"]] = np.array(r["embedding"], dtype=np.float32)
    global_mean = np.mean(list(vecs.values()), axis=0)
    motifs, raw, cen = [], [], []
    for m, ps in motif_cards.items():
        vs = [vecs[p] for p in ps if p in vecs]
        if vs:
            mean = np.mean(vs, axis=0)
            motifs.append(m)
            raw.append(mean / np.linalg.norm(mean))
            c = mean - global_mean
            cen.append(c / np.linalg.norm(c))
    R, C = np.array(raw), np.array(cen)
    SR, SC = R @ R.T, C @ C.T
    iu = np.triu_indices(len(motifs), 1)
    order = np.argsort(-SC[iu])[:15]
    return [(motifs[iu[0][k]], motifs[iu[1][k]], float(SR[iu][k]), float(SC[iu][k])) for k in order], len(vecs), len(wanted)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--dry-run", action="store_true", help="compute and report, write nothing")
    ap.add_argument("--no-pairs", action="store_true", help="skip the optional embedding pair similarity")
    args = ap.parse_args()

    tags = json.loads(TAGS.read_text(encoding="utf-8"))
    motif_cards = defaultdict(list)
    for path, e in tags.items():
        for m in e["motifs"]:
            motif_cards[m].append(path)

    # 1. normalization report (no silent merging)
    groups = defaultdict(list)
    for m in motif_cards:
        groups[variant_key(m)].append(m)
    variants = {k: v for k, v in groups.items() if len(v) > 1}
    print(f"cards in index: {len(tags):,}   distinct motif strings: {len(motif_cards)} (expected {EXPECTED_MOTIFS})")
    if len(motif_cards) != EXPECTED_MOTIFS:
        print(f"  NOTE: distinct count differs from the expected {EXPECTED_MOTIFS}; continuing with what the index holds")
    print(f"strings differing only by case/whitespace/trailing punctuation: {variants if variants else 'none'}")
    odd = [m for m in motif_cards if m != m.strip() or re.search(r"\s", m)]
    print(f"strings containing whitespace: {odd if odd else 'none'}")

    # 2-4. exemplars and per-motif stats
    cooc = defaultdict(Counter)
    for path, e in tags.items():
        for a in e["motifs"]:
            for b in e["motifs"]:
                if a != b:
                    cooc[a][b] += 1
    structured = {p: cardtext.parse_card((paths.CATALOG / p).read_text(encoding="utf-8"))["has_structure"]
                  for p in tags}
    print(f"cards without a Summary / (Detailed) Description section: {sum(not v for v in structured.values())}")
    ordered = sorted(motif_cards, key=lambda m: (-len(motif_cards[m]), m))
    records, skeleton, index = [], [], {}
    for m in ordered:
        ex_paths = pick_exemplars(motif_cards[m], tags, structured)
        exemplars = [exemplar_record(p, tags) for p in ex_paths]
        records.append({
            "motif": m,
            "usage_count": len(motif_cards[m]),
            "distinct_subfolders": len({subfolder_of(p) for p in motif_cards[m]}),
            "top_co_occurring_motifs": [{"motif": b, "cards": n} for b, n in
                                        sorted(cooc[m].items(), key=lambda kv: (-kv[1], kv[0]))[:3]],
            "exemplars": exemplars,
        })
        skeleton.append({"term": m, "count": len(motif_cards[m]), "definition": None,
                         "exemplar_card_uids": [x["card_uid"] for x in exemplars]})

    # validation
    live_uids = set()
    for line in paths.CARD_UID_INDEX.read_text(encoding="utf-8").splitlines():
        if line.strip():
            live_uids.add(json.loads(line)["uid"])
    bad = [x["card_uid"] for r in records for x in r["exemplars"] if x["card_uid"] not in live_uids]
    assert not bad, f"exemplar uids not in card_uid_index: {bad[:5]}"
    assert len({s["term"] for s in skeleton}) == len(motif_cards) == len(skeleton)
    short = [r["motif"] for r in records if len(r["exemplars"]) < min(PER_MOTIF, r["usage_count"])]
    assert not short, short

    where, sizes = write_chunks(records, args.dry_run)
    for r in records:
        index[r["motif"]] = {"usage_count": r["usage_count"], "chunk_file": where[r["motif"]],
                             "exemplar_card_uids": [x["card_uid"] for x in r["exemplars"]]}
    assert max(sizes.values()) < 300_000, sizes
    print(f"motifs with exemplars: {len(records)}   chunk files: {len(sizes)}")
    for n, s in sizes.items():
        print(f"  {n}: {s / 1024:.0f} KB")
    thin = [r["motif"] for r in records if r["usage_count"] < PER_MOTIF]
    print(f"motifs carried by fewer than {PER_MOTIF} cards (all used): {len(thin)}")

    pairs, have, want = [], 0, 0
    if not args.no_pairs:
        pairs, have, want = pair_similarity(motif_cards, tags)
        print(f"pair similarity: embeddings found for {have}/{want} carrying cards")
        for a, b, sr, sc in pairs:
            print(f"  centered {sc:.3f}  raw {sr:.3f}  {a}  <->  {b}")

    if args.dry_run:
        print("(dry run — nothing written)")
        return
    (AI / "motif_exemplars_index.json").write_text(json.dumps(index, ensure_ascii=False, indent=1), encoding="utf-8")
    (AI / "motif_vocabulary_skeleton.json").write_text(json.dumps(skeleton, ensure_ascii=False, indent=1), encoding="utf-8")
    if pairs:
        today = dt.date.today().isoformat()
        lines = [f"# Most similar motif pairs by mean embedding of their carrying cards ({today})", "",
                 "Evidence of possible synonym drift for the definitions; not a merge recommendation. "
                 f"Mean of `phaseB_embeddings.jsonl` vectors over each motif's tagged cards ({have}/{want} found). "
                 "Raw mean-vector cosines are all very high (shared component), so pairs are ranked by the cosine after "
                 "subtracting the mean embedding of all tagged cards (centered); the raw value is shown for reference.", "",
                 "| Centered cosine | Raw cosine | Motif A | Motif B |", "|---|---|---|---|"]
        lines += [f"| {sc:.3f} | {sr:.3f} | `{a}` | `{b}` |" for a, b, sr, sc in pairs]
        (AI / f"motif_pair_similarity_{today}.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("wrote motif_exemplars_index.json, motif_vocabulary_skeleton.json, part files")


if __name__ == "__main__":
    main()
