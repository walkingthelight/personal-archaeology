# _deprecated — index

Retired code, kept for history and recovery (`git log --follow <file>` shows its life before the move). Each Python file carries a `DEPRECATED` header. Nothing here is maintained or expected to run.

| Folder | Why retired | Files |
|---|---|---:|
| `proofread_psych/` | Project Proofread / Project Psych is finished (Carlos, 2026-09-30); its OpenAI-API use is also retired. Data folder 'Journal Transcription Project' no longer exists. | 8 |
| `livejournal/` | LiveJournal export and LJ_clean are finished (Carlos, 2026-09-30); results live in Archive/Raw Source Data/LiveJournal and the Project Log. Paths point at the retired 'JSON Work' tree. | 12 |
| `sheet_music_vision_pipeline/` | Superseded by the ToC/DB pipeline (smi_seed_books.py + smi_extract_works.py, which stay in py scripts/). This was the vision-based Batch API inventory: pilot, full run, apply, dedupe and one-off fixes; Phase 2 executed 2026-07-04 and scripts archived 2026-09-18. | 10 |
| `batch_scripts_replaced_by_pa_batch/` | Replaced by the shared batch runner (`py scripts/pa_batch.py`, `pa/batch/`), each verified byte-identical by golden tests. All batch passes now run on it. | 33 |
| `pdf_to_musescore_v1/` | Chandelier-only scripts of the first PDF -> MuseScore run (cleanup, glyph and tuplet checks, text map, stage 2/3, crops). Replaced by `lib/scorekit/` + `py scripts/pdf_to_musescore/p2m.py` (2026-10-26); equivalence shown by rebuilding Chandelier note for note. Not ported: the red "CHECK vs PDF" markers and filling lyrics/chords from the PDF text layer (`p2m_textmap.py`, `p2m_cleanup.py`). | 11 |

Also here: `ljaparse_attempt/` (tabled `.lja` comment-recovery experiment, see its `DEPRECATED.md`).
