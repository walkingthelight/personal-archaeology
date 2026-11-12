# _Python Working Folder

Source of truth for all of Carlos's Python and shell scripts. A git repository, **not in iCloud** (sync can corrupt `.git`). Remote: private GitHub repo `walkingthelight/personal-archaeology` (`origin`); back up with `git push`. The iCloud bundle backup in `_backup/Script_Repo_Backup/` was a one-time copy on 2026-10-14 — don't run `repo_backup.py --apply` routinely (it prunes older bundles).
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
| `INVENTORY.md` | **Generated** catalogue of every script by project (status, what it does, needs, path style) — from each script's header; `py scripts/gen_inventory.py` rewrites it, `--check` verifies it. The old hand-written one is in `docs/history/` |
| `CHANGELOG.md` | Code-only change log (newest first) |

## GitHub
- Private repo; keep it private. The pushed history was rewritten on 2026-10-14 to remove real archive text and personal addresses. The pre-rewrite history is the local-only branch `pre-github-history` — **never push it**.
- **Untracked on purpose:** `tests/fixtures/` (real archive text in the golden tests; gitignored, the 8 equivalence-test modules skip when it is absent; the only off-disk copy is `test_fixtures_private_2026-10-14.zip` in the iCloud backup folder) and `_local_data/` (run output and config such as `_local_data/treasuremap/own_addrs.json`, the mailbox script's own-address list). Put no archive text, API keys or personal addresses in tracked files.
- Authentication: `gh auth login` (HTTPS, token in the macOS keychain).

## Working rules
See `docs/CONVENTIONS.md`. In short: docstring = current behaviour only; history lives in git + `CHANGELOG.md`; one shared path config; deprecate by moving to `_deprecated/`, never silent deletion; commit only when asked.

## Projects that now live in their own repos
Split out of this repo on 2026-11-11 with their history; their code was removed here (it is still in this repo's git history before the split-out commit). Each is a private repo under `walkingthelight`:

| Repo | What it is |
|---|---|
| [`clean-the-play`](https://github.com/walkingthelight/clean-the-play) | Melody-anchored transcription of live piano MIDI against a benchmark `.mxl` |
| [`pdf-to-musescore`](https://github.com/walkingthelight/pdf-to-musescore) | PDF lead sheets to MuseScore files (Audiveris, text spec, overrides, checks) |
| [`sheet-music-inventory`](https://github.com/walkingthelight/sheet-music-inventory) | Table-of-contents inventory for the sheet-music PDF library |
| [`makemusic`](https://github.com/walkingthelight/makemusic) | Batch Demucs vocal isolation feeding melody transcription |

## Environment
- **Python 3.14** (python.org framework build). Create the repo's venv with `_shell scripts/setup_env.sh` (`--all` adds `requirements-optional.txt`: photos, torch, python-docx; `--fresh` rebuilds). `requirements.txt` lists exactly what live code imports; `tests/test_environment.py` fails if the two drift apart. Run scripts with `python3 "py scripts/<name>.py"` (or the venv's python) — scripts are not executable.
- **API:** `ANTHROPIC_API_KEY` (environment variable; read by the SDK). Model IDs live only in `pa/models.py`.
- **Local models (Ollama):** `qwen3-embedding:4b` (embeddings: resonance, dedup passes; server on `127.0.0.1:11434`) and `qwen2.5vl:7b` (the ToC extraction in `sheet-music-inventory`).
- **External programs** (not pip packages). Present on this Mac as of 2026-10-03: `ffprobe`/`ffmpeg` (photo/video tooling, also at `/Applications/ffmpegstuff/`), `exiftool`, poppler (`pdftoppm`, `pdftotext`, `pdfinfo`), `ollama`, macOS built-ins `textutil`/`trash`/`xattr`. **Not installed:** `mediainfo` (video metadata scripts), `demucs` (`extract_makemusic_vocals.py`).
- **Data locations** are in `pa/paths.py`; scripts write run output to the archive's own folders or the gitignored `_local_data/`.
