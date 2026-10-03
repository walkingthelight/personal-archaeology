"""
reporting.py — CSV and Excel output helpers.

Project: Shared library (lib/)
Status: dormant (no active script imports lib/; seed of the shared library)
Needs: pip: openpyxl
"""
from __future__ import annotations

import csv
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

try:
    from openpyxl import Workbook
    from openpyxl.utils import get_column_letter
    _HAS_OPENPYXL = True
except ImportError:
    _HAS_OPENPYXL = False


def human_dt(ts: float) -> str:
    """Timestamp float -> ISO 8601 string (seconds precision)."""
    try:
        return datetime.fromtimestamp(ts).isoformat(timespec="seconds")
    except Exception:
        return ""


def to_local_timestr(ts: float, fmt: str = "%Y-%m-%d %H:%M:%S") -> str:
    """Timestamp float -> local datetime string."""
    try:
        return datetime.fromtimestamp(ts).strftime(fmt)
    except Exception:
        return ""


def write_csv(
    rows: Sequence[Any],
    out_csv: Path,
    *,
    fieldnames: Optional[List[str]] = None,
    encoding: str = "utf-8",
) -> None:
    """
    Write rows to a CSV file.
    - If rows are dataclasses/named-tuples with __dataclass_fields__, fieldnames are inferred.
    - If rows are dicts, fieldnames can be passed or inferred from first row.
    - Creates parent directories automatically.
    """
    out_csv.parent.mkdir(parents=True, exist_ok=True)

    if not rows:
        out_csv.write_text("", encoding=encoding)
        return

    first = rows[0]

    if fieldnames is None:
        if hasattr(first, "__dataclass_fields__"):
            fieldnames = list(first.__dataclass_fields__.keys())
        elif isinstance(first, dict):
            fieldnames = list(first.keys())
        else:
            raise ValueError("Cannot infer fieldnames; pass them explicitly.")

    with out_csv.open("w", newline="", encoding=encoding) as f:
        w = csv.DictWriter(f, fieldnames=fieldnames)
        w.writeheader()
        for r in rows:
            if isinstance(r, dict):
                w.writerow(r)
            else:
                w.writerow({k: getattr(r, k, "") for k in fieldnames})


def append_csv_log(
    path: Path,
    rows: Iterable[Iterable[Any]],
    *,
    header: Optional[List[str]] = None,
    encoding: str = "utf-8",
) -> None:
    """
    Append rows to a CSV log file.  If the file is empty (or new), writes header first.
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    is_empty = not path.exists() or path.stat().st_size == 0
    with path.open("a", encoding=encoding, newline="") as f:
        w = csv.writer(f)
        if is_empty and header:
            w.writerow(header)
        for row in rows:
            w.writerow(row)


# ---------------------------------------------------------------------------
# Excel helpers (require openpyxl)
# ---------------------------------------------------------------------------

def _require_openpyxl() -> None:
    if not _HAS_OPENPYXL:
        raise ImportError("openpyxl is required for Excel output. Install with: pip install openpyxl")


def autosize_columns(ws) -> None:
    """Auto-size all columns in an openpyxl worksheet (capped at 80 chars)."""
    _require_openpyxl()
    for col in ws.columns:
        max_len = 0
        col_letter = get_column_letter(col[0].column)
        for cell in col:
            if cell.value is not None:
                max_len = max(max_len, len(str(cell.value)))
        ws.column_dimensions[col_letter].width = min(max(12, max_len + 2), 80)


def add_sheet(
    wb,
    title: str,
    rows: List[Dict[str, Any]],
    columns: List[str],
) -> None:
    """Add a sheet to an openpyxl Workbook with a header row and autosize."""
    _require_openpyxl()
    ws = wb.create_sheet(title)
    ws.append(columns)
    for r in rows:
        ws.append([r.get(c, "") for c in columns])
    autosize_columns(ws)


def save_workbook(wb, path: Path) -> None:
    _require_openpyxl()
    path.parent.mkdir(parents=True, exist_ok=True)
    wb.save(path)


def new_workbook():
    _require_openpyxl()
    return Workbook()
