"""Resonance review for the vlog Summary cards: one call per candidate pair, with the signed-off vlog review prompt
(`Briefs and Documentation/Vlog Resonance Review Prompt - DRAFT for sign-off.md`, signed off 2026-11-30).

An item is a PASSAGE (one Part of a vlog Summary card: its summary plus the transcript text between the Part's span
anchors, key `<card uid>#p<N>`) or a CARD (an existing Essays / Fiction idea card, key = its Catalog path). The model
must back every confirm with one verbatim quotation from each item; for a passage the quotation is checked against the
transcript text that was sent, for a card against its Detailed Description (same function that built the request).
Parsing and the quote classification are the ones the idea-card resonance passes use (`resonance_new75.parse_pair`,
`resonance_quotes`); a response with no parseable verdict, a confirm missing a field, or a truncated response goes to
the retry list and nothing defaults to reject.

Request-building lives in py scripts/vlog_resonance_build_requests.py. Results are NOT written into the existing
card-to-card registry; they land in `Archive Index/vlog_resonance/vlog_resonance_parsed.json`.

Status: active (new 2026-11-30)

Project: Personal Archaeology shared layer (pa/)
Needs: ANTHROPIC_API_KEY
"""
import json
import re

from pa import cardtext, paths
from pa.batch import runner
from pa.batch.spec import PassSpec
from pa.passes import resonance_new75 as r75

DATA_DIR = paths.ARCHIVE_INDEX / "vlog_resonance"
SUMMARY_DIR = paths.ARCHIVE_INDEX / "vlog_summary_full"
REGISTRY = paths.ARCHIVE_INDEX / "vlog_summary_cards.jsonl"
MAX_PASSAGE_WORDS = 3000

SPEC = PassSpec(name="vlog_resonance", data_dir=DATA_DIR, poll_interval=120)


def _rx(anchor):
    return r"\s+".join(re.escape(w) for w in anchor.split())


def locate_span(transcript, start, end):
    """The transcript text from the first match of `start` through the next match of `end` (whitespace-tolerant,
    case-insensitive), or None when either anchor is not found."""
    if not start or not end:
        return None
    m = re.search(_rx(start), transcript, re.I)
    if not m:
        return None
    m2 = re.search(_rx(end), transcript[m.start():], re.I)
    if not m2:
        return None
    return transcript[m.start():m.start() + m2.end()]


def is_card_key(key):
    return "#p" not in key


class Corpus:
    """Lazy loader: parsed summary records, registry, transcripts. `texts(key)` -> (message_block, quotable_text)."""

    def __init__(self, read_transcript=None):
        self.parsed = json.loads((SUMMARY_DIR / "vlog_summary_parsed.json").read_text(encoding="utf-8"))["parsed"]
        manifest = json.loads((SUMMARY_DIR / "vlog_summary_manifest.json").read_text(encoding="utf-8"))
        self.cid_of, self.reg = {}, {}
        for cid, m in manifest.items():
            self.cid_of[m["source_uid"]] = cid
        self.manifest = manifest
        with REGISTRY.open(encoding="utf-8") as f:
            for line in f:
                r = json.loads(line)
                self.reg[r["card_uid"]] = r
        self._read = read_transcript or (lambda rel: (paths.RAW_SOURCE_DATA / rel).read_text(encoding="utf-8"))
        self._tx = {}

    def transcript(self, cid):
        if cid not in self._tx:
            self._tx[cid] = self._read(self.manifest[cid]["file"])
        return self._tx[cid]

    def card_date(self, card_uid):
        name = self.reg[card_uid]["path"].rsplit("/", 1)[-1]
        return name[:10] if name[:4].isdigit() else None

    def passage(self, key):
        """-> dict(title, date, summary, text, shown_words, total_words) for a Part key, or None if its span is not found."""
        uid, n = key.split("#p")
        reg = self.reg[uid]
        cid = self.cid_of[reg["source_uid"]]
        rec, b = self.parsed[cid], self.parsed[cid]["blocks"][int(n) - 1]
        text = locate_span(self.transcript(cid), b.get("span_start"), b.get("span_end"))
        if text is None:
            return None
        text = re.sub(r"[ \t]*\n[ \t]*", "\n", text).strip()
        words = text.split()
        shown = " ".join(words[:MAX_PASSAGE_WORDS]) if len(words) > MAX_PASSAGE_WORDS else text
        return {"title": rec["title"], "date": self.manifest[cid]["date"], "summary": b.get("summary", ""),
                "text": shown, "shown_words": min(len(words), MAX_PASSAGE_WORDS), "total_words": len(words)}

    def texts(self, key, read_card=None):
        """-> (the block shown to the model, the text its quotation is checked against); None for an unlocatable Part."""
        if is_card_key(key):
            raw = (read_card or (lambda p: (paths.CATALOG / p).read_text(encoding="utf-8")))(key)
            parsed = cardtext.parse_card(raw)
            shown = (cardtext.compose_card_text(parsed, max_oq=5) if parsed["has_structure"] and parsed["title"]
                     else cardtext.strip_open_questions_beyond(raw, 5).strip())
            return f"===CARD:{key}===\n{shown}\n", cardtext.quotable_text(raw)
        p = self.passage(key)
        if p is None:
            return None
        head = f"===PASSAGE:{key}===\nTitle: {p['title']}\nDate: {p['date']}\nSummary: {p['summary']}\nTranscript text:\n"
        return head + p["text"] + "\n", p["text"]


_CORPUS = None


def corpus():
    global _CORPUS
    if _CORPUS is None:
        _CORPUS = Corpus()
    return _CORPUS


def quote_texts(members):
    return [corpus().texts(k)[1] for k in members]


def fetch(spec=SPEC, poll_interval=None, no_wait=False, client=None, out=print, sleep=None):
    """Same handling as resonance_new75.fetch, with quotations checked against the passage / card text that was sent."""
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
        texts = quote_texts(info["members"])
        links, problems, record = r75.parse_pair(runner.message_text(message), info,
                                                 truncated=message.stop_reason == "max_tokens",
                                                 output_tokens=message.usage.output_tokens, card_texts=texts)
        acc["parsed"][custom_id] = {
            "members": info["members"], "kind": info.get("kind"), "similarity": info.get("similarity"),
            "similarity_band": info.get("similarity_band"), "shorter_detail_len": min(len(t) for t in texts),
            "confirmed": bool(links), "links": links, "problems": problems, "stop_reason": message.stop_reason,
            **record,
            "usage": {"input_tokens": message.usage.input_tokens, "output_tokens": message.usage.output_tokens,
                      "thinking_tokens": r75._thinking_tokens(message.usage)},
        }

    def finish(acc, manifest, state, out):
        result = r75.summarize(acc.get("parsed", {}), acc.get("errors", []))
        a = result["audit"]
        out(f"\nParsed: {len(result['parsed'])} / {len(manifest)}   errored: {len(result['errors'])}")
        out(f"Verified confirms: {len(result['verified'])}   failing the quote check: {len(result['quote_failures'])}   "
            f"rejects: {len(result['rejects'])}   retry list: {len(result['retry'])}")
        out(f"Confirm classifications: {a['classifications']}   reject reasons: {a['reject_reasons']}")
        spec.parsed_path.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
        out(f"Wrote {spec.parsed_path}")
        return result

    kwargs = {} if sleep is None else {"sleep": sleep}
    return runner.fetch_custom(spec, handle, finish, poll_interval=poll_interval, no_wait=no_wait,
                               client=client, out=out, **kwargs)
