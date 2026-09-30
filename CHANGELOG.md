# Changelog
Code-only. Newest first. See `docs/CONVENTIONS.md`.

## 2026-09-30
### Changed (layout)
- `osxphotos_export/` folded into `py scripts/osxphotos_export/` (12 scripts). Its db/csv/logs (101 MB, not code) moved to `_local_data/osxphotos_export/` (gitignored). 8 scripts that located data via `__file__` now use a `DATA_DIR` constant. Compiles; not re-run.
- `ljaparse_attempt/` moved to `_deprecated/` with a `DEPRECATED.md` (tabled `.lja` comment-recovery experiment; its JSON files are npm metadata). (ADR 0003)
### Added
- Git repository, `README.md`, `.gitignore`, `CHANGELOG.md`, `docs/CONVENTIONS.md`, `docs/decisions/`, `_deprecated/`. (ADR 0001)
### Changed
- **Moved** from `~/Library/Mobile Documents/com~apple~CloudDocs/Coding` to `~/_Python Working Folder` (local, outside iCloud). All doc/memory/settings references updated; archived briefs left as history.
- `mint_source_uids.py`: `mint_misc()` reads a single `Misc Items/` folder (was `Misc/`). UIDs unchanged (byte-hash anchored).
### Fixed
- `mint_source_uids.py` and `build_resonance_registry.py` docstrings rewritten to current behaviour (stale output path, `misc` corpus, reconcile description).
- `build_resonance_registry.py`: reconcile re-resolves stale Phase B paths by filename (595 false "missing" → 0 genuine gaps); extraction writes `card_uid`/`target_uid` so a rebuild no longer drops them. Registry rebuilt 1,935 → 3,438 rows. (ADR 0002)
### Deprecated
- `migrate_registries_to_card_uid.py` for the resonance registry (builder now does it). Script itself still used for embeddings/tags files until the script review.
### Known issues (for the script review)
- `phaseB_generate_embeddings.py` prints stale `Ideas/...` paths.
- `VirtualEnviron/video_audit` venv points at a nonexistent path and is empty; `path/to/venv` is an empty stub. `osxphotos_export` scripts: `verify_export.py` is marked superseded/do-not-use in INVENTORY; `export_remaining_videos.py` never run for real.
