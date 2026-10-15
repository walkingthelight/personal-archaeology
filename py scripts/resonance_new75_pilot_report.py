#!/usr/bin/env python3
"""Pilot report for the v3 quote-required Shape B run (Addendum 8, B4/B5). Reads the parsed pilot results and the raw batch
results; writes the report and the confirms file. REPORT ONLY: no API call, no card or index is changed.

Inputs (Archive Index/): resonance_new75_pilot_results_v3_2026-10.json (parsed, from `pa_batch.py resonance_new75 fetch`),
resonance_new75_pilot_raw_results_v3_2026-10.jsonl (raw batch results, kept), same_post_duplicates_2026-10_pairs_part_*.json (Part A).
Outputs: resonance_new75_pilot_report_v3_2026-10.md, resonance_new75_pilot_confirms_v3_2026-10.md.

Usage:
    python3 resonance_new75_pilot_report.py [--force]

Project: Personal Archaeology — resonance batch runs
Status: active (report only)
Needs: stdlib only
"""
import argparse
import collections
import glob
import json
import statistics
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # repo root, for `pa`
from pa import paths  # noqa: E402

AI = paths.ARCHIVE_INDEX
BANDS = ("0.65+", "0.60-0.65", "0.55-0.60", "0.50-0.55")
LEN_BUCKETS = (("under 400", 0, 400), ("400-800", 400, 800), ("800+", 800, 10 ** 9))
# claude-sonnet-5, first-party list price per million tokens (claude-api skill table, cached 2026-10-06); Batch API is 50% of list.
IN_PER_M, OUT_PER_M, BATCH_FACTOR = 2.00, 10.00, 0.5
FULL_REQUESTS = 1442


def title(path):
    return path.rsplit("/", 1)[-1][:-3]


def bucket(n):
    return next(name for name, lo, hi in LEN_BUCKETS if lo <= n < hi)


