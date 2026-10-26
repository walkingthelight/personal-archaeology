# 0006 — PDF → MuseScore: triage before hand work

**Context.** Several scores were worked on for hours before being skipped or nearly skipped (Chandelier almost was). The skill's spot-check rule (more than 1 in 4 mis-counted measures in the first two systems) was applied by eye and, taken literally on bar sums alone, would have rejected Chandelier, whose bad bars were triplets read as plain notes and were fixable.

**Decision.** `lib/scorekit/triage.py` scores a score right after Audiveris's first pass (`p2m.py init` prints the verdict; `triage NAME --redo` recomputes it; `probe PDF` gives the cheap PDF-only facts first). Facts used: vector or scan, scan dpi, music font and whether its note heads are recognised, which pages hold music (scans are retried without pages Audiveris rejects), share of measures whose voices do not add up (whole score and first two systems), runs of identically wrong bars (missed meter changes), clefs whose notes sit far out of range, phantom measures, fragmented parts, movements split off (coda / D.S.), lost measures and fatal errors. Verdicts:
- **skip**: scan under 150 dpi; fatal error; more than 35% of measures irregular; more than 25% in the first two systems *and* more than 30% overall; more than 10% of measures in missed-meter runs.
- **risky**: 15–35% irregular, suspect clef, phantom/lost measures, fragmented parts, split movements, unrecognised music font, or any scan (no glyph check).
- **convert**: none of the above.

**Calibration** (17 scores run through `init`, compared with what was actually done):

| Score | Triage | What happened |
|---|---|---|
| The Cuddles Mary Gave | convert | converted |
| My Kink Is Karma | convert | converted |
| What I Did For Love | risky (9 fragmented parts) | converted |
| Anything Could Happen | risky (20%) | converted |
| Pink Christmas TTBB | risky (phantom measure, missed meters) | converted |
| Chandelier | risky (24%, meter runs) | converted |
| Golden Hour (scan) | risky (15%, coda split off) | not attempted |
| Fields of Gold (scan) | risky (25%) | skipped (scan, unverifiable) |
| I Love You | risky (note heads not recognised) | skipped (clef/glyph trouble) |
| Long Long Time | skip (36%) | skipped |
| Always Be My Baby | skip (40%, first systems 4/4) | skipped |
| Nothing Compares 2 U | skip (54%) | skipped |
| That's the Way Love Goes | skip (48%) | skipped |
| Father to Son | skip (92%) | skipped |
| Love Who You Love | skip (31% overall, first systems 4/8) | skipped |
| Make Our Garden Grow | skip (Audiveris exports nothing) | skipped |
| Uninvited (72 dpi scan) | skip | skipped |

No file that was converted is labelled skip; the three "risky" scores that were skipped by hand are the borderline ones the verdict says to plan for.

**Consequences.** The decision to skip is made in a minute and recorded in `triage.json`. Limits: bar sums miss errors in measures that happen to add up (e.g. wrong pitches); the thresholds rest on 17 scores and should be revisited as more are converted; the verdict does not yet say which problems are cheap to fix (a triplet misread is cheap, a dropped voice is not); the coda movement Audiveris splits off is reported but not yet merged into the spec.
