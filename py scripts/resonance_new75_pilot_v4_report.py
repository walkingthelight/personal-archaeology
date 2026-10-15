#!/usr/bin/env python3
"""Report for the Sonnet 5.5 + v4 pilot (R2) against the Sonnet 5 + v3 pilot (Addendum 10, section 6). REPORT ONLY: no API call
(the raw results are read from files), no card or index is changed, the production parser is not changed.

Strict reading = the production parser as built (`pa/passes/resonance_new75.py`, current quote normalization). The TOLERANT reading
is a diagnostic only and is labeled so in the output: (a) a bare `reject` / `confirm` first line without the `verdict:` label is
accepted; (b) a quote matches if its words, ignoring punctuation, quotation marks and Markdown, form a contiguous word sequence in the
Detailed Description that was sent. A third diagnostic reading, FINAL-VERDICT (added after R2 showed it: Sonnet 5.5 sometimes writes a
confirm and then withdraws it in a second `verdict:` block in the same response), applies (a) and (b) to the LAST verdict block only.
The production parser reads the first verdict, so those responses count as confirms in the strict reading.

Inputs (Archive Index/): resonance_new75_pilot_results_v3_2026-10.json + raw jsonl (baseline), resonance_new75_pilot_results_v4_sonnet55_2026-10.json
+ raw jsonl (R2), resonance_new75_pilot_desktop_labels_2026-10-12.json, resonance_new75_pilot_v4_build_2026-10-12.json.
Outputs: resonance_new75_pilot_report_v4_sonnet55_2026-10.md, resonance_new75_pilot_confirms_v4_sonnet55_2026-10.md.

Usage:
    python3 resonance_new75_pilot_v4_report.py [--force]

Project: Personal Archaeology — resonance batch runs
Status: active (report only)
Needs: stdlib only (imports pa.passes; ANTHROPIC_API_KEY is not used, no API call)
"""
import argparse
import collections
import json
import re
import statistics
import sys
import unicodedata
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # repo root, for `pa`
from pa import paths  # noqa: E402
from pa.passes import resonance_new75 as r75  # noqa: E402
from pa.passes import resonance_quotes as rq  # noqa: E402

AI = paths.ARCHIVE_INDEX
BANDS = ("0.65+", "0.60-0.65", "0.55-0.60", "0.50-0.55")
CATS = ("confirm (verified)", "confirm (failed check)", "reject", "retry")
EXAMPLE_C = {
    "mechanism": "Both say a painful feeling came out as anger and was recognized as something else (grief, fear) only afterward.",
    "quote_a": "Anger was the only thing that came out of me that night, though what I actually felt was grief.",
    "quote_b": "I snapped at the cashier, and only later did I see it had been fear, not irritation.",
}


# ---------------------------------------------------------------- tolerant reading (diagnostic only)

def words(s):
    s = unicodedata.normalize("NFKC", rq.strip_markdown(s)).lower()
    return re.sub(r"[^\w\s]|_", " ", s).split()


def contains_words(text, quote):
    q, t = words(quote), words(text)
    n = len(q)
    return n > 0 and any(t[i:i + n] == q for i in range(len(t) - n + 1))


def parse_tolerant(text):
    """-> dict(verdict, mechanism, quote_a, quote_b, reason) or None when no verdict can be read even tolerantly."""
    first = next((l.strip().lower().rstrip(".:") for l in text.splitlines() if l.strip()), "")
    m = rq.VERDICT_RE.search(text)
    verdict = m.group(1).lower() if m else (first if first in ("confirm", "reject") else None)
    if verdict is None:
        return None
    g = lambda rx: (rx.search(text).group(1).strip() if rx.search(text) else None)  # noqa: E731
    return {"verdict": verdict, "mechanism": g(rq.MECHANISM_RE), "quote_a": g(rq.QUOTE_A_RE), "quote_b": g(rq.QUOTE_B_RE),
            "reason": g(rq.REASON_RE)}


def verdict_blocks(text):
    """Number of `verdict:` lines in a response (more than one = the model revised itself in the same response)."""
    return len(rq.VERDICT_RE.findall(text))


def last_block(text):
    """The response from its last `verdict:` line on (the whole response when there is none)."""
    ms = list(rq.VERDICT_RE.finditer(text))
    return text[ms[-1].start():] if ms else text


