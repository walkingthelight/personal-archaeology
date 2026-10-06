#!/usr/bin/env python3
"""
tag_motif_yield_report.py

Two questions about the 2026-09-05 production resonance run (Tagging and Resonance Prep —
Spec for Code, Part 4). Read-only; analysis only, no API calls.

(a) What did the tag/motif edge merge add that embeddings alone would not have found?
    Per unit type: units, member cards, confirmed links, links per unit, links per member card,
    zero-link-unit rate; then, for the 31 `tag_motif_cluster` units (412 cards): confirmed links
    whose pair was also confirmed in an embedding-based unit, links whose two cards were never
    co-members of one embedding-based unit, and how many of the 49 cards that graduated out of
    the isolate bucket got at least one confirmed link.
(b) How many confirmed links have current embedding similarity below 0.60 (the floor used by
    the 2026-09-22 and 2026-10-03 candidate files; the original run used 0.50) and below 0.55?
    Histogram in 0.05 bins from 0.40.

Unit type survives for every production request: `resonance_manifest.json` maps each of the 550
custom_ids (unit ids) to unit_type and members, and `resonance_parsed.json` repeats unit_type
per record, so nothing is guessed. The overwritten phaseB_candidates.jsonl is not needed.
Reconciled first against the spec's figures (550 units, 31 tag_motif units / 412 cards,
1,171 confirmed links, 49 graduated isolates); a mismatch stops that part and is reported.

Part (a) uses the Sept 5 card paths exactly as recorded (internally consistent). Part (b) needs
current embeddings, and some cards have moved or been renamed since Sept 5, so each old path is
resolved to the card's current path by, in order: exact path; unique filename; unique kebab slug
(kebab-case files were renamed to their H1 title on 2026-09-08); the resonance_links_registry
(rebuilt on current paths), bridging through a link's identical shared-mechanism text from an
already-resolved partner. Links with an endpoint still unresolved are excluded from (b) and
counted. Scores are current-embedding scores, not those used at the time.

Output: Archive Index/tag_motif_yield_report_<date>.md

Usage:
    python3 tag_motif_yield_report.py

Project: Personal Archaeology — tagging prep (2026-10)
Status: done (re-runnable)
Needs: pip: numpy
"""
import datetime as dt
import json
import os
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # repo root, for `pa`
from pa import paths  # noqa: E402

AI = paths.ARCHIVE_INDEX
MANIFEST = AI / "resonance_manifest.json"
PARSED = AI / "resonance_parsed.json"
PRE_TAG_MOTIF = AI / "phaseB_candidates_pre_tag_motif.jsonl"
REGISTRY = paths.RESONANCE_LINKS_REGISTRY
EMBEDDINGS = paths.EMBEDDINGS

EXPECTED = {"units": 550, "tm_units": 31, "tm_cards": 412, "links": 1171, "graduated": 49}
BIN_START, BIN_STEP = 0.40, 0.05


def norm(s):
    return re.sub(r"\s+", " ", s or "").strip()


def slug(s):
    return re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-")


def pair(a, b):
    return tuple(sorted((a, b)))


def load_links():
    """-> list of dict(unit, type, a, b, mech, conf) for every confirmed link record."""
    parsed = json.loads(PARSED.read_text(encoding="utf-8"))["parsed"]
    out = []
    for unit, rec in parsed.items():
        for l in rec.get("links", []):
            out.append({"unit": unit, "type": rec["unit_type"], "a": l["card_a"], "b": l["card_b"],
                        "mech": l["shared_mechanism"], "conf": l.get("confidence")})
        if rec["unit_type"] == "tier3_micro_cluster" and rec.get("verdict") == "confirm":
            a, b = rec["members"]
            out.append({"unit": unit, "type": rec["unit_type"], "a": a, "b": b,
                        "mech": rec["shared_mechanism"], "conf": rec.get("confidence")})
    return out


