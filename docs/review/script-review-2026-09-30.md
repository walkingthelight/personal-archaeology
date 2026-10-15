# Script review — 2026-09-30

**Status:** findings and proposal. **Nothing has been moved, merged or deleted by this review.** The baseline commit (`8ce18e1`) is the restore point.
**Companion file:** `script-inventory-2026-09-30.md` — every script with project, status, needs, flags, proposed action.

## How this was done (and what it does not cover)

- **Static analysis of all 239 scripts in `py scripts/` (47,902 lines) plus the 13 modules in `lib/` (2,166 lines) and 15 shell scripts.** Parsed each with Python's `ast`: docstrings, imports, hardcoded paths, API usage, function definitions, cross-references. Compared scripts pairwise for duplication.
- **Read closely:** the batch-pipeline scripts (`dtc_*`, `essay_draft_*`), `mint_source_uids.py`, `build_resonance_registry.py`, `lib/`, the shell duplicates, and the `osxphotos_export` group.
- **Not done:** no script was executed. The rest were characterised from docstrings, names, imports and `INVENTORY.md` — not read line by line. **Project/status labels in the inventory are proposals** inferred from `INVENTORY.md`, project memory and the phase docs; some need Carlos's confirmation (see "Decisions needed").
- **File dates are unreliable as an age signal:** most Personal Archaeology scripts show `2026-09-11`, the date of the path-reorg sweep, not their real age.

## Headline numbers

| | |
|---|---|
| Scripts (`py scripts/`) | 239, 47,902 lines |
| Shared library `lib/` | 13 modules — **used by 1 of 239 scripts** |
| Scripts calling the Claude API | 41 (via `anthropic.Anthropic()`, key from `ANTHROPIC_API_KEY`) |
| Scripts using local Ollama embeddings | 12 |
| Scripts with a hardcoded absolute path | 187 (most are one `BASE`/`OUT_DIR` line) |
| Distinct hardcoded path literals / of those no longer on disk | 59 / 23, across 26 scripts (some are unmounted external drives, which is expected) |
| Function names redefined in 4+ scripts | `load_jsonl` ×22, `parse_response_text` ×12, `embed_batch` ×10, `iter_files` ×8, `word_count` ×7, `card_uid` ×7, `run_cmd` ×6, `sha256_text` ×5, `norm_title` ×4 … |
| Functions with *identical* bodies in 2+ files | 77 groups, 102 redundant copies |
| Scripts with no docstring / with a `Status:` line | 31 / 2 |
| Scripts with `--dry-run` or `--apply` | 100 |
| Scripts not named anywhere in `INVENTORY.md` | 95 (some are listed only via shorthand like `dtc_{build,…}`) |

## Findings

### 1. The Batch-API pipeline was copy-pasted per pass (largest redundancy)
Every Claude Batch pass (`dtc`, `essay_draft`, `essay_scoring`, `fiction_scoring`, `tag`, `treasuremap`, `facebook_essays_subfolder`, `facebook_vignette`, `facebook_tagging`, `phaseB_resonance`, `large_unit_*`, `smallmed_*`) has its own population → requests → submit → fetch → retry → index scripts. About **65 scripts, ~10,300 lines**.

Measured overlap (code lines, comments/docstrings excluded):
- `submit_batch` ×13, 766 lines total — **84–86% identical** between pairs; they differ only in input/state file names. One generic submitter replaces all 13.
- `fetch_results` ×14, 3,199 lines — 40–84% shared: the poll loop, state handling, delimited-output parser and the **anti-fabrication quote checker** (`normalize_for_match`, `quoted_segments`) are copied. The project's own Guidelines make that checker the core safeguard, and it currently exists as many independently edited copies — a correctness risk, not just tidiness.
- `retry_failed` ×6 — ~25% shared; `build_population` ×6 — ~16% shared; `build_requests` ×14 — pass-specific (they carry the prompts). These stay per-pass.

**Proposal:** one `batch/` module providing `submit`, `poll`, `fetch`, `retry` and the shared parser/quote-checker, with each pass reduced to a small config (paths, model, prompt builder, field parser). Prompts remain per-pass files and stay subject to the existing "show the full system prompt for sign-off" rule.

