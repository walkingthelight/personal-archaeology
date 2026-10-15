#!/usr/bin/env python3
"""Report and spot-check files for the full resonance run (Addendum 12, Part B4 and Part C). REPORT ONLY: no API call (raw results are read from files),
no card or index is changed, NOTHING IS WRITTEN BACK.

Inputs (Archive Index/): resonance_new75_full_manifest_v41.json, the new batch's raw results (resonance_new75_full_raw_results_v41_sonnet55_high_2026-10.jsonl)
and the R4 raw results for the reused pilot requests, Desktop's pilot labels (+ the four extra labels of Addendum 11).

Parser: the production last-verdict parser (Addendum 11). A confirm is WRITE-BACK ELIGIBLE only if it is verified, not multi-verdict, and not already linked.

Outputs: resonance_new75_full_results_v41_sonnet55_high_2026-10.json (every request: outcome, parsed fields, flags),
resonance_new75_full_report_2026-10.md, resonance_new75_full_spotcheck_sample_2026-10_partNN.md (each at most 250 KB).

Usage:
    python3 resonance_new75_full_report.py [--force]

Project: Personal Archaeology — resonance batch runs
Status: active (report only)
Needs: stdlib only (imports pa.passes; ANTHROPIC_API_KEY is not used, no API call)
"""
import argparse
import collections
import importlib.util
import json
import random
import statistics
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # repo root, for `pa`
from pa import paths  # noqa: E402
from pa.passes import resonance_new75 as r75  # noqa: E402

_spec = importlib.util.spec_from_file_location("v4rep", Path(__file__).parent / "resonance_new75_pilot_v4_report.py")
v4 = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(v4)

AI = paths.ARCHIVE_INDEX
BANDS = v4.BANDS
SEED = 20261012          # S2 and S3 random draws (recorded in the report)
S2_FRACTION, SHARED_RUN = 0.25, 8
IN_PER_M, OUT_PER_M = 2.00, 10.00
CHUNK_BYTES = 230_000
EXTRA_LABELS = {"n75_6de9ca59": "ok", "n75_a6293c10": "ok", "n75_65795d94": "strong", "n75_ec3940f5": "withdrawn"}


# ---------------------------------------------------------------- detectors (pure functions)

def longest_shared_run(a, b):
    """Longest run of consecutive words shared by two texts (words as in v4.words: punctuation and Markdown ignored)."""
    wa, wb = v4.words(a), v4.words(b)
    best = 0
    prev = [0] * (len(wb) + 1)
    for i in range(1, len(wa) + 1):
        cur = [0] * (len(wb) + 1)
        for j in range(1, len(wb) + 1):
            if wa[i - 1] == wb[j - 1]:
                cur[j] = prev[j - 1] + 1
                best = max(best, cur[j])
        prev = cur
    return best


def shared_text(rec, run=SHARED_RUN):
    return longest_shared_run(rec["quote_a"] or "", rec["quote_b"] or "") >= run


def hubs(confirms):
    """confirms: {custom_id: record}. -> ({card path: [ids]} for cards in >= 3 confirms, {normalized quote: [ids]} for quotes used >= 3 times)."""
    by_card, by_quote = collections.defaultdict(list), collections.defaultdict(list)
    for cid, r in confirms.items():
        for m in r["members"]:
            by_card[m].append(cid)
        for q in {" ".join(v4.words(r["quote_a"] or "")), " ".join(v4.words(r["quote_b"] or ""))}:
            if q:
                by_quote[q].append(cid)
    return ({c: ids for c, ids in by_card.items() if len(ids) >= 3}, {q: ids for q, ids in by_quote.items() if len(ids) >= 3})


def flags_for(cid, rec, hub_cards, hub_quotes):
    f = []
    over = v4.overreach_tokens(rec["shared_mechanism"] or "", rec["quote_a"] or "", rec["quote_b"] or "")
    if over:
        f.append(f"(a) over-reach screen: {', '.join(over)}")
    if rec.get("confidence") == "low":
        f.append("(b) confidence low")
    hc = [m for m in rec["members"] if m in hub_cards]
    hq = [q for q in {" ".join(v4.words(rec["quote_a"] or "")), " ".join(v4.words(rec["quote_b"] or ""))} if q in hub_quotes]
    if hc or hq:
        f.append("(c) hub: " + "; ".join([f"card {Path(m).stem[:50]} in {len(hub_cards[m])} confirms" for m in hc] + [f"a quote used {len(hub_quotes[q])} times" for q in hq]))
    if shared_text(rec):
        f.append(f"(d) shared text: the two quotes share a run of {longest_shared_run(rec['quote_a'], rec['quote_b'])} consecutive words")
    if rec.get("multi_verdict"):
        f.append("(e) multi-verdict (needs_desktop_review)")
    return f


