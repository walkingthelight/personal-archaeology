"""Motif vocabulary v3 (Addendum 4 decisions D1-D7): assemble the eight Desktop drafts, apply
renames/merges/candidates, map existing tag lists to the new terms, and render the prompt block.

Pure functions only (no file writes, no API); the scripts `motif_vocab_v3_build.py`,
`motif_migration_plan.py` and `motif_migration_apply.py` do the I/O. The two merge-survivor
definitions are literal text from the addendum and must not be paraphrased.

Status: active

Project: Personal Archaeology shared layer (pa/)
Needs: stdlib only
"""
import collections
import glob
import hashlib
import json
from pathlib import Path

EXPECTED_ACTIVE = 186

# old term -> new term. Renames (D1), the crowd/pantheon merge (D2), the two merges (D5, D6).
MAPPING = {
    "generational-preservation-loss": "preserving-loss",
    "gray-area-diagnosis": "late-life-diagnosis",
    "crowd-of-selves": "pantheon-of-selves",
    "adhd-grief": "missed-diagnosis-right-thing-wrong-time",
    "painting-from-the-ex": "men-who-leave-us-become-myth",
}
RENAMES = {"generational-preservation-loss", "gray-area-diagnosis"}
# Terms whose draft entry disappears from the vocabulary as a merge (D2, D5, D6).
MERGED_AWAY = {"crowd-of-selves", "adhd-grief", "painting-from-the-ex"}

CANDIDATES = [  # D7: single-card motifs, leave the vocabulary and become candidates
    "ai-synthetic-voice-detection", "coming-out-as-living-truthfully", "cover-charge",
    "hijacking-the-familiar", "livejournal-saved-per-se-archival-of-self",
    "mirror-neurons-and-humiliation", "queer-identity-without-sexual-expression",
    "reinterpreting-canon-through-direction", "we-rotate-leading-roles",
    "zeitgeist-as-incoherence-marker",
]
PROMOTION_THRESHOLD = 3  # live cards carrying a candidate before it is reported promotable

# Literal definitions for the merge survivors (Addendum 4 section 5). Do not edit.
# (The missed-diagnosis text was replaced by OVERRIDES below, Addendum 5.)
SURVIVOR_DEFINITIONS = {
    "men-who-leave-us-become-myth": (
        "A man who has left or died (an ex, a lost friend) is reconstructed in memory as a figure or "
        "myth (idealized, haunting, split into competing versions, or held in a leftover object) and "
        "the writer examines that reconstruction."),
}

# Definition overrides applied at assembly (Addendum 5 section 2, Carlos 2026-10-09). The Desktop chunk
# files are not edited. Literal text; each entry's `notes` records the override.
OVERRIDES = {
    "adhd-water-level-canal": {
        "definition": (
            "The writer describes what medicated ADHD feels like in practice: medication removing friction "
            "rather than adding capability (a canal's water level raised so the boats float), the unfamiliar "
            "calm, and the multi-step tasks and small lapses it leaves untouched."),
        "confidence": "medium",
        "note": ("Definition rewritten 2026-10-09 from the origin card `ADHD Water Level: The Canal Metaphor`; "
                 "the centroid exemplars did not include it."),
    },
    "missed-diagnosis-right-thing-wrong-time": {
        "definition": (
            "The writer reckons with a diagnosis or treatment that arrived late (the right thing at the wrong "
            "time), grieving the person they could have been, mourning the years lived without it, and "
            "re-reading their past (including pain avoided at the time) in its light. Narrower than "
            "late-life-diagnosis: use it only when lateness and loss are the point. The pipeline adds "
            "late-life-diagnosis automatically."),
        "note": ("Definition overridden 2026-10-09 (Addendum 5): the 'A specific form of' prefix is replaced by a "
                 "sentence saying the motif is narrower than its parent."),
    },
    "pantheon-of-selves": {
        "definition": (
            "The writer's selves (past, parallel, or archetypal) appear as a named cast, crowd, or council "
            "(Paladin, Professor, Airbender, Dog, Boy, Mother) that witnesses, advises, haunts, or is cared for "
            "by the present self, including the cast's growth into a fictional cosmology. Narrower than "
            "identity-instability: use it when the cast itself is present. The pipeline adds "
            "identity-instability automatically."),
        "note": ("Definition overridden 2026-10-09 (Addendum 5): the 'A specific form of' prefix is replaced by a "
                 "sentence saying the motif is narrower than its parent."),
    },
}

