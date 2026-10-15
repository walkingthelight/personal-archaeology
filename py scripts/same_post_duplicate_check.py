#!/usr/bin/env python3
"""Same-post duplicate check (Addendum 8, Part A). REPORT ONLY: no API call, no card or index is changed.

Finds pairs of live cards that draw on the same post (or a Writings file the dedup passes tied to the other card)
even when the `source-uid` scan could not see it: a card whose description header names a LiveJournal post that its
`## Source Files` lines do not (the `text-only` case, e.g. *Covering* and *On Cover Songs as Creative Acts*).

  A1  canonical source keys per card, from Source Files lines and from the first 400 characters of the Detailed Description
  A2  pairs sharing any key (or a linked Writings match), minus the pairs already handled (the nine merges, the Fiction/Essays
      same-source pairs flagged 2026-10-05 and 2026-10-12, the heuristic pairs); Group A = touches one of the 75, Group B = the rest
  A4  candidate pairs at similarity >= 0.80 that A2 did not find
  A5  occurrences of the nine removed cards' titles in the full text of every live card, by section
  A6  requests in the current v3 set whose two cards already have a resonance link in resonance_links_registry.jsonl

The report finds key matches and high similarity; it does not decide duplicates. Desktop reads the pairs.

Outputs (Archive Index/): same_post_duplicates_2026-10.md (summary), same_post_duplicates_2026-10_groupA_NN.md,
..._groupB_NN.md, ..._A4.md, ..._A5.md, ..._A6.md (each at most ~250 KB), same_post_duplicates_2026-10.json and its parts
(JSON twin). Refuses to overwrite unless --force.

Usage:
    python3 same_post_duplicate_check.py [--force]

Project: Personal Archaeology — resonance batch runs
Status: active (report only)
Needs: numpy
"""
import argparse
import collections
import json
import re
import sys
import unicodedata
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # repo root, for `pa`
from pa import cardtext, paths  # noqa: E402

AI = paths.ARCHIVE_INDEX
OUT_STEM = "same_post_duplicates_2026-10"
CHUNK_BYTES = 230_000
HEADER_CHARS = 400
A4_SIM = 0.80

# ---------------------------------------------------------------- A1: keys

LJ_POST_LINE = re.compile(r"^LiveJournal post `(\d+)`")
LJ_COMMENT_LINE = re.compile(r"^LiveJournal comment `(\d+)` on post `(\d+)`")
LJ_RESOLVED_ID = re.compile(r"\(`(\d{4,8})`\)")
DAYONE_LINE = re.compile(r"^Day One `([0-9A-Fa-f]{32})`")
DATE_ISO = re.compile(r"(\d{4}-\d{2}-\d{2})")
OHLIFE_LINE = re.compile(r"^OhLife (\d{4}-\d{2}-\d{2})")
FILE_LINE = re.compile(r"^`([^`]+)`")

HDR_LJ = re.compile(r"LiveJournal[^`\n]{0,80}`(\d{4,8})`", re.I)
HDR_DAYONE = re.compile(r"Day One[^`\n]{0,80}`([0-9A-Fa-f]{32})`", re.I)
HDR_OHLIFE = re.compile(r"OhLife[^\n]{0,60}?(\d{4}-\d{2}-\d{2})", re.I)


def norm_file(name):
    return unicodedata.normalize("NFC", name).strip().lower().replace("\\", "/")