def resolve_paths(old_paths, links):
    """old path -> (current path or None, method)."""
    keys = []
    with EMBEDDINGS.open(encoding="utf-8") as f:
        for line in f:
            keys.append(json.loads(line)["key"])
    kset = set(keys)
    by_name = defaultdict(list)
    by_slug = defaultdict(list)
    for k in keys:
        stem = os.path.basename(k)[:-3]
        by_name[os.path.basename(k)].append(k)
        by_slug[slug(stem)].append(k)

    res = {}
    for o in old_paths:
        if o in kset:
            res[o] = (o, "exact path")
            continue
        c = by_name.get(os.path.basename(o), [])
        if len(c) == 1:
            res[o] = (c[0], "unique filename (card moved subfolder)")
            continue
        stem = os.path.basename(o)[:-3]
        if re.fullmatch(r"[a-z0-9]+(-[a-z0-9]+)+", stem):
            c = by_slug.get(slug(stem), [])
            if len(c) == 1:
                res[o] = (c[0], "unique kebab slug (renamed to title 2026-09-08)")
                continue
        res[o] = (None, "unresolved")

    # registry bridge: identical mechanism text identifies the current pair
    mech_pairs = defaultdict(set)
    for line in REGISTRY.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        r = json.loads(line)
        for c in r["connections"]:
            for t in c.get("targets", []):
                mech_pairs[norm(c.get("explanation"))].add(frozenset((r["card_path"], t["target_path"])))
    changed = True
    while changed:
        changed = False
        for l in links:
            (ca, _), (cb, _) = res[l["a"]], res[l["b"]]
            if bool(ca) == bool(cb):
                continue
            known, unknown_old = (ca, l["b"]) if ca else (cb, l["a"])
            cands = {next(iter(p - {known})) for p in mech_pairs.get(norm(l["mech"]), ()) if known in p and len(p) == 2}
            if len(cands) == 1 and next(iter(cands)) in kset:
                res[unknown_old] = (next(iter(cands)), "registry bridge (identical mechanism text)")
                changed = True
    return res


