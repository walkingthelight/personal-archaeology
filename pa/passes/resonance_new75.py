"""Resonance for the 75 new orphan-essay cards: one call per candidate pair, Shape B with
the quote-required v3 prompt (Part 9, Addendum 3).

The model must back every confirm with a verbatim quotation from each card's Detailed Description (`quote_a` from the
first card shown, `quote_b` from the second) and give a `reject_reason` on every reject. This module parses those
fields (`pa/passes/resonance_quotes.py`) and checks the quotations mechanically against the Detailed Descriptions that
were sent (the same extraction function builds the request and verifies the answer). Only `verified` confirms count as
confirms; the others (`quote-unverified`, `quotes-swapped`, `invalid-length`, `identical-quotes`) are kept in a separate
list, not discarded and not treated as rejects. A response with no parseable verdict, a confirm missing its mechanism or
either quote, or a truncated response (`stop_reason: max_tokens`) goes to the `retry` list; nothing defaults to reject.
A reject with a missing or unrecognized reason is a valid reject recorded as `unspecified`.

Request-building (the prompt file, the card text) stays in py scripts/resonance_shapeb_build_requests.py; nothing is
submitted until Carlos says go, after Desktop reads the dry-run report and the sample payloads.

Status: active

Project: Personal Archaeology shared layer (pa/)
Needs: ANTHROPIC_API_KEY
"""
import json

from pa import cardtext, paths
from pa.batch import runner
from pa.batch.spec import PassSpec
from pa.passes import resonance_quotes as rq
from pa.passes.resonance import parse_shape_b

SPEC = PassSpec(name="resonance_new75", data_dir=paths.ARCHIVE_INDEX, poll_interval=60,
                parse=lambda text: parse_shape_b(text))


def card_texts_for(members, read=None):
    """Quotable text (the Detailed Description that the request carried) for each member card."""
    read = read or (lambda p: (paths.CATALOG / p).read_text(encoding="utf-8"))
    return [cardtext.quotable_text(read(m)) for m in members]


def parse_pair(text, unit_info, truncated=False, output_tokens=None, card_texts=None, reading="last"):
    """-> (links, problems, record). `links` holds only a verified confirm; `problems` non-empty means the call goes to
    the retry list; `record` has verdict, reject_reason, quotes and (for a confirm) the classification.

    `reading="last"` is the production reading (Addendum 11): the last complete verdict block counts, a response with more than
    one verdict block is flagged `multi_verdict`, and a multi-verdict confirm is not write-back eligible (`write_back_eligible`
    False; it stays in the confirm counts and goes to `needs_desktop_review`). `reading="first"` is the old first-block
    reading, kept as a diagnostic only."""
    f = rq.parse_v3(text) if reading == "last" else {**rq.parse_v3_first_block(text), **rq.parse_v3_multi_fields(text)}
    problems = list(f["problems"])
    if truncated:
        problems = [f"stop_reason=max_tokens -- output_tokens={output_tokens}/{unit_info.get('max_tokens')}"] + problems
    record = {"verdict": f["verdict"], "reject_reason": f["reject_reason"], "confidence": f["confidence"],
              "shared_mechanism": f["shared_mechanism"], "quote_a": f["quote_a"], "quote_b": f["quote_b"],
              "classification": None, "classification_detail": None, "reading": reading,
              "multi_verdict": f.get("multi_verdict", False), "first_verdict": f.get("first_verdict"),
              "last_verdict": f.get("last_verdict"), "block_count": f.get("block_count"), "earlier_text": f.get("earlier_text")}
    links = []
    if f["verdict"] == "confirm" and not problems:
        texts = card_texts if card_texts is not None else card_texts_for(unit_info["members"])
        c = rq.classify(f["quote_a"], f["quote_b"], texts[0], texts[1])
        record["classification"], record["classification_detail"] = c["classification"], c
        if c["classification"] == "verified":
            record["write_back_eligible"] = not record["multi_verdict"]
            a, b = unit_info["members"]
            links.append({"card_a": a, "card_b": b, "shared_mechanism": f["shared_mechanism"], "confidence": f["confidence"],
                          "quote_a": f["quote_a"], "quote_b": f["quote_b"]})
    return links, problems, record


def _thinking_tokens(usage):
    d = getattr(usage, "output_tokens_details", None)
    return getattr(d, "thinking_tokens", None) if d is not None else None


def review_list(parsed):
    """Responses with more than one verdict block (Addendum 11, K1): both verdicts and the text before the last block, for
    Desktop. A multi-verdict confirm is not write-back eligible; a multi-verdict reject counts as a reject and is listed."""
    return [{"custom_id": c, "first_verdict": r["first_verdict"], "last_verdict": r["last_verdict"], "block_count": r["block_count"],
             "counted_as": ("confirm (multi-verdict)" if r["verdict"] == "confirm" and r["confirmed"] else r["verdict"] or "retry"),
             "write_back_eligible": False, "earlier_text": r["earlier_text"], "problems": r["problems"]}
            for c, r in sorted(parsed.items()) if r.get("multi_verdict")]


def summarize(parsed, errors=()):
    """The result lists from parsed records (shared by the live fetch and the re-parse of saved raw results)."""
    retry = sorted(c for c, r in parsed.items() if r["problems"])
    retry += sorted(e["custom_id"] for e in errors if e["type"] != "not_in_manifest" and e["custom_id"] not in retry)
    clean = {c: r for c, r in parsed.items() if not r["problems"]}
    verified = sorted(c for c, r in clean.items() if r["confirmed"])
    return {"parsed": parsed, "errors": list(errors), "retry": retry, "verified": verified,
            "quote_failures": sorted(c for c, r in clean.items() if r["verdict"] == "confirm" and not r["confirmed"]),
            "rejects": sorted(c for c, r in clean.items() if r["verdict"] == "reject"),
            "audit": rq.audit(parsed, {c: r["shorter_detail_len"] for c, r in parsed.items()}),
            "write_back_eligible": [c for c in verified if not parsed[c].get("multi_verdict")],
            "needs_desktop_review": review_list(parsed)}