def line_keys(line):
    """Canonical keys one `## Source Files` line contributes. -> set of strings."""
    body = line.lstrip("- ").strip()
    first = body.split("|")[0].strip()
    keys = set()
    m = LJ_POST_LINE.match(first)
    if m:
        keys.add(f"lj:{m.group(1)}")
    m = LJ_COMMENT_LINE.match(first)
    if m:
        keys.update({f"lj:{m.group(2)}", f"ljc:{m.group(2)}:{m.group(1)}"})
    if first.startswith("LiveJournal") and not m:
        r = LJ_RESOLVED_ID.search(body)
        if r:
            keys.add(f"lj:{r.group(1)}")
    m = DAYONE_LINE.match(first)
    if m:
        keys.add(f"do:{m.group(1).upper()}")
    m = OHLIFE_LINE.match(first)
    if m:
        keys.add(f"oh:{m.group(1)}")
    if "| writings |" in body or "| misc |" in body or "| vlog |" in body:
        f = FILE_LINE.match(first)
        if f:
            for part in f.group(1).split(";"):
                keys.add(f"file:{norm_file(part)}")
    u = cardtext.SOURCE_UID_RE.search(body)
    if u:
        keys.add(f"su:{u.group(1).lower()}")
    return keys


def header_keys(text):
    """Keys named in the first HEADER_CHARS characters of the Detailed Description (or Description)."""
    head = (cardtext.detailed_description(text) or "")[:HEADER_CHARS]
    keys = set()
    keys.update(f"lj:{m}" for m in HDR_LJ.findall(head))
    keys.update(f"do:{m.upper()}" for m in HDR_DAYONE.findall(head))
    keys.update(f"oh:{m}" for m in HDR_OHLIFE.findall(head))
    return keys


def card_keys(text):
    """-> (keys from Source Files, keys from the description header, text-only keys = header keys not in Source Files).
    The `su:` and `ljc:` keys are kept in the first set but do not count as post keys for the text-only test."""
    src = set()
    for line in cardtext.source_lines(text):
        src |= line_keys(line)
    hdr = header_keys(text)
    return src, hdr, hdr - src


def is_match_key(k):
    """`ljc:` (comment) keys are recorded but the pair rule matches on the post key they come with."""
    return not k.startswith("ljc:")


# ---------------------------------------------------------------- Writings links

def writings_links(dedup_rows, overlap_rows):
    """-> {normalized writings path: {card path: basis}} from the Step 1 dedup flags (likely_duplicate) and the
    Step 1b STRONG matches."""
    out = collections.defaultdict(dict)
    for r in overlap_rows:
        for m in r.get("matches", []):
            if m.get("verdict") == "STRONG":
                out[norm_file(r["relative_path"])][m["archive_key"]] = f"step1b STRONG (emb {m.get('embedding_similarity')})"
    for r in dedup_rows:
        if r.get("likely_duplicate") and r.get("top_matches"):
            top = r["top_matches"][0]
            out[norm_file(r["relative_path"])].setdefault(top["archive_key"], f"step1 likely_duplicate (emb {top['similarity']})")
    return out


def find_pairs(cards, writ):
    """cards: {path: {"src": set, "hdr": set, "text_only": set}}. -> {frozenset({a, b}): {"keys": set, "text_only": {path: set},
    "linked": [str]}} for every pair sharing a post key (or a Writings match). Pure function."""
    by_key = collections.defaultdict(set)
    for p, c in cards.items():
        for k in (c["src"] | c["hdr"]):
            if is_match_key(k) and not k.startswith("su:"):
                by_key[k].add(p)
        for k in c["src"]:
            if k.startswith("su:"):
                by_key[k].add(p)
    pairs = {}

    def add(a, b, key, linked=None):
        if a == b:
            return
        e = pairs.setdefault(frozenset((a, b)), {"keys": set(), "text_only": {}, "linked": []})
        if key:
            e["keys"].add(key)
        if linked:
            e["linked"].append(linked)

    for k, ps in by_key.items():
        ps = sorted(ps)
        # very common keys (a date, a shared file name) would explode; a post id or uid shared by 20+ cards is reported anyway
        for i in range(len(ps)):
            for j in range(i + 1, len(ps)):
                add(ps[i], ps[j], k)
    # Writings file cited by X whose STRONG match is the card Y (cross-provenance)
    path_set = set(cards)
    for x, c in cards.items():
        for k in c["src"]:
            if k.startswith("file:"):
                for y, basis in writ.get(k[5:], {}).items():
                    if y in path_set and y != x:
                        add(x, y, None, f"{k[5:]} -> {basis}")
    for fs, e in pairs.items():
        for p in fs:
            to = {k for k in e["keys"] if k in cards[p]["text_only"]}
            if to:
                e["text_only"][p] = to
    return pairs