# Seven more overrides (Addendum 7 section 2, approved by Carlos 2026-10-12, decision G1). Literal text; the
# origin card is named in each entry's notes. Confidence stays as drafted.
def _origin(title, extra=""):
    return f"Definition overridden 2026-10-12 from the origin card `{title}` (Addendum 7).{extra}"


OVERRIDES.update({
    "little-charges": {
        "definition": (
            "The writer banks small, ordinary moments of connection, belonging, or being needed (an imagined shared "
            "identity, a dog's trust, a friend's reply, a therapist's touch) as stored charge against loneliness, and "
            "notices that they are doing it."),
        "note": _origin("Little Charges (On Needing to Feel Less Alone)")},
    "powerleveling": {
        "definition": (
            "The writer treats standing or identity as a level reached through accumulated time, effort, and devotion, "
            "set against status that is bought, skipped, or faked (the game 'power-leveling' analogy), and notices "
            "roles accruing gradually into who they are."),
        "note": _origin("Powerleveling (On Earned vs. Purchased Status)")},
    "no-boom-noting-vs-wanting": {
        "definition": (
            "The writer separates noticing, listing, or stating a preference from actually wanting: real desire (or "
            "feeling) arrives as a separate, involuntary response that a checklist of features or a stated type cannot "
            "predict (hot men are whole books, not tables of contents)."),
        "note": _origin("No Boom (On the Difference Between Noting and Wanting)")},
    "no-could-no-try": {
        "definition": (
            "The writer insists a desire or identity is fixed wiring, not something chosen, tried, or gradually "
            "permitted: there is no 'could' and no 'try', often traced to a single involuntary moment of recognition."),
        "note": _origin("No Could, No Try (On the Origins of Chasing)",
                        " Note for reviewers: the eight carrying cards are heterogeneous; the definition follows the origin card.")},
    "that-which-you-manifest-lies-in-front-of-you": {
        "definition": (
            "The writer treats choice under uncertainty as anticipating and committing to the next step rather than "
            "reacting after the fact, and what is imagined, predicted, or spoken ahead of time shows up later as what "
            "is met (a prediction vindicated, a plan realized, an idea spoken into being)."),
        "note": _origin("That Which You Manifest Lies in Front of You")},
    "thermostat-theory": {
        "definition": (
            "The writer treats happiness, mood, or emotion as returning to a baseline or set point (hedonic adaptation, "
            "a thermostat) and examines what can and cannot move it: whether effort, achievement, or regulation changes "
            "the setting or only the intensity."),
        "note": _origin("Thermostat Theory (The Set Point for Happiness)")},
    "four-33-as-active-engagement": {
        "definition": (
            "The writer treats silence, stillness, or the removal of the expected foreground as revealing what was always "
            "there, and attention as an active practice rather than passive reception."),
        "note": _origin("4'33\" as Active Engagement")},
})