def eligible(rec, already_linked):
    """Write-back eligible: verified, not multi-verdict, not already linked. -> (bool, reason)."""
    if not rec["confirmed"]:
        return False, "not a verified confirm"
    if rec.get("multi_verdict"):
        return False, "multi-verdict"
    if already_linked:
        return False, "already linked"
    return True, "eligible"


def stratified_fraction(ids_by_band, fraction=S2_FRACTION, seed=SEED):
    """A reproducible draw: per band, round(fraction * n) ids drawn with a seeded RNG from the sorted ids. -> sorted list."""
    rng = random.Random(seed)
    out = []
    for b in BANDS:
        ids = sorted(ids_by_band.get(b, []))
        out += rng.sample(ids, round(len(ids) * fraction))
    return sorted(out)


def title(p):
    return p.rsplit("/", 1)[-1][:-3]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--force", action="store_true")
    args = ap.parse_args()
    rep = AI / "resonance_new75_full_report_2026-10.md"
    resj = AI / "resonance_new75_full_results_v41_sonnet55_high_2026-10.json"
    if (rep.exists() or resj.exists()) and not args.force:
        print("refusing to overwrite (use --force)")
        return 1
    man = json.loads((AI / "resonance_new75_full_manifest_v41.json").read_text(encoding="utf-8"))
    labels_raw = json.loads((AI / "resonance_new75_pilot_desktop_labels_2026-10-12.json").read_text(encoding="utf-8"))
    new_raw = [l for l in (AI / "resonance_new75_full_raw_results_v41_sonnet55_high_2026-10.jsonl").open(encoding="utf-8") if l.strip()]
    r4_raw = {json.loads(l)["custom_id"]: l for l in (AI / "resonance_new75_pilot_raw_results_v41_sonnet55_high_2026-10.jsonl").open(encoding="utf-8") if l.strip()}
    reused = [c for c, m in man.items() if m["reused_from_r4"]]
    lines = new_raw + [r4_raw[c] for c in reused]
    res = r75.reparse_lines(lines, man, "last")
    parsed, retry = res["parsed"], set(res["retry"])
    missing = sorted(set(man) - set(parsed) - {e["custom_id"] for e in res["errors"]})
    raw_new = {json.loads(l)["custom_id"]: json.loads(l)["result"] for l in new_raw}

    lab = {}
    for grp in ("verified", "failed_quote_check"):
        for c, v in labels_raw[grp].items():
            lab[c] = v["label"]
    for pre, l in EXTRA_LABELS.items():
        hit = [c for c in man if c.startswith(pre)]
        if hit:
            lab[hit[0]] = l

    def outcome(c):
        r = parsed.get(c)
        if r is None or c in retry:
            return "retry"
        if r["confirmed"]:
            return "confirm (verified)"
        return "confirm (failed check)" if r["verdict"] == "confirm" else "reject"

    out = {c: outcome(c) for c in man}
    conf_ids = {c: parsed[c] for c in man if out[c] == "confirm (verified)"}
    hub_cards, hub_quotes = hubs(conf_ids)
    hub_cards_all = collections.defaultdict(list)
    for _c, _r in conf_ids.items():
        for _m_ in _r["members"]:
            hub_cards_all[_m_].append(_c)
    flags = {c: flags_for(c, r, hub_cards, hub_quotes) for c, r in conf_ids.items()}
    elig = {c: eligible(parsed[c], man[c]["already_linked"]) for c in conf_ids}
    n_elig = [c for c in conf_ids if elig[c][0]]
    inel = collections.Counter(elig[c][1] for c in conf_ids if not elig[c][0])

    # ---- results file
    allrec = {}
    for c, m in man.items():
        r = parsed.get(c)
        allrec[c] = {"outcome": out[c], "similarity_band": m["similarity_band"], "similarity": m["similarity"], "members": m["members"],
                     "already_linked": m["already_linked"], "reused_from_r4": m["reused_from_r4"],
                     "write_back_eligible": bool(c in elig and elig[c][0]), "ineligible_reason": (elig[c][1] if c in elig and not elig[c][0] else None),
                     "flags": flags.get(c, []), "record": r}
    resj.write_text(json.dumps({"requests": allrec, "retry": sorted(retry), "needs_desktop_review": res["needs_desktop_review"],
                                "seed": SEED, "errors": res["errors"]}, ensure_ascii=False, indent=1), encoding="utf-8")

    import re as _re
    _m = _re.search(r"estimate \$([0-9.]+)", (AI / "resonance_new75_full_build_report_2026-10.md").read_text(encoding="utf-8"))
    build_est = _m.group(1) if _m else "?"

    # ---- usage (new batch only; reused results carry their own R4 cost)
    new_ids = [c for c in man if not man[c]["reused_from_r4"]]
    u = [raw_new[c]["message"]["usage"] for c in new_ids if c in raw_new and raw_new[c]["type"] == "succeeded"]
    ui, uo = [x["input_tokens"] for x in u], [x["output_tokens"] for x in u]
    ut = [(x.get("output_tokens_details") or {}).get("thinking_tokens") or 0 for x in u]
    cost = (sum(ui) / 1e6 * IN_PER_M + sum(uo) / 1e6 * OUT_PER_M) * 0.5  # claude-sonnet-5-5 list $2 / $10 per million, Batch 50%
    stops = collections.Counter(raw_new[c]["message"]["stop_reason"] if raw_new[c]["type"] == "succeeded" else raw_new[c]["type"] for c in new_ids if c in raw_new)
    dev = []
    for c in new_ids:
        if c in raw_new and raw_new[c]["type"] == "succeeded":
            t = v4.raw_text(raw_new[c])
            ls = [x for x in t.splitlines() if x.strip()]
            if ls and not v4.rq.VERDICT_RE.search(t):
                dev.append((c, "no verdict: label"))
            elif [x for x in ls if not v4.re.match(r"^\s*(verdict|shared_mechanism|quote_a|quote_b|reject_reason|confidence):", x)]:
                dev.append((c, "extra lines"))
    reasons = {b: collections.Counter(parsed[c].get("reject_reason") or "unspecified" for c in man if out[c] == "reject" and man[c]["similarity_band"] == b) for b in BANDS}

    def row(b):
        cs = [c for c in man if b == "All" or man[c]["similarity_band"] == b]
        return [sum(out[c] == k for c in cs) for k in v4.CATS]

    # ---- calibration
    cal = [c for c in man if man[c]["already_linked"]]
    cal_out = collections.Counter(out[c] for c in cal)

    R = ["# Full resonance run (Sonnet 5.5, effort high, v4.1 prompt): report (Addendum 12, Parts B4 and C)", "",
         "**Nothing was written back to any card.** Parser: the production last-verdict parser. The 120 pilot results (R4) are from the same run configuration and are not a random sample of the full set; "
         "the over-reach screen is a pointer, not a judgment.", "",
         "## 1. Counts", "",
         f"- Requests built {len(man)}; reused from R4 {len(reused)}; submitted {len(new_ids)}; results parsed {len(parsed)}; errored/missing {len(res['errors']) + len(missing)}.", "",
         "| Band | " + " | ".join(v4.CATS) + " | Total |", "|---|" + "---|" * (len(v4.CATS) + 1)]
    for b in list(BANDS) + ["All"]:
        r_ = row(b)
        R.append(f"| {b} | " + " | ".join(map(str, r_)) + f" | {sum(r_)} |")
    R += ["", "Reject reasons by band: " + "; ".join(f"{b}: {dict(reasons[b])}" for b in BANDS) + ".",
          f"- Multi-verdict responses: **{len(res['needs_desktop_review'])}**. Retry list: **{len(retry)}**" + (": " + ", ".join(f"`{c}`" for c in sorted(retry)[:30]) if retry else "") + ".",
          f"- New batch (not the reused pilot): thinking tokens min {min(ut)}, median {int(statistics.median(ut))}, p95 {v4.pct(ut, .95)}, max {max(ut)}; responses that thought {sum(1 for x in ut if x)} of {len(ut)}; "
          f"output tokens median {int(statistics.median(uo))}, p95 {v4.pct(uo, .95)}, max {max(uo)}.",
          f"- `stop_reason` (new batch): {dict(stops)}. Format deviations (new batch): {len(dev)}" + (": " + "; ".join(f"`{c}` {d}" for c, d in dev[:10]) if dev else "") + ".",
          f"- Actual usage (new batch): {sum(ui):,} input and {sum(uo):,} output tokens; **cost ${cost:.2f}** (estimate before the run: ${build_est}).", "",
          "## 2. Calibration set (already-linked requests)", "",
          f"{len(cal)} built requests already hold a registry link ({sum(1 for c in cal if man[c]['reused_from_r4'])} are reused pilot results). The new pass: "
          f"confirmed (verified) **{cal_out['confirm (verified)']}**, failed the quote check {cal_out['confirm (failed check)']}, rejected **{cal_out['reject']}**, retry {cal_out['retry']}.", ""]
    for c in sorted(cal, key=lambda c: -man[c]["similarity"]):
        R.append(f"- `{c}` | {man[c]['similarity_band']} | {man[c]['similarity']} | {out[c]} | {title(man[c]['members'][0])} / {title(man[c]['members'][1])}")
    n_conf_cal, n_cal = cal_out["confirm (verified)"], max(len(cal), 1)
    R += ["", f"What it suggests about recall: these pairs were linked by earlier runs, so a fully recalling pass would confirm all {len(cal)}; this one confirmed {n_conf_cal} ({n_conf_cal / n_cal:.0%}). "
              "It is a small set of pairs that earlier runs chose to link, so read it as a rough floor on recall for this configuration, not an estimate for the whole set.", "",
          "## 3. Confirm eligibility for write-back", "",
          f"Write-back eligible only if verified, not multi-verdict, and not already linked. Verified confirms {len(conf_ids)}: **eligible {len(n_elig)}**, ineligible {len(conf_ids) - len(n_elig)} ({dict(inel)}). "
          f"Plus confirms that failed the quote check: {sum(1 for c in man if out[c] == 'confirm (failed check)')} (not counted as confirms).", "",
          "Eligible by band: " + "; ".join(f"{b} {sum(1 for c in n_elig if man[c]['similarity_band'] == b)}" for b in BANDS) + ".", "",
          "## 4. Flags (counts here; every flagged confirm is in the spot-check sample, S1)", ""]
    fl = collections.Counter(f[:3] for c in conf_ids for f in flags[c])
    names = {"(a)": "over-reach screen (capitalized word other than the first, or a number, in the mechanism that is in neither quotation; limits: it sees only capitalized names and numbers, misses added claims in plain words, and flags capitalized category words)",
             "(b)": "confidence low", "(c)": f"hub cards (a card in 3 or more confirms: {len(hub_cards)} cards; a quote used 3 or more times: {len(hub_quotes)} quotes)",
             "(d)": f"shared text (the two quotes share a run of {SHARED_RUN} or more consecutive words after normalization)", "(e)": "needs_desktop_review (multi-verdict)"}
    for k in ("(a)", "(b)", "(c)", "(d)", "(e)"):
        R.append(f"- {k} {names[k]}: **{fl[k]}** confirms")
    flagged = [c for c in conf_ids if flags[c]]
    non_hub = [c for c in conf_ids if any(not f.startswith("(c)") for f in flags[c])]
    sweep = []
    for k in (3, 4, 5, 6, 8):
        hc = {c: ids for c, ids in hub_cards_all.items() if len(ids) >= k}
        sweep.append((k, len(hc), sum(1 for c in conf_ids if any(m in hc for m in man[c]["members"]))))
    R += ["", f"Confirms with at least one flag: **{len(flagged)}** of {len(conf_ids)}. **The hub flag dominates:** with the specified threshold (a card in 3 or more confirms) it flags "
              f"{fl['(c)']} confirms, because the 75 new cards sit in tight clusters of related essays (bear culture, covers, generations), so a card with several confirmed neighbours is normal here. "
              f"Flagged by (a), (b), (d) or (e) alone: **{len(non_hub)}**. If Desktop wants a smaller S1, the card-threshold sweep is:", "",
          "| Card in at least N confirms | Hub cards | Confirms touching one |", "|---|---|---|"] + [f"| {k} | {n_c} | {n_f} |" for k, n_c, n_f in sweep] + [""]
    R += ["",
          "Hub cards: " + ("; ".join(f"{title(c)} ({len(ids)})" for c, ids in sorted(hub_cards.items(), key=lambda kv: -len(kv[1]))) or "none") + ".", ""]

    # ---- spot-check sample
    rest_elig = [c for c in n_elig if not flags[c]]
    by_band = collections.defaultdict(list)
    for c in rest_elig:
        by_band[man[c]["similarity_band"]].append(c)
    s2 = stratified_fraction(by_band)
    rej = [c for c in man if out[c] == "reject"]
    rng = random.Random(SEED + 1)
    s3_hi = sorted(rng.sample(sorted(c for c in rej if man[c]["similarity_band"] == "0.65+"), min(15, sum(1 for c in rej if man[c]["similarity_band"] == "0.65+"))))
    s3_mid = sorted(rng.sample(sorted(c for c in rej if man[c]["similarity_band"] == "0.60-0.65"), 15))
    conf_cards = {m for c in conf_ids for m in man[c]["members"]}
    s3_lo = sorted((c for c in rej if man[c]["similarity_band"] == "0.55-0.60" and set(man[c]["members"]) & conf_cards), key=lambda c: -man[c]["similarity"])[:10]
    s3 = s3_hi + s3_mid + s3_lo
    s4 = sorted((c for c in conf_ids if c in lab), key=lambda c: (lab[c], -man[c]["similarity"]))

    def item(c):
        r, m = parsed[c], man[c]
        paths_ = " | ".join(f"`{p}`" for p in m["members"])
        return (f"### `{c}` | {m['similarity_band']} | similarity {m['similarity']} | confidence {r.get('confidence')} | {'ELIGIBLE' if elig[c][0] else 'not eligible: ' + elig[c][1]}"
                f"{' | reused R4' if m['reused_from_r4'] else ''}{' | label ' + lab[c] if c in lab else ''}\n\n"
                f"- **A:** {title(m['members'][0])}\n- **B:** {title(m['members'][1])}\n- **Paths:** {paths_}\n- **Mechanism:** {r.get('shared_mechanism')}\n"
                f"- **quote_a:** \"{r.get('quote_a')}\"\n- **quote_b:** \"{r.get('quote_b')}\"\n- **Flags:** {'; '.join(flags[c]) or 'none'}\n\n")

    def rej_item(c):
        r, m = parsed[c], man[c]
        sums = [(cardtext_summary(p)) for p in m["members"]]
        return (f"### `{c}` | {m['similarity_band']} | similarity {m['similarity']} | reject_reason {r.get('reject_reason')}\n\n"
                f"- **A:** {title(m['members'][0])}\n  - Summary: {sums[0]}\n- **B:** {title(m['members'][1])}\n  - Summary: {sums[1]}\n\n")

    from pa import cardtext

    def cardtext_summary(p):
        return (cardtext.parse_card((paths.CATALOG / p).read_text(encoding="utf-8")).get("summary") or "").replace("\n", " ")[:300]

    blocks = [("S1 flagged confirms", [item(c) for c in sorted(flagged, key=lambda c: (BANDS.index(man[c]["similarity_band"]), -man[c]["similarity"]))]),
              (f"S2 random {int(S2_FRACTION * 100)}% of the remaining eligible confirms (seed {SEED}, stratified by band)", [item(c) for c in s2]),
              ("S3 rejects for the recall check (15 from 0.65+ and 15 from 0.60-0.65 drawn with seed %d; the 10 highest-similarity rejects of 0.55-0.60 that share a card with a confirmed pair)" % (SEED + 1), [rej_item(c) for c in s3]),
              ("S4 confirms Desktop already labeled (pilot labels), by label", [item(c) for c in s4])]
    parts, cur, size, n = [], [], 0, 1
    head = "# Full run spot-check sample (Addendum 12, Part C)\n\nEach item in full. Only Desktop judges whether the quotes support the mechanism. Nothing is written back.\n\n"
    for h, items in blocks:
        sec = [f"## {h} ({len(items)})\n\n"] + items
        for chunk in sec:
            if size + len(chunk.encode()) > CHUNK_BYTES and cur:
                parts.append(cur)
                cur, size = [], 0
            cur.append(chunk)
            size += len(chunk.encode())
    parts.append(cur)
    names_out = []
    for i, ch in enumerate(parts, start=1):
        fn = f"resonance_new75_full_spotcheck_sample_2026-10_part{i:02d}.md"
        (AI / fn).write_text(head + "".join(ch), encoding="utf-8")
        names_out.append(fn)
    R += ["## 5. Spot-check sample", "",
          f"- S1 flagged confirms: {len(flagged)}; S2 random 25% of the {len(rest_elig)} remaining eligible confirms: {len(s2)} (seed {SEED}, per band: " + ", ".join(f"{b} {sum(1 for c in s2 if man[c]['similarity_band'] == b)}/{len(by_band.get(b, []))}" for b in BANDS) + "); "
          f"S3 rejects: {len(s3)} ({len(s3_hi)} + {len(s3_mid)} + {len(s3_lo)}; seed {SEED + 1}); S4 labeled confirms: {len(s4)}.",
          "- Files: " + ", ".join(f"`{n_}` ({(AI / n_).stat().st_size:,} bytes)" for n_ in names_out) + ".", "",
          "## 6. Limits", "", "The 120 pilot results come from the same run configuration and are not a random sample of the full set; the over-reach screen is a pointer, not a judgment; "
          "`verified` shows the quotes are real and in the right cards, not that they support the mechanism."]
    rep.write_text("\n".join(R) + "\n", encoding="utf-8")
    print("\n".join(R))
    return 0


if __name__ == "__main__":
    sys.exit(main())