### 2. `lib/` exists to fix this but was never adopted
`lib/` (ai_client, fs, hashing, ffprobe, mediainfo, naming, pdf_ops, photos, reporting, shell, text_extract, transcode) was built in early 2026 as "modular replacements for the duplicated code across Scripts/". Only `proofread_batch.py` imports it. The 2026 Personal Archaeology scripts redefine `load_jsonl` (22×), `iter_files` (8×), `sha256_text` (5×) etc. instead. Also missing from `lib/`: the Personal Archaeology helpers that recur everywhere (JSONL I/O, card title/UID/path lookup, Open-Question stripping, embedding calls, quote-checker).

**Proposal:** adopt `lib/` rather than start over — extend it with a `pa/` layer (paths, cards, jsonl, embeddings, batch) and migrate scripts to it as they are touched.

### 3. Hardcoded paths are the reason every reorganisation breaks scripts
160 scripts name `/Users/carlosdeleon/_Claude Working Folder/…`. The 2026-09-11 folder reorg and today's moves each needed sweeps. 26 scripts point at paths that no longer exist:
- `Journal Transcription Project/` (13 scripts: Project Proofread/Psych and text-audit; the data folder is gone),
- `JSON Work/livejournal_export/…` (LJ_clean, ProseClean, `rank_by_wordcount`, `classify_corpus`),
- `_Personal Archaeology/Extracted Media/`, one `phaseB_candidates.jsonl` reference, and `prepare_filing.py` → old `Scripts/` folder.

**Proposal:** one `pa/paths.py` (or `paths.toml`) holding the roots and named locations (`ARCHIVE_INDEX`, `CATALOG`, `RAW_SOURCE`, `LOCAL_DATA`…); scripts import names, never literals. The next reorg is then a one-line edit.

### 4. Completed one-shots and finished passes are mixed in with live code
Of 239 scripts, the proposal classifies: 38 + 6 active, 6 active/blocked, 79 re-runnable finished passes, **33 executed one-shots**, 9 finished experiments, 11 superseded (+2 photo), 11 paused (ProseClean), 29 dormant (older PDF/photo/proofread utilities, several versioned v1/v2/v3), 11 done (LJ export/LJ_clean), 4 unfinished.
Clearest cases:
- `facebook_dedup_batch1…6_execute.py` — six near-identical executors, all run 2026-09-24.
- `phaseA_*`, `apply_*`, `fix_*`, `recategorize_*`, `rename_kebab_*`, `dedup_remove`, `recover_bold_*`, `jti_add_category_headers`, `match_*_to_dayone` — executed corrections whose outcomes are in the Project Log.
- `phaseB_connected_components_experiment`, `giant_component_*`, `tier2_blob_*`, `singleton_tier_*`, `large_unit_scaffold_test_*` — experiments that settled the design; results live in briefs.
- Version families: `downsample_sheetmusic_pdfs` v1–v3, `update_pdf_metadata_from_names` v2/v3, `clean_pdf_filenames` v1/v2, `photos_hash_compare` (v1 superseded), `copy_photos_only_to_newspare` (v1 superseded), `2026_01_proofread` v1/v2, `tag_candidate_review_pass` / `pass2`.
- Sheet-music `smi_*` (11 of 12 superseded per memory); `osxphotos_export` `verify_export.py` and `create_delete_albums.py` (INVENTORY itself says superseded / invalid approach).

**Proposal:** move to `_deprecated/` with a header (why, replaced by, where the outcome is logged). Re-runnable passes are *not* deprecated until the batch runner exists, because the Phase 2 doc lists future drafting/redraft rounds that would reuse them.