# Addendum 9 (Carlos 2026-10-12, decisions I1-I4): 21 replacement definitions and 16 enrichments, literal text from the addendum.
# Each entry's note records 'overridden 2026-10-12 (Addendum 9) from the eponymous card' and the old definition's first 60 characters (added at assembly).
OVERRIDES_ADDENDUM_9 = {
    # --- replacement (I1)
    'unearned-rejection': 'The writer feels rejected, overlooked, or held at a distance in a way they believe they did nothing to earn, or rejects first to pre-empt a rejection that was not coming, and works through what it says about their worth.',
    'fear-not-finished': 'The writer fears being permanently unfinished or unresolved (projects never completed, hurts never closed, a self never put together) and wants an ending, or notes that an old fear persists long after its occasion has passed.',
    'forgive-and-forget-conjunction': "The writer questions whether forgiving and forgetting belong together (the 'and' may be a category error) and argues that forgiveness depends on the offender's acknowledgment and repentance, not on the injured party granting it unasked.",
    'relational-definitions': "The writer works out what a relationship is or must include (in love versus friend, claimed, missed, partnered), usually because the other person's definition differs from theirs, or argues that identity itself is formed through relationships.",
    'missed-diagnosis-right-thing-wrong-time': 'The writer reckons with a diagnosis or treatment that arrived late (the right thing at the wrong time), grieving the person they could have been, mourning the years lived without it, and re-reading their past (including pain avoided at the time) in its light, or weighs whether an earlier diagnosis would have helped or cost something. Narrower than late-life-diagnosis: use it only when lateness and loss are the point. The pipeline adds late-life-diagnosis automatically.',
    'sexuality-irrelevant-to-attraction': "The writer insists that attraction is a plain, involuntary response that does not depend on identity or category (their own, or that of straight-identified men who are curious or active with men), not open-mindedness, compromise, or a stand-in for something else, and corrects others' explanations.",
    'love-is-watching-someone-die': "Love is understood as staying present through someone's decline and death (a dog, a person, a memory or ambition fading), and the writer weighs what they could and could not give.",
    'strange-loop-theater-moment': "A theater moment (a show that begins imperceptibly, a casting choice that rewires a duet, a musical's recursion of self-examination) pulls the writer into or outside the performance, often making them watch themselves watching.",
    'shame-vs-guilt': 'The writer separates guilt (I did something bad, a correctable act) from shame (I am bad, a condemned identity), or examines shame, hiding, and exposure; concealment and confession are the typical moves.',
    'wiki-autobiography': 'The writer builds, or imagines reading, an encyclopedic or archived account of their own life (a wiki, an archive, a Wikipedia page, structured year-in-review exercises) and reflects on what selection and framing do to the self it shows.',
    'dim-lantern-to-flashlight': 'The writer uses light (a lantern, a flashlight, a lit room) as the image for how self-knowledge grows, or for how bright and intense they are and what dimming themselves for others costs.',
    'glasses-in-dreams': 'The writer observes how the dream self differs from the waking self (seeing perfectly without glasses, an ideal body or ease) or records dreams in which glasses and sight figure, alongside dream narratives that end before the third act.',
    'proxy-argument': 'The writer realizes an argument with another person is really one with themselves (the other is a stand-in for their own critic or conflict, which remains when that person is gone), or argues a position as a stand-in (defending a policy they did not write, taking the opposite side to test an idea).',
    'language-before-memories': "The writer considers what exists before or beneath language (preverbal trauma, a toddler's song, a first language such as Spanish that holds feelings English cannot reach) and how healing relates to giving experience words.",
    'polyamory-allows-change': 'The writer reasons about polyamory as a need or capacity (a village to love them, abundance) and as room to change over a life without betraying existing relationships.',
    'fat-is-hot-thin-is-not': 'The writer asserts that the scale of desire runs backwards (fat is what is hot, thin is not, rather than tolerance of size) and examines how media and culture render fat men sexually invisible or only comic.',
    'status-games': 'The writer examines how rank, ambition, or competition for standing plays out in a community or institution (casting, scenes, politics), including the pretense of not wanting it, or reads every small interaction as a negotiation of relative status.',
    'repetition-makes-reality': 'A repeated phrase, ritual, habit, or image becomes meaningful or real through repetition (a sign-off, a birthday call, a purification rite, romantic images that never include your body), and the writer notices what repetition does.',
    'gay-men-in-their-sixties': 'The writer considers what aging means for gay men (not dying alone, the dread of being old in a youth-centered scene, the isolation of the AIDS-era generation now in their sixties) through shows, bars, and older men.',
    'sociopathy-without-lack-of-feeling': 'The writer challenges the idea that sociopathy or coldness means feeling nothing (research, or their own darker or colder-seeming traits) and argues it is differently wired or selective feeling, not absence.',
    'scripted-vs-improvised-living': 'The writer weighs living by script, plan, or process (a script only they wrote, in which other people are passengers) against improvising, impulse, or free fall, sometimes using story structure (acts, plot) to understand where they are.',
    # --- enrichment (I4)
    'climate-not-weather': "The writer distinguishes a lasting background condition (a place's character, a long depression, becoming part of the furniture) from passing events, treating it as climate rather than weather, including judging a relationship by its pattern over time rather than by single incidents.",
    'emergence-no-one-decided': 'The writer reasons about emergence: consciousness, meaning, or historical change arises from accumulations of small parts or half-measures that no one decided, and cannot be traced back to any single piece (including structures that harm without an oppressor who planned them).',
    'forget-to-relish': 'The writer notices they have stopped savoring ordinary moments (no photographs, a life in a work rut) and sets out to relish them again, or notices they defer relishing achievements, moving on at once out of anxiety, or marvels at small happiness arriving unforced.',
    'life-is-not-a-musical': 'The writer uses the musical (people bursting into song, feelings that deserve accompaniment) as the frame for how they express emotion, and for the ways real life does not accompany them (a wish for the rehearsals life never offers).',
    'nostalgic-before-it-ended': 'The writer examines nostalgia (feeling a time as already lost while it is still happening, resisting the pull of it, or revisiting it through old media) and the grief it carries.',
    'permission-to-be': 'The writer allows themselves, or finds a space that allows them, to feel, express, or be a certain way (moody, loud, guarded, imperfect) without needing to justify it, including seeking a diagnosis as a search for permission.',
    'photography-is-not-always-proof': 'The writer reflects on what photographs do and fail to do: capturing more than intended, preserving moments before they end, outliving relationships, but not always proving or keeping what mattered (including photographs as legal evidence of an event).',
    'playing-every-role': 'The writer reflects on the roles they play or are cast in for other people (confidant, big brother, safe space, arbiter), and on the script a family or culture handed them at birth (eldest son, provider, translator), and how those roles give structure while replacing or blocking the one they want.',
    'pre-planning-as-trauma-response': 'The writer plans, decides, or lists tasks ahead of time to manage anxiety and uncertainty (imagining every bad outcome in advance to pre-grieve it), and examines what happens when that effort fails or is displaced into something smaller.',
    'safe-love-vs-unsafe-love': 'The writer distinguishes love that feels safe (steady, reliable, unconditional) from love that feels unsafe (conditional, shaming, open-ended, or toxic), notes that calm love can read as absence to a nervous system calibrated to intensity, and weighs which they can accept or tolerate.',
    'structuring-absence': 'The shape of an absence (a person, job, or routine that is gone) organizes how the writer lives, measures time, or behaves around it, and the absence may be generative, a form that gives life shape.',
    'the-call-center-performance': 'The writer reflects on the performance and texture of call-center and customer-service work (repetitive questions, vanishing time, tone over resolution, performing feelings they do not have) and what it does to them.',
    'tickets-to-each-others-shows': "Friends and partners show love by turning up for each other's shows, or by being the right person to sit beside at someone else's, and the writer values that mutual audience, treating mutual witness (buying tickets to a show you did not write) as what committed relationships require.",
    'twinning-and-attraction': 'The writer notices attraction or friction that comes from resemblance (a shared name or voice, a conversational mirror, a likeness to someone from the past, or the pull toward a mirror-self who already understands you).',
    'watching-yourself-die': 'The writer imagines their own death or disappearance in detail (dying alone, being cremated before anyone knows, slowly letting go) and observes it from the inside, sometimes as a detached watching self that protects them until the feeling arrives.',
    'queerness-as-permission-to-question': 'The writer treats being queer as permission to question inherited norms (an epistemological unlock: if one given truth can be questioned, everything can) such as gender, rituals like bachelor parties, and what counts as rebellion, and to rebuild them on their own terms.',
}