def tolerant_outcome(text, texts):
    p = parse_tolerant(text)
    if p is None:
        return "retry"
    if p["verdict"] == "reject":
        return "reject"
    if not (p["mechanism"] and p["quote_a"] and p["quote_b"]):
        return "retry"
    a, b = p["quote_a"], p["quote_b"]
    ok = (8 <= len(words(a)) <= 50 and 8 <= len(words(b)) <= 50 and words(a) != words(b)
          and contains_words(texts[0], a) and contains_words(texts[1], b))
    return "confirm (verified)" if ok else "confirm (failed check)"


# ---------------------------------------------------------------- mechanism-sentence screen

TOKEN_RE = re.compile(r"\b(?:[A-Z][\w'-]+|\d[\d,.]*)\b")


def overreach_tokens(mechanism, quote_a, quote_b):
    """Capitalized words (not the first word of the sentence) and numbers in the mechanism that appear in neither quotation.
    Limits: it cannot see unnamed over-reach (an added claim in lowercase words), flags proper nouns that are just capitalized
    category words, and misses a name that happens to occur in the other quotation."""
    seen = set(words(quote_a)) | set(words(quote_b))
    toks = TOKEN_RE.findall(mechanism or "")
    first = (mechanism or "").split(" ")[0]
    out = []
    for t in toks:
        if t == first:
            continue
        if t.lower().strip("-',.") not in seen and all(w not in seen for w in words(t)):
            out.append(t)
    return out


def ngrams(ws, n=5):
    return {tuple(ws[i:i + n]) for i in range(len(ws) - n + 1)}


def copied_from_example_c(rec):
    c = set()
    for k in ("mechanism", "quote_a", "quote_b"):
        c |= ngrams(words(EXAMPLE_C[k]))
    mine = set()
    for k in ("shared_mechanism", "quote_a", "quote_b"):
        mine |= ngrams(words(rec.get(k) or ""))
    return len(c & mine)


def pct(vals, p):
    s = sorted(vals)
    return s[min(len(s) - 1, int(round(p * (len(s) - 1))))] if s else None


def title(path):
    return path.rsplit("/", 1)[-1][:-3]


def load_run(parsed_name, raw_name):
    res = json.loads((AI / parsed_name).read_text(encoding="utf-8"))
    raw = {}
    for l in (AI / raw_name).open(encoding="utf-8"):
        if l.strip():
            r = json.loads(l)
            raw[r["custom_id"]] = r["result"]
    return res, raw


def raw_text(res):
    if res["type"] != "succeeded":
        return ""
    return "".join(b.get("text", "") for b in res["message"]["content"] if b["type"] == "text")


