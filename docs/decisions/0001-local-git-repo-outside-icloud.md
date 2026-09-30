# 0001 — Scripts live in a local git repo outside iCloud

**Date:** 2026-09-30 **Status:** accepted

**Context.** Scripts lived in `iCloud Drive/Coding/`, chosen when a second machine was expected. That no longer applies. Script history was tracked by stacked dated notes in docstrings, which went stale (old paths like `Ideas/` and `JTI_Batching/` survived reorganizations). iCloud also risks corrupting a `.git` directory.

**Decision.** Move everything to `/Users/carlosdeleon/_Python Working Folder` (local disk), make it a git repo, track code-change history in git + `CHANGELOG.md`, and keep docstrings to current behaviour only (see `docs/CONVENTIONS.md`).

**Consequences.** Not synced across machines (back up via Time Machine or a git remote if wanted). All references to the old path in docs/memory were updated; archived briefs still mention `Coding/` as frozen history.
