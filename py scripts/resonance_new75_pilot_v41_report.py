#!/usr/bin/env python3
"""Report for R4 (Sonnet 5.5, effort high, v4.1 prompt) against the Sonnet 5 / v3 pilot and R2 (Addendum 11, section 6).
REPORT ONLY: no API call (raw results are read from files), no card or index is changed.

Production reading = the new last-verdict parser (`pa/passes/resonance_new75.py`): the last complete `verdict:` block counts, a response with more
than one block is flagged `multi_verdict`, a multi-verdict confirm is not write-back eligible. All three runs are re-parsed with it. The old
first-block reading is reported for R4 as a diagnostic, and so is the tolerant reading (bare verdict accepted; quotes compared as word sequences
ignoring punctuation and quotation marks). Neither is the production parser.

Inputs (Archive Index/): the three raw-results files, resonance_new75_manifest_v3_full.json, resonance_new75_pilot_desktop_labels_2026-10-12.json
(+ the four extra labels Addendum 11 section 6.5 gives), resonance_new75_pilot_v41_build_2026-10-12.json.
Outputs: resonance_new75_pilot_report_v41_sonnet55_high_2026-10.md, resonance_new75_pilot_results_v41_sonnet55_high_2026-10.json,
resonance_new75_pilot_confirms_v41_sonnet55_high_2026-10.md.

Usage:
    python3 resonance_new75_pilot_v41_report.py [--force]

Project: Personal Archaeology — resonance batch runs
Status: active (report only)
Needs: stdlib only (imports pa.passes; ANTHROPIC_API_KEY is not used, no API call)
"""
import argparse
import collections
import importlib.util
import json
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
BANDS, CATS = v4.BANDS, v4.CATS
# Addendum 11 section 6.5: Desktop's labels for R2's extra confirms (id prefix -> label); ec3940f5 is the confirm the model withdrew.
EXTRA_LABELS = {"n75_6de9ca59": "ok", "n75_a6293c10": "ok", "n75_65795d94": "strong", "n75_ec3940f5": "withdrawn"}
RUNS = (("s5", "Sonnet 5 / v3", "resonance_new75_pilot_raw_results_v3_2026-10.jsonl"),
        ("r2", "R2 (5.5 / v4 / medium)", "resonance_new75_pilot_raw_results_v4_sonnet55_2026-10.jsonl"),
        ("r4", "R4 (5.5 / v4.1 / high)", "resonance_new75_pilot_raw_results_v41_sonnet55_high_2026-10.jsonl"))


