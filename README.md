# _Python Working Folder

Source of truth for all of Carlos's Python and shell scripts. A git repository, **local only — not in iCloud** (sync can corrupt `.git`).
Scripts operate on data that lives elsewhere (e.g. `_Claude Working Folder/_Personal Archaeology/`). The only data here is untracked run output in `_local_data/`.

## Layout
| Path | What |
|---|---|
| `py scripts/` | Python scripts (flat; being reorganized in the script review) |
| `_shell scripts/` | Shell scripts |
| `pa/` | Personal Archaeology shared layer: `paths.py` (named locations), `batch/` (Claude Batch runner: submit/fetch/retry, field-scan and block parsers, shared quote checker), `passes/` (one small module per batch pass — all 14 passes; run with `py scripts/pa_batch.py <pass> submit|fetch|retry`); `jsonl`, `cards` planned |
| `tests/` | `python3 -m unittest discover -s tests` — golden-master tests for the shared code |
| `lib/` | Shared Python modules (`from lib.fs import ...`; add this folder to `sys.path`) — see `lib/README.md` |
| `py scripts/osxphotos_export/` | Photo-library export/verification scripts (a project subfolder of `py scripts/`) |
| `_local_data/` | **Untracked** run output (databases, csv, logs) for scripts that keep it beside them, e.g. `_local_data/osxphotos_export/`. Gitignored; not code |
| `_deprecated/` | Retired scripts/experiments, kept for history (each has a header or `DEPRECATED.md` saying why) — currently `ljaparse_attempt/` |
| `docs/decisions/` | Decision records (ADRs) — why non-obvious choices were made |
| `docs/CONVENTIONS.md` | How scripts are written, documented, deprecated |
| `INVENTORY.md` | Hand-kept catalogue of scripts by project (to be generated from script headers) |
| `CHANGELOG.md` | Code-only change log (newest first) |

## Working rules
See `docs/CONVENTIONS.md`. In short: docstring = current behaviour only; history lives in git + `CHANGELOG.md`; one shared path config; deprecate by moving to `_deprecated/`, never silent deletion; commit only when asked.
