# Changelog
Code-only. Newest first. See `docs/CONVENTIONS.md`.

## 2026-09-30
Baseline commit `8ce18e1`; deprecations, review docs and this changelog committed after it. Git identity set to Carlos Deleon <carlosdeleon@users.noreply.github.com> (baseline commit keeps the auto-generated author).
### Deprecated (moved to `_deprecated/`, per Carlos's decisions 2026-09-30; 30 files, history preserved via `git mv`)
- `_deprecated/proofread_psych/` — Project Proofread/Psych is finished; also retires every OpenAI-API script: `2026_01_entry_summary`, `2026_01_proofread` (+`_v2`, `_reflow`), `Text_file_audit`, `text_file_audit_step2_copy_renamed`, `proofread_batch`, and `lib/ai_client.py` (→ `lib_ai_client.py`). The Anthropic batch proofreader `proofread_batch.py` went with its project.
- `_deprecated/livejournal/` — LiveJournal export and LJ_clean are finished: 7 `livejournal_export_*` scripts + requirements file, `mark_dont_bother*` (3), `strip_html`.
- `_deprecated/sheet_music_vision_pipeline/` — 10 old `smi_*` scripts superseded by the ToC/DB pipeline. `smi_seed_books.py` + `smi_extract_works.py` stay (extract_works imports seed_books; ToC/DB pipeline confirmed in use).
- Each `.py` has a `DEPRECATED` header; `_deprecated/README.md` indexes them. No live script referenced any moved file (checked before moving). Nothing deleted.
- Remaining OpenAI mentions are docstring history in `vlog_proofread_diff_audit.py` / `vlog_redo_proofread.py` (ProseClean, paused) — not API use.
### Changed (layout)
- `osxphotos_export/` folded into `py scripts/osxphotos_export/` (12 scripts). Its db/csv/logs (101 MB, not code) moved to `_local_data/osxphotos_export/` (gitignored). 8 scripts that located data via `__file__` now use a `DATA_DIR` constant. Compiles; not re-run.
- `ljaparse_attempt/` moved to `_deprecated/` with a `DEPRECATED.md` (tabled `.lja` comment-recovery experiment; its JSON files are npm metadata). (ADR 0003)
### Added
- `docs/review/script-review-2026-09-30.md` and `script-inventory-2026-09-30.md`: static-analysis review of all scripts (findings, proposed structure, sequence). Proposals only; nothing moved or deleted.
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
- `VirtualEnviron/video_audit` venv points at a nonexistent path and holds only pip; `path/to/venv` (corrected 2026-09-30: not empty) is a broken 16 MB venv containing only openpyxl, created from a tutorial placeholder path. Both untracked and rebuildable. `osxphotos_export` scripts: `verify_export.py` is marked superseded/do-not-use in INVENTORY; `export_remaining_videos.py` never run for real.
