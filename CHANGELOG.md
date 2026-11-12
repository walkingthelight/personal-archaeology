# Changelog
Code-only. Newest first. See `docs/CONVENTIONS.md`.

## 2026-11-11 (Split-out of four projects into their own repos)
### Removed
- `py scripts/clean_the_play/`, `py scripts/pdf_to_musescore/` + `lib/scorekit/`, `py scripts/smi_extract_works.py` + `smi_seed_books.py`, `py scripts/extract_makemusic_vocals.py`, their tests (`test_clean_the_play`, `test_extend_notes`, `test_prep`, `test_scorekit`) and the pdf-to-musescore ADRs 0005-0011: all now live in the private repos `clean-the-play`, `pdf-to-musescore`, `sheet-music-inventory` and `makemusic` under `walkingthelight`, with their history and a local `paths.py` each. Their older entries below stay as history; later entries for Clean the Play are in that repo's CHANGELOG.
- `pa/paths.py`: `CLEAN_THE_PLAY*`, `PDF_TO_MUSESCORE`, `MY_SCORES` (they moved to the split repos' own `paths.py`). `requirements.txt`: `mido`, `Pillow`; `requirements-optional.txt`: `torch`.
### Changed
- `README.md`: a table of the four standalone repos replaces the Clean the Play row; the old repo name is now `personal-archaeology`.

## 2026-11-11 (Clean the Play: rounded-down chords fixed in the run)
### Changed
- `run.py` (`process_paths`, new `extend=True` argument): every transcription is passed through `extend_notes.process_score` before it is written, so P2 chords rounded down to the benchmark note are already lengthened in new outputs; the per-play line reports how many. `extend=False` reproduces the old output exactly (use it to compare against archived sets). Checked on Alone: the run's output equals the file corrected afterwards by `extend_notes.py`. `extend_notes.py` is still the tool for existing files and is idempotent.

## 2026-11-11 (Clean the Play: mxl_to_mp3)
### Added
- `clean_the_play/mxl_to_mp3.py SRC [--out DIR] [--force]`: exports every `.mxl` in SRC to MP3 with MuseScore 4 in two single-launch `-j` batches (.mxl -> temporary .mscz, then .mscz -> .mp3), writing the Muse Sounds Grand Piano into each temporary score's `audiosettings.json` for both parts (the benchmark melody otherwise plays on the MS Basic soundfont). Output default `SRC/mp3_muse`; existing MP3s skipped.

## 2026-11-11 (Clean the Play: extend_notes)
### Added
- `clean_the_play/extend_notes.py`: writes corrected COPIES (`_transcripts/_corrected/`, same file names; dry run unless `--apply`) of every `*_transcribed.mxl` in `_transcripts` and `_best`, lengthening a P2 chord that is shorter than the P1 (benchmark) note at the same beat and followed by a rest at least as long as the shortfall; the rest shrinks to match. Left alone: triplets/tuplets, chords with other chords played while the benchmark note is held (rest shorter than the shortfall), matches through an inner note only, tied chords, multi-voice bars. Skips files with a hand-corrected `.mscz` beside them. Checked against Carlos's own edits on 5 files (231 of 246 changes identical). Test added.

## 2026-11-08 (pdf -> MuseScore: no crash when Audiveris exports nothing)
### Fixed
- `p2m.py init` now stops with a clear message when Audiveris writes `<divisions>0</divisions>` (it exports almost nothing when a system, typically a coda, has no time signature) and records a skip verdict, instead of dividing by zero; advice: crop that system off into Cropped_PDFs and re-run. `triage._bar_totals` also guards a zero `divisions`.

## 2026-11-11 (Clean the Play: file names `<song name> <YYMMDD>`)
### Changed
- `run.py --pending`: a run's plays are filed as `<song name> <YYMMDD>.mid` (creation date; `_2`, `_3` for the same song and day) and its transcriptions are named the same, `<song name> <YYMMDD>.mxl`, dropping `_play` and `_transcribed`. The song name is the benchmark's (`ledger.song_key`). Single-set and `--batch` modes still write `<midi stem>_transcribed.mxl`. Benchmark names are unchanged.
- `best_transcripts.py` and `extend_notes.py` take any `.mxl` in the transcripts folder (old `_transcribed.mxl` names and new ones); `best_transcripts` still groups by the log's benchmark. Tests updated.

## 2026-11-11 (Clean the Play: take-marker bars, benchmark instrument)
### Changed
- Take markers: between two takes the output now has two marker bars, each a full bar of the benchmark's meter. P2: a C major chord (C4 E4 G4) filling the first bar (a whole note in 4/4; the bar's own length in other meters, tied if needed), then an empty bar. P1: two bar rests, so both parts stay the same length. The first bar of P2's chord carries the label `take marker`. Marker bars are not counted in bars out, skip percentages, the log or `best_transcripts` (which subtracts them); the report has a `take marker` row. Bars out, skipped and the transcription of every real bar are unchanged.
- Part 1 takes the benchmark's instrument name and MIDI program (`align_lib.benchmark_instrument` -> `info['instrument']`) instead of the fixed "Melody (benchmark)" / program 53; when the benchmark names none, the old values are used. Tests added.

## 2026-11-10 (Clean the Play: matches file instead of exact names)
### Added
- `run.py --pending --matches FILE`: the pairs come from a JSON `{play file: benchmark file}` made before the run (by Claude, who leaves out anything that is not a high-confidence match), so file names need not follow `<song>_play` / `<song>_benchmark`. The file is checked whole first and one wrong entry (missing play or benchmark) refuses the run. Only listed plays run; the rest stay in `_to_be_processed/`. A filed play is named after its benchmark's song (`<song>_play_<YYYYMMDD>.mid`). Without `--matches` the name-based pairing is unchanged.
- `run.py --suggest [PLAYS [BENCHMARKS]]`: ranks the benchmarks for each play (1.0 same name, 0.9 one name is the other plus whole words, lower is spelling-level only) to help write the matches file; changes nothing.
- `ledger.read_matches / suggest / song_key / play_key`; `final_names(song_of=)`; `pa/paths.py`: `CLEAN_THE_PLAY_MATCHES`. `best_transcripts` now uses `ledger.song_key`. Tests added.

## 2026-11-09 (Clean the Play: any benchmark divisions)
### Changed
- `align_lib.parse_score` no longer requires the benchmark's `<divisions>` to be even, only constant: MuseScore writes `divisions=1` for a score with nothing shorter than a quarter note (abide-with-me), and a re-export does not change that. `transcribe.build_score` scales the output grid to the smallest multiple of the benchmark's divisions that holds a sixteenth (1->4, 2->4, 3->12, 6->12). Test added.

