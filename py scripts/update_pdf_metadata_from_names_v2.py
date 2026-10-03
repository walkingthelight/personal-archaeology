#!/usr/bin/env python3
"""
Parses 'Composer - Title' (and '- SATB' arrangement) filenames and folder names to set PDF Title, Author and Keywords with exiftool; dry run unless `--write`, existing Title/Author kept unless `--force`.

Project: PDF / sheet-music utilities (2025)
Status: dormant
Needs: programs: exiftool
"""
import argparse
import subprocess
from pathlib import Path
import re

# Arrangement / voicing tokens we care about
ARRANGEMENT_TOKENS = {"satb", "ttbb", "ssa", "ssaa", "sab", "tbb", "tb", "sa", "ttb"}


def parse_name_from_filename(stem: str):
    """
    Parse filenames like 'Composer - Title' or 'Composer - Title - SATB'.
    Returns (composer, title) or (None, None) if pattern not matched.
    """
    parts = stem.split(" - ", 1)
    if len(parts) != 2:
        return None, None

    composer = parts[0].strip()
    title = parts[1].strip()

    # Strip trailing arrangement tokens like " - SATB"
    sub = title.split(" - ")
    if len(sub) > 1 and sub[-1].strip().lower() in ARRANGEMENT_TOKENS:
        title = " - ".join(sub[:-1]).strip()

    if not composer or not title:
        return None, None

    return composer, title


def composer_from_dir(path: Path):
    """
    Infer composer/artist/show from folder names, especially under _Composers or artist folders.
    Ignores higher-level/system folders like 'com~apple~CloudDocs', 'Mobile Documents', etc.
    Stops walking once it reaches 'Sheet Music'.
    """
    ignore = {
        "sheet music",
        "musical theater",
        "classical",
        "choral",
        "pop or rock",
        "film scores",
        "opera",
        "_composers",
        "composers",
        "_artists",
        "artists",
        "books",
        "_books",
        "_listed",
        "melodyscanner",
        "cgmc",
        "singscope sheets",
        ".mscbackup",
        "_gm",
        "traditional",
        "library",
        "mobile documents",
        "com~apple~clouddocs",
        Path.home().name.lower(),  # your username / home folder
    }

    stop_names = {"sheet music"}  # don't look above this in the tree

    for parent in path.parents:
        name = parent.name
        lower_name = name.lower()

        # Stop once we hit "Sheet Music" – anything above is infra, not metadata
        if lower_name in stop_names:
            break

        norm = name.lstrip("_").strip()
        if not norm:
            continue
        if norm.lower() in ignore:
            continue

        # "Lastname, Firstname" → "Firstname Lastname"
        if "," in norm:
            last, first = [p.strip() for p in norm.split(",", 1)]
            if first and last:
                return f"{first} {last}"
        else:
            # Single or multi-word name is fine as a fall-back
            if " " in norm or len(norm) > 2:
                return norm

    return None


def human_title_case(text: str) -> str:
    """Title-case with nicer handling of small words."""
    small = {"the", "a", "an", "and", "but", "or", "for", "nor", "on", "at", "to", "from", "by", "of", "in"}
    words = text.split()
    out = []
    for i, w in enumerate(words):
        lw = w.lower()
        if i not in (0, len(words) - 1) and lw in small:
            out.append(lw)
        else:
            out.append(lw.capitalize())
    return " ".join(out)


def infer_tags(path: Path, composer, title, root: Path):
    """
    Infer Keywords from filename + folder structure:
    - High-level category: top-level subfolder under Sheet Music (Choral, Musical Theater, Books, Pop or Rock, etc.)
    - Arrangement: SATB, TTBB, etc.
    - Choral / Choir
    - Instrument hints: Piano, Guitar
    - Project tags: CGMC, SDGMC, Windy City, Austin GMC
    - Genre: Broadway/Showtune, Classical, Pop/Rock, Opera, Film Score
    - Books / anthologies / vocal scores
    - Rehearsal / Practice / Warmup
    - Always adds "Sheet Music" and composer/title as tags if present
    """
    stem = path.stem
    ancestor_names = [p.name for p in path.parents]
    lower_full = (stem + " " + " ".join(ancestor_names)).lower()

    tags = set()

    # 1) Top-level subfolder under Sheet Music as a tag
    try:
        rel = path.relative_to(root)
        if rel.parts:
            top = rel.parts[0]  # e.g. "Choral", "Musical Theater", "Books"
            clean_top = top.lstrip("_").strip()
            if clean_top:
                tags.add(clean_top)
    except ValueError:
        # path is not under root; ignore
        pass

    # 2) Arrangement (SATB, TTBB, etc.)
    for a in ARRANGEMENT_TOKENS:
        if re.search(rf"\b{a}\b", lower_full):
            tags.add(a.upper())

    # 3) Choral indicators
    if "choral" in lower_full or "choir" in lower_full:
        tags.add("Choral")

    # 4) Instrument hints
    if "piano" in lower_full:
        tags.add("Piano")
    if "guitar" in lower_full:
        tags.add("Guitar")

    # 5) Folder-based genre/category hints
    if "musical theater" in lower_full:
        tags.update({"Broadway", "Showtune"})
    if "classical" in lower_full:
        tags.add("Classical")
    if "opera" in lower_full:
        tags.add("Opera")
    if "film scores" in lower_full:
        tags.add("Film Score")
    if "pop or rock" in lower_full:
        tags.update({"Pop", "Rock"})
    if "/_listed/musical theater" in "/".join(p.lower() for p in ancestor_names):
        tags.update({"Broadway", "Showtune"})
    if "/_listed/pop" in "/".join(p.lower() for p in ancestor_names):
        tags.add("Pop")
    if "/_listed/rock" in "/".join(p.lower() for p in ancestor_names):
        tags.add("Rock")
    if "/_listed/animated" in "/".join(p.lower() for p in ancestor_names):
        tags.add("Animated")

    # 6) Project / choir tags
    if "cgmc" in lower_full:
        tags.add("CGMC")
    if "sdgmc" in lower_full:
        tags.add("SDGMC")
    if "windy city" in lower_full:
        tags.add("Windy City")
    if "austin gmc" in lower_full:
        tags.add("Austin GMC")
    if "old town school of folk music community choir" in lower_full:
        tags.add("Old Town School Community Choir")

    # 7) Books / anthologies / vocal scores
    if "vocal scores" in lower_full or "vocal score" in lower_full:
        tags.add("Vocal Score")
    if "anthology" in lower_full or "anthologies" in lower_full:
        tags.add("Anthology")
    if "books" in lower_full:
        tags.add("Books")

    # 8) SingScope / practice / warmups
    if "singscope" in lower_full:
        tags.add("SingScope")
    if "warmup" in lower_full:
        tags.add("Warmup")
        tags.add("Practice")
    if "rehearsal" in lower_full:
        tags.add("Rehearsal")
    if "practice" in lower_full:
        tags.add("Practice")

    # 9) Always mark as sheet music
    tags.add("Sheet Music")

    # 10) Add composer and title as tags too
    if composer:
        tags.add(composer)
    if title:
        tags.add(title)

    return tags


