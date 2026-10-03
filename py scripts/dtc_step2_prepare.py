#!/usr/bin/env python3
"""
dtc_step2_prepare.py

Prepares dtc_drafts.json (2,585 fully drafted/scored/tagged records from Pass 3,
see JTI-API-PASS.md sec6.9 and Finalized brief sec6d) for its own Step 2 archive-
integration pass, mirroring exactly what step2_print_phaseA_essays.jsonl /
step2_print_phaseA_fiction.jsonl did for Pass 1's essay/fiction backlogs.

Classification method (Claude Desktop, 2026-08-29): rule-based pass on each
record's title/summary, priority-ordered, split by the existing `track` field
(essay_full -> Essays subfolders; fiction_full + reduced -> Fiction subfolders).
See the classify_* functions below for the exact rules -- they are the
authoritative record of the classification decision, not just an implementation
detail. Full distribution counts and spot-check samples were reviewed with
Carlos before this script was written; see chat history / Project Log for that
review. One known bug fixed during review: an early version matched "nfl"
inside "conflict" -- fixed with word-boundary regex for short acronyms.

Known limitation, accepted for this pass per Carlos's "refine later" call:
keyword matching on essay_full's argument-driven summaries is noisier than on
fiction's event-driven ones -- a few records will land in the wrong subfolder
on an incidental word match (e.g. "sports" appearing once in an unrelated
argument). Not fixed here; flagged for the future embeddings-based Phase B
pass to help catch instead (see Finalized brief discussion).

This script does NOT touch the live archive or story_idea_inventory.md. It only
reads dtc_drafts.json and writes local output files:

  1. dtc_classification_decision.jsonl  -- lightweight record of every
     classification decision (key, source, track, bucket, title, filename,
     category, dest_subfolder). ~789KB -- kept local, not pushed through the
     Desktop connector.
  2. dtc_step2_print_essays.jsonl / dtc_step2_print_fiction.jsonl -- full
     step2_print_cards.py-compatible input (post_id, title,
     already_written_this_session, category, target_subfolder, filename,
     summary, detailed_description, open_questions), split by category so
     step2_print_cards.py can run against each the same way it did for the
     essay/fiction Phase A backlogs.
  3. dtc_step2_inventory_bullets_essays.jsonl / _fiction.jsonl -- matching
     step2_update_inventory.py's input schema (post_id, title, summary,
     target_subfolder, category).

Duplicate titles within the corpus (17 found, e.g. two different "Titan's
Shit" entries, two different "A Little Respect" entries) are disambiguated
with a `(key)` suffix in the filename, same convention as the fiction _TBD
batch. All 2,585 `key` values are confirmed unique -- no collision risk in
the join itself.

Before running step2_print_cards.py / step2_update_inventory.py against this
output, Code should do the same safety checks run for the fiction Phase A
batch: verify none of the 2,585 `key` values (post_ids) collide with post_ids
already used in essay_drafts.json / fiction_worthy_summaries.json or already
present in story_idea_inventory.md (Pass 3 was built to cover material Pass 1
never touched, per JTI-API-PASS.md sec6.9, but this has not been independently
re-verified here), and re-scope the inventory bullet-dedup check to the
target (category, subfolder) only -- the exact bug Code found and fixed
during the 2026-08-26 fiction Phase A run.

Usage:
    python3 dtc_step2_prepare.py

Project: Personal Archaeology — Phase A support
Status: done (one-shot, executed)
Needs: stdlib only
"""
import json
import re
from pathlib import Path
from collections import Counter

DTC_DRAFTS = Path("/Users/carlosdeleon/_Claude Working Folder/_Personal Archaeology/Archive/Archive Index/dtc_drafts.json")
OUT_DIR = Path("/Users/carlosdeleon/_Claude Working Folder/_Personal Archaeology/Archive/Archive Index")


def has(text, phrases):
    return any(p in text for p in phrases)


def has_word(text, words):
    return any(re.search(r"\b" + re.escape(w) + r"\b", text) for w in words)


