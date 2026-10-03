"""
tag_candidate_review_pass_2026_08_22.py

One-time cleanup + promotion pass over the JTI tagging pipeline output, run from a
Claude Desktop session on 2026-08-22. Three operations, in order:

  1. Fix 15 corrupted `motifs` records in tags_index.json (parsing-artifact junk,
     mis-placed lineage-title duplicates, or comma-split title fragments). Real
     motifs re-derived from each entry's actual source content.
  2. Reconcile motif-vocabulary sprawl already present in the *clean* 177-term
     in-use vocabulary (near-duplicate phrasings of the same concept, e.g.
     price-is-not-value / price-vs-value -> the already-canonical cost-vs-worth).
  3. Promote 9 motif-candidate clusters from tag_candidates_queue.json to the
     working vocabulary (independently proposed by 3+ distinct entries each,
     satisfying the recurrence gate in JTI_Entry_Tagging_Project_Brief.md §5.4),
     and backfill the canonical term onto the entries that originally proposed
     any of that cluster's variant phrasings.

Also resolves 5 person candidates Carlos identified by hand (screen-name handles,
unambiguous -> real people), applying the resolved person_id to every entry that
proposed them and removing those candidates from the queue. High-volume common
first names (jeff, matt, john, etc.) are deliberately NOT touched -- Carlos's
explicit call, since they likely span multiple real people and need a separate,
more careful disambiguation pass.

Writes backups of all three JSON files (timestamped) before overwriting in place.
Idempotent guard: exits early if it detects it has already been run (checks for
one of the new motif terms already present).

Project: Personal Archaeology — Phase A support
Status: done (one-shot, executed)
Needs: stdlib only
"""
import json
import re
import shutil
from pathlib import Path
from collections import defaultdict
from datetime import datetime
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # repo root, for `pa`
from pa import paths  # noqa: E402

BASE = paths.ARCHIVE_INDEX
TAGS_PATH = BASE / "tags_index.json"
QUEUE_PATH = BASE / "tag_candidates_queue.json"
PERSONS_PATH = BASE / "persons_index.json"

TIMESTAMP = datetime.now().strftime("%Y%m%d_%H%M%S")


def backup(path: Path):
    bak = path.with_name(f"{path.stem}.bak_{TIMESTAMP}{path.suffix}")
    shutil.copy2(path, bak)
    print(f"  backed up -> {bak.name}")


