# Conventions

1. **Docstring = current behaviour.** Purpose, inputs, outputs, usage, `Status:` line (`active | deprecated | superseded-by <script>`). Never a stack of dated "corrections" — rewrite it so it is true now.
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
