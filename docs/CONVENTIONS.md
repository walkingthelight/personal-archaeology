# Conventions

1. **Docstring = current behaviour, plus three header lines.** Purpose (first sentence), inputs, outputs, usage — and at the end of the module docstring (shell: comments right after the shebang):
   - `Project:` which project/group it belongs to;
   - `Status:` starts with one of `active`, `blocked`, `done` (re-runnable / one-shot / finished experiment), `paused`, `dormant`, `superseded`, `unfinished`, `deprecated` (optional detail in parentheses);
   - `Needs:` third-party packages, external programs, `ANTHROPIC_API_KEY`, Ollama, external drives, or `stdlib only`.
   Never a stack of dated "corrections" — rewrite it so it is true now. **`INVENTORY.md` is generated from these lines** (`python3 "py scripts/gen_inventory.py"`); never edit it by hand. `tests/test_headers.py` fails if a header is missing, `Needs:` lags the code, or `INVENTORY.md` is stale.
2. **History lives in git and `CHANGELOG.md`.** Code-only log, [Keep a Changelog](https://keepachangelog.com) style (Added / Changed / Deprecated / Removed / Fixed), newest first. Each entry names the script, the behaviour change, and anything else it affects. Project-level events (runs, data outcomes, archive decisions) stay in the Personal Archaeology `Project Log.md`.
3. **Change behaviour, update the docstring in the same edit.** Re-read the header before finishing.
4. **Deprecation:** move to `_deprecated/`, add a header stating why and what replaced it, add a `Deprecated`/`Removed` changelog entry. Not silent deletion.
5. **Project groups are subfolders of `py scripts/`** (e.g. `py scripts/osxphotos_export/`), not top-level directories. Scripts never write data next to themselves; run output goes to the project's data folder, or `_local_data/<project>/` (gitignored) if it has none. Reference it via a `DATA_DIR` constant, not `__file__`.
6. **One path config: `pa/paths.py`.** Personal Archaeology scripts import named locations instead of hardcoding absolute paths. Bootstrap at the top of a script in `py scripts/`: `sys.path.insert(0, str(Path(__file__).resolve().parents[1]))` (use `parents[2]` one folder deeper), then `from pa import paths`. Migration is incremental — a script is converted when it is next touched; set `PA_WORKING_FOLDER` to run against a copy.
7. **Decisions worth remembering get an ADR** in `docs/decisions/` (numbered, short: context / decision / consequences).
8. **Scripts are dry-run by default** where they write data; `--apply` to write. Back up an index before overwriting it.
9. **Commits only when Carlos asks.** Messages say what changed and why.
10. **Raw Source Data is read-only.** Scripts never write into it, and originals are never opened for editing; to revise a source, edit a copy elsewhere and add it as a new file (see `Phase 1 - Extraction.md`, immutable-original rule). Editing in place changes a hash-anchored file's UID.
11. **Shared code is tested.** Anything in `pa/` or `lib/` that other scripts rely on gets a test in `tests/` (stdlib `unittest`, no API calls — use `tests/fakes.py`). When replacing a script with shared code, prove equivalence with golden files generated from the old script *before* retiring it.
12. **Model IDs only via `pa/models.py`.** No `claude-…` string literal in live code; changing a constant changes the model for every pass that uses it, so do it deliberately. `requirements.txt` must list every third-party import of live code (both are checked by `tests/test_environment.py`).