def get_existing_metadata(path: Path):
    """
    Return existing (Title, Author) from exiftool.
    """
    try:
        result = subprocess.run(
            ["exiftool", "-s3", "-Title", "-Author", str(path)],
            capture_output=True,
            text=True,
            check=False,
        )
    except FileNotFoundError:
        raise RuntimeError("exiftool not found. Please install it and ensure it's in your PATH.")

    lines = result.stdout.splitlines()
    title = lines[0].strip() if len(lines) > 0 else ""
    author = lines[1].strip() if len(lines) > 1 else ""
    return title, author


def write_metadata(path: Path, composer, title, tags, do_write: bool, force: bool):
    """
    Build and run an exiftool command to:
    - Set Title/Author (respecting existing values unless --force)
    - Add Keywords (always appended)
    """
    existing_title, existing_author = get_existing_metadata(path)

    # Default: preserve existing Title/Author if present
    new_title = existing_title or (title or "")
    new_author = existing_author or (composer or "")

    if force:
        if title:
            new_title = title
        if composer:
            new_author = composer

    args = ["exiftool", "-overwrite_original"]

    # Only set Title/Author if we have something reasonable
    if force or not existing_title:
        if new_title:
            args.append(f"-Title={new_title}")
    if force or not existing_author:
        if new_author:
            args.append(f"-Author={new_author}")

    # Append Keywords
    for tag in sorted(tags):
        args.append(f"-Keywords+={tag}")

    if len(args) == 2:
        # Nothing to do for this file
        print(f"SKIP (nothing to update): {path.name}")
        return

    print(f"UPDATE: {path.name}")
    print(f"  Title : '{existing_title}' -> '{new_title}'")
    print(f"  Author: '{existing_author}' -> '{new_author}'")
    print(f"  +Keywords: {', '.join(sorted(tags))}")

    if not do_write:
        return

    args.append(str(path))
    subprocess.run(args, check=False)


def main():
    parser = argparse.ArgumentParser(
        description=(
            "Update PDF metadata (Title/Author/Keywords) from filenames and folder structure.\n"
            "Uses patterns like 'Composer - Title.pdf' and category folders like 'Musical Theater', 'Classical', 'Choral', etc."
        )
    )
    parser.add_argument(
        "root",
        help="Root folder to scan (e.g. /Users/.../Sheet Music)",
    )
    parser.add_argument(
        "--write",
        action="store_true",
        help="Actually write metadata (default is dry run).",
    )
    parser.add_argument(
        "--force",
        action="store_true",
        help="Overwrite existing Title/Author instead of preserving them.",
    )

    args = parser.parse_args()
    root = Path(args.root)

    if not root.is_dir():
        print(f"Error: {root} is not a directory.")
        return

    print(f"Scanning for PDFs under: {root}\n")

    pdfs = list(root.rglob("*.pdf"))
    print(f"Found {len(pdfs)} PDFs.\n")

    processed = 0

    for path in sorted(pdfs, key=lambda p: str(p).lower()):
        stem = path.stem

        # Only process files that already have a clear "Composer - Title" pattern
        if " - " not in stem:
            # Uncomment if you want to see what’s skipped:
            # print(f"SKIP (no dash in name): {path.name}")
            continue

        # 1) Try to parse from filename
        composer, title = parse_name_from_filename(stem)

        # 2) If no composer from filename, try folder inference
        if composer is None:
            comp2 = composer_from_dir(path)
            if comp2:
                composer = comp2

        # Normalize title case for title if we have one
        if title:
            title = human_title_case(title)

        tags = infer_tags(path, composer, title, root)
        write_metadata(path, composer, title, tags, do_write=args.write, force=args.force)
        processed += 1

    print(f"\nDone. Processed {processed} PDFs.")


if __name__ == "__main__":
    main()