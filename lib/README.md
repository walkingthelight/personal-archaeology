# lib/ — Shared Python Library

Modular replacements for the duplicated code across `Scripts/`. Each module is a single-responsibility file. Write a function once, call it from anywhere.

> **Status 2026-09-30:** no active script currently imports `lib/` (its only user, `proofread_batch.py`, was deprecated together with `ai_client.py`, which held the retired OpenAI wrapper). `lib/` is kept as the seed of the shared library — see `docs/review/script-review-2026-09-30.md`.

## Usage

All scripts at `/Users/carlosdeleon/_Claude Working Folder/` can import from `lib`:

```python
import sys
sys.path.insert(0, "/Users/carlosdeleon/_Claude Working Folder")

from lib.hashing import sha256, group_by_hash
from lib.fs import iter_files, write_text
```

## Modules

| Module | What it provides |
|---|---|
| `fs.py` | `iter_files`, `read_text`, `write_text`, `mirrored_output_path`, `safe_relative`, `move_cross_device`, `next_numbered_backup`, `unique_dest_path`, `filter_unique_by_stem`, `find_incomplete_transcripts` |
| `hashing.py` | `sha256`, `sha256_fast`, `sha256_prefix`, `hash_file`, `pick_keep_candidate`, `group_by_hash`, `hash_records_parallel`, `hash_files_parallel`, `HashIndex` (persistent index file) |
| `naming.py` | `human_title_case`, `normalize_name`, `clean_filename`, `choose_artist_title`, `strip_leading_numbers` |
| `shell.py` | `run_cmd`, `run_simple`, `which_exists`, `resolve_tool`, `ensure_venv` |
| `reporting.py` | `write_csv`, `append_csv_log`, `autosize_columns`, `add_sheet`, `human_dt`, `to_local_timestr` |
| `ffprobe.py` | `run_ffprobe`, `video_codec`, `parse_rotation`, `detect_dolby_vision`, `stream_counts`, `audio_stream_summary`, `classify_resolution`, `select_audio_stream_indices` |
| `transcode.py` | `transcode_h264_to_hevc`, `remux_mov_to_mp4`, `output_path_transcode`, `output_path_remux_inplace`, `print_progress`, `chunked` |
| `pdf_ops.py` | `find_pdfs`, `count_high_dpi_pages`, `downsample_pdf_to_200dpi`, `parse_name_from_filename`, `composer_from_dir`, `get_pdf_metadata`, `write_pdf_metadata`, `infer_pdf_tags` |
| `photos.py` | `find_photos_originals_root`, `iter_photo_files`, `copy_files`, `read_xlsx_summary`, `read_xlsx_photos_only` |
| `mediainfo.py` | `mediainfo_recorded_date`, `ffprobe_creation_time_str`, `date_based_filename`, `xattr_get`, `xattr_set`, `preserve_original_filename` |
| `text_extract.py` | `extract_text(path, *, max_pages=None, max_chars=None)` — unified dispatcher for `.txt`, `.md`, `.docx`, `.abw`, `.pdf` |

## New script template

```python
#!/usr/bin/env python3
import sys
sys.path.insert(0, "/Users/carlosdeleon/_Claude Working Folder")

from lib.fs import iter_files, write_text
from lib.hashing import sha256
# ... other imports

def main() -> None:
    pass

if __name__ == "__main__":
    main()
```
