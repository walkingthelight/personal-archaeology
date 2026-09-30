# 0002 — Resonance registry reconciles frozen Phase B paths by filename

**Date:** 2026-09-30 **Status:** accepted

**Context.** `build_resonance_registry.py` checks the registry against `resonance_writeback.jsonl`, a frozen Phase B artifact keyed by card path. Later subfolder moves, renames and dedup removals made 595 of 2,316 paths stale, so the check reported false "lost notes".

**Decision.** Re-resolve a stale path by filename (filename == title convention). Pairs whose source card no longer exists are reported as informational, not failures. Only a live source card missing its note counts as a real gap. The builder also writes `card_uid` / `target_uid` itself, so a rebuild reproduces the full registry.

**Consequences.** The check is meaningful again (0 genuine gaps). It relies on the filename == title convention; a card renamed since Phase B counts as "no longer live".
