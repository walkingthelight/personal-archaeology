# 0011: pdf-to-musescore page preparation for hand-lettered fakebook scans

Date: 2026-11-07. Status: accepted.

## Context
Fakebook lead sheets (hand-lettered, one melody staff, one or two pages) print the clef, key and time signature once and never repeat them, and a hand-lettered title banner with ruled lines can make Audiveris reject a whole page ("too low interline value of 3 pixels"). On American Pie this meant page 1 was thrown away and page 2 (no clef anywhere) was read with no clef or key: 34 of 41 bars "wrong", verdict skip. The cause was the page, not the music. Audiveris also reads a hand-drawn treble clef as a G clef with an octave change.

## Decision
`lib/scorekit/prep.py`, run by `p2m.py init` on scans (`--prep auto`, default; `--prep off` to disable; `p2m.py prep PDF [--out]` to preview):
- Straighten each page, find the five-line staves, drop decorative ruled lines (far inkier than a real staff past the header area), crop above the first and below the last staff.
- A clef is one connected shape at least 6 interlines tall reaching above and below the staff, found just right of the left barline. If at least 40% of the systems have none and at least one does (the fakebook pattern, on single-melody pages with evenly spaced staves; piano-vocal pages are left alone), copy the first clef + key + time cluster onto every system that lacks it. The prepared pages become `in.pdf`; the scan is kept as `in_original.pdf`.
- **Ask, do not guess:** if no clef can be found, or the header's right edge is ambiguous, `init` stops, removes the work folder, and asks "I can't read the clef or the time signature on this score, what is it?". The answer comes back as `--key`, `--time`, `--pickup` (recorded in `project.json`, overriding what Audiveris read) and `--clef` (fixes the octave Audiveris read, stored as `octave_shift` so every regeneration of the spec keeps it). With a key/time given and no readable header the run continues without the copy, and pitches are read by eye.
- A prepared scan that triage would skip is reported as risky instead: the skip reason (missing headers) is gone, and the remaining problem (weak rhythm recognition on hand-drawn notation) is read by eye.

## Consequences
- American Pie: both pages now read (staff spacing 21-22 px, 9 + 10 staves, clefs recognised, octave corrected). Rhythm recognition on the hand-lettered notes is still poor (about half the bars do not add up), so those scores need a by-eye pass; the scaffolding (bars, pages, pitches) is now right.
- Regression check over the 20 files of the 2026-11-07 batch: only American Pie, Bad Romance and I Can't Make You Love Me match the pattern; the 14 delivered files and the piano-vocal scores are untouched.
- Not done: two songs on one page (still cropped by hand), a clef other than G, a key change after the first system, an independent bar counter to catch bars Audiveris drops.