# Candidate record (Addendum 7 section 3, G4): added to the candidate's entry in motif_candidates.json; not promoted.
CANDIDATE_EXTRAS = {
    "hijacking-the-familiar": {
        "origin_card": "Hijacking the Familiar (On Allusion, Homage, Parody, and Satire)",
        "origin_card_path": "Essays/Media & Pop Culture Criticism/Hijacking the Familiar (On Allusion, Homage, Parody, and Satire).md",
        "proposed_definition_if_promoted": (
            "The writer uses a recognizable form to say something the original could not (satire through parody), "
            "against empty parody that only mimics the surface."),
    },
}
# Addendum 9 section 5 (I5): origin cards and origin-based wording for three candidates; not promoted.
CANDIDATE_EXTRAS.update({
    "cover-charge": {
        "origin_cards": [
            {"path": "Essays/Queer Identity & Bear Culture/Cover Charge.md", "card_uid": "5a3df5db-4036-464f-9cc0-d076d2b76bf2"},
            {"path": "Essays/Self & Psychology/The Cover Charge.md", "card_uid": "81704936-dd87-42ee-b045-715f2da0d90b"},
        ],
        "proposed_definition_if_promoted": (
            "The writer names an implicit price paid to be in a relationship or space (always interesting, always checking "
            "in, performing for belonging) and asks whether it is worth paying, or insists that acceptance is the baseline "
            "cost of engagement."),
    },
    "coming-out-as-living-truthfully": {
        "origin_card": "Coming Out as Living Truthfully",
        "origin_card_path": "Essays/Queer Identity & Bear Culture/Coming Out as Living Truthfully.md",
        "origin_card_uid": "3231016e-049e-4680-a6ab-75751e9a7b8f",
        "proposed_definition_if_promoted": (
            "The writer extends coming out beyond orientation into living truthfully in every domain of identity, treating "
            "the closet as hiding from oneself as well as from others."),
    },
    "we-rotate-leading-roles": {
        "origin_card": "We Rotate Leading Roles (On Shared Story Ownership)",
        "origin_card_path": "Essays/Philosophy & Frameworks/We Rotate Leading Roles (On Shared Story Ownership).md",
        "origin_card_uid": "ce061f5a-4974-430f-ac5d-be8dde7b2ef6",
        "proposed_definition_if_promoted": (
            "The writer argues that personal stories are never wholly private (in a small enough community everyone rotates "
            "through leading and supporting roles in everyone else's story) and weighs the privacy, discretion, and care that "
            "requires."),
    },
})

