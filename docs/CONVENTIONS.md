# Conventions

1. **Docstring = current behaviour.** Purpose, inputs, outputs, usage, `Status:` line (`active | deprecated | superseded-by <script>`). Never a stack of dated "corrections" — rewrite it so it is true now.
2. **History lives in git and `CHANGELOG.md`.** Code-only log, [Keep a Changelog](https://keepachangelog.com) style (Added / Changed / Deprecated / Removed / Fixed), newest first. Each entry names the script, the behaviour change, and anything else it affects. Project-level events (runs, data outcomes, archive decisions) stay in the Personal Archaeology `Project Log.md`.
3. **Change behaviour, update the docstring in the same edit.** Re-read the header before finishing.
4. **Deprecation:** move to `_deprecated/`, add a header stating why and what replaced it, add a `Deprecated`/`Removed` changelog entry. Not silent deletion.
5. **Project groups are subfolders of `py scripts/`** (e.g. `py scripts/osxphotos_export/`), not top-level directories. Scripts never write data next to themselves; run output goes to the project's data folder, or `_local_data/<project>/` (gitignored) if it has none. Reference it via a `DATA_DIR` constant, not `__file__`.
6. **One path config.** No hardcoded absolute paths scattered across scripts (migration in progress).
7. **Decisions worth remembering get an ADR** in `docs/decisions/` (numbered, short: context / decision / consequences).
8. **Scripts are dry-run by default** where they write data; `--apply` to write. Back up an index before overwriting it.
9. **Commits only when Carlos asks.** Messages say what changed and why.