def pct(vals, p):
    s = sorted(vals)
    return s[min(len(s) - 1, int(round(p * (len(s) - 1))))]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--force", action="store_true")
    args = ap.parse_args()
    rep_path = AI / "resonance_new75_pilot_report_v3_2026-10.md"
    conf_path = AI / "resonance_new75_pilot_confirms_v3_2026-10.md"
    if (rep_path.exists() or conf_path.exists()) and not args.force:
        print("refusing to overwrite (use --force)")
        return 1

    res = json.loads((AI / "resonance_new75_pilot_results_v3_2026-10.json").read_text(encoding="utf-8"))
    parsed = res["parsed"]
    raw = {}
    for l in (AI / "resonance_new75_pilot_raw_results_v3_2026-10.jsonl").open(encoding="utf-8"):
        if l.strip():
            r = json.loads(l)
            raw[r["custom_id"]] = r["result"]
    n = len(raw)
    retry = set(res["retry"])

    # ---- outcomes by band
    def outcome(c):
        r = parsed.get(c)
        if r is None or c in retry:
            return "retry"
        if r["confirmed"]:
            return "confirm (verified)"
        return "confirm (failed quote check)" if r["verdict"] == "confirm" else "reject"

    cats = ("confirm (verified)", "confirm (failed quote check)", "reject", "retry")
    by_band = {b: collections.Counter() for b in BANDS}
    for c, r in parsed.items():
        by_band[r["similarity_band"]][outcome(c)] += 1
    tot = collections.Counter(outcome(c) for c in parsed)

    # ---- tokens, stops
    in_tok = [raw[c]["message"]["usage"]["input_tokens"] for c in raw]
    out_tok = [raw[c]["message"]["usage"]["output_tokens"] for c in raw]
    stops = collections.Counter(raw[c]["message"]["stop_reason"] for c in raw)
    types = collections.Counter(raw[c]["type"] for c in raw)
    cost_in, cost_out = sum(in_tok) / 1e6 * IN_PER_M * BATCH_FACTOR, sum(out_tok) / 1e6 * OUT_PER_M * BATCH_FACTOR
    per_req_in, per_req_out = sum(in_tok) / n, sum(out_tok) / n
    full_in, full_out = per_req_in * FULL_REQUESTS, per_req_out * FULL_REQUESTS
    full_cost = full_in / 1e6 * IN_PER_M * BATCH_FACTOR + full_out / 1e6 * OUT_PER_M * BATCH_FACTOR

    # ---- reject audit by band and length (+ confirm rate by length)
    audit = res["audit"]
    by_len = collections.defaultdict(collections.Counter)
    for c, r in parsed.items():
        if c in retry:
            continue
        by_len[bucket(r["shorter_detail_len"])][r["verdict"]] += 1

    # ---- Part A overlap
    pa_pairs = {}
    for f in sorted(glob.glob(str(AI / "same_post_duplicates_2026-10_pairs_part_*.json"))):
        for row in json.loads(Path(f).read_text(encoding="utf-8")):
            pa_pairs[frozenset((row["a"]["card_uid"], row["b"]["card_uid"]))] = row
    flagged = {}
    for c, r in parsed.items():
        row = pa_pairs.get(frozenset(r["card_uids"] or []))
        if row:
            flagged[c] = row

    # ---- confirms file
    L = ["# Pilot confirms, v3 quote-required Shape B run (120 of 1,442 requests)", "",
         "For Desktop's read. Every confirm in full: verified ones first, then confirms that failed the mechanical quote check "
         "(kept, not treated as rejects, not eligible for write-back). Then the first 40 rejects with their reasons. "
         "A `verified` quote proves the model copied the card's own description faithfully, not that the pair shares the mechanism; read each quote pair against the mechanism.", ""]

    def confirm_block(c, r):
        s = (f"### `{c}` | {r['similarity_band']} | similarity {r['similarity']} | confidence {r.get('confidence')} | **{r.get('classification')}**\n\n"
             f"- **A:** {title(r['members'][0])} (`{r['members'][0]}`)\n- **B:** {title(r['members'][1])} (`{r['members'][1]}`)\n"
             f"- **Mechanism:** {r.get('shared_mechanism')}\n- **quote_a:** \"{r.get('quote_a')}\"\n- **quote_b:** \"{r.get('quote_b')}\"\n")
        if c in flagged:
            row = flagged[c]
            s += f"- **Part A flag:** shares {', '.join(row['keys']) or 'a linked Writings match'} (same-post / cross-provenance duplicate; a confirm is expected and is not new resonance)\n"
        return s + "\n"

    verified = sorted(res["verified"], key=lambda c: (BANDS.index(parsed[c]["similarity_band"]), -parsed[c]["similarity"]))
    L += [f"## Verified confirms ({len(verified)})", ""] + [confirm_block(c, parsed[c]) for c in verified]
    fails = sorted(res["quote_failures"], key=lambda c: (BANDS.index(parsed[c]["similarity_band"]), -parsed[c]["similarity"]))
    L += [f"## Confirms that failed the quote check ({len(fails)})", ""]
    for c in fails:
        r = parsed[c]
        L.append(confirm_block(c, r).rstrip("\n"))
        det = r.get("classification_detail", {})
        for side, f in (det.get("failed") or {}).items():
            L.append(f"- **Quote {side.upper()} not found** (found without stripping: {f['found_without_stripping']}); closest passage (similarity {f['similarity']}): \"{f['closest_passage'].strip()}\"")
        L.append("")
    rejects = sorted(res["rejects"], key=lambda c: (BANDS.index(parsed[c]["similarity_band"]), -parsed[c]["similarity"]))
    L += [f"## First 40 rejects ({len(rejects)} in all), highest similarity first within band order", ""]
    for c in rejects[:40]:
        r = parsed[c]
        L.append(f"- `{c}` | {r['similarity_band']} | {r['similarity']} | {r.get('reject_reason')} | {title(r['members'][0])} / {title(r['members'][1])}")
    conf_path.write_text("\n".join(L) + "\n", encoding="utf-8")

    # ---- report
    R = ["# Pilot report, v3 quote-required Shape B run for the 75 (Addendum 8, B4/B5)", "",
         "**This pilot is 120 of the 1,442 requests, stratified by band (30 per band). Rates here are not extrapolated to the full set without that caveat: "
         "the pilot draws equal numbers from bands whose sizes are 62, 239, 552 and 589, so overall rates in the full set will weight the lower bands far more heavily.** "
         "Nothing was written back to any card. The full set was not submitted.", "",
         f"Batch `{json.loads((AI / 'resonance_new75_pilot_batch_state_v3.json').read_text())['batch_id']}`; model `claude-sonnet-5`, max_tokens 8192, adaptive thinking, effort medium, no cache_control. "
         f"Raw results kept: `resonance_new75_pilot_raw_results_v3_2026-10.jsonl`. Batch result types: {dict(types)}.", "",
         "## 1. Outcomes", "", "| Band | " + " | ".join(cats) + " | Total |", "|---|" + "---|" * (len(cats) + 1)]
    for b in BANDS:
        R.append(f"| {b} | " + " | ".join(str(by_band[b][k]) for k in cats) + f" | {sum(by_band[b].values())} |")
    R.append("| **All** | " + " | ".join(f"**{tot[k]}**" for k in cats) + f" | **{sum(tot.values())}** |")
    R += ["", f"Of the {n - len(retry)} responses that parsed cleanly, {len(res['verified'])} were verified confirms ({len(res['verified']) / (n - len(retry)):.0%}), "
              f"{len(res['quote_failures'])} confirms failed the quote check, and {len(res['rejects'])} were rejects.", "",
          "## 2. Confirm quality", "", f"Classifications of the {sum(audit['classifications'].values())} confirms: {audit['classifications']}.", ""]
    qu = [c for c in res["quote_failures"] if parsed[c]["classification"] == "quote-unverified"]
    R.append(f"Quote-unverified confirms ({len(qu)}): would any have verified without the Markdown stripping? "
             + ("; ".join(f"`{c}`: " + ", ".join(f"{s.upper()}={f['found_without_stripping']}" for s, f in parsed[c]["classification_detail"]["failed"].items()) for c in qu) or "none") + ".")
    R += ["", "**Pattern in the quote-unverified cases (for Desktop, no normalization was changed):** none would have verified without the stripping, so the stripping is not the cause. "
          "The closest passages show three recurring causes: (a) the model spliced two separate passages into one quote (`n75_372237…` quote A); "
          "(b) the card's own text nests quotation marks (single inside double, or an escaped `\\\"`), and the model re-quoted with different marks or punctuation outside the quote (`n75_515d29…`, `n75_372237…` quote B); "
          "(c) the model dropped or moved punctuation at a quote boundary (`n75_86c270…`: the card has `together\"-which`, the model wrote `together,\" which`). "
          "Causes (b) and (c) would be recoverable by removing all quotation marks and their adjacent punctuation from both sides before comparing; (a) is a true failure. "
          "One invalid-length confirm (`n75_295e28…`) has a 6-word quote B and an 18-word quote A that spans four sentences.", "",
          "## 3. Reject audit", "", f"Reject reasons overall: {audit['reject_reasons']}.", "", "| Band | " + " | ".join(sorted({k for v in audit['by_band'].values() for k in v})) + " |",
          "|---|" + "---|" * len({k for v in audit['by_band'].values() for k in v})]
    keys = sorted({k for v in audit['by_band'].values() for k in v})
    for b in BANDS:
        R.append(f"| {b} | " + " | ".join(str(audit['by_band'].get(b, {}).get(k, 0)) for k in keys) + " |")
    R += ["", "By the shorter card's Detailed Description length (clean responses only):", "", "| Length | confirm | reject | no-shared-mechanism | no-quotable-passage | unspecified |", "|---|---|---|---|---|---|"]
    for name, _, _ in LEN_BUCKETS:
        c = by_len[name]
        rl = audit["by_length"].get(name, {})
        R.append(f"| {name} | {c['confirm']} | {c['reject']} | {rl.get('no-shared-mechanism', 0)} | {rl.get('no-quotable-passage', 0)} | {rl.get('unspecified', 0)} |")
    R += ["", "Only one reject used `no-quotable-passage` (a 0.65+ pair whose shorter card is 400-800 characters), so the quote requirement did not drive the rejects in this sample; "
              "almost all rejects are the model finding no shared mechanism. Only one pilot pair had a shorter card under 400 characters (it was confirmed), so the pilot says little about very short cards.", "",
          "## 4. Output budget", "",
          f"Output tokens per response (thinking included): min {min(out_tok)}, median {int(statistics.median(out_tok))}, p95 {pct(out_tok, 0.95)}, max {max(out_tok)}. "
          f"Input tokens per response: min {min(in_tok)}, median {int(statistics.median(in_tok))}, max {max(in_tok)}.",
          f"`stop_reason` counts: {dict(stops)}. Responses that hit `max_tokens`: **{stops.get('max_tokens', 0)}** (limit 8,192).", "",
          f"**Retry list ({len(retry)}):** " + ", ".join(f"`{c}`" for c in sorted(retry)), ""]
    bare = [c for c in sorted(retry) if raw[c]["message"]["content"][0].get("text", "").lstrip().startswith("reject")]
    R += [f"All {len(bare)} of the retry-list responses ended normally (`end_turn`, 20-26 output tokens) with a bare `reject` as the first line, "
          "then `reject_reason: no-shared-mechanism` and sometimes `confidence: high`: the model dropped the `verdict:` label that the prompt's format uses. "
          "They are clean rejects in substance, but the parser requires the label and sends them to `retry` (nothing defaults to reject), as specified. "
          f"The stop rule (stop if more than 5 of 120 are unparseable) was not tripped: exactly {len(retry)}. Whether to accept a bare `reject` / `confirm` first line in the parser, "
          "or to retry them, is a decision for Desktop; nothing was resubmitted.", "",
          "## 5. Actual usage and cost", "",
          f"Pilot: {sum(in_tok):,} input tokens and {sum(out_tok):,} output tokens. Prices used: claude-sonnet-5 list ${IN_PER_M:.2f} input / ${OUT_PER_M:.2f} output per million tokens "
          f"(claude-api skill table, cached 2026-10-06), Batch API at {BATCH_FACTOR:.0%} of list.",
          f"Pilot cost: ({sum(in_tok):,} / 1e6 x ${IN_PER_M} + {sum(out_tok):,} / 1e6 x ${OUT_PER_M}) x {BATCH_FACTOR} = **${cost_in + cost_out:.2f}** "
          f"(${cost_in:.2f} input + ${cost_out:.2f} output).",
          f"Full set at the pilot's mean per request ({per_req_in:,.0f} input, {per_req_out:,.0f} output): {FULL_REQUESTS} requests = {full_in:,.0f} input + {full_out:,.0f} output tokens, "
          f"**about ${full_cost:.2f}**. This is only a rough guide: the pilot is band-balanced, and input length varies with the pairs. "
          f"Worst-case output ceiling recorded before submission: 120 x 8,192 = 983,040 tokens.", "",
          "## 6. Files", "", f"- `{conf_path.name}`: every confirm in full, the quote failures with closest passages, and the first 40 rejects",
          f"- `resonance_new75_pilot_results_v3_2026-10.json` (parsed), `resonance_new75_pilot_raw_results_v3_2026-10.jsonl` (raw)", "",
          "## 7. Flags for Desktop", ""]
    if flagged:
        for c, row in flagged.items():
            R.append(f"- Part A same-post / cross-provenance pair in the pilot: `{c}` ({parsed[c]['similarity_band']}, {outcome(c)}): {title(parsed[c]['members'][0])} / {title(parsed[c]['members'][1])}; shares {', '.join(row['keys']) or 'a linked Writings match'}.")
    else:
        R.append("- No pilot pair is among the Part A same-post / cross-provenance pairs.")
    sample = next((c for c, r in parsed.items() if {title(m) for m in r["members"]} >= {"Covering (On Why Cover Songs Are a Creative Act)", "On Cover Songs as Creative Acts, Not Creative Bankruptcy"}), None)
    R.append(f"- *Covering* / *On Cover Songs as Creative Acts…* (the 0.904 same-post pair): {'in the pilot, ' + outcome(sample) if sample else 'not in the pilot sample'}.")
    R.append(f"- Responses contradicting the prompt's format: {len(bare)} (the bare `reject`, above). No other response was malformed.")
    R.append("- The pilot pair `n75_295e28…` (confirm, invalid-length) quotes four consecutive sentences as quote A; this is one case, so it shows the length rule can be broken by a long continuous quotation, not how often.")
    rep_path.write_text("\n".join(R) + "\n", encoding="utf-8")
    print("\n".join(R))
    return 0


if __name__ == "__main__":
    sys.exit(main())