# Addendum 9 section 5 (I2): a new candidate with no tagged cards. `process-creation` keeps its own definition.
NEW_CANDIDATES = [{
    "term": "remakes-vs-revivals",
    "card_uid": None, "card_path": None, "definition": None,
    "notes": ("New candidate (Addendum 9, I2). Tagged carrying cards: 0 (the origin card carries `process-creation`, if "
              "anything). `process-creation` stays as defined (the writer's own creative process); the two senses are "
              "recorded separately on purpose."),
    "status": "candidate",
    "origin_card": "Process Creation (Why We Fear Remakes But Not Revivals)",
    "origin_card_path": "Essays/Media & Pop Culture Criticism/Process Creation (Why We Fear Remakes But Not Revivals).md",
    "origin_card_uid": "cc13443c-64db-4800-9b31-ced613bee581",
    "proposed_definition_if_promoted": (
        "The writer examines the retelling of known stories (remakes, revivals, adaptations) and what makes a retelling "
        "justified, why audiences resent some and accept others."),
}]
SURVIVORS = ["pantheon-of-selves", "missed-diagnosis-right-thing-wrong-time", "men-who-leave-us-become-myth"]

OPAQUE_NAMES = ["no-could-no-try", "that-which-you-manifest-lies-in-front-of-you", "no-boom-noting-vs-wanting"]
INFERRED_MEANINGS = ["little-charges", "powerleveling"]


class VocabError(Exception):
    """A check failed; the build stops and reports instead of choosing."""