def main():
    t = json.loads(TAGS_PATH.read_text())
    q = json.loads(QUEUE_PATH.read_text())
    p = json.loads(PERSONS_PATH.read_text())

    # idempotency guard
    if t.get("Fiction/99703", {}).get("motifs") == ["near-miss-relationship-nostalgia"]:
        print("This pass already appears to have been applied (Fiction/99703 already "
              "fixed). Exiting without changes.")
        return

    print("Backing up source files...")
    backup(TAGS_PATH)
    backup(QUEUE_PATH)
    backup(PERSONS_PATH)

    # ============ STEP 1: fix 15 corrupted records ============
    fixes = {
        "Essays/Queer Identity & Bear Culture/male-gaze-who-decides.md": ["black-male-body-as-reclaimed-desire"],
        "Fiction/526189": ["kin-not-family"],
        "Fiction/123480": ["identity-instability"],
        "Fiction/99703": ["near-miss-relationship-nostalgia"],  # new term, content-derived
        "Fiction/956960": ["self-deception-as-hope"],
        "Fiction/1393135": ["photography-is-not-always-proof"],
        "Essays/723638": ["object-constancy", "naming-what-you-need"],
        "Essays/1030487": ["process-over-outcome-legitimacy"],  # new term, content-derived
        "Essays/235196": ["sexuality-irrelevant-to-attraction"],
        "Essays/503686": ["sincerity-vs-irony"],
        "Essays/22345": ["identity-instability"],
        "Essays/1280009": ["restraint-conditioned-power"],
        "Essays/1272420": ["collective-denial-as-complicity"],  # new term, content-derived
        "Essays/965832": ["generational-preservation-loss"],
        "Essays/52384": ["post-bear", "identity-instability"],
    }
    missing = [k for k in fixes if k not in t]
    if missing:
        raise SystemExit(f"Expected keys missing from tags_index.json, aborting: {missing}")
    for k, motifs in fixes.items():
        t[k]["motifs"] = motifs
    print(f"Step 1: fixed {len(fixes)} corrupted motif records.")

    # ============ STEP 2: reconcile in-vocabulary sprawl ============
    sprawl_merges = {
        "too-much-person": "feeling-too-much",
        "price-vs-value": "cost-vs-worth",
        "price-is-not-value": "cost-vs-worth",
        "seeds-of-the-intimate-on-livejournal-and-performance-of-authenticity":
            "seeds-of-the-intimate-on-livejournal-and-the-performance-of-authenticity",
        "preference-not-prejudice": "preference-is-not-prejudice",
        "our-lives-become-the-stories-we-weave-on-musical-theater-as-personal-church":
            "musical-theater-as-personal-church",
        "history-is-written-by-winners": "history-is-written-by-the-winners",
        "big-men-turn-my-crank-physical-preference":
            "big-men-turn-my-crank-not-seeing-past-the-physical",
        "no-could-no-try-chasing-origins": "no-could-no-try",
        "no-could-no-try-on-the-origins-of-chasing": "no-could-no-try",
    }
    merge_count = 0
    for v in t.values():
        motifs = v.get("motifs", [])
        if not motifs:
            continue
        new_motifs = []
        changed = False
        for m in motifs:
            if m in sprawl_merges:
                new_motifs.append(sprawl_merges[m])
                changed = True
                merge_count += 1
            else:
                new_motifs.append(m)
        if changed:
            seen, deduped = set(), []
            for m in new_motifs:
                if m not in seen:
                    deduped.append(m)
                    seen.add(m)
            v["motifs"] = deduped
    print(f"Step 2: merged {merge_count} sprawled motif-tag instances into canonical terms.")

    # ============ STEP 3: candidate-queue promotion (motifs) ============
    # Each cluster independently proposed by 3+ distinct entries -- the brief's own
    # recurrence gate (JTI_Entry_Tagging_Project_Brief.md §5.4).
    promotions = {
        "closeted-identity-disclosure": [
            "chaser-identity-as-orientation", "chasing-as-identity-disclosure",
            "closeted-chaser-identity", "closeted-family-constraint",
            "closeted-family-disclosure", "closeted-family-silence",
            "closeted-identity-disclosure", "cub-vs-chaser-identity",
            "disclosure-as-threshold-for-identity", "preference-as-identity-disclosure",
            "silence-as-family-communication",
        ],
        "art-as-emotional-mirror": [
            "animal-as-emotional-mirror", "media-as-emotional-mirror",
            "musical-theater-as-emotional-mirror",
            "musical-theater-as-emotional-trigger-catalogue",
            "musical-theater-emotional-clarity", "storm-as-emotional-trigger",
            "theater-as-emotional-mirror", "theater-as-emotional-trigger",
        ],
        "public-vs-private-self": [
            "grief-for-public-figure", "public-performance-of-private-life",
            "public-private-boundary-negotiation", "public-vs-private-grief",
            "public-vs-private-self",
        ],
        "expression-as-emotional-architecture": [
            "architecture-as-emotional-projection", "choreography-as-emotional-language",
            "gift-as-emotional-language", "language-as-emotional-architecture",
            "language-as-emotional-directness",
        ],
        "sincerity-vs-irony": [
            "earned-sincerity-vs-irony", "sincerity-over-irony",
            "sincerity-vs-irony-in-performance", "superhero-sincerity-vs-irony",
        ],
        "mood-repair-ritual": [
            "comparative-mood-repair", "mood-repair-ritual", "music-as-mood-ritual",
            "self-inventory-as-mood-repair",
        ],
        "performance-vs-authenticity": [
            "authenticity-as-political-performance", "performance-versus-authenticity",
            "performance-vs-confession-authenticity", "political-performance-as-theater",
        ],
        "animal-suffering-as-moral-marker": [
            "animal-suffering-as-moral-limit", "animal-suffering-as-moral-litmus",
            "animal-suffering-as-moral-marker",
        ],
        "fear-of-being-replaced": ["fear-of-being-replaced"],
    }

    motif_candidates = q["motif_candidates"]
    promoted_indices = set()
    applied_count = 0
    for canonical, variants in promotions.items():
        variant_set = set(variants)
        for i, mc in enumerate(motif_candidates):
            if mc["term"] in variant_set:
                promoted_indices.add(i)
                fname = mc["proposed_by"]
                if fname in t:
                    cur = t[fname].get("motifs", [])
                    if canonical not in cur:
                        cur.append(canonical)
                        applied_count += 1
                    t[fname]["motifs"] = cur
    q["motif_candidates"] = [mc for i, mc in enumerate(motif_candidates) if i not in promoted_indices]
    print(f"Step 3: promoted {len(promotions)} motif clusters "
          f"({len(promoted_indices)} candidate records cleared from queue, "
          f"{applied_count} new tag applications).")

    # ============ Persons: apply Carlos's 5 hand-identified resolutions ============
    resolved_names = {
        "paladincub21": ("p_carlos_deleon", "Carlos Deleon",
                          ["Carlos Deleon", "Carlos", "paladincub21"], "self (author)"),
        "traderbear": ("p_matt_johnson", "Matt Johnson",
                        ["Matt Johnson", "traderbear"], "ex from a long time ago"),
        "chilawbear": ("p_greg_ostfeld", "Greg Ostfeld", None, None),  # merge into existing
        "library_boy": ("p_jeff_bouthiette", "Jeff Bouthiette",
                         ["Jeff Bouthiette", "library_boy", "Jeff"], "ex from a long time ago"),
        "plowboy": ("p_larry_pinnell", "Larry Pinnell",
                     ["Larry Pinnell", "plowboy"], "long-time friend"),
    }

    if "chilawbear" not in p["p_greg_ostfeld"]["aliases"]:
        p["p_greg_ostfeld"]["aliases"].append("chilawbear")

    for person_id, display_name, aliases, relationship in resolved_names.values():
        if person_id == "p_greg_ostfeld":
            continue
        if person_id not in p:
            p[person_id] = {
                "display_name": display_name,
                "aliases": aliases,
                "relationship": relationship,
                "first_seen": "2026-08-22",
                "entries": [],
            }

    person_candidates = q["person_candidates"]
    removed_person_candidates = 0
    for name_key, (person_id, *_rest) in resolved_names.items():
        remaining = []
        for pc in person_candidates:
            if pc["name_as_written"].strip().lower() == name_key:
                fname = pc["proposed_by"]
                if fname in t:
                    cur = t[fname].get("persons", [])
                    if person_id not in cur:
                        cur.append(person_id)
                    t[fname]["persons"] = cur
                    if fname not in p[person_id]["entries"]:
                        p[person_id]["entries"].append(fname)
                removed_person_candidates += 1
            else:
                remaining.append(pc)
        person_candidates = remaining
    q["person_candidates"] = person_candidates
    print(f"Persons: resolved 5 hand-identified names "
          f"({removed_person_candidates} candidate records cleared from queue).")

    # ============ Write back in place ============
    TAGS_PATH.write_text(json.dumps(t, indent=2))
    QUEUE_PATH.write_text(json.dumps(q, indent=2))
    PERSONS_PATH.write_text(json.dumps(p, indent=2))

    print()
    print("Done. Remaining in tag_candidates_queue.json:")
    print(f"  motif_candidates: {len(q['motif_candidates'])}")
    print(f"  person_candidates: {len(q['person_candidates'])}  "
          f"(high-volume common first names -- jeff, matt, john, etc. -- "
          f"deliberately left for a separate disambiguation pass)")


if __name__ == "__main__":
    main()