# ---------------------------------------------------------------- A5: stale titles by section

SECTION_SPLIT = re.compile(r"^## (.+?)[ \t]*$", re.M)
OQ_ITEM = re.compile(r"^(\d+)\.\s", re.M)


def title_occurrences(text, title, ctx=100):
    """-> [(section label, 200-char context)] for each case-insensitive occurrence of `title` in the card text."""
    out = []
    low_title = title.lower()
    marks = [(m.start(), m.group(1)) for m in SECTION_SPLIT.finditer(text)]
    h1 = re.search(r"^# (.+)$", text, re.M)
    pos = 0
    low = text.lower()
    while True:
        i = low.find(low_title, pos)
        if i < 0:
            break
        pos = i + len(low_title)
        sect = "header/title"
        for start, name in marks:
            if start <= i:
                sect = name
        if h1 and h1.start() <= i < h1.end():
            sect = "H1 title"
        if sect.lower().startswith("open questions"):
            sec_start = max(s for s, n in marks if s <= i)
            items = [(sec_start + m.start(), int(m.group(1))) for m in OQ_ITEM.finditer(text[sec_start:])]
            n = [num for st, num in items if st <= i]
            sect = f"Open Questions {'1-5' if n and n[-1] <= 5 else '6+'}" + (f" (item {n[-1]})" if n else "")
        a, b = max(0, i - ctx), min(len(text), i + len(title) + ctx)
        out.append((sect, text[a:b].replace("\n", " ")))
    return out


def already_linked(manifest, linked_uid_pairs, survivor_of):
    """Requests whose two cards (older cards mapped to their merge survivors) already hold a resonance link. Pure function."""
    out = []
    for cid, m in manifest.items():
        us = [survivor_of.get(u, u) for u in m["card_uids"]]
        if frozenset(us) in linked_uid_pairs:
            out.append({"custom_id": cid, "band": m["similarity_band"], "members": m["members"], "similarity": m["similarity"]})
    return out


# ---------------------------------------------------------------- rendering

def write_chunked(stem, blocks, header):
    """Write `blocks` (list of str) into stem_NN.md files of at most CHUNK_BYTES each. -> [file names]."""
    files, cur, size, n = [], [header], len(header.encode()), 1
    for b in blocks + [None]:
        bsz = len(b.encode()) if b else 0
        if b is None or (size + bsz > CHUNK_BYTES and len(cur) > 1):
            name = f"{stem}_{n:02d}.md"
            (AI / name).write_text("".join(cur), encoding="utf-8")
            files.append(name)
            cur, size, n = [header], len(header.encode()), n + 1
        if b:
            cur.append(b)
            size += bsz
    return files