def classify_fiction_full(rec):
    t = rec["title"].lower(); s = rec["summary"].lower(); text = t + " " + s
    erotica_markers = ["pleaded to be fucked", "anal sex", "orgy of", "fifty-word erotic",
        "escalating sexual encounter", "explicit erotic", "erotic vignette", "erotic story"]
    if has(text, erotica_markers): return "Erotica & Adult Archives"
    if has(text, ["dream", "nightmare", "lucid dream"]): return "Dream Transcriptions"
    comedy_markers = ["mock-legal", "mock legal", "mock-military", "parody", "spoof",
        "imagined coda", "roommate agreement", "ventriloquizing", "comic hypotheticals"]
    if has(text, comedy_markers): return "Sketch & Comedy Pitches"
    filmtv_specific = ["le cage aux folles", "the show's dramatic peak", "musical number",
        "documentary and its soundtrack"]
    if has(text, filmtv_specific): return "Film, TV & Comics Pitches"
    fragment_markers = ["friending meme", "chain-letter", "chain letter meme",
        "twenty-five questions", "eight random things", "a numbered list", "fifty-word"]
    if has(text, fragment_markers): return "Grab Bag & Fragment Collections"
    rel_markers = ["boyfriend jeff", "partner jeff", "his boyfriend", "her boyfriend",
        "domestic partnership", "breakup", "break-up", "long-distance relationship",
        "their relationship", "wedding", "engaged to", "engagement", "falling in love",
        "moves out", "moved out", "moving out"]
    if has(text, rel_markers): return "Relationship & Breakup Fiction"
    return "Character Studies & Vignettes"


def classify_reduced(rec):
    t = rec["title"].lower(); s = rec["summary"].lower(); text = t + " " + s
    game_markers = ["game where", "game pitch", "you play as", "gameplay", "video game",
        "game show", "rpg", "game concept"]
    if has(text, game_markers): return "Speculative & Game Premises"
    ip_markers = ["justice league", "watchtower", "green lantern", "the flash", "peggy carter",
        "marvel", "dc comics", "star wars", "star trek", "harry potter", "batman", "superman",
        "x-men", "avengers", "joyful noise", "pushing daisies"]
    if has(text, ip_markers): return "Film, TV & Comics Pitches"
    joke_markers = ["joke", "bit-fodder", "bit fodder", "gag", "riffing on the joke",
        "landing a bit", "plans to land", "satirical"]
    if has(text, joke_markers): return "Sketch & Comedy Pitches"
    real_world_markers = ["daydreams about a job", "without settling", "eco-tech",
        "sets up an anonymous", "jots down a statistic", "notes reading aloud",
        "personal rule", "weighs an autumn", "accent needs a vehicle", "six-word-memoir"]
    if has(text, real_world_markers): return "Grab Bag & Fragment Collections"
    return "Standalone Premises"


def classify_essay_full(rec):
    t = rec["title"].lower(); s = rec["summary"].lower(); text = t + " " + s
    queer_markers = ["bear culture", "chaser", "chub", "cub ", "coming out", "queer joy",
        "queer chorus", "gay community", "lgbtq", "pride parade", "daddy/boy", "bear run",
        "circuit party", "queer ", "gay identity", "gay men", "gay culture", "bear porn"]
    if has(text, queer_markers): return "Queer Identity & Bear Culture"
    race_markers = ["latino", "latina", "dominican", "racial", "hispanic", "immigrant",
        "ethnicity", "skin color", "whiteness", "blackness", "race in america", "race and"]
    if has(text, race_markers): return "Race, Language & Latino Identity"
    politics_markers = ["election", "politic", "policy", "activism", "protest",
        "supreme court", "legislat", "government", "senator", "president", "republican",
        "democrat", "legal system", "voter", "pandemic", "reopening"]
    if has(text, politics_markers): return "Politics, Law & Society"
    sports_words = ["yankees", "baseball", "football", "basketball", "nfl", "nba", "mlb",
        "quarterback", "coach", "sports", "athlete", "playoff", "olympic"]
    if has(text, ["world series"]) or has_word(text, sports_words): return "Sports"
    work_markers = ["career", " job ", "salary", "financial", "workplace", "promotion",
        "ambition", " boss ", "coworker", "professional", "sneaker resale", "business",
        "economy", "bank"]
    if has(text, work_markers): return "Work, Money & Ambition"
    media_markers = ["film", "movie", "tv show", "television", "musical theater", "theater",
        "album", " song ", "novel", "comic book", "director", "actor", "netflix", "gospel",
        "django", "sneaker", "documentary", "framing of", "chorus"]
    if has(text, media_markers): return "Media & Pop Culture Criticism"
    rel_markers = ["boyfriend", "relationship", "breakup", "dating", "partner", "marriage",
        "domestic partnership", "ex-", "divorce", "friendship", "friends"]
    if has(text, rel_markers): return "Relationships & Love"
    family_markers = ["mother", "father", "sister", "brother", "grief", "mourning",
        " died", "funeral", "nostalgia", "childhood memory", "family", "loss of", "memorial",
        "foster", " dog "]
    if has(text, family_markers): return "Family, Grief & Memory"
    writing_markers = ["writing", " voice ", "memoir", "his own words", "a writer",
        "public reading", "blog"]
    if has(text, writing_markers): return "Writing, Voice & Craft"
    philosophy_markers = ["mcluhan", "philosophy", "metaphor", "framework", "epistemology",
        "ethics", "moral ", "meaning of"]
    if has(text, philosophy_markers): return "Philosophy & Frameworks"
    return "Self & Psychology"


