#!/usr/bin/env python3
"""
resonance_spotcheck_score.py

Scores Desktop's verdicts on the blinded resonance spot-check (Tagging and Resonance Prep —
Spec for Code, Part 5, Step 4). Reports numbers only; it issues no verdict on the
`cards_considered` rule.

Inputs: Archive Index/spotcheck_key.json (written by resonance_spotcheck_build_sample.py) and
Archive Index/spotcheck_verdicts.jsonl, one object per line:
{"id": "sc_001", "verdict": "genuine" | "not-genuine" | "borderline", "note": "..."}.
Stops if an id is missing, duplicated or unknown, or a verdict is not one of the three.

Per group (flagged / unflagged): counts; precision = genuine / (genuine + not-genuine) with
borderline set aside; borderline folded in both directions (as genuine; as not-genuine); each
with a Wilson 95% interval; a breakdown by confidence, by unit-size bucket, and for the flagged
group by mismatch direction; and the difference in precision between groups with a
Newcombe 95% interval. With 60 per group only a large gap (roughly 20 points) is detectable.

Output: Archive Index/spotcheck_score_report_<date>.md

Usage:
    python3 resonance_spotcheck_score.py

Project: Personal Archaeology — tagging prep (2026-10)
Status: paused (Part 5 dropped by Carlos 2026-10-04; revisit the cards_considered rule when a Shape A run is next planned)
Needs: stdlib only
"""
import datetime as dt
import json
import math
import sys
from collections import Counter, defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # repo root, for `pa`
from pa import paths  # noqa: E402

AI = paths.ARCHIVE_INDEX
VERDICTS = ("genuine", "not-genuine", "borderline")
Z = 1.959964


def wilson(k, n, z=Z):
    """(low, high) Wilson score interval for k successes in n trials; (None, None) if n == 0."""
    if n == 0:
        return None, None
    p = k / n
    d = 1 + z * z / n
    centre = (p + z * z / (2 * n)) / d
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return max(0.0, centre - half), min(1.0, centre + half)


def newcombe_diff(k1, n1, k2, n2):
    """Newcombe hybrid-score 95% interval for p1 - p2."""
    if n1 == 0 or n2 == 0:
        return None
    p1, p2 = k1 / n1, k2 / n2
    l1, u1 = wilson(k1, n1)
    l2, u2 = wilson(k2, n2)
    d = p1 - p2
    return d, d - math.sqrt((p1 - l1) ** 2 + (u2 - p2) ** 2), d + math.sqrt((u1 - p1) ** 2 + (p2 - l2) ** 2)


def fmt(k, n):
    if n == 0:
        return "n/a (0)"
    lo, hi = wilson(k, n)
    return f"{k / n:.0%} ({k}/{n}; 95% CI {lo:.0%}-{hi:.0%})"


def counts(rows):
    c = Counter(r["verdict"] for r in rows)
    return c["genuine"], c["not-genuine"], c["borderline"]


def row_for(label, rows):
    g, ng, b = counts(rows)
    return (f"| {label} | {len(rows)} | {g} | {ng} | {b} | {fmt(g, g + ng)} | {fmt(g + b, len(rows))} | {fmt(g, len(rows))} |")


HEAD = ("| {} | n | genuine | not-genuine | borderline | precision (borderline set aside) | borderline as genuine | borderline as not-genuine |\n"
        "|---|---|---|---|---|---|---|---|")


def main():
    key_doc = json.loads((AI / "spotcheck_key.json").read_text(encoding="utf-8"))
    key = key_doc["key"]
    verdicts = {}
    for line in (AI / "spotcheck_verdicts.jsonl").read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        r = json.loads(line)
        if r["id"] in verdicts:
            raise SystemExit(f"STOP: duplicate verdict for {r['id']}")
        if r["id"] not in key:
            raise SystemExit(f"STOP: verdict for unknown id {r['id']}")
        if r["verdict"] not in VERDICTS:
            raise SystemExit(f"STOP: {r['id']} verdict {r['verdict']!r} not one of {VERDICTS}")
        verdicts[r["id"]] = r
    missing = sorted(set(key) - set(verdicts))
    if missing:
        raise SystemExit(f"STOP: {len(missing)} ids have no verdict, e.g. {missing[:5]}")

    rows = [{**key[i], "id": i, "verdict": verdicts[i]["verdict"]} for i in key]
    by_group = defaultdict(list)
    for r in rows:
        by_group[r["group"]].append(r)
    today = dt.date.today().isoformat()
    L = [f"# Resonance spot-check scores ({today})", "",
         f"Seed {key_doc['meta']['seed']}; {len(rows)} links. Numbers only: no verdict on the `cards_considered` rule.", "",
         HEAD.format("Group")]
    for g in ("flagged", "unflagged"):
        L.append(row_for(g, by_group[g]))
    gf, ngf, _ = counts(by_group["flagged"])
    gu, ngu, _ = counts(by_group["unflagged"])
    d = newcombe_diff(gf, gf + ngf, gu, gu + ngu)
    L += ["", "Difference in precision (flagged minus unflagged, borderline set aside): "
          + (f"{d[0] * 100:+.0f} points (95% interval {d[1] * 100:+.0f} to {d[2] * 100:+.0f})" if d else "n/a"), ""]
    for title, field in (("confidence", "confidence"), ("unit-size bucket", "size_bucket")):
        L += [f"## By {title}", "", HEAD.format(f"Group / {title}")]
        for g in ("flagged", "unflagged"):
            for v in sorted({r[field] for r in by_group[g]}):
                L.append(row_for(f"{g} / {v}", [r for r in by_group[g] if r[field] == v]))
        L.append("")
    L += ["## Flagged group by mismatch direction", "", HEAD.format("Direction")]
    for v in sorted({r["mismatch_direction"] for r in by_group["flagged"]}):
        L.append(row_for(v, [r for r in by_group["flagged"] if r["mismatch_direction"] == v]))
    L += ["", "## Not-genuine and borderline notes", ""]
    for r in rows:
        if r["verdict"] != "genuine":
            L.append(f"- `{r['id']}` ({r['group']}, {r['verdict']}): {verdicts[r['id']].get('note', '')}")
    out = AI / f"spotcheck_score_report_{today}.md"
    out.write_text("\n".join(L) + "\n", encoding="utf-8")
    print("wrote", out)


if __name__ == "__main__":
    main()
