"""Primitives for parsing repeated `===MARKER===` blocks in model output.

Two layouts occur in this project's batch passes:
  * `field: value` lines with a sentinel header (DTC, tagging) — handled by parsing.scan_fields;
  * repeated blocks, e.g. resonance review: `===LINK===` blocks (one per connection found) or
    `===VERDICT:<n>===` blocks (one per pair), ending in a `===COMPLETION===` block of
    self-reported counts.

This module holds the regexes and the few field helpers those parsers share. What to DO with a
parsed block (which mismatches are problems, which are informational, what shape the record has)
is deliberately NOT here: the resonance passes evolved different rules for the same blocks, and
those rules live, named, in pa/passes/resonance.py.

Status: active

Project: Personal Archaeology shared layer (pa/)
Needs: stdlib only
"""
import re

LINK_BLOCK_RE = re.compile(
    r"===LINK===\s*\n(.*?)(?=\n===LINK===|\n===COMPLETION===|\Z)", re.DOTALL
)
VERDICT_BLOCK_RE = re.compile(
    r"===VERDICT:(\d+)===\s*\n(.*?)(?=\n===VERDICT:|\n===COMPLETION===|\Z)", re.DOTALL
)
# ===COMPLETION=== blocks: two self-reported counts, named differently per review shape
COMPLETION_CARDS_RE = re.compile(
    r"===COMPLETION===\s*\ncards_considered:\s*(\d+)\s*\nlinks_confirmed:\s*(\d+)"
)
COMPLETION_PAIRS_RE = re.compile(
    r"===COMPLETION===\s*\npairs_reviewed:\s*(\d+)\s*\npairs_confirmed:\s*(\d+)"
)
VERDICT_RE = re.compile(r"verdict:\s*(confirm|reject)", re.IGNORECASE)
MECHANISM_RE = re.compile(r"shared_mechanism:\s*(.+)")
CONFIDENCE_RE = re.compile(r"confidence:\s*(high|medium|low)", re.IGNORECASE)


def find_value(pattern, text):
    """First capture group of `pattern` in `text`, stripped — or None."""
    m = pattern.search(text)
    return m.group(1).strip() if m else None


def find_choice(pattern, text):
    """First capture group, lower-cased (for closed-vocabulary fields) — or None."""
    m = pattern.search(text)
    return m.group(1).lower() if m else None


def parse_completion(regex, first_name, second_name, text):
    """{first_name: int, second_name: int} from a ===COMPLETION=== block, or None if absent."""
    m = regex.search(text)
    if not m:
        return None
    return {first_name: int(m.group(1)), second_name: int(m.group(2))}
