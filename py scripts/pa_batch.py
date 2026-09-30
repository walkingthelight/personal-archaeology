#!/usr/bin/env python3
"""Run a Claude Batch API pass: submit its requests, or poll and parse its results.

Generic replacement for the per-pass *_submit_batch.py / *_fetch_results.py scripts.
A pass is a small module in pa/passes/ exposing SPEC; building a pass's requests (its
prompt) stays in that pass's own *_build_requests script.

Usage:
    python3 pa_batch.py essay_scoring submit                 # dry run: counts only, no API call
    python3 pa_batch.py essay_scoring submit --sample 5 --apply   # spends API credits
    python3 pa_batch.py essay_scoring fetch                  # poll until done, parse, write
    python3 pa_batch.py essay_scoring fetch --no-wait        # check status once
    python3 pa_batch.py dtc retry                            # re-send everything in "errors" (spends credits)
    python3 pa_batch.py dtc retry --custom-id dtc_lj_705905  # retry only these

Needs: pip anthropic; ANTHROPIC_API_KEY (only for --apply / fetch).
Status: active
"""
import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # repo root, for `pa`
from pa import passes  # noqa: E402
from pa.batch import runner  # noqa: E402


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("pass_name", help="module name under pa/passes/, e.g. essay_scoring")
    ap.add_argument("action", choices=["submit", "fetch", "retry"])
    ap.add_argument("--sample", type=int, default=None, help="submit: only the first N requests")
    ap.add_argument("--apply", action="store_true", help="submit: actually create the batch (spends credits)")
    ap.add_argument("--poll-interval", type=int, default=60, help="fetch: seconds between status checks")
    ap.add_argument("--custom-id", nargs="*", help="retry: only these ids (default: everything in errors)")
    ap.add_argument("--no-wait", action="store_true", help="fetch: check status once, exit if not ended")
    args = ap.parse_args()

    spec = passes.get(args.pass_name)
    if args.action == "submit":
        runner.submit(spec, sample=args.sample, apply=args.apply)
    elif args.action == "fetch":
        runner.fetch(spec, poll_interval=args.poll_interval, no_wait=args.no_wait)
    else:
        runner.retry(spec, custom_ids=args.custom_id)


if __name__ == "__main__":
    main()
