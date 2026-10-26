# 0009: pdf-to-musescore structure layer

Date: 2026-10-26. Status: accepted.

## Context
Most wrong turns were structural, not notes: repeats and endings dropped (the generated project never had any), pickup bars reported as errors, meter / key / clef changes missed or misplaced. Each was rebuilt by hand per score.

## Decision
`lib/scorekit/structure.py` reads Audiveris's own sheet data (`.omr`), which holds what its MusicXML export loses: stack `special="PICKUP"` and `repeat="LEFT|RIGHT"` attributes, ENDING brackets (a real bracket has a leg; thin lines are ignored), and time / key / clef inters with positions. Items shown after the last note of a bar apply from the next bar. Stack numbers become score measure numbers through `skip_stacks`.
- Applied automatically at `init` (and by `p2m.py structure NAME`): `pickups` and `barlines` (repeat signs, first / second endings).
- Reported only, as `check:` lines and `structure.json`: meter, key and clef changes, conflicting reads at one measure, a first ending with no second one, endings read as open, clefs that "change" four or more times (Audiveris confusing clefs). `structure NAME --apply-all` writes them in.
Because the data comes from Audiveris it also works on scans; no PDF vector parsing is needed.

## Consequences
- Validated against the hand-built Worse Things score: the layer reproduces my pickup, repeat at m2, both endings and the meter / key exactly (only the open bracket is `discontinue` instead of `stop`). On the 16 calibration scores it ran without error and found repeats and endings in 9 of them; I have not checked those against the pages, so they are unverified.
- Audiveris sometimes misses the second bracket (found here as a stray, legless line elsewhere) and confuses F and G clefs on scans; those cases are flagged, not guessed.
- Not done: Audiveris-missed meter changes that left no inter at all (the sheet cannot show them); phantom-measure removal stays a proposal in the triage output.
