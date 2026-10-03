#!/usr/bin/env python3
"""
Renames PDFs named like 'Queen We Are the Champions' to 'Queen - We Are the Champions' by guessing where the artist ends; skips names that already have a dash; dry run unless `--rename`.

Project: PDF / sheet-music utilities (2025)
Status: dormant
Needs: stdlib only
"""
import argparse
from pathlib import Path

SMALL_WORDS = {"of", "the", "a", "an", "and", "or", "but", "for", "nor", "in", "on", "at", "to", "from", "by"}
LEADING_ARTICLE_WORDS = {"the", "a", "an"}


def choose_artist_title(stem: str):
    """
    Given a filename stem like:
        'Queen We Are the Champions'
        'Eric Clapton Wonderful Tonight'
        'Joan Osborne One of Us'
        'Mr. Hollands Opus Visions of a Sunset'
    return (artist, title) or (None, None) if we shouldn't touch it.
    """
    words = stem.split()
    if len(words) < 3:
        # Too short to confidently split
        return None, None

    # If there's already a dash in the stem, don't touch it
    if " - " in stem:
        return None, None

    w1 = words[0]
    w2 = words[1] if len(words) > 1 else ""
    w1_lower = w1.lower()
    w2_lower = w2.lower()

    # Case 1: leading article (The Beatles, The Bangles, etc.)
    if w1_lower in LEADING_ARTICLE_WORDS and len(words) >= 3:
        artist_end = 2  # first two words
    # Case 2: first two words both start with uppercase and second isn't a tiny word
    elif w1[:1].isupper() and w2[:1].isupper() and w2_lower not in SMALL_WORDS:
        artist_end = 2
    else:
        # Default: first word is artist
        artist_end = 1

    artist = " ".join(words[:artist_end])
    title = " ".join(words[artist_end:]).strip()

    if not artist or not title:
        return None, None

    return artist, title


def main():
    parser = argparse.ArgumentParser(
        description=(
            "Insert ' - ' between artist and title for PDF filenames that don't already have it.\n"
            "Example: 'Queen We Are the Champions.pdf' -> 'Queen - We Are the Champions.pdf'"
        )
    )
    parser.add_argument(
        "root",
        help="Root folder to scan (e.g. /Users/.../Sheet Music)",
    )
    parser.add_argument(
        "--rename",
        action="store_true",
        help="Actually rename files (default: dry run only).",
    )
    args = parser.parse_args()

    root = Path(args.root)
    if not root.is_dir():
        print(f"Error: {root} is not a directory.")
        return

    pdfs = list(root.rglob("*.pdf"))
    print(f"Scanning {len(pdfs)} PDFs under: {root}\n")

    changes = 0

    for path in sorted(pdfs, key=lambda p: str(p).lower()):
        stem = path.stem

        # Skip if there's already a proper dash
        if " - " in stem:
            continue

        artist, title = choose_artist_title(stem)
        if artist is None:
            continue

        new_stem = f"{artist} - {title}"
        new_name = new_stem + path.suffix
        new_path = path.with_name(new_name)

        # Handle collisions
        if new_path.exists():
            base = new_stem
            ext = path.suffix
            i = 1
            while True:
                candidate = path.with_name(f"{base} ({i}){ext}")
                if not candidate.exists():
                    new_path = candidate
                    break
                i += 1

        print(f"{path.name}  →  {new_path.name}")
        changes += 1

        if args.rename:
            path.rename(new_path)

    if args.rename:
        print(f"\nDone. Renamed {changes} files.")
    else:
        print(f"\nDry run complete. Would rename {changes} files. Re-run with --rename to apply.")


if __name__ == "__main__":
    main()
