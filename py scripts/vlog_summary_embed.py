#!/usr/bin/env python3
"""
vlog_summary_embed.py

Resonance step 1 for the Journaling summary cards: embed each vlog summary card in pieces, locally,
with the same model as the idea cards (Ollama qwen3-embedding:4b, 2560 dimensions) so the vectors
share one space with `phaseB_embeddings.jsonl`.

Per summary card, one vector for each Part (the block's summary, specifics and exact quotes, with
the card's title in front) and one for the one-line summary. The title is added so a Part is not a
free-floating fragment. Parts are embedded separately because one vector per long, many-topic entry
blurs every theme together (decision with Carlos, 2026-11-29: the summary is not allowed to flatten
a long entry).

Reads `Archive Index/vlog_summary_full/vlog_summary_parsed.json` and `vlog_summary_cards.jsonl` (for
the card UID). Writes `Archive Index/vlog_summary_embeddings.jsonl`, one row per vector:
{key "<card uid>#p<N>" or "#one-line", card_uid, source_uid, kind, part, text_chars, dim, embedding}.
Resumable and idempotent: rows already in the file are skipped. Dry run by default; --apply embeds.
No API call; the Ollama server must be running.

Usage:
    python3 "py scripts/vlog_summary_embed.py"                 # dry run: counts
    python3 "py scripts/vlog_summary_embed.py" --apply         # embed (long; wrap in caffeinate)
    python3 "py scripts/vlog_summary_embed.py" --apply --limit 16   # smoke test

Project: Personal Archaeology — resonance (Journaling)
Status: active (new 2026-11-29; dry-run default)
Needs: Ollama (qwen3-embedding:4b); imports a module that names ANTHROPIC_API_KEY, but this script makes no API call
"""
import argparse
import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # repo root, for `pa`
sys.path.insert(0, str(Path(__file__).resolve().parent))
from pa import paths  # noqa: E402
from pa.passes import vlog_summary as vs  # noqa: E402
import phaseB_generate_embeddings as ge  # noqa: E402  (embed_batch, MODEL)

OUT = paths.ARCHIVE_INDEX / "vlog_summary_embeddings.jsonl"
REGISTRY = paths.ARCHIVE_INDEX / "vlog_summary_cards.jsonl"
MAX_CHARS = 8000


def part_text(rec, block):
    t = [rec["title"], block.get("summary", "")]
    if block.get("specifics"):
        t.append("Specifics: " + "; ".join(block["specifics"]))
    t += [q for q in block.get("quotes") or []]
    return "\n\n".join(x for x in t if x)[:MAX_CHARS]


def units():
    data = json.loads(vs.SPEC.parsed_path.read_text(encoding="utf-8"))
    manifest = json.loads(vs.SPEC.manifest_path.read_text(encoding="utf-8"))
    reg = {}
    for line in REGISTRY.open(encoding="utf-8"):
        r = json.loads(line)
        reg[r["source_uid"]] = r["card_uid"]
    out = []
    for cid, rec in data["parsed"].items():
        suid = manifest[cid]["source_uid"]
        if suid not in reg:
            continue                      # not carded (the conversation)
        uid = reg[suid]
        out.append({"key": f"{uid}#one-line", "card_uid": uid, "source_uid": suid, "kind": "one-line", "part": 0,
                    "text": f"{rec['title']}\n\n{rec['one_line']}"[:MAX_CHARS]})
        for i, b in enumerate(rec["blocks"], 1):
            out.append({"key": f"{uid}#p{i}", "card_uid": uid, "source_uid": suid, "kind": "part", "part": i,
                        "text": part_text(rec, b)})
    return out


def main():
    ap = argparse.ArgumentParser(description="Embed vlog summary cards locally; dry run unless --apply.")
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--limit", type=int)
    ap.add_argument("--batch-size", type=int, default=8)
    args = ap.parse_args()
    us = units()
    done = set()
    if OUT.exists():
        for line in OUT.open(encoding="utf-8"):
            try:
                done.add(json.loads(line)["key"])
            except (ValueError, KeyError):
                pass
    todo = [u for u in us if u["key"] not in done]
    cards = len({u["card_uid"] for u in us})
    print(f"cards {cards}; vectors wanted {len(us)} ({sum(u['kind'] == 'part' for u in us)} parts + "
          f"{sum(u['kind'] == 'one-line' for u in us)} one-lines); already embedded {len(us) - len(todo)}; to do {len(todo)}")
    print(f"text: mean {sum(len(u['text']) for u in us) // max(1, len(us))} chars, longest {max(len(u['text']) for u in us)}")
    if args.limit:
        todo = todo[:args.limit]
    if not args.apply:
        print("DRY RUN - nothing embedded. Re-run with --apply.")
        return
    t0 = time.time()
    with OUT.open("a", encoding="utf-8") as f:
        for i in range(0, len(todo), args.batch_size):
            batch = todo[i:i + args.batch_size]
            vecs = ge.embed_batch([u["text"] for u in batch])
            for u, v in zip(batch, vecs):
                f.write(json.dumps({"key": u["key"], "card_uid": u["card_uid"], "source_uid": u["source_uid"],
                                    "kind": u["kind"], "part": u["part"], "text_chars": len(u["text"]),
                                    "dim": len(v), "embedding": v}) + "\n")
            f.flush()
            n = i + len(batch)
            if n % 200 < args.batch_size or n == len(todo):
                rate = n / (time.time() - t0)
                print(f"  {n}/{len(todo)}  {rate:.1f} vectors/s  eta {(len(todo) - n) / rate / 60:.1f} min", flush=True)
    print(f"wrote {OUT}")


if __name__ == "__main__":
    main()