def load_drafts(paths):
    """-> list of (file name, header dict without motifs, entries). Invalid JSON raises."""
    out = []
    for p in sorted(paths):
        try:
            d = json.loads(Path(p).read_text(encoding="utf-8"))
        except json.JSONDecodeError as e:
            raise VocabError(f"invalid JSON in {p}: {e}") from e
        out.append((Path(p).name, {k: v for k, v in d.items() if k != "motifs"}, d["motifs"]))
    return out


def validate_drafts(files, skeleton_terms):
    """Section 4 checks. -> (entries, problems). Does not raise on mismatches; the caller reports."""
    problems = []
    entries = []
    seen = {}
    for fname, _hdr, ents in files:
        for e in ents:
            if e["term"] in seen:
                problems.append(f"duplicate term {e['term']!r} in {fname} and {seen[e['term']]}")
            seen[e["term"]] = fname
            entries.append(dict(e, _file=fname))
    draft_terms = {e["term"] for e in entries}
    # the skeleton still carries the pre-rename names
    expected = {MAPPING[t] if t in RENAMES else t for t in skeleton_terms}
    for t in sorted(draft_terms - expected):
        problems.append(f"term in drafts but not in skeleton (after renames): {t}")
    for t in sorted(expected - draft_terms):
        problems.append(f"term in skeleton (after renames) but not in drafts: {t}")
    if len(skeleton_terms) != 199:
        problems.append(f"skeleton has {len(skeleton_terms)} terms, expected 199")
    for e in entries:
        if not e.get("definition") and e["term"] != "crowd-of-selves":
            problems.append(f"empty definition: {e['term']}")
    stub = [e for e in entries if e["term"] == "crowd-of-selves"]
    if not stub or stub[0].get("definition") is not None or stub[0].get("merged_into") != "pantheon-of-selves":
        problems.append("crowd-of-selves stub missing, or not (definition null, merged_into pantheon-of-selves)")
    return entries, problems


def card_motif_sets(index):
    """{path: set(motifs)} from a tags_index-shaped dict."""
    return {path: set(v.get("motifs", [])) for path, v in index.items()}


def count_terms(index):
    c = collections.Counter()
    for v in index.values():
        c.update(set(v.get("motifs", [])))
    return c


