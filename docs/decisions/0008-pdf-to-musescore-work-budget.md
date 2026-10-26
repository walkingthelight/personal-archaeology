# 0008: pdf-to-musescore per-score work budget

Date: 2026-10-26. Status: accepted.

## Context
Triage (ADR 0006) only gates a file before work starts. Once a file is "risky" nothing stopped the fix loop from running for hours on one score.

## Decision
Each work folder has `status.json` (`lib/scorekit/budget.py`). A score is parked, with its work kept, when any of these holds at the start of `build` / `render` / `deliver`:
- more than 45 minutes of wall-clock time since `init`;
- 6 build rounds used;
- overrides on more than 25% of measures (that is hand transcription, not conversion).
Parking writes `PARKED.md` (reason, budget used, measures still flagged by the last check). Parked or skipped scores make those commands exit without changing anything unless `--force`. `resume NAME --minutes 30 --rounds 3` adds budget; `park NAME` sets a file aside by hand; `queue` lists every score with state, time, rounds and open measures; `batch PDF..` runs init + build + check for many files with no eye-reading. `deliver` marks the score done. Folders created before this change start their clock at first use.

## Consequences
- The stop lands at command boundaries (every fix goes through `build`), so a read-and-fix pass can overrun by one round.
- The limits are defaults in `budget.DEFAULTS`; wall-clock time counts waiting time too (Audiveris runs, breaks), which errs toward parking.
- Not covered: choosing which parked file to resume first; that is the user's call from `queue`.