def pair_block(i, r):
    a, b = r["a"], r["b"]
    to = "; ".join(f"{p.rsplit('/', 1)[-1][:50]}: {','.join(sorted(k))}" for p, k in r["text_only"].items()) or "none"
    req = f"yes, band {r['request_band']}" if r["in_request_set"] else "no"
    return (f"### {i}. {a['title']}  /  {b['title']}\n\n"
            f"- **Cards:** `{a['path']}` ({a['category']}, created {a['created']}, `{a['card_uid']}`) / "
            f"`{b['path']}` ({b['category']}, created {b['created']}, `{b['card_uid']}`)\n"
            f"- **Similarity:** {r['similarity']}  |  **In v3 request set:** {req}\n"
            f"- **Matched key(s):** {', '.join(sorted(r['keys'])) or '(Writings link only)'}  |  **text-only (key absent from that card's Source Files):** {to}\n"
            + (f"- **Linked Writings match:** {' | '.join(r['linked'])}\n" if r["linked"] else "")
            + f"- **Summary A:** {a['summary']}\n- **Summary B:** {b['summary']}\n\n")


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--force", action="store_true")
    args = ap.parse_args()
    import numpy as np

    existing = [p.name for p in AI.glob(f"{OUT_STEM}*")]
    if existing and not args.force:
        print("refusing to overwrite:", *existing[:5], "(use --force)")
        return 1

    uid_rows = [json.loads(l) for l in paths.CARD_UID_INDEX.open(encoding="utf-8") if l.strip()]
    uid_of = {r["path"]: r["uid"] for r in uid_rows}
    path_of = {r["uid"]: r["path"] for r in uid_rows}
    title_of = {r["path"]: r.get("title") for r in uid_rows}
    print(f"live cards in card_uid_index: {len(uid_rows)}")

    texts, cards, meta = {}, {}, {}
    for p in uid_of:
        t = (paths.CATALOG / p).read_text(encoding="utf-8", errors="replace")
        texts[p] = t
        src, hdr, tonly = card_keys(t)
        cards[p] = {"src": src, "hdr": hdr, "text_only": tonly}
        pc = cardtext.parse_card(t)
        meta[p] = {"path": p, "title": title_of[p] or pc.get("title"), "category": cardtext.header_field(t, "Category"),
                   "created": cardtext.header_field(t, "Card Created Date"), "card_uid": uid_of[p],
                   "summary": (pc.get("summary") or "")[:300].replace("\n", " ")}
    n_text_only = sum(1 for c in cards.values() if c["text_only"])
    print(f"cards with at least one text-only key: {n_text_only}")

    dedup = [json.loads(l) for l in (AI / "writings_step1_dedup_flags.jsonl").open(encoding="utf-8") if l.strip()]
    overlap = [json.loads(l) for l in (AI / "writings_step1b_overlap_flags.jsonl").open(encoding="utf-8") if l.strip()]
    writ = writings_links(dedup, overlap)
    pairs = find_pairs(cards, writ)
    print(f"pairs sharing any key or a Writings link (before exclusions): {len(pairs)}")

    # already handled
    plan = json.loads((AI / "same_source_merge_plan_2026-10.json").read_text(encoding="utf-8"))
    handled_uid = set()
    for pr in plan["pairs"]:
        handled_uid.add(frozenset(c["card_uid"] for c in pr["cards"]))
    handled_path = set()
    flagged_files = ["resonance_new75_same_source_pairs_2026-10-05.jsonl", "resonance_new75_same_source_pairs_2026-10-12.jsonl"]
    n_flagged = collections.Counter()
    for f in flagged_files:
        for l in (AI / f).open(encoding="utf-8"):
            if l.strip():
                r = json.loads(l)
                handled_path.add(frozenset((r["card_a"], r["card_b"])))
                n_flagged[f] += 1

    def handled(fs):
        return frozenset(uid_of[p] for p in fs) in handled_uid or fs in handled_path

    kept = {fs: e for fs, e in pairs.items() if not handled(fs)}
    n_handled = len(pairs) - len(kept)
    print(f"excluded as already handled: {n_handled}; remaining {len(kept)}")

    # the 75, the current requests, the candidate pairs
    manifest = json.loads((AI / "resonance_new75_manifest_v3_full.json").read_text(encoding="utf-8"))
    new75 = {c for m in manifest.values() for c in m["new_cards"]}
    req_by_uids = {frozenset(m["card_uids"]): m["similarity_band"] for m in manifest.values()}
    cand_rows = [json.loads(l) for l in (AI / "phaseB_candidate_pairs_new75_floor050_2026-10-12.jsonl").open(encoding="utf-8") if l.strip()]
    cand_path_pairs = {frozenset((r["card_a"], r["card_b"])): r for r in cand_rows}
    print(f"the 75 (from the v3 manifest): {len(new75)}; candidate pairs: {len(cand_rows)}; requests: {len(manifest)}")

    # embeddings for the pairs we will report
    emb_keys = {}
    need = set()
    for fs in kept:
        need |= fs
    for fs in cand_path_pairs:
        need |= fs
    emb = {}
    with (AI / "phaseB_embeddings.jsonl").open(encoding="utf-8") as fh:
        for l in fh:
            if not l.strip():
                continue
            r = json.loads(l)
            if r["key"] in need:
                emb[r["key"]] = np.asarray(r["embedding"], dtype=np.float32)

    def sim(a, b):
        if a in emb and b in emb:
            ea, eb = emb[a], emb[b]
            return round(float(ea @ eb / (np.linalg.norm(ea) * np.linalg.norm(eb))), 4)
        return None

    rows = []
    for fs, e in kept.items():
        a, b = sorted(fs)
        ua, ub = uid_of[a], uid_of[b]
        band = req_by_uids.get(frozenset((ua, ub)))
        rows.append({"a": meta[a], "b": meta[b], "similarity": sim(a, b), "keys": sorted(e["keys"]),
                     "text_only": {p: sorted(k) for p, k in e["text_only"].items()}, "linked": e["linked"],
                     "in_request_set": band is not None, "request_band": band,
                     "group": "A" if (a in new75 or b in new75) else "B"})
    cat_rank = {("Essays", "Essays"): 0, ("Essays", "Fiction"): 1, ("Fiction", "Essays"): 1, ("Fiction", "Fiction"): 2}
    rows.sort(key=lambda r: (cat_rank.get((r["a"]["category"], r["b"]["category"]), 3), -(r["similarity"] or -1)))

    out_files = []
    group_counts = {}
    for g in ("A", "B"):
        gr = [r for r in rows if r["group"] == g]
        group_counts[g] = len(gr)
        blocks = [pair_block(i + 1, r) for i, r in enumerate(gr)]
        hdr = (f"# Same-post duplicate check, Group {g} ({'at least one card among the 75' if g == 'A' else 'information: neither card among the 75'})\n\n"
               f"{len(gr)} pairs. Sorted Essays/Essays first, then Fiction/Essays, then Fiction/Fiction; similarity descending within each. "
               "Report only: this finds shared keys, it does not decide duplicates.\n\n")
        out_files += write_chunked(f"{OUT_STEM}_group{g}", blocks, hdr)

    text_only_pairs = [r for r in rows if r["text_only"]]
    linked_pairs = [r for r in rows if r["linked"]]

    # A4
    a2_path_pairs = {frozenset((r["a"]["path"], r["b"]["path"])) for r in rows} | set(handled_path) | {
        frozenset(c["path"] for c in pr["cards"]) for pr in plan["pairs"]}
    a4 = []
    for fs, r in cand_path_pairs.items():
        if r["similarity"] >= A4_SIM and fs not in a2_path_pairs:
            a, b = sorted(fs)
            a4.append({"a": meta[a], "b": meta[b], "similarity": r["similarity"], "mutual_nn": r.get("mutual_nn"),
                       "keys_a": sorted(k for k in cards[a]["src"] | cards[a]["hdr"] if is_match_key(k) and not k.startswith("su:"))[:6],
                       "keys_b": sorted(k for k in cards[b]["src"] | cards[b]["hdr"] if is_match_key(k) and not k.startswith("su:"))[:6],
                       "request_band": req_by_uids.get(frozenset((uid_of[a], uid_of[b])))})
    a4.sort(key=lambda r: -r["similarity"])
    a4_blocks = [(f"### {i + 1}. {r['a']['title']}  /  {r['b']['title']}\n\n- `{r['a']['path']}` / `{r['b']['path']}`\n"
                  f"- Similarity {r['similarity']}, mutual-NN {r['mutual_nn']}, request band {r['request_band']}\n"
                  f"- Keys on A: {', '.join(r['keys_a']) or 'none'}; keys on B: {', '.join(r['keys_b']) or 'none'}\n"
                  f"- Summary A: {r['a']['summary']}\n- Summary B: {r['b']['summary']}\n\n") for i, r in enumerate(a4)]
    out_files += write_chunked(f"{OUT_STEM}_A4", a4_blocks,
                               f"# A4: candidate pairs at similarity >= {A4_SIM} with no shared key\n\n{len(a4)} pairs among the "
                               f"{len(cand_rows)} candidate pairs, excluding pairs already handled or found by A2.\n\n")

    # A5
    removed = [pr["older"] for pr in plan["pairs"]]
    removed_titles = [(o["title"], o["path"].rsplit("/", 1)[-1][:-3]) for o in removed]
    removed_paths = {o["title"]: o["path"] for o in removed}
    a5 = []
    occ_counter = collections.Counter()
    for title, stem in removed_titles:
        # cards cite a card by its title with or without the parenthetical subtitle: search the full title, then the base title
        base = title.split(" (")[0].strip()
        forms = [(title, "full title")] + ([(base, "base title")] if base != title and len(base) >= 10 and " " in base else [])
        for p, t in texts.items():
            if p == removed_paths.get(title):
                continue
            seen = set()
            for form, label in forms:
                for sect, ctxt in title_occurrences(t, form):
                    if (sect, ctxt[:60]) in seen:
                        continue
                    seen.add((sect, ctxt[:60]))
                    a5.append({"removed": title, "matched_as": label, "card": p, "section": sect, "context": ctxt})
                    occ_counter[sect.split(" (")[0]] += 1
    a5_blocks = [f"- **{r['removed']}** ({r['matched_as']}) in `{r['card']}`, {r['section']}: \"…{r['context']}…\"\n" for r in a5]
    out_files += write_chunked(f"{OUT_STEM}_A5", a5_blocks,
                               f"# A5: titles of the nine removed cards found in live cards\n\n{len(a5)} occurrences (searched the full text of all {len(texts)} live cards "
                               f"for each title, case-insensitive). By section: {dict(occ_counter)}.\n\n")

    # A6
    linked_uid_pairs = set()
    survivor_of = {}
    for pr in plan["pairs"]:
        survivor_of[pr["older"]["card_uid"]] = pr["survivor"]["card_uid"]
    for l in (AI / "resonance_links_registry.jsonl").open(encoding="utf-8"):
        if not l.strip():
            continue
        r = json.loads(l)
        src_uid = r.get("card_uid") or uid_of.get(r["card_path"])
        for c in r["connections"]:
            for t in c.get("targets", []):
                tu = t.get("target_uid") or uid_of.get(t.get("target_path"))
                if src_uid and tu:
                    linked_uid_pairs.add(frozenset((survivor_of.get(src_uid, src_uid), survivor_of.get(tu, tu))))
    already = already_linked(manifest, linked_uid_pairs, survivor_of)
    by_band = collections.Counter(a["band"] for a in already)
    builder_src = (Path(__file__).parent / "resonance_shapeb_v3_build.py").read_text(encoding="utf-8")
    excludes = "links_registry" in builder_src or "already linked" in builder_src.lower()
    a6_blocks = [f"- `{a['custom_id']}` ({a['band']}, {a['similarity']}): `{a['members'][0]}` / `{a['members'][1]}`\n" for a in already]
    out_files += write_chunked(f"{OUT_STEM}_A6", a6_blocks,
                               f"# A6: requests whose two cards already have a resonance link\n\n{len(already)} of {len(manifest)} requests "
                               f"({dict(by_band)}). Links in `resonance_links_registry.jsonl`, either direction, with the nine older cards mapped to their "
                               f"survivors. Does the request builder exclude them? **{'yes' if excludes else 'no'}** (checked `resonance_shapeb_v3_build.py` for a registry filter).\n\n")

    # JSON twin (chunked)
    twin = {"pairs": rows, "a4": a4, "a5": a5, "a6_already_linked": already}
    twin_files = []
    for i in range(0, max(len(rows), 1), 100):
        name = f"{OUT_STEM}_pairs_part_{i // 100 + 1:02d}.json"
        (AI / name).write_text(json.dumps(rows[i:i + 100], indent=1, ensure_ascii=False), encoding="utf-8")
        twin_files.append(name)
    (AI / f"{OUT_STEM}.json").write_text(json.dumps(
        {"a4": a4, "a5": a5, "a6_already_linked": already,
         "counts": {"pairs": len(rows), "group": group_counts, "text_only_pairs": len(text_only_pairs),
                    "writings_linked_pairs": len(linked_pairs), "a4": len(a4), "a5": len(a5), "a6": len(already)},
         "pair_files": twin_files}, indent=1, ensure_ascii=False), encoding="utf-8")

    # summary
    sample = next((r for r in rows if {r["a"]["title"], r["b"]["title"]} >= {"Covering (On Why Cover Songs Are a Creative Act)",
                                                                          "On Cover Songs as Creative Acts, Not Creative Bankruptcy"}), None)
    ess_ess_a = sum(1 for r in rows if r["group"] == "A" and r["a"]["category"] == r["b"]["category"] == "Essays")
    L = ["# Same-post duplicate check (Addendum 8, Part A), 2026-10-12", "",
         "Report only. No card, index or request file was changed. The report finds shared keys and high similarity; it does not decide duplicates. "
         "Desktop reads the pairs.", "",
         "## Counts", "",
         f"- Live cards read: {len(texts)}; cards with at least one `text-only` key (header names a post that Source Files does not): {n_text_only}",
         f"- Pairs sharing a key or a Writings link, before exclusions: {len(pairs)}; excluded as already handled "
         f"(nine merges, {sum(n_flagged.values())} rows in the two same-source flag files, which include the heuristic pairs): {n_handled}",
         f"- **Reported pairs: {len(rows)}**. Group A (touches one of the {len(new75)}): **{group_counts['A']}** ({ess_ess_a} Essays/Essays). Group B: **{group_counts['B']}**",
         f"- Pairs with a `text-only` key (the *Covering* case): **{len(text_only_pairs)}**; pairs tied only by a linked Writings match: {sum(1 for r in linked_pairs if not r['keys'])}",
         f"- A4 (candidate pairs >= {A4_SIM} with no shared key): **{len(a4)}** of {len(cand_rows)} candidate pairs",
         f"- A5 (stale titles of the nine removed cards in live cards): **{len(a5)}** occurrences, by section {dict(occ_counter)}",
         f"- A6 (requests already linked in the registry): **{len(already)}** of {len(manifest)} {dict(by_band)}; the builder "
         f"{'excludes' if excludes else 'does not exclude'} them", "",
         "## Sample pair", "",
         (f"*Covering* / *On Cover Songs as Creative Acts, Not Creative Bankruptcy* is found: keys {sample['keys']}, text-only {sample['text_only']}, "
          f"similarity {sample['similarity']}, in request set: {sample['in_request_set']} ({sample['request_band']})." if sample else
          "*Covering* / *On Cover Songs…* was NOT found by A2 (check A4)."), "",
         "## Files", ""] + [f"- `{f}` ({(AI / f).stat().st_size:,} bytes)" for f in sorted(set(out_files) | set(twin_files) | {f"{OUT_STEM}.json"})]
    (AI / f"{OUT_STEM}.md").write_text("\n".join(L) + "\n", encoding="utf-8")
    print("\n".join(L))
    return 0


if __name__ == "__main__":
    sys.exit(main())