def assemble(entries, index):
    """Apply D1-D7 to validated entries. -> dict(vocabulary, candidates, survivors, anomalies).
    Raises VocabError when the active count is not EXPECTED_ACTIVE."""
    by_term = {e["term"]: e for e in entries}
    live = count_terms(index)
    cards_with = lambda *terms: {p for p, v in index.items() if set(terms) & set(v.get("motifs", []))}  # noqa: E731
    anomalies = []

    # candidate verification (D7): exactly one live card each, else leave it in the vocabulary
    candidates, held = [], []
    for t in CANDIDATES:
        paths = sorted(cards_with(t))
        if len(paths) != 1:
            held.append(t)
            anomalies.append(f"candidate {t} has {len(paths)} live cards, not 1; left in the vocabulary pending Desktop")
            continue
        e = by_term[t]
        candidates.append({"term": t, "card_uid": index[paths[0]]["card_uid"], "card_path": paths[0],
                           "definition": e["definition"], "notes": e.get("notes"), "status": "candidate",
                           **CANDIDATE_EXTRAS.get(t, {})})
    for nc in NEW_CANDIDATES:
        if cards_with(nc["term"]):
            anomalies.append(f"new candidate {nc['term']} has tagged cards now; expected 0")
        candidates.append(dict(nc))
    cand_terms = {c["term"] for c in candidates}

    survivor_counts = {}
    for s in SURVIVORS:
        olds = [o for o, n in MAPPING.items() if n == s]
        union = cards_with(s, *olds)
        survivor_counts[s] = {"old_counts": {t: live[t] for t in [s, *olds]}, "union": len(union),
                              "overlap": sum(live[t] for t in [s, *olds]) - len(union)}

    vocab = []
    for e in entries:
        t = e["term"]
        if t in MERGED_AWAY or t in cand_terms:
            continue
        definition = SURVIVOR_DEFINITIONS.get(t, e["definition"])
        notes = e.get("notes")
        confidence = e["confidence"]
        if t in OVERRIDES:
            definition = OVERRIDES[t]["definition"]
            confidence = OVERRIDES[t].get("confidence", confidence)
            notes = f"{notes} [{OVERRIDES[t]['note']}]" if notes else OVERRIDES[t]["note"]
        if t in OVERRIDES_ADDENDUM_9:
            was = definition
            definition = OVERRIDES_ADDENDUM_9[t]
            a9 = ("overridden 2026-10-12 (Addendum 9) from the eponymous card; old definition began: "
                  f"\"{was[:60]}\"")
            notes = f"{notes} [{a9}]" if notes else a9
        previous = [e["previous_name"]] if e.get("previous_name") else []
        merged_from = [o for o, n in MAPPING.items() if n == t and o in MERGED_AWAY]
        # live cards still carry the old name until the migration is applied
        own = live[previous[0]] if previous and previous[0] in RENAMES else live[t]
        count = survivor_counts[t]["union"] if t in survivor_counts else own
        if t not in survivor_counts and e.get("count") not in (None, own):
            anomalies.append(f"{t}: draft count {e['count']} != live {own}")
        parent = e.get("parent")
        if t in SURVIVOR_DEFINITIONS and t == "missed-diagnosis-right-thing-wrong-time":
            parent = "late-life-diagnosis"
        vocab.append({"term": t, "definition": definition, "parent": parent,
                      "co_tag_parent": bool(parent), "previous_names": previous, "merged_from": merged_from,
                      "count": count, "confidence": confidence, "notes": notes,
                      "status": "active"})
    vocab.sort(key=lambda v: v["term"])
    if len(vocab) != EXPECTED_ACTIVE:
        raise VocabError(f"{len(vocab)} active motifs, expected {EXPECTED_ACTIVE}")
    terms = {v["term"] for v in vocab}
    for v in vocab:
        if v["definition"].startswith("A specific form of"):
            raise VocabError(f"{v['term']}: definition still begins 'A specific form of'")
        if v["parent"] and v["parent"] not in terms:
            raise VocabError(f"{v['term']}: parent {v['parent']} is not an active term")
        if v["parent"] and not v["co_tag_parent"]:
            raise VocabError(f"{v['term']}: parent set but co_tag_parent false")
    return {"vocabulary": vocab, "candidates": candidates, "survivors": survivor_counts,
            "held_candidates": held, "anomalies": anomalies}


def parent_map(vocab):
    return {v["term"]: v["parent"] for v in vocab if v.get("parent")}


def migrate_motifs(motifs, parents):
    """Old tag list -> new tag list. Renames/merges applied in place, duplicates dropped, parents
    appended after the child when missing. Idempotent. -> (new list, info)."""
    new = []
    for m in motifs:
        m2 = MAPPING.get(m, m)
        if m2 not in new:
            new.append(m2)
    gained = []
    for m in list(new):
        p = parents.get(m)
        if p and p not in new:
            new.append(p)
            gained.append(p)
    return new, {"gained_parents": gained, "changed": new != list(motifs)}