def record_from_raw(custom_id, result, info, texts, reading="last"):
    """One saved raw batch result (the `result` object of a results line) -> the parsed record used by fetch. None when the
    request did not succeed."""
    if result["type"] != "succeeded":
        return None
    msg = result["message"]
    text = "".join(b.get("text", "") for b in msg["content"] if b["type"] == "text")
    links, problems, record = parse_pair(text, info, truncated=msg["stop_reason"] == "max_tokens",
                                         output_tokens=msg["usage"]["output_tokens"], card_texts=texts, reading=reading)
    u = msg["usage"]
    return {"members": info["members"], "card_uids": info.get("card_uids"), "similarity": info.get("similarity"),
            "similarity_band": info.get("similarity_band"), "shorter_detail_len": min(len(t) for t in texts),
            "confirmed": bool(links), "links": links, "problems": problems, "stop_reason": msg["stop_reason"],
            **record, "usage": {"input_tokens": u["input_tokens"], "output_tokens": u["output_tokens"],
                                "thinking_tokens": (u.get("output_tokens_details") or {}).get("thinking_tokens")}}


def reparse_lines(lines, manifest, reading="last", read_card=None):
    """Parse saved raw-result lines (JSON strings) with the given reading. -> the same result dict as a live fetch."""
    parsed, errors = {}, []
    for line in lines:
        if not line.strip():
            continue
        r = json.loads(line)
        cid = r["custom_id"]
        info = manifest.get(cid)
        if info is None:
            errors.append({"custom_id": cid, "type": "not_in_manifest"})
            continue
        rec = record_from_raw(cid, r["result"], info, card_texts_for(info["members"], read=read_card), reading)
        if rec is None:
            errors.append({"custom_id": cid, "type": r["result"]["type"]})
        else:
            parsed[cid] = rec
    return summarize(parsed, errors)


def reparse(raw_jsonl, manifest, reading="last", read_card=None):
    """Parse a saved raw-results file with the given reading. -> the same result dict as a live fetch."""
    return reparse_lines(open(raw_jsonl, encoding="utf-8"), manifest, reading, read_card)


def _sha(text):
    import hashlib
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def fetch(spec=SPEC, poll_interval=None, no_wait=False, client=None, out=print, sleep=None, read_card=None):
    def handle(acc, custom_id, result_type, message, manifest):
        acc.setdefault("parsed", {})
        acc.setdefault("errors", [])
        info = manifest.get(custom_id)
        if info is None:
            acc["errors"].append({"custom_id": custom_id, "type": "not_in_manifest"})
            return
        if result_type != "succeeded":
            acc["errors"].append({"custom_id": custom_id, "type": result_type})
            return
        text = runner.message_text(message)
        texts = card_texts_for(info["members"], read=read_card)
        links, problems, record = parse_pair(text, info, truncated=message.stop_reason == "max_tokens",
                                             output_tokens=message.usage.output_tokens, card_texts=texts)
        changed = [ssha != rq_sha for ssha, rq_sha in zip(info.get("quote_text_sha256") or [], [_sha(t) for t in texts])
                   if info.get("quote_text_sha256")]
        acc["parsed"][custom_id] = {
            "members": info["members"], "card_uids": info.get("card_uids"), "similarity": info.get("similarity"),
            "similarity_band": info.get("similarity_band"), "shorter_detail_len": min(len(t) for t in texts),
            "confirmed": bool(links), "links": links, "problems": problems, "stop_reason": message.stop_reason,
            "card_text_changed_since_request": any(changed), **record,
            "usage": {"input_tokens": message.usage.input_tokens, "output_tokens": message.usage.output_tokens,
                      "thinking_tokens": _thinking_tokens(message.usage)},
        }

    def finish(acc, manifest, state, out):
        parsed, errors = acc.get("parsed", {}), acc.get("errors", [])
        result = summarize(parsed, errors)
        retry, verified, quote_failures, rejects = result["retry"], result["verified"], result["quote_failures"], result["rejects"]
        report, review, eligible = result["audit"], result["needs_desktop_review"], result["write_back_eligible"]
        out(f"\nSucceeded + parsed: {len(parsed)} / {len(manifest)}")
        out(f"Errored calls: {len(errors)}")
        out(f"Verified confirms: {len(verified)} ({len(verified) - len(eligible)} multi-verdict, not write-back eligible)   "
            f"Confirms failing the quote check: {len(quote_failures)}   Rejects: {len(rejects)}")
        out(f"Responses with more than one verdict block: {len(review)}")
        out(f"Confirm classifications: {report['classifications']}   Reject reasons: {report['reject_reasons']}")
        out(f"Retry list (no parseable verdict / confirm missing mechanism or a quote / truncated / errored): {len(retry)}")
        for c in retry:
            out(f"  {c}")
        spec.parsed_path.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
        out(f"\nWrote {spec.parsed_path}")
        return result

    kwargs = {} if sleep is None else {"sleep": sleep}
    return runner.fetch_custom(spec, handle, finish, poll_interval=poll_interval, no_wait=no_wait,
                               client=client, out=out, **kwargs)