### 5. Environment is undocumented and partly broken
- **No `requirements.txt`, no `.venv`.** `setup_env.sh` and `INVENTORY.md` both describe a shared `.venv` built from `requirements.txt` at this folder's root — neither exists.
- What scripts actually need (derived): `anthropic` (41), `numpy` (18), `openpyxl`, `pdfplumber`, `igraph` + `leidenalg` (clustering), `requests`, `osxphotos` + `photoscript`, `openai` (3), `pypdf`, `tqdm`, `Pillow`. External programs: ffprobe/ffmpeg, exiftool, mediainfo, Audiveris, MuseScore, Demucs, poppler (`pdftoppm`, `pdftotext`), `textutil`, Ollama (`qwen3-embedding:4b`). Keys: `ANTHROPIC_API_KEY`; `OPENAI_API_KEY` (3 scripts, proofreading, dormant).
- Two broken venvs sit in the tree (`VirtualEnviron/video_audit`, `path/to/venv`), both pointing at paths that no longer exist; untracked, rebuildable.
- Model IDs are string literals in ~21 places (`claude-sonnet-5` ×17, `claude-opus-5-5` ×2, `claude-opus-5`, `claude-opus-4-8`, `claude-sonnet-4-6`) — one or two scripts pin older models without saying why.

**Proposal:** a single `requirements.txt` (split `requirements-ml.txt` for igraph/leidenalg/numpy if desired), a working `setup_env.sh`, and a `models.py` constants file. Each script's docstring states its own `Needs:` line (the inventory already derives it).

### 6. Documentation has drifted
- 31 scripts have no docstring; only 2 declare `Status:`.
- `INVENTORY.md` (98 KB) is hand-kept, headed "Coding Folder Inventory", still refers to `Coding/` paths and to duplicated top-level/`_shell scripts` copies that no longer exist, and omits or shorthands 95 scripts.
- Stale paths survive in output and docstrings (e.g. `phaseB_generate_embeddings.py` prints `Ideas/Essays`).

**Proposal:** generate the inventory from script headers (`Status:`, `Needs:`, `Project:`) so it cannot drift; retire the hand-written file once generation matches it.

### 7. Smaller items
- **Identical shell copies:** `rename_by_created_date copy.sh`, `rename_by_recorded_date copy.sh`, `rename_by_recorded_date_v2 copy.sh` are byte-identical to their originals (Finder duplicates). Safe to remove (to Trash).
- **Data inside the code tree:** `_shell scripts/incomplete_report.tsv` (155 KB), `py scripts/p2m_style.mss`, `py scripts/livejournal_export_requirements.txt` — config/data/requirements that belong elsewhere.
- **Convention already partly in place:** 223 of 239 scripts have a `main()` guard and 100 have dry-run/`--apply` — the dry-run-by-default rule is mostly followed.
- **No tests.** The highest-value targets are the pure functions that will be shared (quote checker, response parser, title/path matching), because they protect data integrity.

## Proposed target structure

```
lib/                       shared, domain-neutral (fs, hashing, ffprobe, pdf_ops, …)  [exists]
pa/                        Personal Archaeology shared layer (new)
    paths.py  jsonl.py  cards.py  embeddings.py  batch/ (submit, poll, fetch, retry, parse, quotes)
py scripts/
    pa/extraction/  pa/cataloguing/  pa/resonance/  pa/curation/ (future)
    p2m/   smi/   photos/   pdf_tools/   prose_clean/   livejournal/
_deprecated/               executed one-shots, finished experiments, superseded versions
tests/                     for lib/ and pa/ pure functions
```
Phase folders mirror the project's own Extraction/Cataloguing/Curation split, so a script's location tells you which role it plays.

## Proposed sequence (each step independently verifiable, committed separately)

| # | Step | Risk | How verified |
|---|---|---|---|
| 0 | Remove the 3 identical shell copies (to Trash); update the stale `INVENTORY.md` header and notes | none | git diff |
| 1 | Add `pa/paths.py`; migrate **active** scripts only (mint, registry, embeddings, candidates) | low | `--dry-run` outputs identical before/after |
| 2 | Extend `lib/`/`pa/` with `jsonl`, `cards`, `embeddings`; replace redefinitions in active scripts | low | unit tests + dry-runs |
| 3 | Deprecate executed one-shots and finished experiments (33 + 9 + superseded) with headers | low (reversible move) | import/reference grep shows no live caller |
| 4 | Build generic `pa/batch` (submit/poll/fetch/retry + quote checker + tests); migrate **one** pass (e.g. `essay_scoring`) and diff its parsed output against the archived real output | medium | byte-compare against `*_parsed.json` from the original run |
| 5 | Migrate remaining passes, retire the copies | medium | same comparison per pass |
| 6 | `requirements.txt`, `setup_env.sh`, `models.py`, `Needs:` headers; generate `INVENTORY.md` | low | fresh-venv smoke test |
| 7 | Dormant-project archive (Proofread/Psych, ProseClean, old PDF/photo versions) — only after you confirm each | low | — |

