# Script inventory

**Generated** by `py scripts/gen_inventory.py` from each script's header — do not edit by hand. To change a row, edit that script's `Project:` / `Status:` / `Needs:` header (or its docstring's first line) and regenerate. `python3 "py scripts/gen_inventory.py" --check` (run by the test suite) fails if this file is stale.

Status values: `active`, `blocked`, `done` (re-runnable / one-shot / finished experiment), `paused`, `dormant`, `superseded`, `unfinished`. Statuses were assigned in the 2026-09-30 script review (see `docs/review/`) and are the owner's to adjust. **Paths:** `pa.paths` = reads locations from `pa/paths.py` (enforced by `tests/test_no_hardcoded_paths.py`); `hardcoded` would mean absolute paths in the code. `Needs:` is derived from the code (third-party imports, external programs, API key, Ollama, drives) and checked against the header.

**299 scripts and modules** — 121 active, 104 done, 39 dormant, 23 paused, 7 unfinished, 3 blocked, 2 superseded.

## Environment

| Script | Status | What it does | Needs | Paths |
|---|---|---|---|---:|
| `_shell scripts/setup_env.sh` | active | create or update the repo's Python virtual environment (./.venv, gitignored). | python3 (3.14, python.org build) on PATH. External programs and services (ffprobe, Ollama, Audiveris, ...) | — |
| `py scripts/prepare_filing.py` | dormant | Per-project venvs under: /Users/carlosdeleon/_Python Working Folder/VirtualEnviron/<project-name>/ | stdlib only | pa.paths |

## M2_01 Photos → NewSpare

| Script | Status | What it does | Needs | Paths |
|---|---|---|---|---:|
| `_shell scripts/dryrename_by_recorded_date.sh` | paused | Dry run of rename_by_recorded_date.sh: shows the renames by recorded date it would make, changing nothing. | programs: mediainfo (not installed on this Mac); external drive: NewSpare; dry run of rename_by_recorded_date.sh | — |
| `_shell scripts/export_full_library_safe.sh` | paused | Exports the full Photos library to NewSpare with osxphotos, keeping the export database on the internal SSD. | programs: osxphotos CLI (not installed on this Mac); Photos.app library; external drive: NewSpare | — |
| `_shell scripts/rename_by_recorded_date.sh` | paused | Renames media files in a folder by their recorded date (read with mediainfo). | programs: mediainfo (not installed on this Mac); external drive: NewSpare | — |
| `_shell scripts/rename_by_recorded_date_v2.sh` | paused | Renames media files by recorded date across subfolders, storing the original filename in an extended attribute. | programs: mediainfo (not installed on this Mac), xattr; external drive: NewSpare | — |
| `py scripts/osxphotos_export/compare_hash_lists.py` | paused | Compares two CSVs produced by hash_one_root.py, entirely offline - no drive access at all. | stdlib only | — |
| `py scripts/osxphotos_export/create_delete_albums.py` | superseded | Creates one Photos album per year-month, containing exactly the verified-safe image originals (already confirmed present and intact on NewSpare) so they can be reviewed a | pip: photoscript; Photos.app library | pa.paths |
| `py scripts/osxphotos_export/export_remaining_videos.py` | unfinished | Copies the 640 videos identified as not yet in NewSpare/Videos (from video_final_unmatched.csv) into NewSpare/Videos, following the exact same dating rule as the existing | programs: ffprobe, mediainfo; external drive: NewSpare | pa.paths |
| `py scripts/osxphotos_export/hash_one_root.py` | paused | Hashes every file under a single root and saves results to a CSV, one row at a time - written and flushed to disk immediately after each file, not held in memory and writ | stdlib only | — |
| `py scripts/osxphotos_export/list_confirmed_duplicates.py` | paused | Companion to compare_hash_lists.py. | stdlib only | — |
| `py scripts/osxphotos_export/rescue_copy.py` | paused | Copies every file under a source root to a matching path under a destination root, one file at a time. | stdlib only | — |
| `py scripts/osxphotos_export/tag_delete_keyword.py` | paused | Adds the keyword "delete_these" to every verified-safe image (present in the library, confirmed intact on NewSpare) so they can all be found with one search in Photos.app | pip: photoscript; Photos.app library | pa.paths |
| `py scripts/osxphotos_export/verify_export.py` | superseded | Verifies exported files on NewSpare against their actual current source files in the Photos library, by size and SHA-1 content hash. | pip: osxphotos; external drive: M2_01, NewSpare; Photos.app library | pa.paths |
| `py scripts/osxphotos_export/verify_images.py` | paused | Verifies exported IMAGE files (HEIC/JPG/PNG/WEBP) on NewSpare against their source files in the Photos library. | pip: osxphotos; external drive: M2_01, NewSpare; Photos.app library | pa.paths |
| `py scripts/osxphotos_export/video_filename_check.py` | unfinished | Cross-checks the videos that didn't match by timestamp (video_gap_results.csv) against every filename actually present anywhere under /Volumes/NewSpare/Videos, in case a  | external drive: NewSpare | pa.paths |
| `py scripts/osxphotos_export/video_gap_check.py` | unfinished | Compares videos currently present in the M2_01 Photos library against what's already been captured in /Volumes/NewSpare/Videos, matching by QuickTime creation timestamp ( | pip: osxphotos; external drive: M2_01, NewSpare; Photos.app library | pa.paths |
| `py scripts/osxphotos_export/video_gap_check_datematch.py` | unfinished | For videos still unmatched after the timestamp (qt_creationdate) and filename checks, try matching against the "date added to library" timestamp instead of the capture-da | pip: osxphotos; external drive: M2_01, NewSpare; Photos.app library | pa.paths |

## PDF / sheet-music utilities (2025)

| Script | Status | What it does | Needs | Paths |
|---|---|---|---|---:|
| `_shell scripts/strip_leading_numbers_from_pdfs.sh` | dormant | Strips leading numbers from PDF filenames in the iCloud Sheet Music folder. | iCloud Drive 'Sheet Music' folder; standard macOS tools only (find, mv, sed) | — |
| `py scripts/clean_pdf_filenames.py` | dormant | Cleans PDF filenames under a folder (hyphens become spaces, whitespace collapsed, Title Case); dry run unless `--rename`, and name collisions get (1), (2) suffixes. | stdlib only | — |
| `py scripts/clean_pdf_filenames_v2.py` | dormant | Second version of the PDF filename cleaner: also turns underscores into ' - ' and normalizes spacing around hyphens before Title Casing; dry run unless `--rename`. | stdlib only | — |
| `py scripts/downsample_sheetmusic_pdfs.py` | dormant | Finds scanned sheet-music PDFs (250+ dpi images on at least half the pages) and writes a 200 dpi Ghostscript copy of each into `_downsample/`, moving non-scanned PDFs the | programs: pdfinfo | pa.paths |
| `py scripts/downsample_sheetmusic_pdfs_v2.py` | dormant | Second version of the scanned-PDF downsampler: same logic with the test limit raised to 1,500 files and counters that also run during a dry run. | programs: pdfinfo | pa.paths |
| `py scripts/downsample_sheetmusic_pdfs_v3.py` | dormant | Third version: drops the scanned-PDF heuristic and runs every PDF through Ghostscript at 200 dpi, counting high-dpi pages before and after, verifying the output and its c | stdlib only | pa.paths |
| `py scripts/dup_pdf.py` | dormant | dupe_reporter.py — Scan a directory, detect potential duplicate files, and write an Excel report. | pip: openpyxl | — |
| `py scripts/dupe_reporter.py` | dormant | Scan a directory, detect duplicate files, and write an Excel report. | pip: openpyxl, tqdm | — |
| `py scripts/find_duplicate_pdfs.py` | dormant | Finds duplicate PDFs under a folder by identical size and SHA-256 content and prints the groups; with `--delete` removes all but one per group (the oldest is kept, or the | external drive: M2_01 | — |
| `py scripts/find_likely_duplicate_pdfs_delete_second.py` | dormant | Groups PDFs whose normalized names match (ignoring case, '(1)' and 'copy' suffixes), lists each group by size, and with `--delete` removes the second file of each group;  | stdlib only | — |
| `py scripts/find_likely_duplicate_pdfs_metadata.py` | dormant | Lists likely duplicate PDFs using only metadata (normalized name plus file size) without opening any file; report only, deletes nothing. | stdlib only | — |
| `py scripts/insert_dash_artist_title.py` | dormant | Renames PDFs named like 'Queen We Are the Champions' to 'Queen - We Are the Champions' by guessing where the artist ends; skips names that already have a dash; dry run un | stdlib only | — |
| `py scripts/update_pdf_metadata_from_names_v2.py` | dormant | Parses 'Composer - Title' (and '- SATB' arrangement) filenames and folder names to set PDF Title, Author and Keywords with exiftool; dry run unless `--write`, existing Ti | programs: exiftool | — |
| `py scripts/update_pdf_metadata_from_names_v3.py` | dormant | Third version: no longer writes any metadata; reads each PDF's existing Title/Author/Keywords with exiftool and writes a CSV of suggested metadata inferred from filenames | programs: exiftool | — |

## Personal Archaeology shared layer (pa/)

| Script | Status | What it does | Needs | Paths |
|---|---|---|---|---:|
| `pa/batch/__init__.py` | active | Generic Claude Batch API runner: submit, poll/fetch, parse. | stdlib only | — |
| `pa/batch/blocks.py` | active | Primitives for parsing repeated `===MARKER===` blocks in model output. | stdlib only | — |
| `pa/batch/parsing.py` | active | Shared parsing for plain-text, field-labelled model output. | stdlib only | — |
| `pa/batch/quotes.py` | active | Anti-fabrication quote check: every quoted span in a model-written field must appear verbatim in the source text the model was shown. | stdlib only | — |
| `pa/batch/runner.py` | active | Submit, poll, collect and retry a Claude Batch API pass described by a PassSpec. | pip: anthropic; ANTHROPIC_API_KEY | — |
| `pa/batch/spec.py` | active | Description of one batch pass: where its files live and how to parse its output. | stdlib only | — |
| `pa/cardtext.py` | active | Read the parts of a catalog card that downstream passes need: Title (H1), Summary, Detailed Description, the numbered Open Questions, and the Card UID. | stdlib only | — |
| `pa/holds.py` | active | 'Not ready for print' marker (Carlos, 2026-10-14): a patchable JSONL registry of things that must not be written to cards, or treated as final, yet. | stdlib only | pa.paths |
| `pa/likely_duplicates.py` | active | Pairs of cards marked as likely duplicates (Carlos, 2026-10-12): not resonance, not merged yet. | stdlib only | pa.paths |
| `pa/lj_audit.py` | active | LiveJournal authorship audit (Resonance close-out brief, Step 1b): pure functions that label every LiveJournal source unit as a post or a comment, name its author, and ma | stdlib only | — |
| `pa/models.py` | active | Claude model IDs used by Personal Archaeology scripts — the one place to change them. | stdlib only | — |
| `pa/motif_origin.py` | active | Helpers for the motif review reports (Addendum 5): keywords from a motif name, ordering of carrying cards by Idea Date with the earliest marked, and the text screens for  | stdlib only | — |
| `pa/motif_vocab.py` | active | Motif vocabulary v3 (Addendum 4 decisions D1-D7): assemble the eight Desktop drafts, apply renames/merges/candidates, map existing tag lists to the new terms, and render  | stdlib only | — |
| `pa/passes/__init__.py` | active | One small module per batch pass, each exposing `SPEC` (a pa.batch.spec.PassSpec). | ANTHROPIC_API_KEY | — |
| `pa/passes/common.py` | active | Helpers shared by several pass modules. | stdlib only | pa.paths |
| `pa/passes/dtc.py` | active | Draft+Tag Combined (DTC) pass: one call per raw entry that drafts a catalog card AND tags it. | ANTHROPIC_API_KEY | pa.paths |
| `pa/passes/essay_draft.py` | active | Essay Draft pass: drafts a catalog card (title, summary, detailed description, five open questions) for each scored-worthy essay. | ANTHROPIC_API_KEY | pa.paths |
| `pa/passes/essay_scoring.py` | active | Essay-Worthy Backlog Scoring (Part C): scores each essay-worthy post on coherence, completeness and clarity and suggests a category/title. | ANTHROPIC_API_KEY | pa.paths |
| `pa/passes/facebook_essays_subfolder.py` | active | Facebook Essay Subfolder Classification: two calls per Essay-tagged unit — Call A picks the existing topic subfolder (and may propose an open-vocabulary sub_label); Call  | ANTHROPIC_API_KEY | pa.paths |
| `pa/passes/facebook_tagging.py` | active | Facebook Cataloguing tagging + drafting pass: one call per unit of Facebook text that classifies it (Essay / Fiction / Journaling / Vignette / Premise / Monologue / Poetr | ANTHROPIC_API_KEY | pa.paths |
| `pa/passes/facebook_vignette.py` | active | Facebook Vignette Subcategory Classification: one call per fiction vignette proposes an open-vocabulary `proposed_label` (and a rationale) for the vignette's kind; labels | ANTHROPIC_API_KEY | pa.paths |
| `pa/passes/fiction_scoring.py` | active | Fiction Scoring pass (vignette + character-concept buckets): scores each piece on plot, characters, setting, development and wit (1-5, each with a justification) and draf | ANTHROPIC_API_KEY | pa.paths |
| `pa/passes/handle_correction.py` | active | Handle correction (Resonance close-out brief, Step 1): any version of `paladincub` is Carlos's own LiveJournal handle, so a card that treats it as another person, an unkn | ANTHROPIC_API_KEY | pa.paths |
| `pa/passes/resonance.py` | active | Resonance review parsers: how the model's `===LINK===` / `===VERDICT:n===` answers are read. | ANTHROPIC_API_KEY | pa.paths |
| `pa/passes/resonance_large_unit.py` | active | Resonance large-unit rerun (28 units of 50+ cards, Opus): each unit is sent as a list of candidate PAIRS and answered as numbered `===VERDICT:n===` blocks (Shape C), so a | ANTHROPIC_API_KEY | pa.paths |
| `pa/passes/resonance_large_unit_scaffold_test.py` | active (finished experiment) | Large-unit scaffold TEST (4 requests, run before the production large-unit pass): same flow as resonance_large_unit but with the counted parser and per-unit detail output | ANTHROPIC_API_KEY | pa.paths |
| `pa/passes/resonance_new75.py` | active | Resonance for the 75 new orphan-essay cards: one call per candidate pair, Shape B with the quote-required v3 prompt (Part 9, Addendum 3). | ANTHROPIC_API_KEY | pa.paths |
| `pa/passes/resonance_production.py` | active | Resonance-by-API production pass: each review unit (a cluster of cards, or one pre-identified pair) is sent as one call, and the answer parsed by the unit's shape (see pa | pip: anthropic; ANTHROPIC_API_KEY | pa.paths |
| `pa/passes/resonance_quotes.py` | active | Quote-required Shape B resonance (Part 9, Addendum 3): parsing of the v3 prompt's output and mechanical verification of the two quotations against the Detailed Descriptio | stdlib only | — |
| `pa/passes/resonance_smallmed.py` | active | Resonance small/medium rerun (2026-09-24, Sonnet): the cleaned archive's small and medium review units, one call per unit, Shape A (cluster → links) or Shape B (one pair  | ANTHROPIC_API_KEY | pa.paths |
| `pa/passes/tag.py` | active | JTI Entry Tagging pass (catalog cards only): one call per card that tags it — category, quality scores, shape, motifs, provenance, lineage, status, persons — and proposes | ANTHROPIC_API_KEY | pa.paths |
| `pa/passes/treasuremap.py` | active | LiveJournal treasure-map triage (Making Treasure Maps, seven-label taxonomy): one call covers a post and/or its comments, answered as `===POST:<id>===` / `===COMMENT:<id> | ANTHROPIC_API_KEY | pa.paths |
| `pa/passes/treasuremap_dayone.py` | active | Day One treasure-map triage (second source under the same taxonomy): every call scores exactly one, already-known entry, so there is no ambiguity about which entry a bloc | ANTHROPIC_API_KEY | pa.paths |
| `pa/passes/vlog_idea.py` | active (new 2026-11-30) | Vlog Idea-card pass (Pass 2): one call per vlog entry the Summary-card pass marked `Idea?` TRUE returns zero or more card blocks (title, summary, detailed description, fi | ANTHROPIC_API_KEY | pa.paths |
| `pa/passes/vlog_resonance.py` | active (new 2026-11-30) | Resonance review for the vlog Summary cards: one call per candidate pair, with the signed-off vlog review prompt (`Briefs and Documentation/Vlog Resonance Review Prompt - | ANTHROPIC_API_KEY | pa.paths |
| `pa/passes/vlog_summary.py` | active | Vlog summary-card pass (Pass 1): one call per validated vlog transcript returns title, one line, topic blocks with exact quotes and span anchors, names, metadata, voice,  | ANTHROPIC_API_KEY | pa.paths |
| `pa/paths.py` | active | Shared filesystem locations for Personal Archaeology scripts. | stdlib only (names, but does not require, the iCloud 'Sheet Music' folder and external drives NewSpare, M2_01 — mounted only while attached) | defines them |
| `pa/same_source_merge.py` | active | Same-source essay merges (Addendum 6): the pure logic. | stdlib only | — |
| `pa/snapshot_gate.py` | active | Snapshot gate (Carlos, 2026-10-14): scripts that edit cards in bulk (the handle-correction apply, the resonance write-back) must not run unless a recent snapshot that INC | stdlib only | pa.paths |
| `pa/writeback.py` | active | Resonance write-back (close-out brief, Steps 4-5): pure functions for assembling the final list and building the reciprocal note records. | stdlib only | — |
| `pa/writeback_readiness.py` | active | Write-back readiness (Carlos, 2026-10-14: write back what is ready; do not wait for everything). | stdlib only | — |

## Personal Archaeology — Cataloguing

| Script | Status | What it does | Needs | Paths |
|---|---|---|---|---:|
| `py scripts/archive_coverage_tally.py` | active (new 2026-11-28) | Tally of every in-scope source item by word-count tier and by whether any card references it (Carlos, 2026-11-28). | stdlib only | pa.paths |

## Personal Archaeology — Cataloguing (Conversation)

| Script | Status | What it does | Needs | Paths |
|---|---|---|---|---:|
| `py scripts/vlog_conversation_sort.py` | active (new 2026-11-30; dry-run default) | Sort vlog Summary cards of entries that are primarily talking into the Conversation category (Carlos, 2026-11-30: Conversation sits beside Ideas and Journaling; entries t | stdlib only (imports pa.passes.vlog_summary, which uses ANTHROPIC_API_KEY only to submit and fetch; no API call here) | pa.paths |

## Personal Archaeology — Cataloguing (Journaling, vlog pass 2)

| Script | Status | What it does | Needs | Paths |
|---|---|---|---|---:|
| `py scripts/vlog_idea_build_requests.py` | active (new 2026-11-30; dry-run default) | Build the Batch API requests for the vlog Idea-card pass (Pass 2) over every vlog entry whose Summary card is `Idea?` TRUE. | stdlib only (ANTHROPIC_API_KEY only for the pa_batch.py submit step it feeds) | pa.paths |
| `py scripts/vlog_idea_write_cards.py` | active (new 2026-11-30; dry-run default) | Write the vlog Idea cards (Pass 2 results) into the Catalog: `Essays/<subfolder>/`, `Fiction/<subfolder>/` and `Odds and Ends/<subfolder>/`, one file per card, named by i | stdlib only (imports pa.passes.vlog_idea, which uses ANTHROPIC_API_KEY only to submit and fetch; no API call here) | pa.paths |

## Personal Archaeology — Cataloguing (Journaling, vlog)

| Script | Status | What it does | Needs | Paths |
|---|---|---|---|---:|
| `py scripts/vlog_summary_build_requests.py` | active (new 2026-11-29; dry-run default) | Build the Batch API requests for the vlog summary-card pass (Pass 1) over all validated vlog transcripts (1,105; sidecar `Archive Index/vlog_extraction_full/entries.jsonl | stdlib only (ANTHROPIC_API_KEY only for the pa_batch.py submit step it feeds) | pa.paths |
| `py scripts/vlog_summary_pilot.py` | active (new 2026-11-29; dry-run default) | Pilot of the vlog summary-card pass (Pass 1) from `Phase 2 - Cataloguing - Journaling.md` ("Vlog exception and card format"). | pip: anthropic; ANTHROPIC_API_KEY | pa.paths |
| `py scripts/vlog_summary_rerun.py` | active (new 2026-11-29; dry-run default) | Regenerate selected vlog summary records with the current prompt through the Batch API, and merge the new records into `vlog_summary_parsed.json`. | pip: anthropic; ANTHROPIC_API_KEY | pa.paths |
| `py scripts/vlog_summary_retry.py` | active (new 2026-11-29; dry-run default) | Mechanical retry for the vlog summary-card pass (Pass 1) after `pa_batch.py vlog_summary fetch`. | pip: anthropic; ANTHROPIC_API_KEY | pa.paths |
| `py scripts/vlog_summary_snap.py` | active (new 2026-11-29; dry-run default) | One-time repair of the fetched vlog summary results (`Archive Index/vlog_summary_full/vlog_summary_parsed.json`): quotes, span anchors and idea quotes that differ from th | stdlib only (imports the retry module, which needs pip anthropic and ANTHROPIC_API_KEY only for its API calls; this script makes none) | pa.paths |
| `py scripts/vlog_summary_write_cards.py` | active (new 2026-11-29; dry-run default) | Card writer for the vlog summary-card pass (Pass 1). | stdlib only (the imported pilot module needs pip anthropic and ANTHROPIC_API_KEY only for API calls, which this script never makes) | pa.paths |

## Personal Archaeology — Day One

| Script | Status | What it does | Needs | Paths |
|---|---|---|---|---:|
| `py scripts/dayone_describe_entries.py` | active (new 2026-11-28; dry-run default) | Mechanical describer for Day One entries: a deterministic, no-model description of WHAT each entry is, built from the structure the export keeps: journal name, creation d | stdlib only | pa.paths |

## Personal Archaeology — Extraction (Journaling, Requirement 3)

| Script | Status | What it does | Needs | Paths |
|---|---|---|---|---:|
| `pa/journal_units.py` | active | Journaling Extraction Requirement 3: clean text, sentence units, paragraph units and a content hash, all with offsets back to the raw text. | stdlib only | — |
| `py scripts/vlog_extraction_pilot.py` | active | Journaling Extraction Requirement 3 (clean text, sentence units, paragraph units, content hash) on the validated vlog transcripts: a 35-file pilot sample or all 1,105. | stdlib only | pa.paths |

## Personal Archaeology — Facebook

| Script | Status | What it does | Needs | Paths |
|---|---|---|---|---:|
| `py scripts/facebook_card_structuring_build.py` | done (re-runnable) | Card Structuring Pass, per `Facebook Cataloguing — Card Structuring Pass — Spec for Code.md` §§1-3. | stdlib only | pa.paths |
| `py scripts/facebook_card_structuring_dedup_calibrate.py` | done (re-runnable) | Dedup threshold calibration, per §2(d) of `Facebook Cataloguing — Card Structuring Pass — Spec for Code.md`. | pip: numpy; Ollama (qwen3-embedding:4b) | pa.paths |
| `py scripts/facebook_card_structuring_dedup_full.py` | done (re-runnable) | Full dedup check for the Card Structuring pass, per spec §2(d). | pip: numpy; Ollama (qwen3-embedding:4b) | pa.paths |
| `py scripts/facebook_comments_apply_population_rules.py` | done (re-runnable) | Step 3 of `Facebook Comments Extraction + Population Pruning — Spec for Code.md`: applies Carlos's three-bucket word-count rules and produces the pruned taggable populati | stdlib only | pa.paths |
| `py scripts/facebook_comments_extract_text.py` | done (re-runnable) | Step 2 of `Facebook Comments Extraction + Population Pruning — Spec for Code.md`: fixes the same Facebook mojibake bug already confirmed in posts (UTF-8 decoded as Latin- | stdlib only | pa.paths |
| `py scripts/facebook_dedup_autosort.py` | done (re-runnable) | Auto-classifies every candidate across all four duplicate populations (the existing 18-group file, the existing 345-item possible-duplicates queue, the 39 genuinely-new s | stdlib only | pa.paths |
| `py scripts/facebook_describe_comments.py` | active (new 2026-11-28; dry-run default) | Mechanical describer for Carlos's own Facebook comments (corpus `facebook_comment`). | stdlib only | pa.paths |
| `py scripts/facebook_describe_posts.py` | active (new 2026-11-28; dry-run default) | Mechanical describer for Facebook posts: builds a deterministic, no-model description of WHAT each post is (status update, shared link, photo upload, check-in, cross-post | stdlib only | pa.paths |
| `py scripts/facebook_extract_text.py` | done (re-runnable) | Extraction-phase text conversion for the Facebook corpus: fixes the classic Facebook mojibake bug (post text is UTF-8 that got decoded as Latin-1 somewhere in Facebook's  | stdlib only | pa.paths |
| `py scripts/facebook_pre_prune.py` | done (re-runnable) | Extraction-phase pre-pruning for the Facebook corpus: mechanically drops posts with zero real text (the "post" field, joined across the data[] array, is empty -- e.g. | stdlib only | pa.paths |
| `py scripts/facebook_print_cards.py` | done (re-runnable) | Print step for Facebook Cataloguing -- the not-yet-scoped step Card Structuring's own spec explicitly excluded (§3). | stdlib only | pa.paths |
| `py scripts/facebook_same_batch_dedup_dryrun.py` | done (re-runnable) | DRY-RUN diagnostic for `Facebook Cataloguing -- Same-Batch Duplicate Cleanup -- Spec for Code.md`. | pip: numpy | pa.paths |

## Personal Archaeology — Facebook classification passes

| Script | Status | What it does | Needs | Paths |
|---|---|---|---|---:|
| `py scripts/facebook_essays_recategorize_misfiled.py` | done (re-runnable) | Acts on Call B's `misfile_flag` findings from the Essay Subfolder Classification pass (`Facebook Cataloguing — Essay Subfolder Classification — Spec for Code.md`, §3.2):  | ANTHROPIC_API_KEY | pa.paths |
| `py scripts/facebook_essays_subfolder_aggregate.py` | done (re-runnable) | Final aggregation for the Essay Subfolder Classification pass, per §7 of `Facebook Cataloguing — Essay Subfolder Classification — Spec for Code.md`. | ANTHROPIC_API_KEY | pa.paths |
| `py scripts/facebook_essays_subfolder_build_full_population.py` | done (re-runnable) | Builds the full-run population files for the Facebook Essay Subfolder Classification pass, now that the test wave (`test_wave_callA/B.jsonl`) came back clean -- 55/55 suc | stdlib only | pa.paths |
| `py scripts/facebook_essays_subfolder_build_requests.py` | done (re-runnable) | Builds Batch API requests for the Facebook Cataloguing Essay Subfolder Classification pass, per §§2-5 of `Facebook Cataloguing — Essay Subfolder Classification — Spec for | stdlib only | pa.paths |
| `py scripts/facebook_essays_subfolder_select_test_wave.py` | done (re-runnable) | Builds the 40-unit Call A test wave + 15-unit Call B test wave for the Facebook Cataloguing Essay Subfolder Classification pass, per §6 of `Facebook Cataloguing — Essay S | stdlib only | pa.paths |
| `py scripts/facebook_essays_sublabel_cluster.py` | done (re-runnable) | Consolidates the Self & Psychology sub-label pool via local embeddings, per `Facebook Cataloguing — Essay Subfolder Classification — Spec for Code.md` §3a/§4: canonicaliz | Ollama (qwen3-embedding:4b) | pa.paths |
| `py scripts/facebook_tagging_aggregate.py` | done (re-runnable) | Final aggregation for the Facebook Cataloguing tagging+drafting pass, per §7 of `Facebook Cataloguing — Tagging Pass — Spec for Code.md`. | stdlib only | pa.paths |
| `py scripts/facebook_tagging_build_full_population.py` | done (re-runnable) | Builds the full (non-sampled) population for the Facebook Cataloguing tagging+drafting pass, per `Facebook Cataloguing — Tagging Pass — Spec for Code.md` §4: every unit i | stdlib only | pa.paths |
| `py scripts/facebook_tagging_build_requests.py` | done (re-runnable) | Builds Batch API requests for the Facebook Cataloguing tagging+drafting pass, per `Facebook Cataloguing — Tagging Pass — Spec for Code.md` §§2-7. | stdlib only | pa.paths |
| `py scripts/facebook_tagging_select_prototype.py` | done (re-runnable) | §8 of `Facebook Cataloguing — Tagging Pass — Spec for Code.md`: builds the 20-30 unit stratified prototype sample before any full run. | stdlib only | pa.paths |
| `py scripts/facebook_vignette_build_population.py` | done (re-runnable) | Builds the full population for the Vignette Subcategory Classification pass, per §2 of `Facebook Cataloguing — Vignette Subcategory Classification — Spec for Code.md`. | stdlib only | pa.paths |
| `py scripts/facebook_vignette_build_requests.py` | done (re-runnable) | Builds Batch API requests for the Vignette Subcategory Classification pass, per `Facebook Cataloguing — Vignette Subcategory Classification — Spec for Code.md` §§3-5. | stdlib only | pa.paths |
| `py scripts/facebook_vignette_cluster.py` | done (re-runnable) | Consolidates the Vignette Subcategory label pool via local embeddings, per `Facebook Cataloguing — Vignette Subcategory Classification — Spec for Code.md` §3/§4 -- canoni | pip: numpy, scipy; Ollama (qwen3-embedding:4b) | pa.paths |
| `py scripts/facebook_vignette_recategorize.py` | done (re-runnable) | Acts on the Vignette Subcategory Classification pass's clustering results (`facebook_vignette_cluster.py`'s output, complete-linkage corrected). | stdlib only | pa.paths |
| `py scripts/facebook_vignette_select_prototype.py` | done (re-runnable) | §5 of `Facebook Cataloguing — Vignette Subcategory Classification — Spec for Code.md`: builds a 25-unit stratified prototype (by description length, same convention as ev | stdlib only | pa.paths |

## Personal Archaeology — Facebook dedup

| Script | Status | What it does | Needs | Paths |
|---|---|---|---|---:|
| `py scripts/facebook_dedup_batch1_execute.py` | done (one-shot, executed) | Executes the first confirmed batch of the Facebook/Day One duplicate cleanup (2026-09-24): 24 Facebook-sourced cards confirmed as genuine duplicates of an existing Day On | stdlib only | pa.paths |
| `py scripts/facebook_dedup_batch2_execute.py` | done (one-shot, executed) | Executes the second confirmed batch of the Facebook cross-corpus duplicate cleanup (2026-09-24): 20 Facebook-sourced cards confirmed as duplicates of an existing OhLife/L | stdlib only | pa.paths |
| `py scripts/facebook_dedup_batch3_execute.py` | done (one-shot, executed) | Executes Population 3's remaining confirmed same-batch duplicates (2026-09-24) -- the gap discovered when Carlos asked whether the ~500 non-large units could be assumed d | stdlib only | pa.paths |
| `py scripts/facebook_dedup_batch4_execute.py` | done (one-shot, executed) | Executes Population 2's 138 never-individually-read CONFIRM pairs (2026-09-24) -- the "Card-Structuring dedup queue" bucket (new Facebook-sourced card vs. | stdlib only | pa.paths |
| `py scripts/facebook_dedup_batch5_execute.py` | done (one-shot, executed) | Executes Population 1's confirmed duplicates (2026-09-24) -- the 18-group exact-title/same-subfolder print-time collision file (`facebook_print_within_batch_title_duplica | stdlib only | pa.paths |
| `py scripts/facebook_dedup_batch6_execute.py` | done (one-shot, executed) | Executes Population 4's remaining confirmed duplicates (2026-09-24) -- the rebuilt Day One <-> Facebook cross-corpus check (`dayone_facebook_duplicates_rebuild_candidates | stdlib only | pa.paths |

## Personal Archaeology — Google Keep

| Script | Status | What it does | Needs | Paths |
|---|---|---|---|---:|
| `py scripts/gkeep_describe_notes.py` | active (new 2026-11-28; dry-run default) | Mechanical describer for Google Keep notes: a deterministic, no-model description of WHAT each note is, built from the structure the Takeout HTML keeps: the heading times | stdlib only | pa.paths |

## Personal Archaeology — LiveJournal

| Script | Status | What it does | Needs | Paths |
|---|---|---|---|---:|
| `py scripts/lj_describe_comments.py` | active (new 2026-11-28; dry-run default) | Mechanical describer for Carlos's OWN LiveJournal comments. | stdlib only | pa.paths |
| `py scripts/lj_describe_posts.py` | active (new 2026-11-28; dry-run default) | Mechanical describer for LiveJournal posts: a deterministic, no-model description of WHAT each post is, built from the structure the export keeps: subject, post time vers | stdlib only | pa.paths |

## Personal Archaeology — Mailbox

| Script | Status | What it does | Needs | Paths |
|---|---|---|---|---:|
| `py scripts/mailbox_describe_messages.py` | active (new 2026-11-28; dry-run default) | Mechanical describer for Carlos's own sent email in the consolidated mail archive (`OhLife/MBOX_Work/archive/mail_archive.sqlite3`, corpus `mailbox`). | stdlib only | pa.paths |

## Personal Archaeology — Names (Journaling)

| Script | Status | What it does | Needs | Paths |
|---|---|---|---|---:|
| `py scripts/names_apply_to_cards.py` | active (new 2026-11-30; dry-run default) | Apply the curated name corrections (`Archive Index/name_corrections.json`: high confidence only; not confirmed, rejected, medium or context rows) to the Journaling Summar | stdlib only | pa.paths |
| `py scripts/names_variants_csv.py` | active (new 2026-11-30; dry-run default) | A spell-check style index of every person, place, organization and work named in the Journaling Summary cards (`Catalog/Journaling`, the "## Names" lines), with a suggest | stdlib only | pa.paths |

## Personal Archaeology — OhLife

| Script | Status | What it does | Needs | Paths |
|---|---|---|---|---:|
| `py scripts/ohlife_describe_entries.py` | active (new 2026-11-28; dry-run default) | Mechanical describer for OhLife diary entries. | stdlib only | pa.paths |

## Personal Archaeology — Phase A

| Script | Status | What it does | Needs | Paths |
|---|---|---|---|---:|
| `py scripts/phaseA_fiction_tbd_reclassify.py` | done (one-shot, executed) | Moves the 589 Fiction cards that Phase A staged flat into Ideas/_TBD/ (2026-08-26) into their real subfolders under Ideas/Fiction/, per the classification decided by Clau | stdlib only | pa.paths |

## Personal Archaeology — Phase A batch passes

| Script | Status | What it does | Needs | Paths |
|---|---|---|---|---:|
| `py scripts/dtc_build_index.py` | done (re-runnable) | Step 5 (final) of the Draft+Tag Combined (DTC) pass. | stdlib only | pa.paths |
| `py scripts/dtc_build_population.py` | done (re-runnable) | Step 1 of the Draft+Tag Combined (DTC) pass. | stdlib only | pa.paths |
| `py scripts/dtc_build_requests.py` | done (re-runnable) | Step 2 of the Draft+Tag Combined (DTC) pass. | stdlib only | pa.paths |
| `py scripts/essay_draft_build_index.py` | done (re-runnable) | Step 5 (final) of the Essay Draft pass. | stdlib only | pa.paths |
| `py scripts/essay_draft_build_population.py` | done (re-runnable) | Step 1 of the Essay Draft pass. | stdlib only | pa.paths |
| `py scripts/essay_draft_build_print.py` | active | Turns an essay-draft round's index (essay_drafts_<tag>.json, from essay_draft_build_index.py) into the JSONL that step2_print_cards.py prints into the live Catalog. | stdlib only | pa.paths |
| `py scripts/essay_draft_build_requests.py` | done (re-runnable) | Step 2 of the Essay Draft pass. | stdlib only | pa.paths |
| `py scripts/essay_draft_stamp_cards.py` | active | Adds the date block and `## Source Files` to the cards just printed from an essay-draft round (essay_draft_build_print.py -> step2_print_cards.py), from the draft records | stdlib only | pa.paths |
| `py scripts/essay_scoring_build_population.py` | done (re-runnable) | Step 1 of the Essay-Worthy Backlog Scoring project (Part C — see Essay_Scoring_Backlog_Brief.md, JSON Work/JSON Work folder, section 11). | stdlib only | pa.paths |
| `py scripts/essay_scoring_build_queue.py` | done (re-runnable) | Step 5 (final) of the Essay-Worthy Backlog Scoring project (Part C — see Essay_Scoring_Backlog_Brief.md section 11). | stdlib only | pa.paths |
| `py scripts/essay_scoring_build_requests.py` | done (re-runnable) | Step 2 of the Essay-Worthy Backlog Scoring project (Part C — see Essay_Scoring_Backlog_Brief.md section 11). | stdlib only | pa.paths |
| `py scripts/fiction_scoring_build_index.py` | done (re-runnable) | Step 5 (final) of the Fiction Scoring pass (vignette + character-concept buckets). | stdlib only | pa.paths |
| `py scripts/fiction_scoring_build_population.py` | done (re-runnable) | Step 1 of the Fiction Scoring pass (vignette + character-concept buckets). | stdlib only | pa.paths |
| `py scripts/fiction_scoring_build_requests.py` | done (re-runnable) | Step 2 of the Fiction Scoring pass (vignette + character-concept buckets). | stdlib only | pa.paths |
| `py scripts/tag_build_index.py` | done (re-runnable) | Step 5 (final) of the JTI Entry Tagging pass (catalog cards only). | stdlib only | pa.paths |
| `py scripts/tag_build_population.py` | done (re-runnable) | Step 1 of the JTI Entry Tagging pass (catalog cards only — see JTI_Entry_Tagging_Project_Brief.md in _Personal Archaeology/Briefs and Documentation/). | stdlib only | pa.paths |
| `py scripts/tag_build_requests.py` | done (re-runnable) | Step 2 of the JTI Entry Tagging pass (catalog cards only). | stdlib only | pa.paths |
| `py scripts/treasuremap_build_index.py` | done (re-runnable) | Stage 4 (final) of the LiveJournal "treasure map" pipeline. | stdlib only | pa.paths |
| `py scripts/treasuremap_build_requests.py` | done (re-runnable) | Stage 1 of the LiveJournal "treasure map" pipeline (see Making_Treasure_Maps.md and treasure_map/RUBRIC.md for the full design). | stdlib only | pa.paths |
| `py scripts/treasuremap_dayone_build_index.py` | done (re-runnable) | Stage 4 (final) of the Day One treasure-map pipeline. | stdlib only | pa.paths |
| `py scripts/treasuremap_dayone_build_requests.py` | done (re-runnable) | Stage 1 of the Day One treasure-map pipeline (second source under the same project as the LiveJournal treasure-map pipeline — see projects in work/JSON Work/Making_Treasu | stdlib only | pa.paths |
| `py scripts/treasuremap_mailbox_build_pruned.py` | done (re-runnable) | Pruning/cleaning step for the Mailbox treasure-map pipeline (third source under the same project as the LiveJournal and Day One treasure-map pipelines — see projects in w | stdlib only | pa.paths |

## Personal Archaeology — Phase A support

| Script | Status | What it does | Needs | Paths |
|---|---|---|---|---:|
| `py scripts/dtc_step2_prepare.py` | done (one-shot, executed) | Prepares dtc_drafts.json (2,585 fully drafted/scored/tagged records from Pass 3, see JTI-API-PASS.md sec6.9 and Finalized brief sec6d) for its own Step 2 archive- integra | stdlib only | pa.paths |
| `py scripts/model_selection_test.py` | done (one-shot, executed) | Implements the spec in: _Personal Archaeology/Briefs and Documentation/Model Selection Test — Sonnet vs Opus.md | pip: anthropic; ANTHROPIC_API_KEY | pa.paths |
| `py scripts/tag_candidate_review_pass2_2026_08_22.py` | done (one-shot, executed) | Second motif-candidate promotion pass, same day as the first (tag_candidate_review_pass_2026_08_22.py). | stdlib only | pa.paths |
| `py scripts/tag_candidate_review_pass_2026_08_22.py` | done (one-shot, executed) | One-time cleanup + promotion pass over the JTI tagging pipeline output, run from a Claude Desktop session on 2026-08-22. | stdlib only | pa.paths |
| `py scripts/tag_source_resolvability.py` | done (one-shot, executed) | Source Resolvability Tagging (Part 2 of `Resonance Registry + Source Resolvability — Spec for Code.md`). | stdlib only | pa.paths |
| `py scripts/treasuremap_series_duplicate_check.py` | done (one-shot, executed) | Series & duplicate detector for the LiveJournal Treasure Map backlog. | stdlib only | pa.paths |

## Personal Archaeology — Writings/Vlog extraction

| Script | Status | What it does | Needs | Paths |
|---|---|---|---|---:|
| `py scripts/vlog_step0_inventory_extract.py` | blocked (waits on the 18 pending Vlog dedup flags) | Vlog Transcripts excavation, Steps 0+0.5 combined: inventory the full Vlog Transcripts corpus and extract plain text in one pass. | stdlib only | pa.paths |
| `py scripts/vlog_step1_dedup_check.py` | blocked (waits on the 18 pending Vlog dedup flags) | Vlog Transcripts excavation, Step 1: check every extracted transcript against the LIVE ARCHIVE before anything gets triaged or drafted from it. | pip: numpy; Ollama (qwen3-embedding:4b) | pa.paths |
| `py scripts/vlog_validated_rekey.py` | active | Re-keys the vlog Step 0/Step 1 files from the deleted `vlog transcripts/...` tree to the validated set in `Raw Source Data/Vlog Transcripts/Validated Transcripts/` (1,105 | pip: numpy; Ollama (qwen3-embedding:4b) | pa.paths |
| `py scripts/writings_step0_5_extract_text.py` | done | Writings excavation, Step 0.5: turn Step 0's inventory into actual plain text for every text_convertible file, and cleanly separate out everything that isn't a real triag | pip: pdfplumber; programs: textutil | pa.paths |
| `py scripts/writings_step0_inventory.py` | done | Writings excavation, Step 0: build the file-level inventory that has never existed for this folder. | stdlib only | pa.paths |
| `py scripts/writings_step1_dedup_check.py` | done | Writings excavation, Step 1: check every extracted candidate against the LIVE ARCHIVE before anything gets triaged or drafted from it -- the one structural change this ex | pip: numpy; Ollama (qwen3-embedding:4b) | pa.paths |
| `py scripts/writings_step1b_title_overlap_check.py` | done | Writings excavation, Step 1b: the title / proper-noun / quoted-phrase overlap check that Excavation Part 3 §7 calls for and that writings_step1_dedup_check.py does not do | stdlib only | pa.paths |

## Personal Archaeology — identity/registry infra

| Script | Status | What it does | Needs | Paths |
|---|---|---|---|---:|
| `py scripts/add_provenance_dates.py` | active | §7a.1 revision (Carlos, 2026-09-08). | stdlib only | — |
| `py scripts/backfill_source_files.py` | active | §7a / §7a.1 full-archive backfill (Excavation Part 3 §7a "Backfill scope", CONFIRMED Carlos 2026-09-06). | stdlib only | — |
| `py scripts/build_resonance_registry.py` | active (re-run after any write-back) | Resonance Registry (Part 1 of `Resonance Registry + Source Resolvability — Spec for Code.md`). | stdlib only | pa.paths |
| `py scripts/find_orphan_sources.py` | active | The reverse of tag_source_resolvability.py. | stdlib only | pa.paths |
| `py scripts/link_card_sources_to_uid.py` | active | Per `Unified UID Scheme -- Spec for Code.md`: appends a `source-uid:<uid>` field to each card's existing `## Source Files` line(s), resolved against `source_uid_index.jso | stdlib only | pa.paths |
| `py scripts/migrate_registries_to_card_uid.py` | active | Per `Unified UID Scheme -- Spec for Code.md`: adds a `card_uid` field to the path-keyed registries that have broken before whenever cards got renamed (the 2026-09-08 keba | stdlib only | pa.paths |
| `py scripts/mint_card_uids.py` | active | Per `Unified UID Scheme -- Spec for Code.md`: stamps a permanent `Card UID:` line onto every archive card that doesn't already have one, and builds Archive Catalog/JTI_Ba | stdlib only | pa.paths |
| `py scripts/mint_source_uids.py` | active | Per `Unified UID Scheme -- Spec for Code.md`: mints one uniform-format UID for every raw source item across every in-scope corpus, so card-to-source linking never again h | stdlib only | pa.paths |
| `py scripts/project_archive_snapshot.py` | active | Preventative-maintenance snapshot for Personal Archaeology, per Carlos's 2026-09-22 request -- guards against a repeat of this session's `phaseB_candidates.jsonl` overwri | stdlib only | pa.paths |
| `py scripts/refresh_dayone_export.py` | active | Promotes a freshly downloaded Day One "Export All" zip to the canonical Raw_Source_Data/DayOne/ export, replacing the previous one -- automating the verification done by  | stdlib only | pa.paths |
| `py scripts/repo_backup.py` | active | Off-site backup of the scripts repo as a git BUNDLE in an iCloud folder (Carlos, 2026-10-14). | git; pip: send2trash (pruning only) | — |
| `py scripts/source_word_count_backfill.py` | active | Backfills a `Source Word Count(s):` line into every live card's header block, per Carlos's 2026-09-22 request. | stdlib only | pa.paths |
| `py scripts/source_word_count_resolve.py` | active | Builds a uid -> word_count lookup across all 9 corpora, for the `Source Word Count(s):` header backfill. | stdlib only | pa.paths |
| `py scripts/step2_apply_reciprocal_edits.py` | active | Applies the "note it both ways" half of JTI Step 2 integration: for every verified cross-reference where a NEW card points at an EXISTING archive file, this appends a mat | stdlib only (imports pa; ANTHROPIC_API_KEY is not used, no API call) | pa.paths |
| `py scripts/step2_print_cards.py` | active | Mechanical "print" step for JTI Step 2 integration, as designed in the 2026-08-08 Step 2 methodology session and formalized in the Finalized JTI_Batch_Drafting_Pipeline_B | stdlib only | pa.paths |
| `py scripts/step2_update_inventory.py` | active | Final mechanical step of JTI Step 2 integration: adds one bullet per newly printed card to story_idea_inventory.md, under the correct "## <subfolder>" header within its " | stdlib only | pa.paths |

## Personal Archaeology — one-shot corrections

| Script | Status | What it does | Needs | Paths |
|---|---|---|---|---:|
| `py scripts/apply_alias_names.py` | done (one-shot, executed) | Cross-references two sender names Carlos has identified as the same real person (e.g. | programs: exiftool | — |
| `py scripts/apply_dayone_facebook_date_corrections.py` | done (one-shot, executed) | One-time correction pass: for cards whose Day One source entry was matched to a Facebook post (see dayone_facebook_duplicates.jsonl, built 2026-09-19), update the card's  | stdlib only | pa.paths |
| `py scripts/apply_dayone_matches.py` | done (one-shot, executed) | Writes the confirmed Day One source matches (from match_cards_to_dayone.py) onto the no-citation cards: - replaces the `## Source Files` `- (unresolved) \| ...` line with  | stdlib only | pa.paths |
| `py scripts/apply_identity_correction.py` | done (one-shot, executed) | Corrects a misattributed identity (e.g. | programs: exiftool | — |
| `py scripts/dayone_facebook_duplicates_rebuild.py` | done (one-shot, executed) | Rebuilds the Day One <-> Facebook cross-posting duplicate check (`dayone_facebook_duplicates.jsonl`, originally built 2026-09-19) to fix a real gap found 2026-09-23 while | stdlib only | pa.paths |
| `py scripts/dayone_reconcile_journals.py` | done (one-shot, executed) | One-time reconciliation of every known DayOne export into a single, deduplicated master dataset with each entry's originating named journal resolved. | stdlib only | pa.paths |
| `py scripts/dedup_extracted_media_sender.py` | done (one-shot, executed) | Content-dedup for one sender's folder under Extracted Media/Messenger Media/. | programs: exiftool, trash | — |
| `py scripts/dedup_remove.py` | done (one-shot, executed) | One-off dedup cleanup: removes the 117 confirmed same-source-duplicate cards identified via Phase B embeddings (see Project Log, 2026-08-29 dedup investigation entries, a | programs: trash | pa.paths |
| `py scripts/extract_messenger_media.py` | done (one-shot, executed) | Extracts photos/videos referenced in the 2021-12-20 Facebook Messenger export into Extracted Media/Messenger Media/<sender>/<sender>_NNNNN.ext, embedding as much of the s | programs: exiftool | pa.paths |
| `py scripts/fix_body_lj_ids.py` | done (one-shot, executed) | Follow-up to backfill_source_files.py. | stdlib only | — |
| `py scripts/fix_hash_filename_dayone_ids.py` | done (one-shot, executed) | Follow-up to backfill_source_files.py. | stdlib only | — |
| `py scripts/jti_add_category_headers.py` | done (one-shot, executed) | Add missing 'Category: Fiction' / 'Category: Essays' header to Just_The_Ideas .md files. | stdlib only | pa.paths |
| `py scripts/match_cards_to_dayone.py` | done (one-shot, executed) | Carlos placed a fuller Day One export (09-06-2026 JTI Addendum) with entries through Sept 2026 -- after the last export. | pip: numpy; Ollama (qwen3-embedding:4b) | pa.paths |
| `py scripts/match_nocitation_cards_to_drafts.py` | done (one-shot, executed) | Tests Carlos's hypothesis (2026-09-06): the cards we can't resolve a source for (the ~197 `no-citation` bucket from tag_source_resolvability.py) should match up with draf | stdlib only | pa.paths |
| `py scripts/match_vague_cards_to_dayone.py` | done (one-shot, executed) | The 39 "vague" residual no-citation cards (from bold_source_recovery_report.json) carry a rough period — "journal, Aug 2022", "dictated note Jan 2022" — but no id/exact d | pip: numpy; Ollama (qwen3-embedding:4b) | pa.paths |
| `py scripts/recategorize_speculative_to_standalone.py` | done (one-shot, executed) | Carlos, 2026-09-08: 21 cards are mischaracterized as game/speculative-game premises; they are ordinary standalone premises. | stdlib only | pa.paths |
| `py scripts/recover_bold_source_lines.py` | done (one-shot, executed) | Fixes a `tag_source_resolvability.py` classifier miss (found by Carlos, 2026-09-07): `extract_citation` only recognised `**Source material (X):**` (parenthetical form). | stdlib only | pa.paths |
| `py scripts/rename_kebab_card_filenames.py` | done (one-shot, executed) | Carlos, 2026-09-08: rename every card whose filename uses dashes in place of spaces (kebab-case slug, e.g. | stdlib only | pa.paths |
| `py scripts/writings_fuller_draft_rewrite.py` | done (one-shot, executed) | Mechanical scaffold for `Writings Fuller-Draft Rewrite — Spec for Code.md` (Desktop, 2026-09-08). | pip: anthropic; ANTHROPIC_API_KEY | pa.paths |
| `py scripts/writings_merge_write.py` | done (one-shot, executed) | Writings ingestion Step 1 hand-off: the dedup work (Steps 0-1b, adjudication closed 2026-09-06) found ~72 existing archive cards that have a Writings-archive file as an * | stdlib only | pa.paths |

## Personal Archaeology — resonance (Journaling)

| Script | Status | What it does | Needs | Paths |
|---|---|---|---|---:|
| `py scripts/vlog_resonance_build_requests.py` | active (new 2026-11-30; dry-run default) | Build the Batch API requests for resonance review of the vlog Summary-card candidate pairs (`Archive Index/vlog_resonance_candidate_pairs.jsonl`, from vlog_summary_find_c | stdlib only (ANTHROPIC_API_KEY only for the pa_batch.py submit step it feeds) | pa.paths |
| `py scripts/vlog_resonance_registry.py` | active (new 2026-11-30; dry-run default) | Turn the model's vlog resonance verdicts (`Archive Index/vlog_resonance/vlog_resonance_parsed.json`) into the vlog resonance registry (`Archive Index/vlog_resonance_regis | stdlib only (no API call; imports pa.passes.vlog_resonance, which uses ANTHROPIC_API_KEY only to submit and fetch) | pa.paths |
| `py scripts/vlog_resonance_write_cards.py` | active (new 2026-11-30; dry-run default) | Write the "## Resonance" section of each vlog Summary card in Catalog/Journaling from the vlog resonance registry (`Archive Index/vlog_resonance_registry.jsonl`, kept lin | stdlib only | pa.paths |
| `py scripts/vlog_summary_embed.py` | active (new 2026-11-29; dry-run default) | Resonance step 1 for the Journaling summary cards: embed each vlog summary card in pieces, locally, with the same model as the idea cards (Ollama qwen3-embedding:4b, 2560 | Ollama (qwen3-embedding:4b); imports a module that names ANTHROPIC_API_KEY, but this script makes no API call | pa.paths |
| `py scripts/vlog_summary_find_candidates.py` | active (new 2026-11-29; dry-run default) | Resonance step 2 for the Journaling summary cards: shortlist candidate pairs from the local vectors (`vlog_summary_embeddings.jsonl`, from vlog_summary_embed.py, and the  | pip: numpy | pa.paths |

## Personal Archaeology — resonance (Phase B)

| Script | Status | What it does | Needs | Paths |
|---|---|---|---|---:|
| `py scripts/phaseB_build_candidates.py` | blocked (reads Sept 4 experiment artifacts with stale paths; hand-tuned for the old card population; cannot run on the current catalog) | Regenerates `phaseB_candidates.jsonl` as the single, final combination of every population the resonance-review clustering project has now resolved, per the "Once this co | pip: numpy | pa.paths |
| `py scripts/phaseB_find_candidates.py` | active | Phase B, step 2: turn phaseB_embeddings.jsonl (one 2560-dim vector per live JTI catalog card, from phaseB_generate_embeddings.py) into a shortlist of candidate cross-refe | pip: numpy | pa.paths |
| `py scripts/phaseB_generate_embeddings.py` | active | Phase B, step 1: generate one embedding vector per live JTI catalog card, via a local Ollama server running qwen3-embedding:4b (see Finalized JTI_Batch_Drafting_Pipeline_ | Ollama (qwen3-embedding:4b) | pa.paths |
| `py scripts/phaseB_mark_new_isolates.py` | active | Mechanically marks the 5 new isolate cards surfaced by the 2026-09-24 post-cleanup review-unit re-cluster (`phaseB_review_units_recluster_check.py`) as reviewed with zero | stdlib only | pa.paths |
| `py scripts/phaseB_new_giant_component_subcluster.py` | active | Applies the exact technique of `phaseB_giant_component_subclustering.py` (Leiden community detection via igraph/leidenalg, RBConfigurationVertexPartition, real-similarity | pip: igraph, leidenalg, numpy | pa.paths |
| `py scripts/phaseB_postcleanup_build_writeback.py` | active | Converts the 2026-09-25 post-cleanup production run's two parsed result files -- `large_unit_production_parsed.json` (28-unit Opus 5.5 Shape C pass, `confirmed_pairs`) an | stdlib only | pa.paths |
| `py scripts/phaseB_resonance_build_writeback.py` | active | Stage 4 of the production Resonance-by-API pass. | stdlib only | pa.paths |
| `py scripts/phaseB_resonance_theme_clusters.py` | active | Finds the most common recurring themes/mechanisms across the resonance pass's 1,158 unique confirmed connections (resonance_parsed.json), so Carlos can get a "what did th | pip: igraph, leidenalg, numpy; Ollama (qwen3-embedding:4b) | pa.paths |
| `py scripts/phaseB_review_units_recluster_check.py` | active | Post-duplicate-cleanup connectivity check for `phaseB_new_review_units_2026-09-22.json`, per Carlos's 2026-09-24 instruction to re-cluster after removing 47 duplicate car | pip: numpy | pa.paths |
| `py scripts/phaseB_tag_motif_edges.py` | active | Steps 1-8 of "Tag/Motif Edge Merge — Additive Candidate Generation.md", operating on tags_index_reconciled.json (Step 0's output, 4,647 / 4,685 live cards, 99.2% coverage | stdlib only | pa.paths |
| `py scripts/phaseB_tags_reconcile.py` | active | Step 0 of "Tag/Motif Edge Merge — Additive Candidate Generation.md" (corrected spec, 2026-09-05). | stdlib only | pa.paths |

## Personal Archaeology — resonance batch runs

| Script | Status | What it does | Needs | Paths |
|---|---|---|---|---:|
| `py scripts/phaseB_large_unit_production_build_requests.py` | done (re-runnable) | Builds the production Batch API requests for the full 28-unit large-unit resonance pass, per the design locked in `Facebook Cataloguing -- Resonance Review, Large-Unit Ha | stdlib only | pa.paths |
| `py scripts/phaseB_resonance_build_requests.py` | done (re-runnable) | Stage 1 of the production Resonance-by-API pass (Briefs and Documentation/Resonance by API — Production Cluster Review Pass.md). | stdlib only | pa.paths |
| `py scripts/phaseB_smallmed_production_build_requests.py` | done (re-runnable) | Builds the production Batch API requests for the ~500 non-large review units (2-49 cards each) against the FULLY-CLEANED post-cleanup review units file (`phaseB_new_revie | stdlib only | pa.paths |
| `py scripts/resonance_new75_full_build.py` | active (build only; submission is `pa_batch.py resonance_new75 submit --requests resonance_new75_full_requests_v41_sonnet55_high.json ...`) | Full resonance request set in the R4 configuration (Addendum 12, Part B1-B2). | stdlib only (imports pa; ANTHROPIC_API_KEY is not used, no API call) | pa.paths |
| `py scripts/resonance_new75_full_report.py` | active (report only) | Report and spot-check files for the full resonance run (Addendum 12, Part B4 and Part C). | stdlib only (imports pa.passes; ANTHROPIC_API_KEY is not used, no API call) | pa.paths |
| `py scripts/resonance_new75_pilot_report.py` | active (report only) | Pilot report for the v3 quote-required Shape B run (Addendum 8, B4/B5). | stdlib only | pa.paths |
| `py scripts/resonance_new75_pilot_v41_report.py` | active (report only) | Report for R4 (Sonnet 5.5, effort high, v4.1 prompt) against the Sonnet 5 / v3 pilot and R2 (Addendum 11, section 6). | stdlib only (imports pa.passes; ANTHROPIC_API_KEY is not used, no API call) | pa.paths |
| `py scripts/resonance_new75_pilot_v41_run.py` | active | R4 pilot: Sonnet 5.5 at effort high with the v4.1 prompt (Addendum 11, Part B). | ANTHROPIC_API_KEY (preflight --apply only) | pa.paths |
| `py scripts/resonance_new75_pilot_v4_build.py` | active (build only; submission is `pa_batch.py resonance_new75 submit --requests resonance_new75_pilot_requests_v4_sonnet55.json ...`) | Build the Sonnet 5.5 + v4-prompt pilot request file (Addendum 10, R2). | stdlib only | pa.paths |
| `py scripts/resonance_new75_pilot_v4_report.py` | active (report only) | Report for the Sonnet 5.5 + v4 pilot (R2) against the Sonnet 5 + v3 pilot (Addendum 10, section 6). | stdlib only (imports pa.passes; ANTHROPIC_API_KEY is not used, no API call) | pa.paths |
| `py scripts/resonance_new75_same_source_flag.py` | active | Flags candidate pairs for the 75 new orphan-essay cards whose two cards draw on the same source (Tagging and Resonance Prep — Spec for Code, Addendum 1, Part 8), so Carlo | stdlib only | pa.paths |
| `py scripts/resonance_new75_widen_pairs.py` | active | Reports how many candidate pairs a lower similarity floor adds for the 75 new orphan-essay cards, and writes the widened pair set to a NEW file (Tagging and Resonance Pre | pip: numpy | pa.paths |
| `py scripts/resonance_shapeb_build_requests.py` | active (build and dry-run only; submission awaits Carlos) | Builds the Shape B (one pair per call) resonance requests for the 75 new orphan-essay cards against their candidate neighbours (Tagging and Resonance Prep — Spec for Code | stdlib only | pa.paths |
| `py scripts/resonance_shapeb_v3_build.py` | active (build and dry-run only; submission awaits Carlos) | Shape B resonance requests for the 75 new orphan-essay cards with the quote-required v3 prompt (Part 9, Addendum 3). | stdlib only | pa.paths |
| `py scripts/same_post_duplicate_check.py` | active (report only) | Same-post duplicate check (Addendum 8, Part A). | numpy | pa.paths |

## Personal Archaeology — resonance close-out

| Script | Status | What it does | Needs | Paths |
|---|---|---|---|---:|
| `py scripts/handle_correction_apply.py` | unfinished (written and tested on synthetic data; awaits Desktop's go on the plan) | Handle correction, apply (Resonance close-out brief, Step 1). | Ollama (qwen3-embedding:4b) for the re-embedding; stdlib otherwise (imports pa.passes; ANTHROPIC_API_KEY is not used, no API call) | pa.paths |
| `py scripts/handle_correction_build.py` | active (build only) | Handle correction, build (Resonance close-out brief, Step 1). | stdlib only (imports pa; ANTHROPIC_API_KEY is not used, no API call) | pa.paths |
| `py scripts/handle_correction_plan.py` | active (report only) | Handle correction, plan (Resonance close-out brief, Step 1). | ANTHROPIC_API_KEY (only to fetch the results the first time) | pa.paths |
| `py scripts/holds_build.py` | active | Build the 'not ready for print' registry (Carlos, 2026-10-14) and the write-back readiness tiers. | stdlib only (imports pa; ANTHROPIC_API_KEY is not used, no API call) | pa.paths |
| `py scripts/holds_report.py` | active | Report on the 'not ready for print' registry (Carlos, 2026-10-14): what is held, by group, who owns clearing it, what would clear it, and where the detail lives. | stdlib only | pa.paths |
| `py scripts/lj_authorship_audit.py` | active (read only) | LiveJournal authorship audit (Resonance close-out brief, Step 1b widened), THREAD-AWARE version. | stdlib only (imports pa.passes; ANTHROPIC_API_KEY is not used, no API call); pdftotext (poppler) for the PDF books | pa.paths |
| `py scripts/resonance_final_write_back_list.py` | active | Final resonance write-back list (close-out brief, Step 4) and the record file for the Phase B apply tool (Step 5, plan only). | stdlib only (imports pa; ANTHROPIC_API_KEY is not used, no API call) | pa.paths |

## Personal Archaeology — resonance experiments

| Script | Status | What it does | Needs | Paths |
|---|---|---|---|---:|
| `py scripts/phaseB_connected_components_experiment.py` | done (finished experiment) | Phase B threshold experiment. | pip: numpy | pa.paths |
| `py scripts/phaseB_giant_component_full_communities.py` | done (finished experiment) | Closes the outstanding loose end flagged in _Personal Archaeology/Briefs and Documentation/Giant-Component Sub-Clustering Experiment.md ("Next step" paragraph, Desktop de | pip: igraph, leidenalg | pa.paths |
| `py scripts/phaseB_giant_component_subclustering.py` | done (finished experiment) | Follow-up to phaseB_connected_components_experiment.py. | pip: igraph, leidenalg, numpy | pa.paths |
| `py scripts/phaseB_large_unit_edge_cut_analysis.py` | done (finished experiment) | Answers Desktop's 2026-09-23 follow-up in §5 of `Facebook Cataloguing -- Resonance Review, Large-Unit Handling -- Spec for Code.md`, before its per-unit re-clustering dec | pip: igraph, leidenalg, numpy | pa.paths |
| `py scripts/phaseB_large_unit_scaffold_test_build_requests.py` | done (finished experiment) | Builds the 4 Batch API requests for the §3 two-model comparison test (`Facebook Cataloguing -- Resonance Review, Large-Unit Handling -- Spec for Code.md`, §3 as finalized | stdlib only | pa.paths |
| `py scripts/phaseB_singleton_tier_handling.py` | done (finished experiment) | Implements the spec in: _Personal Archaeology/Briefs and Documentation/Singleton Review — Three-Tier Near-Miss Handling.md | pip: numpy | pa.paths |
| `py scripts/phaseB_tier2_blob_subclustering.py` | done (finished experiment) | Fixes a real defect found while estimating production cost from the regenerated phaseB_candidates.jsonl: Tier 2's own connected-components pass (Singleton Review — Three- | pip: igraph, leidenalg, numpy | pa.paths |

## Personal Archaeology — tagging prep (2026-10)

| Script | Status | What it does | Needs | Paths |
|---|---|---|---|---:|
| `py scripts/motif_exemplars_extract.py` | done (re-runnable) | Picks 2-3 representative already-tagged cards per motif so Desktop can write each motif's one-line definition from examples instead of from scratch (Tagging and Resonance | pip: numpy | pa.paths |
| `py scripts/motif_exemplars_repick.py` | active | Re-picks motif exemplars (v2) so Desktop can write each motif's definition from cards that show where the motif's actual centre of use sits (Tagging and Resonance Prep —  | pip: numpy | pa.paths |
| `py scripts/motif_queue_promotion_report.py` | done (re-runnable; per-term heading also reports distinct source-uids, Addendum 5 E5) | Evidence for Carlos's post-prototype decision on promoting queued motif terms (Tagging and Resonance Prep — Spec for Code, Part 2). | pip: numpy; Ollama (qwen3-embedding:4b) | pa.paths |
| `py scripts/resonance_spotcheck_build_sample.py` | paused (Part 5 dropped by Carlos 2026-10-04; revisit the cards_considered rule when a Shape A run is next planned) | Builds the blinded precision spot-check for the `cards_considered` rule (Tagging and Resonance Prep — Spec for Code, Part 5; Decision 5). | stdlib only | pa.paths |
| `py scripts/resonance_spotcheck_score.py` | paused (Part 5 dropped by Carlos 2026-10-04; revisit the cards_considered rule when a Shape A run is next planned) | Scores Desktop's verdicts on the blinded resonance spot-check (Tagging and Resonance Prep — Spec for Code, Part 5, Step 4). | stdlib only | pa.paths |
| `py scripts/tag_motif_yield_report.py` | done (re-runnable) | Two questions about the 2026-09-05 production resonance run (Tagging and Resonance Prep — Spec for Code, Part 4). | pip: numpy | pa.paths |

## Personal Archaeology — tagging prep (Addendum 3, item R)

| Script | Status | What it does | Needs | Paths |
|---|---|---|---|---:|
| `py scripts/source_uid_gap_report.py` | done (re-runnable) | Item R (Part 9 / Addendum 3): reconcile the count of `## Source Files` lines that carry no `source-uid`. | stdlib only | pa.paths |

## Personal Archaeology — tagging prep (Addendum 4)

| Script | Status | What it does | Needs | Paths |
|---|---|---|---|---:|
| `py scripts/motif_migration_apply.py` | unfinished (written and dry-run tested; apply awaits Desktop review and Carlos's go) | Apply the motif renames, merges and parent co-tags to the live tag index (Addendum 4). | stdlib only | pa.paths |
| `py scripts/motif_migration_plan.py` | done (re-runnable) | Dry-run migration plan for the live tag index after the motif vocabulary merge (Addendum 4). | stdlib only | pa.paths |
| `py scripts/motif_vocab_v3_build.py` | done (re-runnable) | Assemble the eight Desktop motif-definition drafts into the v3 vocabulary draft (Addendum 4). | stdlib only | pa.paths |

## Personal Archaeology — tagging prep (Addendum 4/5)

| Script | Status | What it does | Needs | Paths |
|---|---|---|---|---:|
| `py scripts/motif_candidates_report.py` | active | List motif candidates (D7) with `live_cards` and `distinct_sources`, and flag those with 3 or more distinct source-uids (promotable; Addendum 5 E5). | stdlib only | pa.paths |

## Personal Archaeology — tagging prep (Addendum 5)

| Script | Status | What it does | Needs | Paths |
|---|---|---|---|---:|
| `py scripts/motif_origin_cards.py` | done (re-runnable) | Origin-card lookup for eight motifs whose meaning is uncertain (Addendum 5 section 6). | stdlib only | pa.paths |
| `py scripts/motif_parent_gain_review.py` | done (re-runnable) | Review lists for the merged diagnosis motif (Addendum 5 section 6b). | stdlib only | pa.paths |

## Personal Archaeology — tagging prep (Addendum 6)

| Script | Status | What it does | Needs | Paths |
|---|---|---|---|---:|
| `py scripts/author_handle_attribution_report.py` | done (re-runnable) | Handle-attribution report (Addendum 6, Step 11). | stdlib only | pa.paths |
| `py scripts/same_source_merge_apply.py` | unfinished (written and tested on synthetic data; apply awaits Desktop review and Carlos's go) | Apply the nine same-source essay merges (Addendum 6, Steps 6, 7 and 9). | pip: send2trash; programs: osascript | pa.paths |
| `py scripts/same_source_merge_plan.py` | done (re-runnable) | Dry-run plan for merging the nine Essays/Essays same-source card pairs (Addendum 6, Steps 0-8). | stdlib only | pa.paths |
| `py scripts/same_source_pairs_archivewide.py` | done (re-runnable) | Archive-wide report of live cards that share a `source-uid` with another live card (Addendum 6 section 5). | stdlib only | pa.paths |

## Personal Archaeology — tagging prep (Addendum 7)

| Script | Status | What it does | Needs | Paths |
|---|---|---|---|---:|
| `py scripts/motif_eponymous_cards.py` | done (re-runnable) | Eponymous-card report (Addendum 7 section 4). | stdlib only | pa.paths |

## Photo A archive dedup

| Script | Status | What it does | Needs | Paths |
|---|---|---|---|---:|
| `_shell scripts/move_photo_archive_v1.sh` | dormant | Hash-index based dedup mover for Photo A libraries into the archive, with a persistent SHA-256 index; excludes video. | external drive: Photo A; standard macOS tools (shasum, find, mv) | — |

## Photo/video library utilities (Jan–Feb 2026)

| Script | Status | What it does | Needs | Paths |
|---|---|---|---|---:|
| `py scripts/copy_photos_only_to_newspare.py` | dormant | Copies the files listed on the PhotosOnlyCandidates sheet of a staged hash-compare workbook (in the Photos library but missing from NewSpare) into a `_FromPhotos_Missing` | pip: openpyxl | — |
| `py scripts/copy_photos_only_to_newsparev2.py` | dormant | Second version of the photos-only copier: adds a free-space reserve that stops the copy when the destination runs low, and a choice between `ditto` (keeps macOS metadata) | pip: openpyxl; programs: ditto | — |
| `py scripts/export_video_metadata_csv.py` | dormant | Export ffprobe metadata for all files under a root to ONE CSV. | pip: tqdm; programs: ffprobe; external drive: NewSpare | pa.paths |
| `py scripts/h264_to_h265.py` | dormant | Batch video maintenance tool (mechanical, no judgment calls): | programs: ffmpeg, ffprobe | — |
| `py scripts/media_audit.py` | dormant | Video_Audit (portable, run-from-root) | programs: ffprobe, mediainfo | — |
| `py scripts/photos_hash_compare.py` | dormant | Compares SHA-256 hashes of every original in an Apple Photos library against a folder and writes matches, photos-only, folder-only and duplicate-hash files to an Excel wo | pip: openpyxl | — |
| `py scripts/photos_hash_compare_staged.py` | dormant | Faster staged version of the Photos-vs-folder hash comparison: ignores files over 1 GB, matches by size, then a fast head-and-tail hash, then full SHA-256 only for the ca | pip: openpyxl | — |
| `py scripts/remux_hevc_mov_to_mp4.py` | dormant | Purpose: - Remux HEVC/H.265 .MOV files to .MP4 without re-encoding (stream copy) - Map ONLY supported streams: - Video: 0:v:0 - Audio: only streams with supported codecs  | programs: ffmpeg, ffprobe; external drive: M2_01 | pa.paths |

## ProseClean

| Script | Status | What it does | Needs | Paths |
|---|---|---|---|---:|
| `py scripts/audit_output.py` | paused | Audit cleaned/flagged output against source — corpus-wide QA pass. | stdlib only | — |
| `py scripts/batch_process.py` | paused | Batch (async, 50% off) version of the prose-clean pipeline for the full archive. | pip: anthropic; ANTHROPIC_API_KEY | — |
| `py scripts/build_review_artifact.py` | paused | Generate the review artifact HTML by embedding review_subset.json into the template. | stdlib only | — |
| `py scripts/classify_corpus.py` | paused | Corpus triage: classify every post as worth sending to the API for prose- cleaning, or not - to cut cost and noise before rebuilding the pipeline. | stdlib only | pa.paths |
| `py scripts/diff_audit.py` | paused | Word-level diff audit: find large contiguous insertions (possible fabricated content) or deletions across every processed post/comment in the corpus. | stdlib only | — |
| `py scripts/full_similarity_scan.py` | paused | Full-corpus similarity scoring: compute a sequence-similarity ratio between every original and clean_text pair (posts and Carlos's own comments), not just the ones that t | stdlib only | — |
| `py scripts/process_posts.py` | paused | Prose-clean LiveJournal posts (and Carlos's own embedded comments) via the Claude API. | pip: anthropic; ANTHROPIC_API_KEY | pa.paths |
| `py scripts/rank_by_wordcount.py` | paused | Rank LiveJournal posts by actual post.body prose word count (not file size). | stdlib only | pa.paths |
| `py scripts/scan_truncation.py` | paused | Retroactive scan: find already-written output/flagged files where a Carlos comment present in the source has neither clean_text nor clean_flag in the output - the silent- | stdlib only | — |
| `py scripts/vlog_proofread_diff_audit.py` | paused | Audits the OpenAI-based proofreading/structuring pass that was run over vlog transcripts, by diffing each `_Proofread/<year>/P_*.txt` file (still at `projects in work/Jus | stdlib only | pa.paths |
| `py scripts/vlog_redo_proofread.py` | paused | Redo prose-cleaning for the 18 vlog transcripts where the prior (non-Claude, OpenAI-based) proofreading pass silently truncated the output — see projects in work/ProseCle | pip: anthropic; ANTHROPIC_API_KEY | pa.paths |

## Shared batch runner

| Script | Status | What it does | Needs | Paths |
|---|---|---|---|---:|
| `py scripts/pa_batch.py` | active | Generic replacement for the per-pass *_submit_batch.py / *_fetch_results.py scripts. | pip anthropic; ANTHROPIC_API_KEY (only for --apply / fetch). | pa.paths |

## Shared library (lib/)

| Script | Status | What it does | Needs | Paths |
|---|---|---|---|---:|
| `lib/ffprobe.py` | dormant (no active script imports lib/; seed of the shared library) | Video probing via ffprobe (JSON output), stream parsing, metadata extraction. | programs: ffprobe | — |
| `lib/fs.py` | dormant (no active script imports lib/; seed of the shared library) | File walking, text I/O, path helpers. | stdlib only | — |
| `lib/hashing.py` | dormant (no active script imports lib/; seed of the shared library) | Checksums, file fingerprinting, deduplication helpers. | stdlib only | — |
| `lib/mediainfo.py` | dormant (no active script imports lib/; seed of the shared library) | Recorded/creation date extraction via mediainfo, xattr helpers. | programs: ffprobe, mediainfo, xattr | — |
| `lib/naming.py` | dormant (no active script imports lib/; seed of the shared library) | Filename normalization, title-casing, string cleaning. | stdlib only | — |
| `lib/pdf_ops.py` | dormant (no active script imports lib/; seed of the shared library) | PDF scanning, downsampling, filename parsing, metadata helpers. | programs: exiftool, pdfinfo | — |
| `lib/photos.py` | dormant (no active script imports lib/; seed of the shared library) | Apple Photos library helpers and photo-file copy utilities. | stdlib only | — |
| `lib/reporting.py` | dormant (no active script imports lib/; seed of the shared library) | CSV and Excel output helpers. | pip: openpyxl | — |
| `lib/shell.py` | dormant (no active script imports lib/; seed of the shared library) | Subprocess wrappers, tool detection, venv bootstrap. | stdlib only | — |
| `lib/text_extract.py` | dormant (no active script imports lib/; seed of the shared library) | Multi-format text extraction with optional windowing. | pip: pdfplumber, python-docx | — |
| `lib/transcode.py` | dormant (no active script imports lib/; seed of the shared library) | FFmpeg encode / remux operations, progress display. | programs: ffmpeg | — |

## Shared tooling

| Script | Status | What it does | Needs | Paths |
|---|---|---|---|---:|
| `py scripts/gen_inventory.py` | active | Generate INVENTORY.md from every script's header, so the inventory cannot drift from the code. | stdlib only | — |

## Star Wars leitmotif melodies (hand transcription to MusicXML)

| Script | Status | What it does | Needs | Paths |
|---|---|---|---|---:|
| `py scripts/sw_melodies_to_mxl.py` | active | Build one MusicXML (.mxl) file holding the 18 Star Wars leitmotif melodic incipits transcribed by hand from Frank Lehman's "Complete Catalogue of the Musical Themes of St | stdlib only | — |

## text/transcript tools

| Script | Status | What it does | Needs | Paths |
|---|---|---|---|---:|
| `_shell scripts/find_incomplete_transcripts.sh` | dormant | Flags .txt files whose last line doesn't end in sentence punctuation (possibly truncated transcripts). | standard macOS tools only (awk, find, sed) | — |

## vlogs/audio (MediaChub)

| Script | Status | What it does | Needs | Paths |
|---|---|---|---|---:|
| `_shell scripts/copy_unique_dir2.sh` | dormant | Dedup-copies audio files by normalized filename between two vlog directories (copies only those not already in the other). | external drive: MediaChub; standard macOS tools only (find, cp) | — |
| `_shell scripts/copy_unique_dir2_bash32.sh` | dormant | Same dedup-copy as copy_unique_dir2.sh, written for bash 3.2 (macOS default). | external drive: MediaChub; bash 3.2-compatible variant of copy_unique_dir2.sh (awk, comm, sed, sort) | — |
| `_shell scripts/rename_by_created_date.sh` | dormant | ffprobe-based renamer: renames vlog files in _toberenamed by their creation date. | programs: ffprobe; external drive: MediaChub | — |

## Retired (`_deprecated/`)

Nothing is deleted; see `_deprecated/README.md` for why each group was retired.

| Folder | Files |
|---|---:|
| `batch_scripts_replaced_by_pa_batch/` | 33 |
| `livejournal/` | 12 |
| `ljaparse_attempt/` | 4 |
| `pdf_to_musescore_v1/` | 11 |
| `proofread_psych/` | 8 |
| `sheet_music_vision_pipeline/` | 10 |

Test fixtures, tests and docs are not inventoried here: see `README.md`.
