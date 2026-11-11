"""Shared filesystem locations for Personal Archaeology scripts.

Scripts import named locations from here instead of hardcoding absolute paths,
so a folder reorganisation is a one-line edit in this file.

Usage (from a script in `py scripts/`):

    import sys
    from pathlib import Path
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))   # repo root
    from pa import paths

For a script one folder deeper (`py scripts/<group>/x.py`) use `parents[2]`.

Override: set the environment variable PA_WORKING_FOLDER to point every script at a
different copy of `_Claude Working Folder` (e.g. a scratch copy for testing). Unset, it
defaults to the real folder.

Status: active

Project: Personal Archaeology shared layer (pa/)
Needs: stdlib only (names, but does not require, the iCloud 'Sheet Music' folder and external drives NewSpare, M2_01 — mounted only while attached)
"""
import os
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]

WORKING_FOLDER = Path(os.environ.get("PA_WORKING_FOLDER", "/Users/carlosdeleon/_Claude Working Folder"))
ARCHAEOLOGY = WORKING_FOLDER / "_Personal Archaeology"
ARCHIVE = ARCHAEOLOGY / "Archive"

CATALOG = ARCHIVE / "Catalog"                          # live cards (Essays/, Fiction/)
ARCHIVE_INDEX = ARCHIVE / "Archive Index"              # registries and pipeline data
RAW_SOURCE_DATA = ARCHIVE / "Raw Source Data"          # read-only originals
BRIEFS = ARCHIVE / "Briefs and Documentation"
EXCAVATION_TOOLS = ARCHIVE / "Excavation Tools"

# Locations outside the Personal Archaeology archive that live scripts also use
SHEET_MUSIC = Path("/Users/carlosdeleon/Library/Mobile Documents/com~apple~CloudDocs/Sheet Music")   # iCloud Drive
# External drives (mount points; only present while the drive is attached)
NEWSPARE = Path("/Volumes/NewSpare")
M2_01 = Path("/Volumes/M2_01")

CLEAN_THE_PLAY = WORKING_FOLDER / "projects in work" / "clean_the_play" / "working files"   # benchmark .mxl + live .mid in; _transcribed.mxl + report out (subfolders are archives)
CLEAN_THE_PLAY_BATCH = CLEAN_THE_PLAY / "_to_be_processed"      # --pending input: plays waiting to be run; (--batch input: <song>_benchmark.mxl + <song>_play[N].mid)
CLEAN_THE_PLAY_TRANSCRIPTS = CLEAN_THE_PLAY / "_transcripts"    # --pending output: <play>_transcribed.mxl
CLEAN_THE_PLAY_REPORTS = CLEAN_THE_PLAY / "_reports"            # transcription reports are saved here
CLEAN_THE_PLAY_PROJECT = WORKING_FOLDER / "projects in work" / "clean_the_play"   # --batch output (_transcribed.mxl)
CLEAN_THE_PLAY_BENCHMARKS = CLEAN_THE_PLAY / "_benchmarks"      # --pending: benchmarks stay here, <song>_benchmark.mxl
CLEAN_THE_PLAY_PLAYS = CLEAN_THE_PLAY / "_plays"                # --pending: plays are filed here once transcribed
CLEAN_THE_PLAY_MATCHES = CLEAN_THE_PLAY_PROJECT / "clean_the_play_matches.json"   # --matches: {play file: benchmark file}, written before a run
CLEAN_THE_PLAY_LOG = CLEAN_THE_PLAY_PROJECT / "clean_the_play_log.md"   # which plays have been processed, and when
MY_SCORES = Path("/Users/carlosdeleon/Library/Mobile Documents/com~apple~CloudDocs/My Arrangements/My Scores")   # finished .mscz files (iCloud Drive)

# Untracked run output kept beside the repo (see README, docs/decisions/0003)
LOCAL_DATA = REPO_ROOT / "_local_data"
PDF_TO_MUSESCORE = LOCAL_DATA / "pdf_to_musescore"                                  # per-score work folders (Audiveris output, spec, overrides, renders)

VLOG_VALIDATED = RAW_SOURCE_DATA / "Vlog Transcripts" / "Validated Transcripts"   # 1,105 validated vlog transcripts (read-only)
VLOG_EXTRACTION_PILOT = ARCHIVE_INDEX / "vlog_extraction_pilot"                  # Requirement 3 pilot sidecars (35-file sample)
VLOG_EXTRACTION_FULL = ARCHIVE_INDEX / "vlog_extraction_full"                    # Requirement 3 sidecars for all validated vlog transcripts

# Well-known registries in ARCHIVE_INDEX
SOURCE_UID_INDEX = ARCHIVE_INDEX / "source_uid_index.jsonl"
SOURCE_UID_LINEAGE = ARCHIVE_INDEX / "source_uid_lineage.jsonl"
CARD_UID_INDEX = ARCHIVE_INDEX / "card_uid_index.jsonl"
DAYONE_FACEBOOK_DUPLICATES = ARCHIVE_INDEX / "dayone_facebook_duplicates.jsonl"
EMBEDDINGS = ARCHIVE_INDEX / "phaseB_embeddings.jsonl"
RESONANCE_WRITEBACK = ARCHIVE_INDEX / "resonance_writeback.jsonl"
RESONANCE_LINKS_REGISTRY = ARCHIVE_INDEX / "resonance_links_registry.jsonl"