def outcome(res, c):
    r = res["parsed"].get(c)
    if r is None or c in set(res["retry"]):
        return "retry"
    if r["confirmed"]:
        return "confirm (verified)"
    return "confirm (failed check)" if r["verdict"] == "confirm" else "reject"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--force", action="store_true")
    args = ap.parse_args()
    rep = AI / "resonance_new75_pilot_report_v41_sonnet55_high_2026-10.md"
    conf = AI / "resonance_new75_pilot_confirms_v41_sonnet55_high_2026-10.md"
    resj = AI / "resonance_new75_pilot_results_v41_sonnet55_high_2026-10.json"
    if any(p.exists() for p in (rep, conf, resj)) and not args.force:
        print("refusing to overwrite (use --force)")
        return 1
    man = json.loads((AI / "resonance_new75_manifest_v3_full.json").read_text(encoding="utf-8"))
    build = json.loads((AI / "resonance_new75_pilot_v41_build_2026-10-12.json").read_text(encoding="utf-8"))
    labels = json.loads((AI / "resonance_new75_pilot_desktop_labels_2026-10-12.json").read_text(encoding="utf-8"))
    raw, res, first = {}, {}, {}
    for key, _name, f in RUNS:
        raw[key] = {}
        for l in (AI / f).open(encoding="utf-8"):
            if l.strip():
                r = json.loads(l)
                raw[key][r["custom_id"]] = r["result"]
        res[key] = r75.reparse(AI / f, man, "last")
    first["r4"] = r75.reparse(AI / RUNS[2][2], man, "first")
    ids = sorted(raw["r4"])
    assert set(ids) == set(raw["s5"]) == set(raw["r2"]), "the runs cover different custom_ids"
    band_of = {c: man[c]["similarity_band"] for c in ids}
    texts = {c: r75.card_texts_for(man[c]["members"]) for c in ids}
    out = {k: {c: outcome(res[k], c) for c in ids} for k in res}
    out_first = {c: outcome(first["r4"], c) for c in ids}
    tol = {k: {c: v4.tolerant_outcome(v4.raw_text(raw[k][c]), texts[c]) for c in ids} for k in raw}
    multi = {k: sorted(r["custom_id"] for r in res[k]["needs_desktop_review"]) for k in res}
    eligible = {k: set(res[k]["write_back_eligible"]) for k in res}

    lab = {}
    for grp in ("verified", "failed_quote_check"):
        for c, v in labels[grp].items():
            lab[c] = v["label"]
    for pre, l in EXTRA_LABELS.items():
        hit = [c for c in ids if c.startswith(pre)]
        assert len(hit) == 1, pre
        lab[hit[0]] = l

    def good_kept(k):
        return {l: collections.Counter(("kept" if (out[k][c] == "confirm (verified)" and c in eligible[k]) else
                                         "multi-verdict confirm" if out[k][c] == "confirm (verified)" else out[k][c]) for c, ll in lab.items() if ll == l)
                for l in ("strong", "ok", "weak", "withdrawn")}

    def usage(k):
        u = [raw[k][c]["message"]["usage"] for c in ids if raw[k][c]["type"] == "succeeded"]
        return ([x["input_tokens"] for x in u], [x["output_tokens"] for x in u],
                [(x.get("output_tokens_details") or {}).get("thinking_tokens") or 0 for x in u])

    pr = build["prices"]
    ui, uo, ut = usage("r4")
    cost = (sum(ui) / 1e6 * pr["input_per_mtok"] + sum(uo) / 1e6 * pr["output_per_mtok"]) * pr["batch_factor"]
    full = (sum(ui) / len(ui) * 1442 / 1e6 * pr["input_per_mtok"] + sum(uo) / len(uo) * 1442 / 1e6 * pr["output_per_mtok"]) * pr["batch_factor"]
    stops = {k: collections.Counter(raw[k][c]["message"]["stop_reason"] if raw[k][c]["type"] == "succeeded" else raw[k][c]["type"] for c in ids) for k in raw}

    def table(rows):
        o = ["| Band | " + " | ".join(f"{n} {c}" for _k, n, _f in RUNS for c in CATS) + " |", "|---|" + "---|" * (3 * len(CATS))]
        for b in list(BANDS) + ["All"]:
            cs = [c for c in ids if b == "All" or band_of[c] == b]
            o.append(f"| {b} | " + " | ".join(str(sum(rows[k][c] == cat for c in cs)) for k, _n, _f in RUNS for cat in CATS) + " |")
        return o

    def matrix(a, b, na, nb):
        m = collections.Counter((out[a][c], out[b][c]) for c in ids)
        o = [f"| {na} \\ {nb} | " + " | ".join(CATS) + " |", "|---|" + "---|" * len(CATS)]
        for x in CATS:
            o.append(f"| {x} | " + " | ".join(str(m[(x, y)]) for y in CATS) + " |")
        return o

    def mech(k):
        ms = [(c, r["shared_mechanism"], r["quote_a"], r["quote_b"]) for c, r in res[k]["parsed"].items() if r.get("verdict") == "confirm" and r.get("shared_mechanism")]
        wc = [len(m.split()) for _, m, _, _ in ms]
        fl = [(c, t) for c, m, a, b in ms for t in [v4.overreach_tokens(m, a, b)] if t]
        return len(ms), (statistics.median(wc) if wc else None), (max(wc) if wc else None), fl

    def deviations(k):
        d = []
        for c in ids:
            t = v4.raw_text(raw[k][c])
            lines = [x for x in t.splitlines() if x.strip()]
            if lines and not v4.rq.VERDICT_RE.search(t):
                d.append((c, "no verdict: label"))
            elif [x for x in lines if not v4.re.match(r"^\s*(verdict|shared_mechanism|quote_a|quote_b|reject_reason|confidence):", x)]:
                d.append((c, "extra lines"))
        return d

    def reasons(k):
        p = res[k]["parsed"]
        return (collections.Counter(r.get("reject_reason") or "unspecified" for r in p.values() if r.get("verdict") == "reject"),
                {b: dict(collections.Counter(r.get("reject_reason") or "unspecified" for c, r in p.items() if r.get("verdict") == "reject" and band_of[c] == b)) for b in BANDS})

    mech_s = {k: mech(k) for k in res}
    copies = [(c, v4.copied_from_example_c(r)) for c, r in res["r4"]["parsed"].items() if r.get("verdict") == "confirm"]
    copies = [(c, n) for c, n in copies if n]
    thought = sum(1 for x in ut if x)

    # ---- confirms file
    def tags(c):
        t = []
        if out["s5"][c].startswith("confirm"):
            t.append("also in baseline")
        if out["r2"][c].startswith("confirm"):
            t.append("also in R2")
        return " / ".join(t) or "new"

    def cblock(c):
        r = res["r4"]["parsed"][c]
        s = (f"### `{c}` | {band_of[c]} | similarity {r['similarity']} | confidence {r.get('confidence')} | **{r.get('classification')}**"
             f"{' | MULTI-VERDICT (not write-back eligible)' if r.get('multi_verdict') else ''} | `{tags(c)}`"
             + (f" | Desktop label: {lab[c]}" if c in lab else "") + "\n\n"
             f"- **A:** {v4.title(r['members'][0])}\n- **B:** {v4.title(r['members'][1])}\n- **Mechanism:** {r.get('shared_mechanism')}\n"
             f"- **quote_a:** \"{r.get('quote_a')}\"\n- **quote_b:** \"{r.get('quote_b')}\"\n")
        if r.get("multi_verdict"):
            s += f"- **Earlier text ({r['first_verdict']} then {r['last_verdict']}):** \"{(r.get('earlier_text') or '')[:700]}\"\n"
        for side, f in ((r.get("classification_detail") or {}).get("failed") or {}).items():
            s += f"- Quote {side.upper()} not found; closest passage (similarity {f['similarity']}): \"{f['closest_passage'].strip()}\"\n"
        return s + "\n"

    confs = sorted((c for c in ids if res["r4"]["parsed"].get(c, {}).get("verdict") == "confirm" and c not in set(res["r4"]["retry"])),
                   key=lambda c: (BANDS.index(band_of[c]), -man[c]["similarity"]))
    dis = [c for c in ids if out["r4"][c] != out["r2"][c]]
    C = ["# R4 confirms (Sonnet 5.5, effort high, v4.1 prompt), pilot of 120 of 1,442 requests", "",
         "For Desktop's read. Every R4 confirm in full (new parser: last verdict block), tagged `also in baseline` / `also in R2` / `new`, with Desktop's label where one exists. "
         "Multi-verdict confirms are marked and are not write-back eligible. Then every pair where R4 and R2 disagree. Only Desktop judges whether the quotes support the mechanism.", "",
         f"## All R4 confirms ({len(confs)})", ""] + [cblock(c) for c in confs]
    C += [f"## Pairs where R4 and R2 disagree ({len(dis)})", ""]
    for c in sorted(dis, key=lambda c: (BANDS.index(band_of[c]), -man[c]["similarity"])):
        C.append(f"- `{c}` | {band_of[c]} | {man[c]['similarity']} | R2: {out['r2'][c]} | R4: {out['r4'][c]} | {v4.title(man[c]['members'][0])} / {v4.title(man[c]['members'][1])}"
                 + (f" | label {lab[c]}" if c in lab else ""))
    conf.write_text("\n".join(C) + "\n", encoding="utf-8")
    resj.write_text(json.dumps({"r4": res["r4"], "r4_first_block_diagnostic": {k: first["r4"][k] for k in ("verified", "quote_failures", "rejects", "retry")}}, ensure_ascii=False, indent=2), encoding="utf-8")

    # ---- report
    unl = [c for c in res["r4"]["verified"] if c not in lab]
    gk = {k: good_kept(k) for k in ("s5", "r2", "r4")}
    good_n = sum(sum(gk["r4"][l].values()) for l in ("strong", "ok"))
    R = ["# Pilot report, R4 (Sonnet 5.5, effort high, v4.1) vs R2 and the Sonnet 5 / v3 pilot (Addendum 11)", "",
         "**Plain statement:** this is 120 of the 1,442 requests, band-balanced (30 per band), not a random sample of the full set. Differences of a few pairs are within noise. "
         "Relative to the Sonnet 5 / v3 baseline, model, effort and prompt all changed together; relative to R2, effort (medium to high) and one prompt section (ONE ANSWER ONLY) changed together. "
         "Nothing was written back; the full set was not submitted. All three runs are read with the new last-verdict parser unless a table says otherwise.", "",
         "## 1. Model, effort and cost", "",
         f"- Model `{build['model']}`, `thinking: {{type: adaptive}}`, `output_config.effort: {build['effort']}`, max_tokens {build['max_tokens']}, no cache_control. Effort `high` is accepted for Sonnet 5.5 and is its API default; "
         f"adaptive thinking is requested as in R2; reasoning tokens are reported in `usage.output_tokens_details.thinking_tokens`. Source: {pr['source']}.",
         f"- v4.1 prompt `{build['prompt_file']}`: SHA-256 `{build['prompt_sha256']}`, {build['prompt_chars']:,} characters. Request diff vs R2: {build['diff_check']}.",
         f"- R4 usage: {sum(ui):,} input, {sum(uo):,} output (of which {sum(ut):,} thinking) tokens; actual cost **${cost:.2f}** (estimate before the run ${build['estimated_cost_usd']:.2f}; worst-case output ceiling ${build['worst_case_output_ceiling_usd']:.2f}). "
         f"All 1,442 at the same shape: about **${full:.2f}**.", "",
         "## 2. Thinking", "",
         f"- Thinking tokens per response: min {min(ut)}, median {int(statistics.median(ut))}, p95 {v4.pct(ut, .95)}, max {max(ut)}. **Responses that thought: {thought} of {len(ut)}** (R2: 0 of 120; Sonnet 5: 96 of 120).",
         f"- Output tokens per response (thinking included): median {int(statistics.median(uo))}, p95 {v4.pct(uo, .95)}, max {max(uo)}.",
         f"- **Responses with more than one verdict block (target 0): R4 {len(multi['r4'])}**, R2 {len(multi['r2'])}, Sonnet 5 {len(multi['s5'])}.",
         f"- `stop_reason`: R4 {dict(stops['r4'])}; R2 {dict(stops['r2'])}; Sonnet 5 {dict(stops['s5'])}.", "",
         "## 3. Outcomes by band (new parser, all three runs)", ""] + table(out) + [
         "", "R4 under the OLD first-block reading (diagnostic): verified " + str(len(first['r4']['verified'])) + ", failed " + str(len(first['r4']['quote_failures'])) +
         ", rejects " + str(len(first['r4']['rejects'])) + ", retry " + str(len(first['r4']['retry'])) + ".", "",
         "**Tolerant reading (DIAGNOSTIC ONLY; bare verdict accepted, quotes compared as word sequences ignoring punctuation and quotation marks; first block):**", ""] + table(tol) + [
         "", f"Multi-verdict confirms (counted, not write-back eligible): R4 {sum(1 for c in res['r4']['verified'] if c not in eligible['r4'])}, R2 {sum(1 for c in res['r2']['verified'] if c not in eligible['r2'])}.", "",
         "## 4. Agreement on the same 120 ids", "", "R4 against the Sonnet 5 / v3 pilot:", ""] + matrix("s5", "r4", "Sonnet 5/v3", "R4") + [
         "", "R4 against R2:", ""] + matrix("r2", "r4", "R2", "R4") + ["",
         "## 5. Desktop's labels", "",
         "Labels: Desktop's 37 baseline confirms plus R2's four extras (`n75_6de9ca59…` ok, `n75_a6293c10…` ok, `n75_65795d94…` strong, `n75_ec3940f5…` withdrawn). "
         "'Kept' means R4 confirmed it (verified) and it is not multi-verdict.", "",
         "| Label | n | R4 kept | R4 multi-verdict confirm | R4 confirm (failed check) | R4 reject | R4 retry | R2 kept | Sonnet 5 kept |", "|---|---|---|---|---|---|---|---|---|"]
    for l in ("strong", "ok", "weak", "withdrawn"):
        g = gk["r4"][l]
        R.append(f"| {l} | {sum(g.values())} | {g['kept']} | {g['multi-verdict confirm']} | {g['confirm (failed check)']} | {g['reject']} | {g['retry']} | {gk['r2'][l]['kept']} | {gk['s5'][l]['kept']} |")
    good_kept_n = {k: sum(gk[k][l]["kept"] for l in ("strong", "ok")) for k in gk}
    R += ["", f"- **Weak confirms kept:** R4 {gk['r4']['weak']['kept']} of {sum(gk['r4']['weak'].values())} (R2 {gk['r2']['weak']['kept']}, Sonnet 5 {gk['s5']['weak']['kept']}).",
          f"- **Strong or ok confirms kept (recall of good):** R4 **{good_kept_n['r4']} of {good_n}** (R2 {good_kept_n['r2']}, Sonnet 5 {good_kept_n['s5']}).",
          f"- **The withdrawn confirm (`n75_ec3940f5…`) kept by R4:** {gk['r4']['withdrawn']['kept']}.",
          f"- **R4 verified confirms with no label (Desktop must label these): {len(unl)}**: " + (", ".join(f"`{c}`" for c in unl) or "none") + ". All are in the confirms file.", "",
          "## 6. Mechanism-sentence behavior", "",
          "Words per sentence: " + "; ".join(f"{n} median {mech_s[k][1]}, max {mech_s[k][2]} (n={mech_s[k][0]})" for k, n, _f in RUNS) + ".",
          "Over-reach screen (capitalized word other than the first word, or a number, in the mechanism that appears in neither quotation): " + "; ".join(f"{n} {len(mech_s[k][3])} of {mech_s[k][0]}" for k, n, _f in RUNS) +
          ". Limits: it sees only capitalized names and numbers, misses an added claim in plain lowercase words, and flags capitalized category words that are not over-reach. It is a screen, not a judgment.",
          "R4 flagged: " + ("; ".join(f"`{c}`: {', '.join(t)}" for c, t in mech_s['r4'][3]) or "none") + ".", "",
          "## 7. Output behavior", "",
          "- Format deviations: " + "; ".join(f"{n} {len(deviations(k))}" for k, n, _f in RUNS) + ". R4: " + ("; ".join(f"`{c}` {d}" for c, d in deviations('r4')) or "none") + ".",
          "- Reject reasons: " + "; ".join(f"{n} {dict(reasons(k)[0])}" for k, n, _f in RUNS) + ". R4 by band: " + "; ".join(f"{b}: {reasons('r4')[1][b]}" for b in BANDS) + ".",
          "- Did R4 copy Example C's wording? Shared 5-word sequences: " + ("none in any confirm." if not copies else "; ".join(f"`{c}`: {n}" for c, n in copies) + "."),
          f"- Retry list (R4): {res['r4']['retry'] or 'none'}.", "",
          f"### needs_desktop_review (R4): {len(res['r4']['needs_desktop_review'])}", ""]
    for r in res["r4"]["needs_desktop_review"]:
        R.append(f"- `{r['custom_id']}`: {r['first_verdict']} then {r['last_verdict']} ({r['block_count']} blocks), counted as {r['counted_as']}. Earlier text: \"{(r['earlier_text'] or '')[:400]}\"")
    if not res["r4"]["needs_desktop_review"]:
        R.append("None: every R4 response has one verdict block.")
    R += ["", "## 8. Files", "", f"- `{conf.name}`, `{resj.name}`, `resonance_new75_pilot_raw_results_v41_sonnet55_high_2026-10.jsonl`, `resonance_new75_pilot_requests_v41_sonnet55_high.json`, "
          "`resonance_new75_pilot_v41_build_2026-10-12.json`, `resonance_new75_preflight_v41_2026-10-12.json`"]
    rep.write_text("\n".join(R) + "\n", encoding="utf-8")
    print("\n".join(R))
    return 0


if __name__ == "__main__":
    sys.exit(main())