def migration_report(index, vocab, candidates):
    """Dry-run numbers for Task D. -> dict (JSON-serialisable)."""
    parents = parent_map(vocab)
    active = {v["term"] for v in vocab}
    cand_terms = {c["term"] for c in candidates}
    live = count_terms(index)
    mapping_rows = []
    for old, new in MAPPING.items():
        has_old = {p for p, v in index.items() if old in v["motifs"]}
        both = {p for p in has_old if new in index[p]["motifs"]}
        mapping_rows.append({"old": old, "new": new, "kind": "rename" if old in RENAMES else "merge",
                             "cards_affected": len(has_old), "already_carry_destination": len(both),
                             "uids_affected": sorted(index[p]["card_uid"] for p in has_old),
                             "uids_already_carrying_destination": sorted(index[p]["card_uid"] for p in both)})
    # cards whose mapped tag list would hold a destination twice (deduped by the migration)
    multi_source = []
    for p, v in index.items():
        mapped = [MAPPING.get(m, m) for m in v["motifs"]]
        if len(set(mapped)) < len(mapped):
            multi_source.append({"card_uid": v["card_uid"], "path": p, "tags": v["motifs"]})
    gains = collections.defaultdict(list)
    changed = 0
    for p, v in index.items():
        new, info = migrate_motifs(v["motifs"], parents)
        changed += info["changed"]
        for g in info["gained_parents"]:
            gains[g].append(v["card_uid"])
        again, info2 = migrate_motifs(new, parents)
        if again != new or info2["changed"]:
            raise VocabError(f"migration not idempotent on {p}")
    cand_rows = [{"term": c["term"], "card_uid": c["card_uid"], "card_path": c["card_path"],
                  "current_tags": index[c["card_path"]]["motifs"]} for c in candidates if c.get("card_path")]
    known = active | set(MAPPING) | cand_terms
    orphans = {t: n for t, n in sorted(live.items()) if t not in known}
    new_counts = collections.Counter()
    for v in index.values():
        new_counts.update(set(migrate_motifs(v["motifs"], parents)[0]))
    return {"mapping": mapping_rows, "multi_source_cards": multi_source,
            "parent_gains": {k: {"cards_gaining": len(u), "uids": sorted(u)} for k, u in gains.items()},
            "cards_changed": changed, "total_cards": len(index),
            "candidates": cand_rows, "orphans": orphans,
            "post_migration_counts_match_vocabulary": {
                v["term"]: [new_counts[v["term"]], v["count"] + len(gains.get(v["term"], []))]
                for v in vocab if new_counts[v["term"]] != v["count"] + len(gains.get(v["term"], []))}}


def render_block(vocab):
    """Alphabetical `term: definition` lines. Sub-case wording lives inside the definition itself
    (Addendum 5); parent co-tagging is done in code, not by the model. No counts, confidence, notes
    or exemplars."""
    lines = []
    for v in sorted(vocab, key=lambda v: v["term"]):
        if v.get("status", "active") != "active":
            continue
        lines.append(f"{v['term']}: {v['definition']}")
    return "\n".join(lines) + "\n"


def estimate_tokens(text):
    """No tokenizer offline (and no API call allowed): chars/4 is the usual English estimate for
    Claude tokenizers; chars/3 bounds it for hyphen-heavy terms. -> (low, mid, high)."""
    n = len(text)
    return round(n / 4), round(n / 3.5), round(n / 3)


def sha256_file(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def low_confidence_review(vocab):
    by = {v["term"]: v for v in vocab}
    return {"low": [v["term"] for v in vocab if v["confidence"] == "low"],
            "inferred": [t for t in INFERRED_MEANINGS if t in by],
            "opaque": [t for t in OPAQUE_NAMES if t in by],
            "missing": [t for t in INFERRED_MEANINGS + OPAQUE_NAMES if t not in by]}


def distinct_sources(cards):
    """Support for the 3-entry promotion rule (Addendum 5 section 4). `cards` is a list of
    (card_uid, [source-uids]). Cards sharing a source-uid count once; a card with several
    source-uids contributes each; a card with none counts as its own source (flagged).
    -> (number of distinct sources, number of cards with an unresolved source)."""
    sources, unresolved = set(), 0
    for card_uid, uids in cards:
        if uids:
            sources.update(uids)
        else:
            sources.add(f"unresolved:{card_uid}")
            unresolved += 1
    return len(sources), unresolved


def live_only(index, live_uids):
    """Entries of a tags-index dict whose `card_uid` is still a live card. Reports that read the index must
    ignore UIDs that are no longer live (after the same-source merges, Addendum 6 section 9.6)."""
    return {p: v for p, v in index.items() if v.get("card_uid") in live_uids}