def strict_outcome(res, c):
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
    rep_path = AI / "resonance_new75_pilot_report_v4_sonnet55_2026-10.md"
    conf_path = AI / "resonance_new75_pilot_confirms_v4_sonnet55_2026-10.md"
    if (rep_path.exists() or conf_path.exists()) and not args.force:
        print("refusing to overwrite (use --force)")
        return 1
    base, braw = load_run("resonance_new75_pilot_results_v3_2026-10.json", "resonance_new75_pilot_raw_results_v3_2026-10.jsonl")
    r2, rraw = load_run("resonance_new75_pilot_results_v4_sonnet55_2026-10.json", "resonance_new75_pilot_raw_results_v4_sonnet55_2026-10.jsonl")
    labels = json.loads((AI / "resonance_new75_pilot_desktop_labels_2026-10-12.json").read_text(encoding="utf-8"))
    build = json.loads((AI / "resonance_new75_pilot_v4_build_2026-10-12.json").read_text(encoding="utf-8"))
    manifest = json.loads((AI / "resonance_new75_manifest_v3_full.json").read_text(encoding="utf-8"))
    ids = sorted(braw)
    assert set(ids) == set(rraw), "the two runs cover different custom_ids"
    band_of = {c: manifest[c]["similarity_band"] for c in ids}
    texts = {c: r75.card_texts_for(manifest[c]["members"]) for c in ids}

    strict = {"base": {c: strict_outcome(base, c) for c in ids}, "r2": {c: strict_outcome(r2, c) for c in ids}}
    tol = {"base": {c: tolerant_outcome(raw_text(braw[c]), texts[c]) for c in ids},
           "r2": {c: tolerant_outcome(raw_text(rraw[c]), texts[c]) for c in ids}}
    fin = {"base": {c: tolerant_outcome(last_block(raw_text(braw[c])), texts[c]) for c in ids},
           "r2": {c: tolerant_outcome(last_block(raw_text(rraw[c])), texts[c]) for c in ids}}
    multi = {k: [c for c in ids if verdict_blocks(raw_text(raw[c])) > 1] for k, raw in (("base", braw), ("r2", rraw))}

    def table(rows, label):
        out = [f"| Band | " + " | ".join(f"Sonnet 5/v3 {k}" for k in CATS) + " | " + " | ".join(f"R2 {k}" for k in CATS) + " |",
               "|---|" + "---|" * (2 * len(CATS))]
        for b in list(BANDS) + ["All"]:
            cs = [c for c in ids if b == "All" or band_of[c] == b]
            out.append(f"| {b} | " + " | ".join(str(sum(rows['base'][c] == k for c in cs)) for k in CATS) + " | "
                       + " | ".join(str(sum(rows['r2'][c] == k for c in cs)) for k in CATS) + " |")
        return out

    # ---- usage and cost
    def usage(raw):
        i = [raw[c]["message"]["usage"]["input_tokens"] for c in ids if raw[c]["type"] == "succeeded"]
        o = [raw[c]["message"]["usage"]["output_tokens"] for c in ids if raw[c]["type"] == "succeeded"]
        return i, o

    ri, ro = usage(rraw)
    pr = build["prices"]
    cost = lambda i, o: (sum(i) / 1e6 * pr["input_per_mtok"] + sum(o) / 1e6 * pr["output_per_mtok"]) * pr["batch_factor"]  # noqa: E731
    full_n = 1442
    full_cost = cost([sum(ri) / len(ri) * full_n], [sum(ro) / len(ro) * full_n])

    # ---- agreement
    cats4 = CATS
    mat = collections.Counter((strict["base"][c], strict["r2"][c]) for c in ids)
    mat_t = collections.Counter((tol["base"][c], tol["r2"][c]) for c in ids)
    mat_f = collections.Counter((fin["base"][c], fin["r2"][c]) for c in ids)

    def matrix(m):
        o = ["| Sonnet 5/v3 \\ R2 | " + " | ".join(cats4) + " |", "|---|" + "---|" * len(cats4)]
        for a in cats4:
            o.append(f"| {a} | " + " | ".join(str(m[(a, b)]) for b in cats4) + " |")
        return o

    # ---- labels
    lab = {}
    for grp in ("verified", "failed_quote_check"):
        for c, v in labels[grp].items():
            lab[c] = v["label"]
    join = {k: collections.Counter() for k in ("strong", "ok", "weak")}
    for c, l in lab.items():
        join[l][strict["r2"][c]] += 1
    joinf = {k: collections.Counter() for k in ("strong", "ok", "weak")}
    for c, l in lab.items():
        joinf[l][fin["r2"][c]] += 1
    r2_ver = [c for c in ids if strict["r2"][c] == "confirm (verified)"]
    labeled_ver = [c for c in r2_ver if c in lab]
    weak_ver = [c for c in labeled_ver if lab[c] == "weak"]
    unlabeled_conf = [c for c in ids if rraw[c]["type"] == "succeeded" and c not in lab
                      and r2["parsed"].get(c, {}).get("verdict") == "confirm"]

    # ---- mechanism sentences
    def mech_stats(res):
        ms = [(c, r["shared_mechanism"], r["quote_a"], r["quote_b"]) for c, r in res["parsed"].items()
              if r.get("verdict") == "confirm" and r.get("shared_mechanism")]
        wc = [len(m.split()) for _, m, _, _ in ms]
        flagged = [(c, overreach_tokens(m, a, b)) for c, m, a, b in ms]
        flagged = [(c, t) for c, t in flagged if t]
        return {"n": len(ms), "median": statistics.median(wc) if wc else None, "max": max(wc) if wc else None,
                "flagged": flagged}

    ms_b, ms_r = mech_stats(base), mech_stats(r2)

    def thinking(raw):
        t = [raw[c]["message"]["usage"].get("output_tokens_details", {}).get("thinking_tokens") or 0 for c in ids if raw[c]["type"] == "succeeded"]
        return sum(t), sum(1 for x in t if x)

    # ---- output behaviour
    def behaviour(res, raw):
        stops = collections.Counter(raw[c]["message"]["stop_reason"] if raw[c]["type"] == "succeeded" else raw[c]["type"] for c in ids)
        dev = []
        keys = ("verdict", "shared_mechanism", "quote_a", "quote_b", "reject_reason", "confidence")
        for c in ids:
            t = raw_text(raw[c])
            lines = [l for l in t.splitlines() if l.strip()]
            if lines and not rq.VERDICT_RE.search(t):
                dev.append((c, "no verdict: label (first line: %r)" % lines[0][:40]))
            extra = [l for l in lines if not re.match(r"^\s*(%s):" % "|".join(keys), l)]
            if extra and rq.VERDICT_RE.search(t):
                dev.append((c, "extra lines: %r" % extra[0][:60]))
        reasons = collections.Counter(r.get("reject_reason") or "unspecified" for r in res["parsed"].values() if r.get("verdict") == "reject")
        by_band = {b: collections.Counter(r.get("reject_reason") or "unspecified" for c, r in res["parsed"].items()
                                          if r.get("verdict") == "reject" and band_of[c] == b) for b in BANDS}
        return stops, dev, reasons, by_band

    b_stops, b_dev, b_reasons, b_rband = behaviour(base, braw)
    r_stops, r_dev, r_reasons, r_rband = behaviour(r2, rraw)
    copies = [(c, copied_from_example_c(r)) for c, r in r2["parsed"].items() if r.get("verdict") == "confirm"]
    copies = [(c, n) for c, n in copies if n]

    # ---- confirms file
    def cblock(c):
        r = r2["parsed"][c]
        tag = "also in baseline" if strict["base"][c].startswith("confirm") else "new"
        s = (f"### `{c}` | {band_of[c]} | similarity {r['similarity']} | confidence {r.get('confidence')} | **{r.get('classification')}** | `{tag}`"
             + (f" | Desktop label: {lab[c]}" if c in lab else "") + "\n\n"
             f"- **A:** {title(r['members'][0])}\n- **B:** {title(r['members'][1])}\n- **Mechanism:** {r.get('shared_mechanism')}\n"
             f"- **quote_a:** \"{r.get('quote_a')}\"\n- **quote_b:** \"{r.get('quote_b')}\"\n")
        if c in multi["r2"]:
            tail = raw_text(rraw[c])
            after = tail[tail.find("\n\n") + 2:] if "\n\n" in tail else tail
            s += f"- **Self-corrected in the same response (final-verdict reading: {fin['r2'][c]}).** The rest of the response reads: \"{after.strip()[:600]}\"\n"
        for side, f in ((r.get("classification_detail") or {}).get("failed") or {}).items():
            s += f"- Quote {side.upper()} not found; closest passage (similarity {f['similarity']}): \"{f['closest_passage'].strip()}\"\n"
        return s + "\n"

    r2_conf = sorted((c for c in ids if r2["parsed"].get(c, {}).get("verdict") == "confirm"), key=lambda c: (BANDS.index(band_of[c]), -manifest[c]["similarity"]))
    C = ["# R2 confirms (Sonnet 5.5 + v4 prompt), pilot of 120 of 1,442 requests", "",
         "For Desktop's read. Every R2 confirm in full, tagged `also in baseline` (the Sonnet 5 / v3 pilot confirmed it too) or `new`, with Desktop's label where one exists. "
         "Then every pair where R2 and the baseline disagree. Only Desktop judges whether the quotes support the mechanism.", "",
         f"## All R2 confirms ({len(r2_conf)})", ""] + [cblock(c) for c in r2_conf]
    dis = [c for c in ids if strict["base"][c] != strict["r2"][c]]
    C += [f"## Pairs where R2 and the baseline disagree, strict reading ({len(dis)})", ""]
    for c in sorted(dis, key=lambda c: (BANDS.index(band_of[c]), -manifest[c]["similarity"])):
        m = manifest[c]
        C.append(f"- `{c}` | {band_of[c]} | {m['similarity']} | baseline: {strict['base'][c]} | R2: {strict['r2'][c]} | "
                 f"{title(m['members'][0])} / {title(m['members'][1])}" + (f" | label {lab[c]}" if c in lab else ""))
    conf_path.write_text("\n".join(C) + "\n", encoding="utf-8")

    # ---- report
    R = ["# Pilot report, Sonnet 5.5 + v4 prompt (R2) vs Sonnet 5 + v3 (Addendum 10)", "",
         "**Plain statement:** this is 120 of the 1,442 requests, band-balanced (30 per band), not a random sample of the full set. Differences of a few pairs are within noise. "
         "Model and prompt changed together in R2, so a difference cannot be credited to one or the other. Nothing was written back; the full set was not submitted; the production parser is unchanged.", "",
         "## 1. Model facts and cost", "",
         f"- Model `{build['model']}` (global `models.SONNET` since 2026-10-12; baseline `{build['baseline_model']}` is `models.SONNET_5`). Prices ${pr['input_per_mtok']:.2f} input / ${pr['output_per_mtok']:.2f} output per million tokens, "
         f"Batch API {pr['batch_factor']:.0%} of list. Source: {pr['source']}. Adaptive thinking, effort medium, max_tokens 8192, no cache_control (same as the baseline).",
         f"- v4 prompt `{build['prompt_file']}`: SHA-256 `{build['prompt_sha256']}`, {build['prompt_chars']:,} characters. Request diff vs the baseline file: {build['diff_check']}.",
         f"- R2 usage: {sum(ri):,} input and {sum(ro):,} output tokens; actual cost **${cost(ri, ro):.2f}** (estimate before the run: ${build['estimated_cost_usd']:.2f}). "
         f"The same shape for all {full_n}: ({sum(ri) / len(ri):,.0f} input, {sum(ro) / len(ro):,.0f} output per request) x {full_n} = about **${full_cost:.2f}**.",
         "- Scripts that use `models.SONNET` (they now build for Sonnet 5.5 if re-run): " + ", ".join(f"`{s.split('/')[-1]}`" for s in build["scripts_using_models_SONNET"]) + ".", "",
         "## 2. Outcomes by band", "", "**Strict (production parser):**", ""] + table(strict, "strict") + [
         "", "**Tolerant reading (DIAGNOSTIC ONLY, not the production parser):** a bare verdict line is accepted and quotes are compared as word sequences ignoring punctuation, quotation marks and Markdown.", ""] + table(tol, "tolerant") + [
         "", f"**Final-verdict reading (DIAGNOSTIC ONLY; also tolerant):** where a response holds more than one `verdict:` block, only the last counts. "
         f"Responses with more than one verdict block: Sonnet 5/v3 {len(multi['base'])}, **R2 {len(multi['r2'])}** (R2: " + ", ".join(f"`{c}`" for c in multi['r2']) + "). "
         "The production parser reads the first block, so a confirm that the model withdrew further down still counts as a confirm in the strict table above.", ""] + table(fin, "final") + [
         "", "## 3. Agreement with the baseline on the same 120 ids", "", "Strict:", ""] + matrix(mat) + ["", "Tolerant (diagnostic):", ""] + matrix(mat_t) + ["", "Final-verdict (diagnostic):", ""] + matrix(mat_f) + [
         "", "## 4. Desktop's labels", "",
         "The baseline's 37 confirms (33 verified, 4 failed-quote) carry Desktop's labels (strong, ok, weak). For each label: what R2 did with the same pair (strict).", "",
         "| Label | n | R2 confirm (verified) | R2 confirm (failed check) | R2 reject | R2 retry |", "|---|---|---|---|---|---|"]
    for l in ("strong", "ok", "weak"):
        j = join[l]
        R.append(f"| {l} | {sum(j.values())} | {j['confirm (verified)']} | {j['confirm (failed check)']} | {j['reject']} | {j['retry']} |")
    wk_n, sok_n = sum(join['weak'].values()), sum(join['strong'].values()) + sum(join['ok'].values())
    wk_kept, sok_kept = join['weak']['confirm (verified)'], join['strong']['confirm (verified)'] + join['ok']['confirm (verified)']
    R += ["", "Same join under the **final-verdict reading (diagnostic)**:", "", "| Label | n | R2 confirm (verified) | R2 confirm (failed check) | R2 reject | R2 retry |", "|---|---|---|---|---|---|"]
    for l in ("strong", "ok", "weak"):
        j = joinf[l]
        R.append(f"| {l} | {sum(j.values())} | {j['confirm (verified)']} | {j['confirm (failed check)']} | {j['reject']} | {j['retry']} |")
    R += ["", f"- **Weak confirms kept (verified):** {wk_kept} of {wk_n}. **Strong or ok confirms kept (verified):** {sok_kept} of {sok_n}.",
          f"- **Verified weak share among R2's verified confirms, where labeled:** {len(weak_ver)} of {len(labeled_ver)} labeled "
          f"({len(r2_ver)} R2 verified confirms in all; {len(r2_ver) - len(labeled_ver)} are unlabeled). "
          f"Under the final-verdict reading: weak kept {joinf['weak']['confirm (verified)']} of {sum(joinf['weak'].values())}, strong or ok kept "
          f"{joinf['strong']['confirm (verified)'] + joinf['ok']['confirm (verified)']} of {sum(joinf['strong'].values()) + sum(joinf['ok'].values())}.",
          f"- **R2 confirms with no label (Desktop must label these):** {len(unlabeled_conf)}: " + (", ".join(f"`{c}`" for c in unlabeled_conf) or "none") + ". All are in the confirms file.", "",
          "## 5. Mechanism-sentence behavior", "",
          f"- Words per mechanism sentence: Sonnet 5/v3 median {ms_b['median']}, max {ms_b['max']} (n={ms_b['n']}); R2 median {ms_r['median']}, max {ms_r['max']} (n={ms_r['n']}).",
          f"- Over-reach screen (capitalized word other than the first word, or a number, in the mechanism that appears in neither quotation): Sonnet 5/v3 {len(ms_b['flagged'])} of {ms_b['n']} sentences; "
          f"R2 {len(ms_r['flagged'])} of {ms_r['n']}. Rule and limits: it sees only capitalized names and numbers, so it misses an added claim in plain lowercase words, "
          "and it flags capitalized category words that are not over-reach. It is a screen, not a judgment.",
          "- R2 flagged: " + ("; ".join(f"`{c}`: {', '.join(t)}" for c, t in ms_r["flagged"]) or "none") + ".", "",
          "## 6. Output behavior", "",
          f"- Output tokens per response (thinking included): Sonnet 5/v3 median {int(statistics.median(usage(braw)[1]))}, p95 {pct(usage(braw)[1], .95)}, max {max(usage(braw)[1])}; "
          f"R2 median {int(statistics.median(ro))}, p95 {pct(ro, .95)}, max {max(ro)}.",
          f"- **Thinking tokens (from `usage.output_tokens_details`):** Sonnet 5/v3 {thinking(braw)[0]:,} thinking tokens, {thinking(braw)[1]} of 120 responses thought; "
          f"**R2 {thinking(rraw)[0]:,}, {thinking(rraw)[1]} of 120.** With adaptive thinking at effort medium, Sonnet 5.5 did not think on any request, so R2 is effectively a no-thinking run. "
          f"Its visible output carries what looks like reasoning ('Wait, ...', 'Correction: ...') in {len(multi['r2'])} responses that then reverse or restate the verdict (above).",
          f"- `stop_reason` counts: Sonnet 5/v3 {dict(b_stops)}; **R2 {dict(r_stops)}** (`refusal` is counted when it occurs; any such response goes to the retry list).",
          f"- Format deviations: Sonnet 5/v3 {len(b_dev)} ({'; '.join(sorted({d for _, d in b_dev})[:3]) or 'none'}); R2 {len(r_dev)} ({'; '.join(sorted({d for _, d in r_dev})[:3]) or 'none'}).",
          f"- Reject reasons: Sonnet 5/v3 {dict(b_reasons)}; R2 {dict(r_reasons)}. By band, R2: " + "; ".join(f"{b}: {dict(r_rband[b])}" for b in BANDS) + ".",
          f"- Did R2 copy Example C's wording? Shared 5-word sequences with Example C's mechanism or quotes: " + ("none in any confirm." if not copies else "; ".join(f"`{c}`: {n}" for c, n in copies) + "."), "",
          "## 7. Files", "", f"- `{conf_path.name}`", "- `resonance_new75_pilot_results_v4_sonnet55_2026-10.json`, `resonance_new75_pilot_raw_results_v4_sonnet55_2026-10.jsonl`",
          "- `resonance_new75_pilot_requests_v4_sonnet55.json`, `resonance_new75_pilot_v4_build_2026-10-12.json`"]
    rep_path.write_text("\n".join(R) + "\n", encoding="utf-8")
    print("\n".join(R))
    return 0


if __name__ == "__main__":
    sys.exit(main())
