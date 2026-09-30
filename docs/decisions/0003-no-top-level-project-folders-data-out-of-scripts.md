# 0003 — Project groups live under `py scripts/`; run data stays out of the code tree

**Date:** 2026-09-30 **Status:** accepted

**Context.** `osxphotos_export/` and `ljaparse_attempt/` sat at the repo root. The first was 12 scripts mixed with 101 MB of databases, csvs and logs; the second a dead one-off Node experiment. Eight scripts found their data via `os.path.dirname(__file__)`, which ties data to the script's location.

**Decision.** Script groups are subfolders of `py scripts/`. Scripts reference data through a `DATA_DIR` constant. Run output that has no other home lives in `_local_data/<project>/`, gitignored. Dead experiments go to `_deprecated/` with a `DEPRECATED.md`.

**Consequences.** The repo stays code-only and small. The eight repointed scripts are untested (compile-checked only). Whether `_local_data/` should be relocated into a project's own data folder is open (e.g. `_Media Archive/`).
