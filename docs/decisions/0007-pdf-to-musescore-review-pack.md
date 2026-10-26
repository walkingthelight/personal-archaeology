# 0007: pdf-to-musescore verification beyond pitch, and a review pack

Date: 2026-10-26. Status: accepted.

## Context
The glyph check (ADR 0005) only covers pitch on vector PDFs. Scans got no check, and rhythm and tuplets were never checked against the page, so a wrong duration with the right pitches passed. Reading every measure by eye does not scale.

## Decision
`check` now runs four layers and writes `review.html` (PDF crop plus spec text for each flagged measure only):
1. Structure (bar lengths, ties, slurs), unchanged.
2. Pitch: vector PDFs use music-font glyphs (exact); scans use the note heads Audiveris detected, placed against its staff lines under the clef in the MusicXML. Scan pitch is advisory: letter and octave only, no accidentals.
3. Rhythm: distinct pitched onsets per staff role in the spec versus note-head columns on the page. Heads within one column tolerance share a column (8 pt on vector pages, 0.7 head width on scans), so displaced seconds in chords do not count twice.
4. Tuplets (vector only): printed italic "3" numerals per measure versus triplet groups in the spec.

## Consequences
- Chandelier (known good): 0 pitch, 0 rhythm flags; 3 tuplet flags (a stray "3" on the page, to be read by eye). The first tolerance (4 pt) gave 15 false rhythm flags from chord seconds.
- Golden Hour (a messy scan): 84 flagged measures, including the tail where the spec has no notes; this is the intended signal.
- Limits: onset counts miss a wrong pitch or duration that keeps the same number of onsets; scan pitch depends on Audiveris having found the head; tolerances rest on two scores.
- Fixed on the way: `render.measure_crops` passed `pdftoppm` its arguments in the wrong order, so crops silently failed.
