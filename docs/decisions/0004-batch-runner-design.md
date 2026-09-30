# 0004 — Shared batch runner: a small library with per-pass modules, proven by golden tests

**Date:** 2026-09-30 **Status:** accepted

**Context.** ~65 scripts (≈10,300 lines) were copies of one Claude Batch pipeline — submit, fetch/parse, retry — varying only in file locations, the parser, and some pass-specific checks. The fetch copies included the anti-fabrication quote checker, edited independently. Raw results of every batch had expired, so the originals could not be replayed.

**Decision.**
- `pa/batch/` holds the plumbing (`runner`: submit / collect / fetch / retry plus small primitives and `fetch_custom`) and shared parsing (`parsing.scan_fields`, `blocks`, `quotes`). Each pass is a small module in `pa/passes/` exposing a `PassSpec` and, only where its output or retry doesn't fit the standard shape, its own `fetch`/`retry` built from the primitives. Prompts stay in each pass's `*_build_requests` script: they are the Reasoning step and are reviewed separately.
- Where the passes evolved **different rules** for the same thing (resonance `cards_considered`; the Facebook tagging quote tiers vs the drafting passes' quote check) the variants are kept, named and documented — not merged. Reconciling them is a decision about the project's rules, not a refactor.
- **No script is retired until a golden test proves the replacement reproduces it.** Goldens come from the old code: parsers on real (or faithfully re-rendered) model output, and full fetch/retry flows through a fake client, compared byte for byte. Deliberate differences are listed in `CHANGELOG.md` and pinned by tests.
- `submit` and `retry` spend credits: `submit` is a dry run unless `--apply`; tests never call the API.

**Consequences.** Adding a pass means writing a spec and (if needed) a parser, not a pipeline. The first port adds code; the saving comes from the other 13. Fixtures hold real post text (5.6 MB). The per-pass modules for finished passes are kept runnable, so a re-run needs no resurrection.