def sanitize(title):
    return title.replace("/", "-")


def main():
    with open(DTC_DRAFTS, "r", encoding="utf-8") as f:
        records = json.load(f)
    print(f"Loaded {len(records)} dtc records.")

    title_counts = Counter(r["title"] for r in records)

    decision_lines = []
    print_essays, print_fiction = [], []
    bullets_essays, bullets_fiction = [], []

    for r in records:
        track = r["track"]
        if track == "essay_full":
            dest = classify_essay_full(r)
            category = "Essays"
        elif track == "fiction_full":
            dest = classify_fiction_full(r)
            category = "Fiction"
        elif track == "reduced":
            dest = classify_reduced(r)
            category = "Fiction"
        else:
            raise ValueError(f"Unknown track: {track}")

        base_title = sanitize(r["title"])
        filename = f"{base_title} ({r['key']}).md" if title_counts[r["title"]] > 1 else f"{base_title}.md"

        decision_lines.append({
            "key": r["key"], "source": r["source"], "track": track, "bucket": r.get("bucket", ""),
            "title": r["title"], "filename": filename, "category": category, "dest_subfolder": dest,
        })

        print_entry = {
            "post_id": r["key"],
            "title": r["title"],
            "already_written_this_session": False,
            "category": category,
            "target_subfolder": dest,
            "filename": filename,
            "summary": r["summary"],
            "detailed_description": r["detailed_description"],
            "open_questions": r["open_questions"],
        }
        bullet_entry = {
            "post_id": r["key"], "title": r["title"], "summary": r["summary"],
            "target_subfolder": dest, "category": category,
        }

        if category == "Essays":
            print_essays.append(print_entry)
            bullets_essays.append(bullet_entry)
        else:
            print_fiction.append(print_entry)
            bullets_fiction.append(bullet_entry)

    def write_jsonl(path, lines):
        with open(path, "w", encoding="utf-8") as f:
            for l in lines:
                f.write(json.dumps(l) + "\n")
        print(f"  wrote {len(lines):5d} lines -> {path.name}")

    write_jsonl(OUT_DIR / "dtc_classification_decision.jsonl", decision_lines)
    write_jsonl(OUT_DIR / "dtc_step2_print_essays.jsonl", print_essays)
    write_jsonl(OUT_DIR / "dtc_step2_print_fiction.jsonl", print_fiction)
    write_jsonl(OUT_DIR / "dtc_step2_inventory_bullets_essays.jsonl", bullets_essays)
    write_jsonl(OUT_DIR / "dtc_step2_inventory_bullets_fiction.jsonl", bullets_fiction)

    print("\nDistribution:")
    for cat, lines in [("Essays", print_essays), ("Fiction", print_fiction)]:
        counts = Counter(l["target_subfolder"] for l in lines)
        print(f"  {cat} ({len(lines)}):")
        for k, v in counts.most_common():
            print(f"    {v:5d}  {k}")

    print("\nNo live files or story_idea_inventory.md were touched. Next steps (Code):")
    print("  1. Sanity-check the two print JSONLs' post_ids against existing")
    print("     essay_drafts.json/fiction_worthy_summaries.json/story_idea_inventory.md")
    print("     for collisions before printing (see module docstring).")
    print("  2. Run step2_print_cards.py against dtc_step2_print_essays.jsonl,")
    print("     then again against dtc_step2_print_fiction.jsonl.")
    print("  3. Run step2_update_inventory.py against dtc_step2_inventory_bullets_essays.jsonl,")
    print("     then dtc_step2_inventory_bullets_fiction.jsonl (scope the bullet-dedup check")
    print("     to (category, subfolder) -- see the 2026-08-26 fix for why).")


if __name__ == "__main__":
    main()
