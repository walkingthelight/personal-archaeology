"""Same-source essay merges (Addendum 6) on synthetic cards: Source Files union, survivor choice, connection-note
carrying and retargeting, completeness of author comments, the archive count check, the archive-wide pair finder,
and the apply script end to end on a temporary working folder (idempotent). No API calls; no real archive file is read."""
import importlib.util
import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "py scripts"))

from pa import same_source_merge as ssm  # noqa: E402


def load_script(name):
    spec = importlib.util.spec_from_file_location(name, ROOT / "py scripts" / f"{name}.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


POST = "- LiveJournal post `100` | livejournal | whole | resolved — post_id present in export | source-uid:aaaaaaaa-0000-0000-0000-000000000001"
POST_FULL = ("- LiveJournal post `100` (+ author comments `5`, `6`) | livejournal | whole | parent post bundled with the comment; "
             "post_id present in the export | source-uid:aaaaaaaa-0000-0000-0000-000000000001")
COMMENT = "- LiveJournal comment `6` on post `100` | livejournal | whole | resolved — comment id present | source-uid:bbbbbbbb-0000-0000-0000-000000000002"
NO_UID = "- `old.txt` | unknown | whole | names a source file"


class Union(unittest.TestCase):
    def test_same_source_on_both_keeps_more_complete_once(self):
        lines, events = ssm.union_source_lines([COMMENT, POST_FULL], [POST])
        self.assertEqual(lines, [COMMENT, POST_FULL])
        self.assertEqual([e["event"] for e in events], ["same_source_deduped"])
        self.assertEqual(events[0]["kept"], "survivor")

    def test_more_complete_older_line_wins(self):
        lines, _ = ssm.union_source_lines([POST], [POST_FULL])
        self.assertEqual(lines, [POST_FULL])

    def test_source_only_on_older_is_added_verbatim(self):
        lines, events = ssm.union_source_lines([POST_FULL], [POST, COMMENT])
        self.assertEqual(lines, [POST_FULL, COMMENT])
        self.assertIn("added_from_older", [e["event"] for e in events])

    def test_different_scope_stops(self):
        partial = POST.replace("| whole |", "| partial |")
        with self.assertRaises(ssm.MergeStop):
            ssm.union_source_lines([POST], [partial])

    def test_line_without_uid_is_kept_and_reported(self):
        lines, events = ssm.union_source_lines([POST_FULL], [NO_UID])
        self.assertEqual(lines, [POST_FULL, NO_UID])
        self.assertTrue(any(e["event"] == "line_without_source_uid" for e in events))

    def test_note_information_only_in_the_dropped_line_is_kept(self):
        older = POST.replace("resolved — post_id present in export", "resolved — confirmed by Carlos 2026-09-08")
        lines, events = ssm.union_source_lines([POST_FULL], [older])
        self.assertIn("confirmed by Carlos 2026-09-08", lines[0])
        self.assertTrue(events[0]["note_info_added"])

    def test_section_replacement_keeps_position(self):
        text = "# T\n\n## Source Files\n- a\n\n## Open Questions\n1. q\n"
        out = ssm.replace_source_section(text, ["- b", "- c"])
        self.assertEqual(out, "# T\n\n## Source Files\n- b\n- c\n\n## Open Questions\n1. q\n")


class Survivor(unittest.TestCase):
    def test_later_created_survives(self):
        a = {"path": "a", "created": "2026-08-04"}
        b = {"path": "b", "created": "2026-10-03"}
        self.assertEqual(ssm.choose_survivor(a, b)[0]["path"], "b")
        self.assertEqual(ssm.choose_survivor(b, a)[1]["path"], "a")

    def test_tie_and_missing_date_stop(self):
        with self.assertRaises(ssm.MergeStop):
            ssm.choose_survivor({"path": "a", "created": "2026-10-03"}, {"path": "b", "created": "2026-10-03"})
        with self.assertRaises(ssm.MergeStop):
            ssm.choose_survivor({"path": "a", "created": None}, {"path": "b", "created": "2026-10-03"})


OLDER = ("# Old\n\n## Open Questions\n1. q1\n2. **Connection to Early Card:** low item\n3. q3\n4. q4\n5. q5\n"
         "6. **Connection to Other Essay:** Both say X.\n7. **Connection to New Title:** names the survivor\n")
SURV = "# New Title\n\n## Open Questions\n1. a\n2. b\n3. c\n4. d\n5. e\n"


class Notes(unittest.TestCase):
    def test_carry_renumbers_after_survivor_items(self):
        out, carried, skipped = ssm.carry_notes(OLDER, SURV, "New Title")
        self.assertEqual(carried, ["**Connection to Other Essay:** Both say X."])
        self.assertTrue(out.rstrip().endswith("6. **Connection to Other Essay:** Both say X."))
        self.assertEqual(sorted(x["item"] for x in skipped), [2, 7])

    def test_low_items_carried_only_on_request(self):
        _out, carried, _s = ssm.carry_notes(OLDER, SURV, "New Title", include_below_6=True)
        self.assertEqual(len(carried), 2)

    def test_already_present_note_is_not_duplicated(self):
        surv = SURV + "6. **Connection to Other Essay:** Both say X.\n"
        out, carried, _ = ssm.carry_notes(OLDER, surv, "New Title")
        self.assertEqual((out, carried), (surv, []))

    def test_retarget_changes_only_the_header_title(self):
        note = "**Connection to Old Title:** Both argue that Old Title is the same thing."
        new, changed = ssm.retarget_note(note, "Old Title", "New Title")
        self.assertTrue(changed)
        self.assertEqual(new, "**Connection to New Title:** Both argue that Old Title is the same thing.")
        self.assertEqual(ssm.retarget_note("**Connection to Else:** x", "Old Title", "New Title")[1], False)

    def test_chain_resolves_through_the_mapping(self):
        mapping = {"Old A": "New A", "Old B": "New B"}
        note = "**Connection to Old B:** why"
        for old, new in mapping.items():
            note, _ = ssm.retarget_note(note, old, new)
        self.assertEqual(note, "**Connection to New B:** why")

    def test_multi_title_header(self):
        note = '**Connection to "Old A" and "Other":** why'
        self.assertEqual(ssm.retarget_note(note, "Old A", "New A")[0], '**Connection to "New A" and "Other":** why')


class Threads(unittest.TestCase):
    COMMENTS = {100 >> 8: [{"id": 5, "author": "paladincub21", "posterid": 397963, "date": "d", "body": "mine"},
                           {"id": 6, "author": "paladincub21", "posterid": 397963, "date": "d", "body": "mine too"},
                           {"id": 7, "author": "paladincub21", "posterid": 397963, "date": "d", "body": "never cited " * 30},
                           {"id": 8, "author": "someone", "posterid": 1, "date": "d", "body": "theirs"}]}

    def test_uncited_author_comment_reported(self):
        cited = ssm.cited_comment_ids([COMMENT, POST_FULL])
        self.assertEqual(cited, {"100": {"5", "6"}})
        rep = ssm.thread_report("100", self.COMMENTS, cited["100"])
        self.assertEqual([c["id"] for c in rep["uncited_author_comments"]], [7])
        self.assertEqual(len(rep["uncited_author_comments"][0]["start"]), 200)
        self.assertEqual((rep["non_author_comments"], rep["author_comments_in_thread"]), (1, 3))


class Overlap(unittest.TestCase):
    SOURCES = {"post": "The quick brown fox jumps over the lazy dog every single morning without fail", "comment 9": "A second voice says something else entirely different here today"}

    def test_shared_passage_is_not_disjoint(self):
        o = 'He wrote "the quick brown fox jumps over the lazy dog" once.'
        s = 'She quoted "quick brown fox jumps over the lazy dog every single morning" too.'
        r = ssm.screen_overlap(o, s, self.SOURCES)
        self.assertEqual((r["shared"], r["disjoint"]), (1, False))

    def test_disjoint_passages_flagged(self):
        o = 'He wrote "the quick brown fox jumps over the lazy dog" once.'
        s = 'She quoted "a second voice says something else entirely different here" instead.'
        self.assertTrue(ssm.screen_overlap(o, s, self.SOURCES)["disjoint"])

    def test_nothing_locatable_is_not_called_disjoint(self):
        self.assertFalse(ssm.screen_overlap('He said "something not in the source at all really"', "no quotes", self.SOURCES)["disjoint"])


class CountCheck(unittest.TestCase):
    def test_count(self):
        self.assertTrue(ssm.count_check(11203, 9, 11194, 11194)[0])
        self.assertFalse(ssm.count_check(11203, 9, 11194, 11195)[0])


class ArchiveWide(unittest.TestCase):
    def test_groups_and_exclusions(self):
        aw = load_script("same_source_pairs_archivewide")
        src = "## Source Files\n- `x` | livejournal | whole | n | source-uid:%s\n"
        cards = {"Essays/A/a.md": src % "u1", "Fiction/B/b.md": src % "u1", "Essays/A/c.md": src % "u2", "Essays/A/d.md": src % "u3"}
        groups = aw.collect(cards)
        self.assertEqual(set(groups), {"u1"})
        self.assertEqual(len(aw.pairs_from(groups, set())), 1)
        self.assertEqual(aw.pairs_from(groups, {frozenset(("Essays/A/a.md", "Fiction/B/b.md"))}), [])
        self.assertEqual(aw.category_pair("Fiction/x", "Essays/y"), "Essays / Fiction")


class ApplyOnSyntheticFolder(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        t = Path(self.tmp.name)
        self.cat, self.idx = t / "Catalog", t / "Archive Index"
        (self.cat / "Essays/X").mkdir(parents=True)
        self.log = self.idx / "same_source_merge_2026-10"
        (self.log / "proposed").mkdir(parents=True)
        self.old_p, self.new_p, self.oth_p = "Essays/X/Old.md", "Essays/X/New.md", "Essays/X/Other.md"
        old = "Card UID: u-old\n\n# Old\n\n## Source Files\n" + POST + "\n"
        new = "Card UID: u-new\n\n# New\n\n## Source Files\n" + POST_FULL + "\n\n## Open Questions\n1. a\n"
        oth = "Card UID: u-oth\n\n# Other\n\n## Open Questions\n1. **Connection to Old:** same\n"
        for p, text in ((self.old_p, old), (self.new_p, new), (self.oth_p, oth)):
            (self.cat / p).write_text(text, encoding="utf-8")
        new_after = new.replace("1. a\n", "1. a\n")
        oth_after = oth.replace("Connection to Old:", "Connection to New:")
        proposed = {}
        for n, (p, before, after, role) in enumerate(((self.new_p, new, new_after.replace("Card UID: u-new", "Card UID: u-new"), "survivor"),
                                                      (self.oth_p, oth, oth_after, "retargeted")), start=1):
            (self.log / "proposed" / f"{n:03d}.md").write_text(after, encoding="utf-8")
            proposed[p] = {"file": f"proposed/{n:03d}.md", "before_sha256": ssm.sha256_text(before),
                           "after_sha256": ssm.sha256_text(after), "role": role}
        self.plan = {"stopped": [], "proposed": proposed, "count": {"expected_after": 2},
                     "pairs": [{"status": "ready", "older": {"path": self.old_p, "card_uid": "u-old", "sha256": ssm.sha256_text(old)},
                                "survivor": {"path": self.new_p, "card_uid": "u-new"}}]}
        (self.idx / "plan.json").write_text(json.dumps(self.plan), encoding="utf-8")
        (self.idx / "uid.jsonl").write_text("".join(json.dumps({"uid": u, "path": p}) + "\n" for u, p in
                                                    (("u-old", self.old_p), ("u-new", self.new_p), ("u-oth", self.oth_p))), encoding="utf-8")
        (self.idx / "tags.json").write_text(json.dumps({self.old_p: {"motifs": ["m"], "card_uid": "u-old"}}), encoding="utf-8")
        (self.idx / "emb.jsonl").write_text("".join(json.dumps({"key": p, "embedding": [0.1]}) + "\n" for p in (self.old_p, self.new_p)), encoding="utf-8")
        self.removed = []
        self.registry_calls = []

        def remove(path, rel, park_dir):
            self.removed.append(Path(path).name)
            Path(path).unlink()
            return "send2trash"

        self.ctx = {"catalog": self.cat, "index_dir": self.idx, "card_uid_index": self.idx / "uid.jsonl", "tags": self.idx / "tags.json",
                    "embeddings": self.idx / "emb.jsonl", "plan": self.idx / "plan.json", "log": self.log, "remove": remove,
                    "rebuild_registry": lambda: self.registry_calls.append(1)}
        self.apply = load_script("same_source_merge_apply")

    def tearDown(self):
        self.tmp.cleanup()

    def test_dry_run_changes_nothing(self):
        before = {p: (self.cat / p).read_text() for p in (self.old_p, self.new_p, self.oth_p)}
        r = self.apply.apply_plan(self.ctx, apply=False, out=lambda *_: None)
        self.assertEqual(r["status"], "dry-run")
        self.assertEqual(before, {p: (self.cat / p).read_text() for p in before})
        self.assertEqual(self.removed, [])

    def test_apply_then_second_run_is_a_noop(self):
        quiet = lambda *_: None  # noqa: E731
        r = self.apply.apply_plan(self.ctx, apply=True, out=quiet)
        self.assertEqual(r["status"], "applied")
        self.assertFalse((self.cat / self.old_p).exists())
        self.assertIn("Connection to New:", (self.cat / self.oth_p).read_text())
        self.assertEqual(len((self.idx / "uid.jsonl").read_text().splitlines()), 2)
        tags = json.loads((self.idx / "tags.json").read_text())
        self.assertEqual(list(tags), [self.new_p])
        self.assertEqual((tags[self.new_p]["card_uid"], tags[self.new_p]["carried_from_merge"]), ("u-new", True))
        self.assertEqual(len((self.idx / "emb.jsonl").read_text().splitlines()), 1)
        self.assertTrue(list(self.log.glob("applied_*/cards/**/*.md")))
        snapshot = {f.name: f.read_text() for f in (self.idx).glob("*") if f.is_file()}
        r2 = self.apply.apply_plan(self.ctx, apply=True, out=quiet)
        self.assertEqual(r2["status"], "noop")
        self.assertEqual(snapshot, {f.name: f.read_text() for f in (self.idx).glob("*") if f.is_file()})
        self.assertEqual(len(self.registry_calls), 1)

    def test_changed_card_refuses(self):
        (self.cat / self.oth_p).write_text("edited by hand", encoding="utf-8")
        r = self.apply.apply_plan(self.ctx, apply=True, out=lambda *_: None)
        self.assertEqual(r["status"], "refused")
        self.assertTrue((self.cat / self.old_p).exists())

    def test_stopped_pair_refuses(self):
        self.plan["pairs"][0]["status"] = "stopped"
        (self.idx / "plan.json").write_text(json.dumps(self.plan), encoding="utf-8")
        self.assertEqual(self.apply.apply_plan(self.ctx, apply=True, out=lambda *_: None)["status"], "refused")


class ReciprocityAndFallbacks(unittest.TestCase):
    def test_low_item_note_carried_only_when_target_links_back(self):
        older = "# Old\n\n## Open Questions\n1. q\n2. **Connection to Linked Card:** a\n3. **Connection to Unlinked Card:** b\n"
        surv = "# New\n\n## Open Questions\n1. a\n"
        linked_text = "# Linked Card\n\n## Open Questions\n1. **Connection to Old:** back\n"
        unlinked_text = "# Unlinked Card\n\n## Open Questions\n1. nothing\n"
        texts = {"Linked Card": linked_text, "Unlinked Card": unlinked_text}

        def ok(note):
            return any(ssm.has_inbound_link(texts[t], "Old") for t in ssm.titles_in_header(ssm.note_header_title(note), texts))
        out, carried, skipped = ssm.carry_notes(older, surv, "New", low_item_ok=ok)
        self.assertEqual(carried, ["**Connection to Linked Card:** a"])
        self.assertEqual([x["item"] for x in skipped], [3])
        self.assertIn("2. **Connection to Linked Card:** a", out)

    def test_titles_in_header_prefers_the_longest(self):
        self.assertEqual(ssm.titles_in_header("A Longer Title and Other", ["A Longer Title", "Longer", "Other"]), ["A Longer Title", "Other"])

    def test_remove_card_parks_when_trash_is_unavailable(self):
        apply = load_script("same_source_merge_apply")
        with tempfile.TemporaryDirectory() as d:
            card = Path(d) / "Catalog" / "Essays" / "X" / "Old.md"
            card.parent.mkdir(parents=True)
            card.write_text("x", encoding="utf-8")
            import unittest.mock as mock
            with mock.patch.dict(sys.modules, {"send2trash": None}), mock.patch.object(apply.subprocess, "run", side_effect=OSError("no osascript")):
                method = apply.remove_card(card, "Essays/X/Old.md", Path(d) / "parked")
            self.assertEqual(method, "parked")
            self.assertFalse(card.exists())
            self.assertTrue((Path(d) / "parked" / "Essays/X/Old.md").exists())


class LiveOnly(unittest.TestCase):
    def test_dead_uids_are_ignored(self):
        from pa import motif_vocab as mv
        idx = {"a.md": {"card_uid": "u1", "motifs": []}, "b.md": {"card_uid": "u2", "motifs": []}}
        self.assertEqual(list(mv.live_only(idx, {"u1"})), ["a.md"])


if __name__ == "__main__":
    unittest.main()


class CoveringGate(unittest.TestCase):
    """Addendum 12, Part A: the apply is clear only when the plan has no blocking flag."""
    def setUp(self):
        import importlib.util
        spec = importlib.util.spec_from_file_location("ssm_apply", Path(__file__).resolve().parents[1] / "py scripts" / "same_source_merge_apply.py")
        self.m = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.m)

    def plan(self, flags=(), status="ready", dup=(), check="11194 - 1 = 11193; expected 11193; found 11193"):
        return {"pairs": [{"status": status, "flags": list(flags)}], "duplicate_targets": list(dup), "count": {"check": check}}

    def test_informational_flags_do_not_block(self):
        flags = ["Step 4: Idea Date set to the earliest source date in the union: 2008-06-26 -> 2008-06-25",
                 "Step 5/D1: 1 connection note(s) at the older card's items 1-5 not carried (their target holds no inbound link to the older card); kept in the merge log",
                 "Step 3: 2 author comment(s) on post 910106 cited by neither card"]
        self.assertEqual(self.m.blocking_flags(self.plan(flags)), [])

    def test_each_blocking_flag_stops_the_apply(self):
        for flags, kw in ((["Overlap screen: the two Detailed Descriptions quote DISJOINT passages"], {}),
                          (["Step 5: chain: the older card's note names another older card (X)"], {}),
                          (["Step 2: scope question: whole vs partial"], {}),
                          (["Step 5: another card already holds a note to the survivor; see duplicate_targets (not applied)"], {}),
                          ([], {"status": "stopped"}), ([], {"dup": [{"card": "c"}]}), ([], {"check": "MISMATCH: 11194 - 1"})):
            self.assertTrue(self.m.blocking_flags(self.plan(flags, **kw)), (flags, kw))