## Decisions needed from Carlos
1. **ProseClean, Project Proofread/Psych, LiveJournal export/LJ_clean:** confirm each is paused/done. Their data paths are already gone, so they can't run today.
2. **Re-runnable batch passes:** do you expect more drafting/redraft rounds (Phase 2 lists a ~359-card redraft and 75 orphan essays)? That decides whether step 4/5 is worth doing before anything else.
3. **osxphotos / M2_01 project:** is it still active, and should the unfinished video-gap scripts be finished or dropped?
4. **Sheet music:** confirm `smi_extract_works` is the only `smi_*` script still live.
5. **OpenAI-based proofreading** (3 scripts): still needed, or fully replaced by Claude?
6. **Git identity:** commits are currently authored as `Carlos Deleon <<machine-local default identity>>` (git's automatic fallback). Set a real name/email?

## Decisions received (2026-09-30) and what was done

| Decision | Action |
|---|---|
| Project Proofread/Psych, LiveJournal export, LJ_clean: done | Moved to `_deprecated/` (step 7 for these, executed now) |
| ProseClean: was always work-in-progress, no active development | Left in place, status PAUSED |
| Batch passes: consistently successful, no redrafting expected; use a shared runner | Step 4/5 confirmed as planned (runner first; the finished one-off *executions* can be deprecated, the per-pass scripts become config) |
| M2_01 photo project: paused | Left in place, status PAUSED (no moves) |
| Sheet music: the script modified today is in use | Only the `p2m_*` (PDF→MuseScore) scripts were modified today — kept. `smi_extract_works.py` (2026-09-19) and `smi_seed_books.py` (2026-09-18) were *not*, but are the live ToC/DB pipeline (extract_works imports seed_books; memory/spec mark it active), so they stay; the 10 superseded vision-pipeline scripts were deprecated. **Confirmed by Carlos (2026-09-30): the ToC/DB pipeline is still in use.** |
| Anything using the OpenAI API → deprecated | 3 scripts + `lib/ai_client.py` deprecated (all inside the Proofread/Psych set) |

Side effect worth knowing: with `proofread_batch.py` gone, **no active script imports `lib/`** — it is now purely the seed for the shared library.

## Progress log
- **Steps 0–2 done (2026-09-30):** shell duplicates removed; `pa/paths.py` added; 6 active scripts migrated with before/after verification (see `CHANGELOG.md`). Step 0's `INVENTORY.md` refresh is deferred to step 6 (generated inventory).
- **New findings from verification:** `phaseB_build_candidates.py` is not runnable against current data (stale card paths in `phaseB_edges_full.jsonl`) — this matters for any resonance re-run and should be fixed before step 4/5 touches resonance scripts; and hash-anchored Writings UIDs change when a file is edited.
- **Step 3 (shared batch runner) — first pass done:** `essay_scoring` ported; byte-identical to the original, 10 tests. Its submit/fetch scripts retired. Honest accounting: the first pass adds code (runner + parser + spec + CLI ≈ 330 lines vs 253 replaced); the saving arrives as the other 13 submit and 14 fetch scripts (~4,000 lines) collapse onto the same runner with ~60-line pass modules.
- **Step 3 continued:** `essay_draft` and `fiction_scoring` ported; shared quote checker extracted (`pa/batch/quotes.py`). 2,470 archived records identical old↔new; 21 tests. 6 batch scripts now retired; ~8 passes (dtc, tag, treasuremap ×2, facebook_essays/vignette/tagging, phaseB resonance/large_unit/smallmed) remain, several with `===BLOCK===` output formats and retry steps still to be added to the runner.
- **Step 3 continued (retry + block parsers):** `runner.retry`, per-request metadata and runner primitives added; `dtc` ported; resonance parsers consolidated as named variants in `pa/passes/resonance.py` (the three runs have different rules — kept apart on purpose, see CHANGELOG finding) and the three resonance fetch scripts now import them (−203 lines). 34 tests. Remaining unported batch scripts are finished passes with pass-specific storage/merge logic (`tag`, `treasuremap` ×2, `facebook_*`, resonance `main()`/retry) — porting them would be code-reduction only; do it if a pass is ever re-run.

## Post-review baseline (2026-09-30)

| | Before | After |
|---|---:|---:|
| Live scripts in `py scripts/` | 239 (47,902 lines) | **179 (38,140 lines)** |
| Batch-role scripts (submit/fetch/retry) | 37 | **0** (all 14 passes on `pa_batch.py`) |
| Retired to `_deprecated/` | 0 | 62 files (9,812 lines), nothing deleted |
| Shared code (`pa/`) | — | 25 files, 3,019 lines (`paths`, `batch/`, `passes/`) |
| Tests | 0 | **59** (11 files, 1,128 lines) + 5.6 MB of golden fixtures |
| Scripts importing shared code | 1 | every active Personal Archaeology batch/identity/registry script |
| Hardcoded-path scripts migrated to `pa.paths` | 0 | 6 identity/registry/embedding scripts (the rest migrate when next touched) |
| Docs | hand-kept `INVENTORY.md`, stale docstrings | `README`, `CONVENTIONS`, ADRs 0001–0004, code-only `CHANGELOG`, generated inventory |

Steps done: 0 (shell duplicates), 1–2 (paths), 3 (batch runner incl. retry, block parsers, all passes), deprecations of finished/superseded projects (Proofread/Psych, LiveJournal, OpenAI, old sheet-music pipeline). Not done, by design or decision: resonance `cards_considered` rule reconciliation (Carlos: later session); `requirements.txt` / `models.py` / generated `INVENTORY.md` (step 6); dormant-project archive of older PDF/photo versions (step 7, needs confirmation); ProseClean and the M2_01 photo project stay in place, paused.

Open items worth a future session: (1) which resonance rule to use going forward; (2) `phaseB_edges_full.jsonl` / `phaseB_candidates.jsonl` rebuild before any resonance re-run; (3) hash-anchored Writings UIDs and lineage decisions (one proposal pending); (4) two quote-check standards; (5) the remaining ~150 scripts with hardcoded paths.

## Follow-up (2026-10-03): environment documented
Desktop noted that the environment was undocumented (no `requirements.txt`, no working `.venv`, no `models.py`). That was step 6 of this review, listed above as not done. Done now: `requirements.txt` + `requirements-optional.txt`, a corrected `setup_env.sh`, `pa/models.py` (adopted by 18 live scripts), an environment section in the README, and `tests/test_environment.py` to stop it drifting. Verified in a fresh venv: 64 tests pass. Still open from step 6: `Needs:` headers and a generated `INVENTORY.md`. See `CHANGELOG.md` (2026-10-03).

**Step 6 completed (2026-10-03):** `Project:`/`Status:`/`Needs:` headers on every script, `py scripts/gen_inventory.py` generating `INVENTORY.md`, and `tests/test_headers.py` keeping both honest (67 tests). All steps of this review are now done except the later decisions listed above.

**Descriptions (2026-10-03):** the 25 scripts that lacked one now have a real one-sentence description; the generated inventory has no undescribed entries. Remaining from this review's list: hardcoded paths (migrate when next touched) and the decisions deferred to Carlos.

**Hardcoded paths migrated (2026-10-03):** all 129 Python scripts that hardcoded locations now use `pa.paths` (897 module-level constants proved identical against the previous commit; 113 old/new pairs also compared by importing). `tests/test_no_hardcoded_paths.py` keeps it that way. The remaining open items are the decisions deferred to Carlos (resonance rule, lineage proposal, stale resonance files) and the 11 shell scripts, which still hardcode paths.
