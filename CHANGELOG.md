# Changelog
Code-only. Newest first. See `docs/CONVENTIONS.md`.

## 2026-09-30
Baseline commit `8ce18e1`; deprecations, review docs and this changelog committed after it. Git identity set to Carlos Deleon <carlosdeleon@users.noreply.github.com> (baseline commit keeps the auto-generated author).
### Added — batch runner: `essay_draft` and `fiction_scoring` ported, shared quote checker
- **`pa/batch/quotes.py`** — the anti-fabrication quote checker, one copy instead of identical copies in each drafting pass's fetch script (verified identical modulo docstrings before merging). Unit-tested directly (`tests/test_quotes.py`). A missing source text is reported as a problem, never a silent pass.
- Runner extended (no change to `essay_scoring` output): per-pass `load_context` (source posts, read once before polling so a missing file fails fast), `postcheck` (quote verification after parsing), and `flagged_style` (the drafting scripts print flagged items one per line).
- `pa/passes/essay_draft.py`, `pa/passes/fiction_scoring.py` (+ `pa/passes/common.py` for the shared treasure-map source loader).
- **Verified, no API used** (both batches' raw results also expired, 2026-08-08): (1) all 1,551 essay_draft and 919 fiction_scoring archived records run through old and new pipelines — **identical record bytes and flags for all 2,470**; essay_draft additionally reproduces every archived record and all 553 archived flags from the real source posts (fiction: 917/919; the other two came from garbled model output and can't be re-rendered, old and new still agree); (2) golden files — 74 + 78 cases incl. fabricated/ellipsis/slash/nested-quote/missing-source edge cases, and full fetch flows byte-identical to the old `main()`. `python3 -m unittest discover -s tests` → 21 tests pass.
- Documented limit of the checker (pinned by a test): punctuation that differs mid-string inside a nested quote, not at a quote boundary, is flagged.
- Retired to `_deprecated/batch_scripts_replaced_by_pa_batch/`: `{essay_draft,fiction_scoring}_{submit_batch,fetch_results}.py`. Their `build_population` / `build_requests` / `build_index` scripts stay.
- Test fixtures add ~1.4 MB to the repo (real post text); acceptable, revisit if it grows.
### Added — shared batch runner (review step 3), first pass ported: `essay_scoring`
- `pa/batch/` (`runner.py` submit / collect / fetch, `parsing.py` marker-scan parser, `spec.py` PassSpec) and `pa/passes/essay_scoring.py` (paths + fields + validation). CLI: `py scripts/pa_batch.py <pass> submit|fetch`.
- **Behaviour change:** `submit` is a dry run unless `--apply` (it spends API credits; the old scripts submitted immediately).
- **Verified, no API used:** the original batch's raw results expired 2026-08-06, so equivalence is proven by golden-master tests — 169 parser cases (synthetic responses built from the 1,722 archived records, edge-case variants, and the real failed outputs) and two full fetch-flow scenarios (polling, errored/expired/missing results, sample run) through a fake client. The new runner reproduces the old script's `parsed.json` **byte for byte**, stdout included. `python3 -m unittest discover -s tests` → 10 tests pass.
- Retired to `_deprecated/batch_scripts_replaced_by_pa_batch/`: `essay_scoring_submit_batch.py`, `essay_scoring_fetch_results.py`. The pass's `build_population` / `build_requests` / `build_queue` scripts stay (they hold the prompt and selection logic).
- Not yet in the runner: `retry`, the shared quote checker (`pa/batch/quotes.py`), other passes' output formats (`===BLOCK===` parsers). These come with the next passes ported (`essay_draft`, `fiction_scoring` for the quote checker; `dtc`/`tag`/`facebook_*` for retry).
### Added — rule
- `docs/CONVENTIONS.md` #10 and the Phase 1 doc: Raw Source Data is read-only; revise a source by editing a copy and adding it as a new file; never move the original out of Raw.
### Changed — `mint_source_uids.py`: lineage records, non-dropping index, dry-run default
- **Lineage:** for hash-anchored corpora (writings, gkeep, vlog, misc), when an indexed UID is no longer on disk and a new UID appears at the **same locator**, a `proposed` pair is written to `source_uid_lineage.jsonl` for a person to confirm (`--confirm-lineage NEW_UID`), reject (`--reject-lineage NEW_UID`), or create by hand for renamed/copied files (`--link-lineage OLD NEW`). Nothing is linked automatically.
- **Index no longer drops rows:** items no longer on disk stay in `source_uid_index.jsonl` with `"status": "missing"`, so a card's `source-uid` never resolves to nothing. Previously a full run silently removed them.
- **Dry run by default** (`--apply` writes), and `--apply` first saves a dated `source_uid_index.pre-remint-<date>.jsonl.bak`. *Behaviour change: running the script with no flags used to write.*
- Applied 2026-09-30: +1 row (`3058f726-…`, edited Highland file), 1 row marked missing (`7ba813b8-…`), all other 101,140 rows byte-identical; lineage proposal `7ba813b8 → 3058f726` awaits confirmation. `pa/paths.py` gained `SOURCE_UID_LINEAGE`.
### Added / Changed (script review steps 1–2)
- **Removed** 3 byte-identical Finder duplicates from `_shell scripts/` (`rename_by_created_date copy.sh`, `rename_by_recorded_date copy.sh`, `rename_by_recorded_date_v2 copy.sh`) — moved to the Trash after `cmp` confirmed identity.
- **Added `pa/paths.py`**: named locations (`CATALOG`, `ARCHIVE_INDEX`, `RAW_SOURCE_DATA`, registry files, …) with a `PA_WORKING_FOLDER` override for testing against a copy. Scripts bootstrap with `sys.path.insert(0, <repo root>)` then `from pa import paths`.
- **Migrated to `pa.paths`** (no behaviour change; every path constant verified identical before/after): `mint_source_uids`, `mint_card_uids`, `build_resonance_registry`, `phaseB_generate_embeddings`, `phaseB_build_candidates`, `step2_apply_reciprocal_edits`. Dry-runs match; a read-only re-mint of all corpora reproduced every existing UID (0 locator mismatches).
- `phaseB_generate_embeddings.py`: stale `Ideas/…` wording in docstrings and its summary line now says `Catalog/…`.
### Known issues found while verifying (not fixed)
- `phaseB_build_candidates.py` cannot run against current data: `phaseB_edges_full.jsonl` is keyed by pre-reorg card paths (e.g. `Fiction/Character Studies & Vignettes/…`), so `load_edges` raises `KeyError`. Identical failure in the unmigrated original. Needs edges rebuilt (or remapped via `card_uid`) before any candidate regeneration.
- `source_uid_index.jsonl` is one row behind `Writings/`: `Writings/_Porn/_PORN_Rules_White Boy Commandments.highland` was edited today, so its bytes (and therefore its sha256-anchored UID) changed; the old UID `7ba813b8-…` is still indexed. Any edited Writings file will do this — a property of hash-anchored identity, to decide on if it matters.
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