## 2026-11-08 (Clean the Play: best transcription ranked by skip share)
### Changed
- `best_transcripts.py`: the winner of a song is the transcription with the lowest percentage of skipped bars (was the lowest count, which favoured short fragments). A file in `_best` that stops being its song's winner is moved back to `_transcripts/`. New flags: SHORT (a zero-skip winner with under half the bars of the song's longest take; still moved) and BAD (the song's best take is over 40% skipped; nothing moved). Tests updated.

## 2026-11-08 (Clean the Play: bad runs are flagged)
### Added
- `run.py --pending` flags a play with more than 40% of its bars skipped (or nothing aligned): a `FLAG bad run` line as it is filed, a closing `BAD RUNS` list, and `BAD RUN, <n>% skipped: bad` in the log's Note column. Nothing is deleted or held back; the flag is only a signal.

## 2026-11-08 (Clean the Play: best transcription per song)
### Added
- `clean_the_play/best_transcripts.py`: on-demand post-process, not part of the run. Groups the transcripts by song (benchmark in the log, old and new benchmark names unified), picks the one with the fewest skipped bars (counted from the file; ties go to more bars), and moves it to `_transcripts/_best/` (files already in `_best` count as candidates, so a re-run never moves a worse take over a better one). `--list` only prints the choice. Tests added.

## 2026-11-08 (Clean the Play: --pending reads _to_be_processed)
### Changed
- `run.py --pending`: the jobs are the plays in `working files/_to_be_processed/` (no longer "plays in `_plays/` not in the log"). Each is paired by name with `<song>_benchmark.mxl` in `_benchmarks/` (benchmarks stay there), written to `_transcripts/`, then moved to `_plays/` (a name already in `_plays/` is filed with the date added; nothing is overwritten). Plays with no benchmark, and plays whose benchmark is refused, stay in `_to_be_processed/`. The log is now a record only. New `--archive DIR`; default `--out` is `_transcripts/`; `pa/paths.py` gains `CLEAN_THE_PLAY_TRANSCRIPTS`. Test added.
- After a play is transcribed, `--pending` renames it `<song>_play_<YYYYMMDD>.mid` (the file's creation date, `st_birthtime`; `_2`, `_3` for the same song and day, never overwriting) before filing it in `_plays/`; outputs carry the new name. Plays may arrive under any `<song>_play...` name (`ledger.PLAY_SUFFIX`, also used by `--batch`). `--list` shows the new names. `ledger.created_date` / `final_names`; `process_paths(stems=)`; `file_play` refuses to overwrite. Tests updated.

## 2026-11-07 (pdf -> MuseScore: fakebook page preparation)
### Added
- `lib/scorekit/prep.py` + ADR 0011 + `tests/test_prep.py` (13 tests, synthetic pages): straighten, crop to the staves, drop decorative title lines, and copy the first system's clef/key/time onto systems that lack one. `p2m.py init` runs it on fakebook-pattern scans (`--prep auto|off`), keeping the scan as `in_original.pdf`; new `p2m.py prep PDF [--out FILE]` previews it.
- `p2m.py init --key / --time / --pickup / --clef`: facts read off the page by the person; `--key/--time/--pickup` override what Audiveris read, `--clef` corrects the octave Audiveris read for hand-drawn G clefs (`project.json` `octave_shift`, applied in `auto_spec`, so the text stage keeps it).
- When a header cannot be read `init` stops with "I can't read the clef or the time signature ..., what is it?" (work folder removed, nothing changed).
### Changed
- A prepared scan whose verdict would be skip is reported risky (the missing-header cause is gone; rhythm is read by eye).

## 2026-11-07 (Clean the Play: processing log and --pending runs)
### Added
- `clean_the_play/ledger.py`: the processing log (`clean_the_play_log.md`, a Markdown table: when, play, benchmark, bars, skipped, output, report, content hash) and the pending-plays logic.
- `run.py --pending [--list] [PLAYS [BENCHMARKS]] [--out] [--reports] [--log]`: runs every play in `_plays/` that is not in the log, pairing each with `<song>_benchmark.mxl` in `_benchmarks/`; plays without a benchmark wait. A play counts as done when its name and content hash are in the log. `--list` only reports. Reports from this mode are dated (`..._transcription_report_<date>.md`, `_2` for a second run the same day) so a later run for the same benchmark never overwrites an earlier report. `process_set` is now a thin wrapper over `process_paths` (output unchanged; single-set and `--batch` modes checked identical).
- `pa/paths.py`: `CLEAN_THE_PLAY_BENCHMARKS`, `CLEAN_THE_PLAY_PLAYS`, `CLEAN_THE_PLAY_LOG`. Tests added.

## 2026-11-07 (Clean the Play: reports go to _reports)
### Changed
- `clean_the_play/run.py`: transcription reports are saved in `working files/_reports/` (`pa.paths.CLEAN_THE_PLAY_REPORTS`). `--batch` takes `--reports DIR` (default that folder; when `--out` is given without `--reports`, reports go to OUT). Single-set mode writes its report to FOLDER/_reports when that folder exists, else to FOLDER.

## 2026-11-07 (Clean the Play: case-insensitive batch pairing)
### Changed
- `clean_the_play/run.py --batch`: `<song>_benchmark` / `<song>_play[N]` names are paired ignoring case (macOS filenames are case-insensitive); test extended.

## 2026-11-07 (Clean the Play: skip-rate bands in reports)
### Added
- `clean_the_play/report.py`: each file's summary line now ends with its skip rate and a band (under 10% excellent, up to 20% good, up to 25% not great but usable, up to 40% shaky, above 40% bad). Guidance only, from Carlos; test added.

## 2026-11-07 (Clean the Play: batch mode)
### Added
- `clean_the_play/run.py --batch [FOLDER] [--out OUT]`: pairs `<song>_benchmark.mxl` with `<song>_play[N].mid` in a folder (default `_to_be_processed`), refuses to start if any file is unmatched, runs each song on its own (a refused benchmark stops that song only) and writes the usual `_transcribed.mxl` + report to OUT (default the project folder). Single-set mode is unchanged. `pa/paths.py`: `CLEAN_THE_PLAY_BATCH`, `CLEAN_THE_PLAY_PROJECT`. Test added.

## 2026-11-01 (Clean the Play: any even divisions; P2 bars always add up)
### Changed
- `align_lib.parse_score` accepts any even, constant `<divisions>` (was 4 only); triplets and dotted quarters parse to exact quarter-beat positions.
- `transcribe`: output divisions = the benchmark's, doubled when not a multiple of 4 (P1 durations scaled); P2 rounds each note's end point instead of its length, so every P2 bar equals its P1 bar. Output for divisions-4 sets is unchanged (checked on all archived sets; LoCBM archives predate the accompaniment-aware placement).

## 2026-11-01 (Clean the Play: benchmark must be a single line)
### Changed
- `clean_the_play/align_lib.py`: `parse_score` stops with a clear message when a benchmark bar has stacked notes (`<chord/>`); test added.

## 2026-10-29 (Clean the Play: scripts moved into the repo; no data touched)
### Added
- `py scripts/clean_the_play/` (`run.py`, `transcribe.py`, `align_lib.py`, `markers.py`, `notes_lib.py`, `report.py`): melody-anchored transcription of live piano MIDI against one benchmark `.mxl`; one `<stem>_transcribed.mxl` per MIDI file plus `<benchmark>_transcription_report.md` in the data folder. Meter, pickup bars and key-aware spelling come from the benchmark; MIDI 96+ markers split takes; pauses, re-struck held notes, bar-line carry and slot shifting place accompaniment (rules in the project's `clean_the_play_brief.md`). Moved here from the project folder, where it was developed and committed separately (the project folder keeps no scripts).
- `pa/paths.py`: `CLEAN_THE_PLAY` (the project's `working files` folder; top level only, subfolders are archives and never read).
- `tests/test_clean_the_play.py` (9 tests, synthetic inputs); `mido` added to `requirements.txt`.

## 2026-10-26 (pdf -> MuseScore 2.0 cleanup; delivered Chandelier replaced)
### Changed
- Retired the 10 Chandelier-only `py scripts/p2m_*.py` and `p2m_style.mss` to `_deprecated/pdf_to_musescore_v1/` (convention 11: the 2.0 tool reproduces the delivered Chandelier; see ADR 0005).
- Re-delivered Chandelier from the 2.0 tool: identical to the 2026-10-22 file except one dangling tie removed (m105). The old file and log went to the Trash.

## 2026-10-26 (pdf -> MuseScore 2.0, text stage; no data touched)
### Added
- `lib/scorekit/text.py` (6 tests): chord symbols from the sheet data, lyric and chord checks, PDF text-layer comparison for vector scores; ADR 0010.
- `p2m.py text NAME [--lyrics on|off] [--chords on|off]`; `init` runs the stage; `text_report.md`; `check` compares the PDF text layer on vector scores.
- `spec.generate(lyrics=True)` puts Audiveris's lyrics on the tokens; `apply_overrides` keeps them when the note count is unchanged and reports the voices where it is not.
### Fixed
- `lib/scorekit/builder.py`: chord marks crashed (`_sub` got `text` twice); common chord kinds are now written as MusicXML kinds.

## 2026-10-26 (pdf -> MuseScore 2.0, structure layer; no data touched)
### Added
- `lib/scorekit/structure.py` (3 tests): pickups, repeats and first / second endings (applied) and meter / key / clef changes (reported) read from Audiveris's `.omr`; ADR 0009.
- `p2m.py`: `init` runs it and prints `check:` lines; `structure NAME [--apply-all]` re-runs it and writes `structure.json`.

## 2026-10-26 (pdf -> MuseScore 2.0, work budget; no data touched)
### Added
- `lib/scorekit/budget.py` (3 tests): per-score budget (45 min, 6 build rounds, overrides on over 25% of measures) -> parked with work kept (ADR 0008).
- `p2m.py`: `queue`, `park`, `resume`, `batch`; `build` / `render` / `deliver` refuse parked or over-budget scores unless `--force`; `deliver` marks done; `check` and `build` record the open measures in `status.json`.
- Builder/checker: `pickups` in `project.json` writes short anacrusis bars as implicit and the structure check accepts them.

## 2026-10-26 (pdf -> MuseScore 2.0, verification and review pack; no data touched)
### Added
- `lib/scorekit/review.py` (5 tests): Audiveris head positions for scans, rhythm check (onsets vs note-head columns), tuplet-numeral check (vector), `write_review` HTML pack. Rationale and limits: ADR 0007.
- `p2m.py check` now runs structure + pitch (glyphs on vector PDFs, detected heads on scans) + rhythm + tuplets and writes `review.html` with a PDF crop and spec lines for each flagged measure.
### Changed
- `lib/scorekit/checks.py`: `read_pdf_heads` fills a `positions` dict; `compare(spelling=False)` for scans.
### Fixed
- `lib/scorekit/render.py` `measure_crops`: `pdftoppm` argument order (crops had been failing silently).

## 2026-10-26 (pdf -> MuseScore 2.0, triage; no data touched)
### Added
- `lib/scorekit/triage.py` (8 tests in `tests/test_scorekit.py`): `pdf_profile`, `music_pages`, `page_spec`, `analyze`, `verdict` (convert / risky / skip with reasons; thresholds in ADR 0006, calibrated on 17 scores).
- `py scripts/pdf_to_musescore/p2m.py`: `probe PDF`; `init` now detects the music pages when `--pages` is omitted and writes `triage.json` + prints the verdict; `triage NAME [--redo]`.
### Changed
- `lib/scorekit/omr.py`: `run_audiveris` retries without pages Audiveris rejects (`pages_dropped.txt`); `-sheets` accepts lists; `default_staff_names(0)` returns [].
- `lib/scorekit/spec.py`: `generate` treats measures missing from a short part as rests instead of crashing.
- `lib/scorekit/checks.py`: structure check now verifies tie continuity per voice (found one dangling tie in the delivered Chandelier, m105-106).
- Known gap: when Audiveris splits a coda off as a second movement, `init` reports it but the spec covers only the first movement.

## 2026-10-26 (pdf -> MuseScore 2.0: the spec / overrides / check pipeline made permanent; no data touched)
### Added
- `lib/scorekit/` (tests: `tests/test_scorekit.py`, 20 tests): `grid.py` (durations on a configurable unit grid, rest splitting), `spec.py` (the text spec: parse/format, generation from Audiveris MusicXML, overrides with `DELETE`, slur clean-up), `builder.py` (MusicXML from spec + project: meter/key/clef maps, tuplets incl. rests, ties across bars, dyad measures, repeats/endings, marks), `checks.py` (bar lengths, tie continuity per voice, slur pairing, and for vector PDFs every pitch and accidental against the PDF's music-font heads), `fonts.py` (Doremi / MScore / Maestro profiles), `omr.py` (Audiveris runner and `.omr` layout reader), `render.py` (MuseScore conversion, page PNGs, labelled PDF crops).
- `py scripts/pdf_to_musescore/p2m.py` (`init / build / check / render / crops / deliver`): one work folder per score under `_local_data/pdf_to_musescore/<name>/` (`project.json`, `spec_auto.txt`, `overrides.txt`, `changelog.md`); corrections are lines of text that survive a rebuild. `pa/paths.py`: `PDF_TO_MUSESCORE`, `MY_SCORES`.
### Notes
- Equivalence: Chandelier rebuilt from scratch with this tool (init + 67 override lines) matches the previously delivered `.mscz` note for note (pitch, spelling, duration, all 114 measures), with 0 structure problems and 0 glyph mismatches.
- The stricter tie check found one dangling tie in the delivered Chandelier (m105 D4 into m106, where that note continues in another voice); the work-folder version fixes it, the delivered file was not changed.
- The older Chandelier-only `py scripts/p2m_*.py` helpers are unchanged and not yet retired (convention 11: retire only after golden tests); they are superseded in intent by `p2m.py`.

## 2026-10-16 (Requirement 3: the five dry-run decisions implemented; sidecars regenerated, nothing in Raw touched)
### Changed — `pa/journal_units.py` (`SEGMENTER_VERSION` regex-3) and `py scripts/vlog_extraction_pilot.py` (Carlos, 2026-10-15)
- **Behaviour change: ids carry a kind marker**, `<source-uid>:u:<start>-<end>` for units and `<source-uid>:p:<start>-<end>` for paragraphs, so a one-unit paragraph no longer shares its unit's id. All ids from regex-2 are gone; sidecars regenerated.
- **`display_text`** on every unit: whitespace collapsed (differs from `text` only for the 43 units that span a moved paragraph break). Offsets and `text` unchanged.
- **`lyrics_possible_basis`** on every entry: the signals that fired among `marker`, `all_caps_block` (3 consecutive all-caps units of at least 6 letters; new) and `filename`. `lyrics_possible` is set when any fired.
- **Moved-boundary triggers** are recorded on the merged unit (`moved_boundary_triggers`) and as paragraph flags `boundary_moved:abbreviation` / `boundary_moved:lowercase_after_question`; the `?` + lowercase rule is unchanged.
- **`thin`** entry flag: fewer than 3 eligible units (`THIN_BELOW`); nothing else changes for those entries. 37 tests in `tests/test_journal_units.py`.

## 2026-10-15 (Requirement 3: the five prototype decisions implemented, full 1,105-transcript dry run; sidecars only, nothing in Raw touched)
### Changed — `pa/journal_units.py` (`SEGMENTER_VERSION` regex-2) and `py scripts/vlog_extraction_pilot.py` (Carlos's decisions of 2026-10-14)
- **Behaviour change: ids.** Unit and paragraph ids are now `<source-uid>:<raw_start>-<raw_end>` (no uid: `h<hash12>:…`) instead of `<hash12>-u<n>`; every record carries `segmenter_version`. Old pilot ids no longer exist; the pilot sidecars were regenerated.
- **Moved paragraph boundaries.** A source break after Mr./Mrs./Dr./St. etc., or after a `?` followed by a lowercase start, is moved in the sidecar to the end of its sentence: the pieces become one unit whose text contains the break, and the earlier paragraph absorbs it. Entry fields `moved_boundaries`, `moved_boundary_count`, `raw_paragraph_count`; paragraph flag `boundary_moved`; entry flag `paragraph_boundary_moved`. The `notes` field on units and `midsentence_paragraph_break` flag are gone. `source_paragraph_count` now counts aligned paragraphs, which feeds the `derived_4s` rule.
- **Replacement-capable offset map.** `clean()` returns `cspan[i] = (raw_start, raw_end)` per cleaned character and a list of `edits` (replaces `cmap`/`removed`); `<unk>` becomes `&` (flag `unk_replaced`, was `unk_token`). `verify()` round-trips every character and checks the offset ids and paragraph nesting.
- **Eligibility.** Flags only: floor of 3 words, later repeats marked `duplicate_of` (first occurrence stays eligible; duplicates are now marked among all units, not only length-ok ones). The 120-word cap is informational (`too_long`) and no longer affects `eligible`.
- **`lyrics_possible`** entry flag: a `[lyrics abridged` marker, or a sing/song/musical/music/lyrics/karaoke word in the file name.
- `py scripts/vlog_extraction_pilot.py --scope full` runs all transcripts and `--apply` writes `Archive Index/vlog_extraction_full/` (entries, units, paragraphs); `--scope sample` (default) keeps the 35-file pilot. `pa/paths.py`: `VLOG_EXTRACTION_FULL`. 30 tests in `tests/test_journal_units.py`.

## 2026-10-14 (Extraction Requirement 3 pilot; sidecars only, no API calls, nothing in Raw touched)
### Added
- `pa/journal_units.py`: `extract(raw)` returns the cleaned text (deletions only, with a cleaned-to-raw offset map), numbered sentence units (regex splitter; a single newline is a unit boundary, fragments count), paragraph units, the SHA-256 of the cleaned text, per-unit filters (exact substring, length 3 to 120 words, duplicates among length-ok units) and per-entry totals with flags. `paragraph_basis` is `source`, or `derived_4s` (at least half of >= 2 source paragraphs are a single sentence; consecutive units grouped in fours, sidecar only). Ids are `<hash12>-u<NNNNN>` / `<hash12>-p<NNNN>`; `SEGMENTER_VERSION` is stored on every entry. `verify()` re-checks offsets and ids. 21 tests in `tests/test_journal_units.py`.
- `py scripts/vlog_extraction_pilot.py`: dry-run report on all 1,105 validated vlog transcripts plus a deterministic 35-file pilot sample; `--apply` writes `entries.jsonl`, `units.jsonl`, `paragraphs.jsonl`, `sample.jsonl` to `Archive Index/vlog_extraction_pilot/` (overwritten each run). `pa/paths.py` gains `VLOG_VALIDATED` and `VLOG_EXTRACTION_PILOT`.

## 2026-10-14 (vlog validation follow-through; dry runs only, nothing applied)
### Added / Changed — vlog corpus moved to `Validated Transcripts/` (Carlos)
- `mint_source_uids.py`: `mint_vlog()` now reads `Raw Source Data/Vlog Transcripts/Validated Transcripts/` (1,105 transcripts; the `_archived transcription documentation/` hash lists stay excluded). **Behaviour change:** vlog locators change to `Vlog Transcripts/Validated Transcripts/…`; UIDs are unchanged (sha256 of bytes). New `vlog_key()` (recording date+time from a filename; no time reads as `0001`) pairs a replaced transcript with the one it replaced when the path differs, so the 13 longer Current versions get `proposed` lineage rows; the 3 lyrics-only exclusions (`VLOG_EXCLUDED_KEYS`) are kept `missing` with a `missing_reason`. Dry run: 13 proposals, 16 vlog rows missing, 1,092 re-pointed. `--apply` also adds one unrelated new Misc item (`hunting-ground-project-brief.md`).
- New `vlog_validated_rekey.py` (dry run by default): re-keys `vlog_step0_candidates`, `vlog_step1_embeddings`, `vlog_step1_dedup_flags` to the validated paths, reusing text/embeddings/flags for the 1,092 unchanged files, re-embedding and re-flagging the 13 replaced, dropping the 3 excluded; reports (does not rename) ` Clean`/` Current` suffixes, missing `P_` prefixes and `.00` days.

## 2026-10-14
### Changed — the repo moved to private GitHub; real-content fixtures and personal addresses removed from tracking (Carlos)
- `origin` is now the private repo `walkingthelight/Personal-Archaeology`; main was pushed with history rewritten first (30 commits). `tests/fixtures/` (20 golden files holding real archive text) is gitignored and stripped from all history; `tests/scenarios.require_fixtures()` makes the 8 equivalence-test modules skip when it is absent (a fresh clone: 246 tests pass, 8 modules skipped; with fixtures: 289). `treasuremap_mailbox_build_pruned.py` now reads `OWN_ADDRS` from untracked `_local_data/treasuremap/own_addrs.json` and exits if it is missing (behaviour change: before, the addresses were hard-coded). Six addresses and an old machine name were redacted from history. Old history kept locally as branch `pre-github-history` (never push).
- The iCloud git-bundle backup (entry below) was used once and is not recurring; do not run `repo_backup.py --apply` routinely.
- Incident: a `--help` run of the mailbox script executed it and overwrote `mailbox_pruned.json` with `[]`; regenerated from the SQLite archive (391 survivors), not restored from a backup (none existed).

### Changed — the project snapshot now includes the cards; bulk card edits require a fresh snapshot (Carlos)
- `project_archive_snapshot.py` adds `Catalog/` (about 48 MB) to the snapshot, writes a `.manifest.json` beside each snapshot, and its README text records the reversal of the earlier "no Catalog" decision. **Behaviour change:** snapshots are larger (523 MB today, because `Archive Index/` is now 2 GB) and take a few minutes.
- New `pa/snapshot_gate.py`: `require_snapshot()` raises unless the newest snapshot includes `Catalog/`, is under 24 hours old, and is newer than every card change. `handle_correction_apply.py --apply` calls it (`--skip-snapshot-check` is for tests only). The resonance write-back tool, when written, must call it too. 265 tests pass.

### Added — off-site backup of the scripts repo as git bundles in iCloud (Carlos, 2026-10-14)
- `repo_backup.py`: writes `scripts_repo_<date>_<time>_<sha>.bundle` (the whole history in one file) to `iCloud Drive/_backup/Script_Repo_Backup/`, verifies it, keeps the newest 10 (older ones go to the Trash), restore-checks it by cloning to a temp folder, and skips when the newest bundle already holds HEAD. Dry run by default (`--apply` writes). A bundle was chosen over a live bare repo as the remote because iCloud syncs files one at a time and can corrupt or evict a `.git`-style directory (see `docs/decisions/0001`); there is no `git remote`. A bundle holds commits only, not uncommitted changes. 287 tests pass.

### Changed — the applied-pairs ledger for the resonance write-back (2026-10-14, after the first apply)
- `pa/writeback.assemble(..., written=...)` and `load_written()`: pairs in `Archive Index/resonance_write_back_applied_2026-10.jsonl` are never listed again (the list reports `minus_already_written`). 289 tests pass. The first write-back (25 pairs, 50 notes, 34 cards) was applied with the extended Phase B tool; no code behaviour changed beyond the ledger.

### Added / Changed — the resonance write-back tool (close-out Steps 4-5; nothing written to any card yet)
- `pa/writeback.py` (final-list assembly: eligible confirms minus open pair holds minus likely duplicates plus Desktop-approved extras; reciprocal record building; Open Questions checks), `resonance_final_write_back_list.py` (dry run by default; `--write` produces `resonance_final_write_back_list_2026-10.json`, the records file and `resonance_write_back_plan_2026-10.md` with a runbook).
- **`step2_apply_reciprocal_edits.py` extended (the Phase B tool is reused, not replaced).** Behaviour changes: **dry run is now the default (`--apply` writes; it used to write unless `--dry-run`)**; the note is inserted at the end of the Open Questions list (before any later `## ` section; one ready card has a stray `## Source` section after its Open Questions, where the old append-at-end-of-file would have put the note in the wrong section) and the next number comes from that list only. New options: `--backup-dir`, `--bump-modified`, `--check-holds` (skip pairs with an open hold), a check that only one inserted item (and the modified date) differs, and `--apply` requires the snapshot gate. 284 tests pass.

### Added — the not-ready-for-print registry and write-back readiness tiers (Carlos, 2026-10-14)
- `pa/holds.py` (additive JSONL registry of holds on pairs, cards, raw units and whole populations; `partition()` / `is_held()` for tools about to write to cards), `pa/writeback_readiness.py` (tiers each eligible resonance confirm: ready, handle-card-clean, blocked, held), `holds_build.py` (dry run by default; `--write` appends the holds and writes the readiness files; idempotent), `holds_report.py` (the view `not_ready_report.md`). Reads only; changes no card. The write-back tool, when written, must call `holds` and `snapshot_gate`.

## 2026-10-12 (audit)
### Added — Resonance close-out Step 1b: LiveJournal authorship audit, thread-aware (local; read only)
- `pa/lj_audit.py` and `lj_authorship_audit.py` (sidecar `lj_source_labels.jsonl`, audit report, per-card thread table with whom the handle replied to and a quote check, exclusion plan). `handle_correction_apply.py` refuses the two patterns Desktop named; `handle_correction_plan.py --raise-cap TITLE=N`; `pa.passes.handle_correction.parse_response(max_edits=)`, `guard_edit`. 258 tests pass. No card, export, embedding or index changed; the handle-correction apply was not run.

## 2026-10-12 (close-out)
### Added — Resonance close-out brief, Step 1 dry run and Step 2 (one Batch job; nothing applied)
- `pa/passes/handle_correction.py` (scan, strict output parser, mechanical verification, exact section-scoped `apply_edits`), `handle_correction_build.py`, `handle_correction_plan.py`, `handle_correction_apply.py` (dry run by default; gated on Desktop's go; re-embeds changed cards). `pa/likely_duplicates.py` and `Archive Index/likely_duplicate_pairs.json`; `resonance_new75_full_build.py` skips listed pairs. 247 tests pass. No card, index or embedding was changed.

## 2026-10-12 (last)
### Added — Addendum 12 Parts B-E: the full resonance run (one Batch job, 1,319 requests; no write-back)
- `resonance_new75_full_build.py` (R4 configuration asserted in code, count-range stop, $12 cost guard, Group A exclusion, already-linked marking, reuse of byte-identical pilot requests), `resonance_new75_full_report.py` (report, results file, hub / shared-text / over-reach / low-confidence flags, eligibility, reproducible spot-check sample). `--suffix` on `resonance_new75_widen_pairs.py` and `resonance_new75_same_source_flag.py` so a same-day rebuild does not overwrite earlier files; `models.SONNET_5_5` (pinned id, for runs that must assert Sonnet 5.5); `pa.passes.resonance_new75.reparse_lines`. 226 tests pass.

## 2026-10-12 (late)
### Changed — Addendum 12 Part A: the Covering merge applied
- `same_source_merge_plan.py --covering` and `same_source_merge_apply.py --covering` take the single Covering pair (log in `same_source_merge_2026-10/covering_2026-10/`, plan `covering_merge_plan_2026-10.*`); the nine-pair behaviour is unchanged. `blocking_flags()` makes the Addendum 12 gate code: a stopped pair, scope question, DISJOINT result, chain, retarget conflict or count mismatch refuses the apply. `build_resonance_registry.py` merged-title aliases now come from both merge plans. **Behaviour change:** the live archive is 11,193 cards (was 11,194); one card moved to the Trash; `card_uid_index.jsonl`, `phaseB_embeddings.jsonl`, `tags_index_reconciled.json` and the resonance registry were updated. 215 tests pass.

## 2026-10-12 (night)
### Changed — resonance parser reads the LAST verdict block (Addendum 11, K1)
- `pa/passes/resonance_quotes.py`, `pa/passes/resonance_new75.py`: the last complete `verdict:` block counts; a response with more than one block is flagged (`multi_verdict`, `first_verdict`, `last_verdict`, `earlier_text`); a multi-verdict confirm is not write-back eligible and is listed in `needs_desktop_review`; an incomplete last block goes to retry with no fallback. The old first-block reading stays as a diagnostic (`parse_v3_first_block`, `reading="first"`). New `summarize()`, `record_from_raw()`, `reparse()`. **Behaviour change:** results files have new keys (`write_back_eligible`, `needs_desktop_review`, per-record multi-verdict fields and `usage.thinking_tokens`). A single-block response is still read whole.
### Added — Addendum 11 R4 (3 preflight calls, one Batch job)
- `resonance_new75_pilot_v41_run.py` (build with nested effort diff check, $3.00 cost guard, three-call preflight with the zero-thinking gate), `resonance_new75_pilot_v41_report.py`. 213 tests pass.

## 2026-10-12 (evening)
### Changed — `models.SONNET` is now `claude-sonnet-5-5` (Carlos's decision: Sonnet 5.5 is the baseline)
- `pa/models.py`: `SONNET = "claude-sonnet-5-5"`; new `SONNET_5 = "claude-sonnet-5"` keeps the model the finished passes ran with. **Behaviour change:** every script that imports `models.SONNET` (20, listed in `resonance_new75_pilot_v4_build_2026-10-12.json`) now builds requests for Sonnet 5.5 when re-run, including finished passes. List price is unchanged ($2 / $10 per million tokens). `OPUS` and `OPUS_5` are unchanged. Sonnet 5.5 returned 0 thinking tokens under adaptive thinking at effort medium in the Addendum 10 pilot; see that handback before reusing the same settings.
### Added — Addendum 10 (one Batch job, 120 requests)
- `resonance_new75_pilot_v4_build.py` (two-field diff check, $3.00 cost guard, prompt check), `resonance_new75_pilot_v4_report.py` (strict, tolerant and final-verdict readings, label join). 197 tests pass.

## 2026-10-12 (later)
### Added — Addenda 8 and 9 (pilot batch submitted; no other API call)
- **Addendum 8:** `max_tokens` 8192 in `resonance_shapeb_v3_build.py` (full, pilot and sample files rebuilt; prompt SHA-256 unchanged). `same_post_duplicate_check.py` (report only: canonical post keys from Source Files and description headers, `text-only` detection, linked Writings matches, A4 high-similarity pairs, A5 stale titles, A6 already-linked requests). `resonance_new75_pilot_report.py`. The 120-request pilot was submitted as one Batch job; results parsed and the raw results kept.
- **Addendum 9:** `OVERRIDES_ADDENDUM_9` (37), `CANDIDATE_EXTRAS` for three candidates and `NEW_CANDIDATES` (`remakes-vs-revivals`) in `pa/motif_vocab.py`; assembly records the old definition's first 60 characters in each entry's notes; `migration_report` skips candidates with no card. 182 tests pass.

## 2026-10-12
### Added — Addendum 6 apply, Addenda 7 and Part 9 (no API calls; nothing submitted)
- **Addendum 6:** `same_source_merge_apply.py --apply` run: nine Essays/Essays same-source merges applied (older cards to the macOS Trash via `send2trash`, which is added to `requirements.txt`; fallbacks Finder, then a parked copy). Plan script now carries item 1-5 connection notes whose target links back, sets Idea Date to the earliest source date in the union, and saves the exact proposed texts. `author_handle_attribution_report.py` (Step 11). `build_resonance_registry.py`'s subset check accepts merged-away titles as aliases (read from the merge plan). Reports ignore UIDs that are no longer live (`pa.motif_vocab.live_only`).
- **Addendum 7:** seven more `OVERRIDES` in `pa/motif_vocab.py`, `CANDIDATE_EXTRAS` (origin card and proposed definition for `hijacking-the-familiar`), `motif_eponymous_cards.py`, `motif_origin_cards.py --set b`, `pa/motif_origin.py` title-matching helpers.
- **Part 9:** `pa/passes/resonance_quotes.py` (v3 parse, quote verification, reject audit), `pa/passes/resonance_new75.py` rewritten for the quote-required prompt, `pa.cardtext.detailed_description` / `quotable_text`, `resonance_shapeb_v3_build.py`, `source_uid_gap_report.py`; `resonance_new75_widen_pairs.py --baseline-embeddings`, `resonance_new75_same_source_flag.py --post-merge`. 167 tests pass.

## 2026-10-09
### Added — Addendum 5 and 6 (no API calls; apply steps not run)
- **Addendum 5:** `OVERRIDES` in `pa/motif_vocab.py` (three literal definitions, noted on each entry); the block renderer drops the "(sub-case of …)" suffix and assembly rejects a definition starting "A specific form of". `motif_vocab_v3_build.py` stops writing `vocabulary_review_notes.md` / `vocabulary_low_confidence_review.md` (writes `vocabulary_review_notes_generated.md`). `motif_candidates_report.py` now counts distinct source-uids (`pa.motif_vocab.distinct_sources`); `motif_queue_promotion_report.py` adds a distinct-source-uid figure per term. New `motif_origin_cards.py`, `motif_parent_gain_review.py`, `pa/motif_origin.py`; `pa/cardtext.py` gains `source_lines`, `source_uids`, `header_field`. `motif_migration_plan.py` records Carlos's "leave derived files" decision.
- **Addendum 6:** `pa/same_source_merge.py`; `same_source_merge_plan.py` (dry-run plan, merge-log snapshots, proposed card texts), `same_source_merge_apply.py` (dry run default, hash-checked against the plan, idempotent, OS Trash for the older cards; status unfinished until Desktop's go), `same_source_pairs_archivewide.py`. 136 tests pass.

### Added — motif vocabulary v3 draft and dry-run migration plan, Addendum 4 (no API calls; no write to any existing index)
- **`pa/motif_vocab.py`** (+ `tests/test_motif_vocab.py`, 15 tests): draft validation, decisions D1-D7 (2 renames, 3 merges, 10 candidates), tag-list migration (`MAPPING`, duplicate drop, parent co-tag in code, idempotent), the alphabetical prompt block, token estimate. Merge-survivor definitions are the literal text from the addendum.
- **`motif_vocab_v3_build.py`**: assembles chunk01-08 into `motif_vocabulary_v3_draft.json` (186 active; stops if not 186), `motif_candidates.json`, `tagging_vocabulary_block_draft.txt`, and the two review notes. Report-only unless `--write`; refuses to overwrite without `--force`.
- **`motif_migration_plan.py`**: dry-run plan (`motif_migration_plan_2026-10.md/.json`) against `tags_index_reconciled.json`. **`motif_migration_apply.py`**: proposed apply step (dry run default, timestamped `.bak`, idempotent); status `unfinished`, not run with `--apply`. **`motif_candidates_report.py`**: candidates with live counts, flags 3+.
- Producer-side code (`pa/passes/tag.py`, `tag_build_requests.py`, `tag_build_index.py`, the tag golden fixtures) is untouched; the plan lists what it will need. `INVENTORY.md` regenerated.

## 2026-10-05
### Added — tagging/resonance prep, Addendum 1 and 2 (no API calls; read-only on live cards and indexes)
- **`resonance_new75_widen_pairs.py`**: candidate pairs for the 75 at a 0.50 floor (top-15 cap, same rule as `phaseB_find_candidates.py`; first reproduces the existing 334 pairs and their mutual flags exactly). 1,462 pairs at 0.50 (885 at 0.55), under the 1,500 guardrail. New pairs file only; no existing candidate file touched.
- **`resonance_new75_same_source_flag.py`**: flags pairs whose cards share a `source-uid` (22 of the 334, 23 of the 1,462); heuristic first-field matches for cards without a source-uid are listed, never excluded.
- **`resonance_shapeb_build_requests.py`**: new `--pairs-file` and `--exclude-same-source` options build the widened set (1,439 requests after removing flagged pairs), with a pair-count table by stage, similarity band per manifest row, and `_widened` output names. Default behaviour unchanged. Dry run and sample only.
- **`motif_exemplars_repick.py`**: v2 exemplars ranked by centered cosine to each motif's centroid (substantial cards, source/subfolder spread, breadth card for N >= 50, coherence against a random baseline). v1 files untouched.
### Changed
- `resonance_spotcheck_build_sample.py` and `resonance_spotcheck_score.py`: Status `paused` (Part 5 dropped by Carlos 2026-10-04).

## 2026-10-04
### Added — tagging/resonance prep groundwork (no API calls; all read-only on live cards and indexes)
- **`pa/cardtext.py`** (+ `tests/test_cardtext.py`): shared card parsing (Title, Summary, Detailed Description, numbered Open Questions, Card UID; older `## Description` / `## Questions` headings read as their modern equivalents) and the Fix 5 strip of Open Questions above 5. `strip_open_questions_beyond` is proven identical to `model_selection_test.strip_extra_open_questions` on every live card.
- **`motif_exemplars_extract.py`**: 3 exemplar cards per motif (fewest motifs on the card, then spread across subfolder/provenance, then SHA-256 of `card_uid`; cards with no Summary/Description section rank last) for Desktop to write definitions from. Writes `motif_exemplars_index.json`, 5 chunk files (<= 232 KB), `motif_vocabulary_skeleton.json` (definitions null) and a motif-pair similarity note (mean-embedding cosine, centered).
- **`motif_queue_promotion_report.py`**: evidence for promoting the 4 queued motif terms with 3+ proposers (proposers resolved to live cards, nearest in-use motifs by local qwen3-embedding:4b). Reconciles the brief's figures first and stops on a mismatch; promotes nothing.
- **`tag_motif_yield_report.py`**: yield of the 2026-09-05 `tag_motif_cluster` units against the other unit types, and the current-embedding similarity of all 1,171 confirmed links. Unit type survives in `resonance_manifest.json`, so nothing is inferred; Sept 5 card paths are resolved to current paths (exact, unique filename, kebab slug, registry bridge) for the similarity half.
- **`resonance_spotcheck_build_sample.py`** and **`resonance_spotcheck_score.py`** (+ `tests/test_spotcheck_score.py`): the blinded precision spot-check for the `cards_considered` rule. The builder reconciles the 478 / 31 / 213 figures, reports the disposition of the flagged links and the mismatch direction, then **stops: the size-matched sample is not feasible** (flagged units are mostly 20-49 cards; the unflagged pool has only 20 links, in 3 units, there). The scorer (Wilson and Newcombe intervals, no verdict on the rule) is tested and waits for a verdicts file.
- **`resonance_shapeb_build_requests.py`** and **`pa/passes/resonance_new75.py`** (+ `tests/test_resonance_new75.py`): Shape B request build for the 75 new essay cards (334 pairs), dry-run and `--sample` only; nothing submitted. The pass module's fetch routes unparseable / truncated / mechanism-less answers to a `retry` list instead of defaulting to reject. `pa_batch.py` docstring lists the pass. 86 tests pass; `INVENTORY.md` regenerated.
- Audit (no code change): nothing reads tag-index `quality`; storing `null` is safe (`quality_field_consumers_audit_2026-10-04.md`).

## 2026-10-03
### Added — `essay_draft_stamp_cards.py` (date block + Source Files for a fresh essay round)
- Adds the date block and `## Source Files` to cards printed from an essay-draft round, from the draft records' exact ids (post, comment, and the comment ids bundled into the model's source text) and the source UID index — no title/date guessing, unlike `backfill_source_files.py` (which reported "needs a human pick" for these). Comment-origin cards get the comment line plus a parent-post line, because the draft was written from both. Idempotent, `--apply` required to write, unresolvable cards reported and left alone. Run it before `mint_card_uids.py` (that anchors on `Idea Date:`).
- **Orphan round applied (2026-10-03):** 75 cards stamped (11 post, 39 post + bundled comments, 25 comment-origin), 0 problems; then `mint_card_uids.py --apply` (index backed up as `card_uid_index.pre-orphan-essays-2026-10-03.jsonl.bak`): 11,128 → 11,203 rows, every old uid and path unchanged, all new header/section shapes verified.
### Added — orphan essay round: merge, index, print file (no live archive writes yet)
- **`essay_draft_build_index.py --include-flagged`** accepts drafts the quote check flagged (Carlos, 2026-10-03: the remaining flags were judged non-substantive, so the 45 are taken as-is); they are marked `quote_flags_accepted` with the flag text in the output. Default behaviour unchanged.
- **New `essay_draft_build_print.py`**: `essay_drafts_<tag>.json` → `essay_print_<tag>.jsonl` for `step2_print_cards.py`. Subfolder = the draft's `suggested_category`, filename = title with `/` → `⁄` (the same rule as `facebook_print_cards.py`; quotes/colons/`?` are in hundreds of live filenames). It holds back, rather than guessing, any card with a missing subfolder, a control character, or a filename collision with a live card or within the round. Never overwrites its output.
- **Orphan round state:** sample (5) + rest (70) merged into `essay_draft_parsed_orphans_2026-10-03.json` (75 parsed, 0 errors/missing); index `essay_drafts_orphans_2026-10-03.json` (75); print dry run: 75 printable, 0 held.
### Fixed — quote checker no longer misreads inch marks (shared `pa/batch/quotes.py`)
- **Cause (not apostrophes, as first assumed):** quoted source material containing an inch mark (`32" waist`, or the model's escaped `32\" waist`) put a bare `"` inside a span and flipped every later pairing, so the checker tested the model's own prose as if it were a quote — 28 false flags on one orphan draft alone.
- **Fix:** only when the plain pairing finds problems, a span may stretch across inner `"` marks that directly follow a digit or a backslash; fewest unmatched segments wins, then most verified text, then the plain pairing. `normalize_for_match` also drops a backslash before a quote mark. Stretching across ordinary quote marks is deliberately not allowed.
- **Two earlier attempts rejected, both caught by checking before trusting:** (1) letting any span stretch to the longest source-verbatim match added 502 flags on historical drafts, because the model's prose often repeats source phrasing; (2) a fewest-flags choice flagged the prose instead of a real misquote next to an inch mark (ties). Both are now covered by tests.
- **Proof against history:** all 2,470 essay_draft + fiction_scoring parsed records re-checked old vs new: 2,459 identical; the 11 that differ all contain an inch mark / escaped quote, and none has more flags (new > old: 0). 72 tests pass.
- **Golden files updated, deliberately (the only differences):** `essay_draft` case 9 (13 → 1 flags), `fiction_scoring` case 10 (18 → 0), and the `full` fetch scenario of each pass (flagged-count 23 → 22 for fiction; same count, fewer flags inside, for essay). Each changed case contains an inch mark / escaped quote; parsed records, errors and missing are identical; flagged lists only shrank. Noted in each fixture's `_note`.
- Applied to the 75 orphan drafts: flagged drafts 47 → 45, quote flags 134 → 87. The rest are genuine near-misses (bracketed `[s]`, a trailing comma, a missing word) or other stray-quote typos the rule does not cover, left for review.
### Added — essay draft build scripts can run a follow-up round without touching the original run
- **`essay_draft_build_requests.py` and `essay_draft_build_index.py`** take `--population <file>` and `--tag <suffix>`. With `--tag` they read/write `essay_draft_{requests,manifest,parsed}_<tag>.json`, `essay_drafts_<tag>.json`, `essay_draft_pending_<tag>.json` and refuse to overwrite an existing tagged file. Without them behaviour is unchanged (default dry run still builds 1,557 requests). The runner already takes `--requests/--state/--manifest/--parsed`, so no new pass module is needed.
- **Purpose:** the 75 orphan essay ideas (`essay_draft_queue_orphans.json`; 29 of them were never in the drafting population). Dry run: 75 requests, 0 missing source text; the 46 that already had a request in the original run would be built byte-identical (system prompt, source text, model). Nothing written or submitted.
### Changed — resonance candidate pairs: safe output + rebuilt from current embeddings
- **`phaseB_find_candidates.py`** gained `--out` and `--overwrite`. Default output is now `phaseB_candidate_pairs.jsonl`, **not** `phaseB_candidates.jsonl` (that name is the review-*unit* file; writing pairs under it overwrote the original on 2026-09-22). An existing output is refused unless `--overwrite` is given.
- **Run:** current embeddings (11,128 rows = 11,128 live cards), top-k 15, threshold 0.60 → `Archive Index/phaseB_candidate_pairs_2026-10-03.jsonl`, 17,478 pairs (12,870 mutual-NN). All card paths exist in the live Catalog; all 17,380 pairs of the Sept 22 file are still present path-exact. Local numpy only, no API. Historical artifacts untouched.
- **`phaseB_build_candidates.py`** header `Status: blocked` (reads Sept 4 artifacts with stale paths; hand-tuned for the old population). `resonance_production.retry` now explains a missing unit file instead of a bare "not found". INVENTORY.md regenerated; 69 tests pass.
- Not done: the unit-building chain (edges → components → clustering → units) was **not** re-run; it is not mechanically reproducible, and the real production units remain `phaseB_new_review_units_2026-09-24_postcleanup.json`.
### Changed — hardcoded paths migrated to `pa.paths` (review's biggest remaining item)
- **129 scripts, 168 path literals → `pa.paths`.** Every absolute `/Users/carlosdeleon/…` and `/Volumes/…` string in live code now comes from `pa/paths.py`: `ARCHAEOLOGY`, `ARCHIVE_INDEX`, `CATALOG`, `RAW_SOURCE_DATA`, `EXCAVATION_TOOLS`, `WORKING_FOLDER`, `LOCAL_DATA`, `REPO_ROOT`, plus new `SHEET_MUSIC`, `NEWSPARE`, `M2_01`. 152 inventory entries now read `pa.paths`; 0 are hardcoded. A Path stays a Path (`paths.X / "sub"`), a plain string stays a string (`str(paths.X / "sub")`). `lib/shell.py`'s venv folder is now repo-relative (lib must not depend on pa).
- **No behaviour change by default:** every literal was rewritten from its position in the code, then **proved**: (1) all module-level constants of all 129 files — 897 of them — evaluate to identical strings before (git HEAD) and after; (2) 113 scripts that are safe to import were actually imported in old and new form and every module-level string/Path/CONSTANT matched; the other 14 do work at import time and were not run (static proof only); 2 fail to load identically in both with my loader. All files compile; 69 tests pass.
- **One intended difference:** because `WORKING_FOLDER` honours `PA_WORKING_FOLDER`, setting that variable now redirects every migrated script (135 import `pa.paths`) to a copy of the working folder. Unset, nothing changes.
- **`tests/test_no_hardcoded_paths.py`** (2 tests): no path literals in live code (the generator's own `"/Users/carlosdeleon/"` string comparison is exempt), and every `paths.NAME` used exists in `pa/paths.py` and is imported. 14 scripts use `paths` as a local variable name inside a function; none rebinds it at module level.
- Not covered: the 11 shell scripts still hardcode paths (they cannot import `pa`); dead paths stay dead (`JSON Work/…`, `Scripts/`, `Extracted Media/…` now just route through `WORKING_FOLDER`/`ARCHAEOLOGY`, same strings).
### Added — the 25 missing script descriptions
- The 25 scripts that had only a placeholder now have a real one-sentence description, written from reading each (PDF/sheet-music utilities ×11, Photos hash-compare/copy ×4, the Chandelier `p2m_*` pipeline ×10). `INVENTORY.md` regenerated; no script is without a description any more. Applied with a proof per file: only the placeholder line changed.
- Findings from reading them: `update_pdf_metadata_from_names_v3.py` no longer writes any metadata (it only emits a CSV of suggestions; `--write`/`--force` are ignored) while v2 does write via exiftool; the `p2m_*` scripts are the stages of a **Chandelier-specific** pipeline hardcoded to `chand.pdf`, `omrgeo.json` and friends in the current directory (omrgeo → textmap → tuplets → cleanup → stage2 → suspects → verify → stage3, plus glyphs and mont helpers), not a generic tool — generalizing them is a real piece of work, not a cleanup.
### Added — headers on every script; INVENTORY.md generated (review step 6 completed)
- **`Project:` / `Status:` / `Needs:` header lines on all 179 scripts, 36 `pa/`+`lib/` modules and 11 shell scripts** (Python: end of the module docstring; shell: comments after the shebang). Project and Status come from the 2026-09-30 review's classification (mapped to a closed word list, CONVENTIONS #1 — the statuses are proposals Carlos can adjust); `Needs:` is derived from the code (third-party imports, external programs, API key, Ollama, drives). Applied with a proof per file: the docstring equals the old one plus the appended lines and the rest of the AST is identical. 25 scripts had no docstring: they got a placeholder `(No description yet.)` line plus the header — not an invented description. Shell scripts got a one-line description each, written from reading them.
- **`py scripts/gen_inventory.py`** generates `INVENTORY.md` (227 scripts/modules grouped by project: status, what it does, needs, `pa.paths` vs hardcoded paths, retired folders) and has `--check`. It also re-derives each Python script's needs and flags a `Needs:` that lags the code.
- **`tests/test_headers.py`** (3 tests): headers valid and `Needs:` truthful for every script; `INVENTORY.md` equals the generator's output. **67 tests** pass.
- The old hand-written inventory moved to `docs/history/INVENTORY-hand-written-until-2026-09-30.md` with a note (its project-by-project notes are still useful; its paths predate the move). `docs/review/script-inventory-2026-09-30.md` stays as the review's dated snapshot.
- Findings: 129 of 227 still hardcode absolute paths (the inventory's **Paths** column is the migration to-do list); the generator exempts itself from the Needs check (its program table would read as usage).
### Added — environment documented (review step 6, part 1)
- `requirements.txt` (core: anthropic, numpy, scipy, igraph, leidenalg, openpyxl, pdfplumber, Pillow, tqdm — exactly what live code imports) and `requirements-optional.txt` (osxphotos, photoscript, torch, python-docx for the paused/occasional tooling).
- `_shell scripts/setup_env.sh` rewritten: it already pointed at a `requirements.txt` and `.venv` that did not exist; now derives the repo path from its own location, adds `--all` / `--fresh`, and installs into the gitignored `./.venv`.
- **`pa/models.py`**: the one place Claude model IDs live (`SONNET = "claude-sonnet-5"`, `OPUS = "claude-opus-5-5"`, `OPUS_5 = "claude-opus-5"` — the values already in use; not bumped). 20 literals in 18 live scripts now reference it; each file's AST is identical to the original once the constants are substituted back.
- `tests/test_environment.py` (5 tests): every third-party import is declared, every core requirement is used, no model-ID literal outside `pa/models.py`, pinned model values unchanged, `setup_env.sh` points at real files. README gained an "Environment" section (Python, API key, Ollama models, external programs present/missing); CONVENTIONS #12.
- **Verified:** `pip install --dry-run -r requirements.txt` resolves; a fresh venv built from `requirements.txt` (Python 3.14, wheels for igraph/leidenalg available, ~19 s) runs all **64 tests** green, including under `anthropic` 1.11.0 (the system has 0.111.0 — the minimums in `requirements.txt` hold for both).
### Changed
- 33 scripts' shebang `#!/usr/bin/python3` (Apple's Python 3.9, no packages) → `#!/usr/bin/env python3`, matching the other 130. **Correction to my own earlier framing:** none of those 33 are executable (only 7 of 179 scripts are, all already on `env python3`), so this is consistency, not a live fix — direct `./script.py` launches never worked for them.
### Known issues
- `mediainfo` and `demucs` are not installed here (see README); `py scripts/fix_hash_filename_dayone_ids.py` has a docstring with an invalid escape (`\``) that Python 3.14 only warns about.
- The core pip packages were checked against the Python this Mac uses; `osxphotos` / `photoscript` / `torch` / `python-docx` were checked only as declared dependencies, not installed.


## 2026-09-30
Baseline commit `8ce18e1`; deprecations, review docs and this changelog committed after it. Git identity set to Carlos Deleon <carlosdeleon@users.noreply.github.com> (baseline commit keeps the auto-generated author).
### Added — every remaining batch pass ported; post-review baseline
- **Ported** (fetch + retry where one existed; submit is generic): `tag`, `treasuremap`, `treasuremap_dayone`, `facebook_tagging`, `facebook_essays_subfolder`, `facebook_vignette`, and the four resonance runs (`resonance_production`, `resonance_smallmed`, `resonance_large_unit`, `resonance_large_unit_scaffold_test`). With the earlier ports (`essay_scoring`, `essay_draft`, `fiction_scoring`, `dtc`) **all 14 batch passes now run on `py scripts/pa_batch.py`** and **all 24 remaining submit/fetch/retry scripts are retired** (33 in `_deprecated/batch_scripts_replaced_by_pa_batch/`). The per-pass `*_build_population/_build_requests/_build_index` scripts stay: they hold the prompts (Reasoning) and selection logic.
- **Runner:** `fetch_custom(spec, handle, finish)` (plumbing only; the pass supplies a per-result handler and a finisher), `wait_for_batch(status_sep=…)`, optional `PassSpec.parse`, `poll_interval`, `status_sep`; CLI dispatches to a pass module's own `fetch`/`retry` when it has one, and takes `--requests/--state/--manifest/--parsed` file overrides. New fakes: per-result `stop_reason`/usage, real-time `create`, streaming (`with_options().messages.stream()`).
- **Verified without the API, on real data:** Facebook tagging 12,901 / essay subfolder 7,193 / vignette 1,322 real raw model outputs → identical old vs new (and they reproduce the archived records: 12,868 / 7,193 / 1,321; the few others were edited in place by later quote-review steps, parsed records identical); LJ treasure map 5,162 and Day One 6,228 archived records reproduced exactly; `tag` 3,082 of 3,082 (old==new and reproduces the archive). All fetch flows and retries byte-identical (stdout, parsed file, report JSON) against the original `main()` functions; `python3 -m unittest discover -s tests` → **59 tests** pass, stable across hash seeds.
- **Deliberate differences from the originals** (each pinned by a test): (1) `retry` lists a request that fails again once in `errors`, not twice (dtc/tag); (2) `submit` is a dry run unless `--apply`; (3) unknown ids become `not_in_manifest` errors instead of crashes (manifest-aware passes); (4) two outputs that varied from run to run because they came from Python sets are now deterministic — the LJ and Day One `missing` lists (sorted) and the Facebook "reason not in {…}" message (sorted).
- Two live scripts (`facebook_essays_subfolder_aggregate.py`, `facebook_essays_recategorize_misfiled.py`) now import `is_genuine_misfile` from `pa.passes.facebook_essays_subfolder`.
- Findings (not changed): the Facebook tagging pass's quote checker (strict → relaxed → ellipsis-segment, with audit notes) is a different standard from `pa/batch/quotes.py` (the drafting passes' single normalized check) — kept separate; `phaseB_candidates.jsonl` (needed by the resonance retry and `phaseB_build_candidates.py`) does not currently exist in `Archive Index/`. Test fixtures are now 5.6 MB (real post text); revisit if the repo should stay smaller.
### Added — batch runner: retry, per-request metadata, block parsers; `dtc` ported
- **`runner.retry()`** (CLI: `pa_batch.py <pass> retry [--custom-id …]`) — re-sends failed requests in real time with their stored params and a larger token budget (`retry_max_tokens`; DTC 16,000), re-parses, merges. A recovered record's new problems (or none) **overwrite the stale flag** — the fix the old retry scripts only learned after the fact. **Spends API credits.**
- **Deliberate difference from the original retry scripts:** a request that fails again is left in `errors` **once** (latest failure). The originals removed only *resolved* ids, so a repeat failure ended up in `errors` twice. Pinned by a test that applies just that one adjustment to the original's golden output.
- **Per-request metadata:** `PassSpec.parse_needs_meta` passes the manifest entry to the parser (DTC's `track`). A result whose id is missing from the manifest is now reported as error type `not_in_manifest` (original: crash).
- **Runner primitives** for passes that don't fit the one-response-one-record shape: `wait_for_batch`, `requested_ids`, `iter_results`, `message_text`. Kept as small functions rather than hooks for one pass's quirks.
- **`pa/batch/blocks.py`** — `===LINK===` / `===VERDICT:n===` / `===COMPLETION===` regexes and field helpers. **`pa/passes/resonance.py`** — the five resonance parsers as *named variants*: the three resonance runs reached different rules for the same blocks (see finding below), so they were deliberately NOT merged.
- **`pa/passes/dtc.py`** ported (fetch + retry + submit). Verified without the API: all 2,589 archived records give identical output old vs new; 396 differ from the archive only because the catalog no longer has the `Character Studies & Vignettes` folder (the category check reads the live catalog; one more is garbled model output); 65 golden parser cases, byte-identical fetch flows, byte-identical retry flows.
- The three resonance fetch scripts (`phaseB_resonance_`, `phaseB_smallmed_production_`, `phaseB_large_unit_production_fetch_results.py`) now import the shared parsers — **−203 lines**, `main()` untouched. Checked by running each original (from git) and the edited version on identical fake results built from the real manifests (incl. truncated, errored, unknown-id, unknown-unit-type results): stdout and `parsed.json` identical for all three. 1,150 parser cases: identical incl. problem strings; all 529 archived original Shape A units reproduced.
- Retired: `dtc_{submit_batch,fetch_results,retry_failed}.py`. `python3 -m unittest discover -s tests` → 34 tests pass.
- Not ported (deliberately): the resonance `main()`s (truncation check, per-shape routing, summaries), the other `*_retry_failed.py` (`tag`, `treasuremap`, the three Facebook passes, `phaseB_resonance`) and `tag`/`treasuremap`/`facebook_*` fetches — each has pass-specific storage or merge rules, and those passes are finished.
### Finding — resonance parsers disagree about `cards_considered` (not fixed; a decision)
- The original production run concluded the model's `cards_considered` self-count is unreliable and made a mismatch an informational note. The 2026-09-24 small/medium rerun's parser makes the same mismatch a **problem**, and also adds a membership check. In that run 31 of 478 units were flagged (nearly all for this), carrying 213 confirmed links; Desktop's spot-check reviewed every flagged unit before write-back, so nothing was lost, but those flags are likely noise by the original finding. Pinned by `tests/test_resonance_parsers.py`.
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
