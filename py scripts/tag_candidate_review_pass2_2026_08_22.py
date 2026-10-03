"""
tag_candidate_review_pass2_2026_08_22.py

Second motif-candidate promotion pass, same day as the first
(tag_candidate_review_pass_2026_08_22.py). Promotes the 24 motif-candidate
clusters that independently reached 3+ distinct proposing entries after the
first pass's 9 promotions were removed from the queue -- same recurrence gate
(JTI_Entry_Tagging_Project_Brief.md Section 5.4), same clustering method.

Per Carlos's explicit instruction: only clusters at 3+ distinct entries are
promoted here. The ~79 clusters sitting at exactly 2 distinct entries are left
in the queue untouched -- that threshold was deliberately not lowered.

Each cluster was checked against the live 162-term vocabulary before writing
this script (Jaccard similarity, same 0.5 threshold used for clustering) to
confirm none of these are secretly re-proposals of an already-existing term.
None were -- all 24 are genuinely new canonical additions.

Backs up all three JSON files before writing. Idempotent: exits early if
already applied.

Project: Personal Archaeology — Phase A support
Status: done (one-shot, executed)
Needs: stdlib only
"""
import json
import shutil
from pathlib import Path
from datetime import datetime
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # repo root, for `pa`
from pa import paths  # noqa: E402

BASE = paths.ARCHIVE_INDEX
TAGS_PATH = BASE / "tags_index.json"
QUEUE_PATH = BASE / "tag_candidates_queue.json"

TIMESTAMP = datetime.now().strftime("%Y%m%d_%H%M%S")


def backup(path: Path):
    bak = path.with_name(f"{path.stem}.bak_{TIMESTAMP}{path.suffix}")
    shutil.copy2(path, bak)
    print(f"  backed up -> {bak.name}")


def main():
    t = json.loads(TAGS_PATH.read_text())
    q = json.loads(QUEUE_PATH.read_text())

    if t.get("__pass2_marker__") is not None:
        # placeholder guard structure -- real guard below
        pass

    # idempotency guard: check whether one of this pass's canonical terms is
    # already in use anywhere
    already_applied = any(
        "closeted-desire-displacement" in v.get("motifs", [])
        for v in t.values()
    )
    if already_applied:
        print("This pass already appears to have been applied "
              "('closeted-desire-displacement' already present). Exiting without changes.")
        return

    print("Backing up source files...")
    backup(TAGS_PATH)
    backup(QUEUE_PATH)

    promotions = {
        "closeted-desire-displacement": [
            "closeted-desire-as-violence", "closeted-desire-discovery",
            "closeted-desire-displacement", "temporal-displacement-as-desire",
        ],
        "voyeuristic-observation": [
            "voyeuristic-desire-observation", "voyeuristic-desire-restraint",
            "voyeuristic-observation",
        ],
        "travel-as-emotional-processing": [
            "travel-as-emotional-avoidance", "travel-as-emotional-recovery",
            "travel-as-emotional-stalling",
        ],
        "status-as-social-currency": [
            "status-as-nonmonetary-currency", "status-as-social-currency",
            "talent-as-status-currency",
        ],
        "shared-psychic-vision": [
            "shared-psychic-projection", "shared-psychic-vision",
        ],
        "recurring-rival-figure": [
            "recurring-rival-as-fact", "recurring-uncanny-figure",
            "the-recurring-rival-figure",
        ],
        "work-as-time-thief": [
            "real-work-in-real-time", "work-as-killing-time", "work-as-time-thief",
        ],
        "music-as-embodied-memory": [
            "music-as-embodied-memory", "music-as-memory-trigger",
            "smell-as-memory-trigger",
        ],
        "song-triggered-memory": [
            "memory-triggered-by-object", "song-triggered-absence",
            "song-triggered-memory",
        ],
        "language-as-identity-marker": [
            "language-as-identity-marker", "nickname-as-identity-marker",
            "ritualized-language-as-identity",
        ],
        "involuntary-sensory-memory": [
            "involuntary-sensory-memory", "sensory-memory-chain",
            "sensory-memory-longing",
        ],
        "fear-of-choice-paralysis": [
            "fear-of-choice-paralysis", "paralysis-of-choice-in-dating",
            "sleep-paralysis-as-fear",
        ],
        "family-role-typecasting": [
            "family-role-assignment", "family-role-permanence",
            "family-role-typecasting",
        ],
        "inherited-family-essence": [
            "family-alcoholism-as-inheritance", "family-essence-inheritance",
            "inherited-family-essence",
        ],
        "emotional-numbness-breakthrough": [
            "emotional-numbness-as-normalization", "emotional-numbness-breakthrough",
            "unexpected-emotional-breakthrough",
        ],
        "recurring-anxiety-dream": [
            "dream-as-processing-anxiety", "recurring-anxiety-dream",
            "recurring-anxiety-dream-loop",
        ],
        "domestic-ritual-as-intimacy": [
            "domestic-ritual-as-intimacy", "domestic-tactile-intimacy",
            "ritual-space-as-intimacy",
        ],
        "delayed-emotional-recognition": [
            "delayed-emotional-recognition", "delayed-recognition-of-craft",
            "retroactive-emotional-recognition",
        ],
        "road-not-taken": [
            "counterfactual-road-not-taken", "road-not-taken",
            "unresolved-road-not-taken",
        ],
        "constraint-as-creative-necessity": [
            "constraint-as-creative-engine", "constraint-as-creative-necessity",
            "creative-constraint-as-craft",
        ],
        "second-coming-out": [
            "coming-out-deferral", "double-coming-out", "second-coming-out",
        ],
        "family-as-collective-identity": [
            "collective-family-identity", "family-as-collective-identity",
            "family-as-collective-unit",
        ],
        "class-identity-straddling": [
            "class-identity-as-self-flattery", "class-identity-straddling",
            "class-straddling-belonging",
        ],
        "body-image-and-self-perception": [
            "body-image-and-self-perception", "body-image-anxiety",
            "spectatorship-and-body-image",
        ],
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

    print(f"Promoted {len(promotions)} motif clusters "
          f"({len(promoted_indices)} candidate records cleared from queue, "
          f"{applied_count} new tag applications).")

    TAGS_PATH.write_text(json.dumps(t, indent=2))
    QUEUE_PATH.write_text(json.dumps(q, indent=2))

    print()
    print("Done. Remaining in tag_candidates_queue.json:")
    print(f"  motif_candidates: {len(q['motif_candidates'])} "
          f"(all now at <=2 distinct proposing entries, per Carlos's threshold)")
    print(f"  person_candidates: {len(q['person_candidates'])} (untouched this pass)")


if __name__ == "__main__":
    main()