def main():
    today = dt.date.today().isoformat()
    manifest = json.loads(MANIFEST.read_text(encoding="utf-8"))
    links = load_links()
    pre = [json.loads(l) for l in PRE_TAG_MOTIF.read_text(encoding="utf-8").splitlines() if l.strip()]
    pre_isolates = {m for u in pre if u["unit_type"] == "isolate" for m in u["members"]}
    tm_units = {u: v for u, v in manifest.items() if v["unit_type"] == "tag_motif_cluster"}
    tm_cards = {m for v in tm_units.values() for m in v["members"]}
    graduated = tm_cards & pre_isolates
    actual = {"units": len(manifest), "tm_units": len(tm_units), "tm_cards": len(tm_cards),
              "links": len(links), "graduated": len(graduated)}
    print("reconciliation:", actual, "expected:", EXPECTED)
    mismatch = {k: (EXPECTED[k], actual[k]) for k in EXPECTED if EXPECTED[k] != actual[k]}
    if mismatch:
        raise SystemExit(f"STOP: figures differ from the spec (expected, found): {mismatch}. Nothing written.")

    L = [f"# Tag/motif signal yield and similarity of confirmed links ({today})", "",
         "**By:** Claude Code (Tagging and Resonance Prep, Part 4). Read-only analysis of the 2026-09-05 production run; no API calls.", "",
         "## Attribution survived", "",
         "Unit type survives for every request. `resonance_manifest.json` holds unit type, size and members for all 550 custom_ids, "
         "and `resonance_parsed.json` repeats `unit_type` on every record. The overwritten `phaseB_candidates.jsonl` is not needed. "
         "Nothing below is inferred.", "",
         "## Reconciliation", "", "| Figure | Spec | Found |", "|---|---|---|",
         f"| Production units | {EXPECTED['units']} | {actual['units']} |",
         f"| `tag_motif_cluster` units | {EXPECTED['tm_units']} | {actual['tm_units']} |",
         f"| Cards in those units | {EXPECTED['tm_cards']} | {actual['tm_cards']} |",
         f"| Confirmed links (1,162 link records in Shape A units + 9 Shape B confirms) | {EXPECTED['links']:,} | {actual['links']:,} |",
         f"| Cards graduated out of the isolate bucket | {EXPECTED['graduated']} | {actual['graduated']} |", "",
         "All match. Counted as link *records*; the same pair confirmed in two units counts twice here "
         f"({len({pair(l['a'], l['b']) for l in links}):,} distinct unordered pairs among the {len(links):,}).", ""]

    # ---- (a)
    by_unit = Counter(l["unit"] for l in links)
    types = ["main_partition_cluster", "tier2_secondary_cluster", "giant_subcluster_small_medium",
             "giant_residual_theme_batch", "tier3_micro_cluster", "tag_motif_cluster"]
    L += ["## 4(a) Yield by unit type", "",
          "| Unit type | Units | Member cards (sum of unit sizes) | Confirmed links | Links per unit | Links per member card | Zero-link units | Zero-link rate |",
          "|---|---|---|---|---|---|---|---|"]
    for t in types:
        us = [u for u, v in manifest.items() if v["unit_type"] == t]
        cards = sum(manifest[u]["size"] for u in us)
        n = sum(by_unit[u] for u in us)
        zero = sum(1 for u in us if by_unit[u] == 0)
        L.append(f"| `{t}` | {len(us)} | {cards:,} | {n} | {n / len(us):.2f} | {n / cards:.3f} | {zero} | {zero / len(us):.0%} |")
    tot_cards = sum(v["size"] for v in manifest.values())
    L += [f"| **all** | {len(manifest)} | {tot_cards:,} | {len(links)} | {len(links) / len(manifest):.2f} | {len(links) / tot_cards:.3f} | "
          f"{sum(1 for u in manifest if by_unit[u] == 0)} | {sum(1 for u in manifest if by_unit[u] == 0) / len(manifest):.0%} |", "",
          "Note: Shape B (`tier3_micro_cluster`, 21 two-card units) records one verdict per unit, so its links are 0 or 1. "
          "4 units were flagged by the Fix 4 count check (`giant_subcluster_small_medium_007/011/016`, `tag_motif_cluster_0002`); "
          "their parsed links are counted as recorded.", ""]

    embed_units = {u for u, v in manifest.items() if v["unit_type"] != "tag_motif_cluster"}
    embed_pairs_confirmed = {pair(l["a"], l["b"]) for l in links if l["unit"] in embed_units}
    co_member = set()
    for u in embed_units:
        ms = manifest[u]["members"]
        for i in range(len(ms)):
            for j in range(i + 1, len(ms)):
                co_member.add(pair(ms[i], ms[j]))
    tm_links = [l for l in links if l["unit"] in tm_units]
    tm_pairs = {pair(l["a"], l["b"]) for l in tm_links}
    also_confirmed = tm_pairs & embed_pairs_confirmed
    cross_unit = {p for p in tm_pairs if p not in co_member}
    only_tm = tm_pairs - embed_pairs_confirmed
    grad_links = [l for l in tm_links if l["a"] in graduated or l["b"] in graduated]
    grad_with_link = {c for l in tm_links for c in (l["a"], l["b"]) if c in graduated}

    L += ["### Unique contribution of the `tag_motif_cluster` units", "",
          "| Measure | Count |", "|---|---|",
          f"| Confirmed links in `tag_motif_cluster` units | {len(tm_links)} |",
          f"| …distinct pairs | {len(tm_pairs)} |",
          f"| …pairs also confirmed in some embedding-based unit | {len(also_confirmed)} |",
          f"| …pairs **not** confirmed in any embedding-based unit | {len(only_tm)} |",
          f"| …pairs whose two cards were **not** co-members of any one embedding-based unit | {len(cross_unit)} |",
          f"| …pairs both of whose cards were co-members of an embedding-based unit (reviewed there, not confirmed there) | {len(tm_pairs) - len(cross_unit)} |",
          f"| Links involving at least one graduated isolate | {len(grad_links)} |", "",
          f"**Graduated isolates:** {len(graduated)} cards entered a `tag_motif_cluster` unit from the isolate bucket (553 → 504). "
          f"**{len(grad_with_link)} of {len(graduated)}** ({len(grad_with_link) / len(graduated):.0%}) got at least one confirmed link; "
          f"{len(graduated) - len(grad_with_link)} did not.", "",
          "Reading note: the tag/motif edge step dropped candidate edges whose two cards already shared an embedding-based unit, so a high "
          "'not co-members' share is expected by construction. The number that measures new reach is the pairs not co-members of any embedding unit.", ""]
    L += ["### The 31 `tag_motif_cluster` units", "", "| Unit | Size | Confirmed links | Cards that were isolates |", "|---|---|---|---|"]
    for u, v in sorted(tm_units.items()):
        L.append(f"| `{u}` | {v['size']} | {by_unit[u]} | {sum(1 for m in v['members'] if m in graduated)} |")
    L.append("")

    # ---- (b)
    old_paths = {c for l in links for c in (l["a"], l["b"])}
    res = resolve_paths(old_paths, links)
    methods = Counter(m for _, m in res.values())
    emb = {}
    need = {p for p, _ in res.values() if p}
    with EMBEDDINGS.open(encoding="utf-8") as f:
        for line in f:
            r = json.loads(line)
            if r["key"] in need:
                v = np.array(r["embedding"], dtype=np.float32)
                emb[r["key"]] = v / np.linalg.norm(v)
    sims, dropped = [], []
    for l in links:
        ca, cb = res[l["a"]][0], res[l["b"]][0]
        if ca and cb:
            sims.append((l, float(emb[ca] @ emb[cb])))
        else:
            dropped.append(l)
    n = len(sims)
    vals = np.array([s for _, s in sims])

    def hist(vs):
        edges = np.arange(BIN_START, 1.0001, BIN_STEP)
        rows = [("< 0.40", int((vs < BIN_START).sum()))]
        for lo in edges[:-1]:
            rows.append((f"{lo:.2f}-{lo + BIN_STEP:.2f}", int(((vs >= lo - 1e-9) & (vs < lo + BIN_STEP - 1e-9)).sum())))
        return rows

    tm_vals = np.array([s for l, s in sims if l["unit"] in tm_units])
    emb_vals = np.array([s for l, s in sims if l["unit"] not in tm_units])
    L += ["## 4(b) Current-embedding similarity of confirmed links", "",
          f"Links scored: **{n:,} of {len(links):,}**. {len(dropped)} links excluded because an endpoint could not be resolved to a current card.", "",
          "Path resolution (distinct Sept 5 card paths):", ""]
    L += [f"- {m}: {c}" for m, c in methods.most_common()]
    L += ["", "Caveat: card text may have been edited since the original embeddings, so these are current-embedding scores, not the scores used at the time.", "",
          "| Similarity bin | All links | Embedding-based units | `tag_motif_cluster` units |", "|---|---|---|---|"]
    ha, hb, hc = hist(vals), hist(emb_vals), hist(tm_vals)
    for (b, x), (_, y), (_, z) in zip(ha, hb, hc):
        L.append(f"| {b} | {x} | {y} | {z} |")
    L.append(f"| **total** | {n} | {len(emb_vals)} | {len(tm_vals)} |")
    L += ["", "| Threshold | All links | Share | Embedding-based units | `tag_motif_cluster` units |", "|---|---|---|---|---|"]
    for th in (0.60, 0.55):
        a_, e_, t_ = int((vals < th).sum()), int((emb_vals < th).sum()), int((tm_vals < th).sum())
        L.append(f"| below {th:.2f} | {a_} | {a_ / n:.1%} | {e_} ({e_ / len(emb_vals):.1%}) | {t_} ({t_ / len(tm_vals):.1%}) |")
    L += ["", f"Median {np.median(vals):.3f}; minimum {vals.min():.3f}; embedding-based median {np.median(emb_vals):.3f}; "
          f"`tag_motif_cluster` median {np.median(tm_vals):.3f}."]
    if dropped:
        L += ["", "Excluded links:", ""]
        L += [f"- `{l['unit']}`: {l['a']} / {l['b']}" for l in dropped[:30]]

    out = AI / f"tag_motif_yield_report_{today}.md"
    out.write_text("\n".join(L) + "\n", encoding="utf-8")
    print("wrote", out)


if __name__ == "__main__":
    main()
