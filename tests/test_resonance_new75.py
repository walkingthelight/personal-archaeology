"""resonance_new75 (Shape B with the quote-required v3 prompt, prepared not run): the parser, the mechanical quote
verification and the reject audit on synthetic model outputs, and the fetch flow on a fake client. No API calls."""
import json
import sys
import tempfile
import unittest
import dataclasses
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))

import fakes  # noqa: E402
import pa.passes.resonance_new75 as r75  # noqa: E402
from pa import cardtext  # noqa: E402
from pa.passes import resonance_quotes as rq  # noqa: E402

INFO = {"members": ["Essays/A/a.md", "Essays/B/b.md"], "max_tokens": 4096}
A = ("She said no once, with no reasons attached, and the whole room simply accepted it. Afterwards nobody mentioned "
     "the refusal again, which felt like the point of the whole afternoon.")
B = ("Her silence only worked because she never rushed in to explain or soften it afterward. The therapist waited, and "
     "the quiet did the work that any justification would have undone.")
QA = "She said no once, with no reasons attached, and the whole room simply accepted it."
QB = "Her silence only worked because she never rushed in to explain or soften it afterward."


def confirm(qa=QA, qb=QB, mech="Both say explaining a refusal undoes it."):
    return f"verdict: confirm\nshared_mechanism: {mech}\nquote_a: {qa}\nquote_b: {qb}\nconfidence: high"


class Parser(unittest.TestCase):
    def test_verified_confirm(self):
        links, problems, rec = r75.parse_pair(confirm(), INFO, card_texts=[A, B])
        self.assertEqual(problems, [])
        self.assertEqual(rec["classification"], "verified")
        self.assertEqual(links[0]["quote_a"], QA)
        self.assertEqual((links[0]["card_a"], links[0]["card_b"]), tuple(INFO["members"]))

    def test_confirm_missing_a_quote_or_mechanism_goes_to_retry(self):
        for text in ("verdict: confirm\nshared_mechanism: X.\nquote_a: only one\nconfidence: low",
                     "verdict: confirm\nquote_a: a\nquote_b: b\nconfidence: low"):
            links, problems, _ = r75.parse_pair(text, INFO, card_texts=[A, B])
            self.assertEqual(links, [])
            self.assertTrue(problems)

    def test_no_verdict_is_a_problem_not_a_default_reject(self):
        links, problems, rec = r75.parse_pair("I think these are related.", INFO, card_texts=[A, B])
        self.assertEqual((links, rec["verdict"]), ([], None))
        self.assertTrue(problems)

    def test_truncation_is_flagged(self):
        _l, problems, _r = r75.parse_pair("verdict: reject\nreject_reason: no-shared-mechanism", INFO, truncated=True,
                                          output_tokens=4096, card_texts=[A, B])
        self.assertTrue(problems[0].startswith("stop_reason=max_tokens"))

    def test_reject_reasons(self):
        for text, want in (("verdict: reject\nreject_reason: no-shared-mechanism\nconfidence: high", "no-shared-mechanism"),
                           ("verdict: reject\nreject_reason: no-quotable-passage\nconfidence: low", "no-quotable-passage"),
                           ("verdict: reject\nconfidence: high", "unspecified"),
                           ("verdict: reject\nreject_reason: because I said so\nconfidence: high", "unspecified")):
            links, problems, rec = r75.parse_pair(text, INFO, card_texts=[A, B])
            self.assertEqual((links, problems, rec["reject_reason"]), ([], [], want))


class LastVerdictParser(unittest.TestCase):
    """Addendum 11 (K1): the last complete verdict block counts; more than one block is flagged."""
    REJ = "verdict: reject\nreject_reason: no-shared-mechanism\nconfidence: medium"

    def test_confirm_then_reject_reads_as_reject_and_is_flagged(self):
        text = confirm() + "\n\nWait, the sentence overreaches.\n\n" + self.REJ
        links, problems, rec = r75.parse_pair(text, INFO, card_texts=[A, B])
        self.assertEqual((links, problems, rec["verdict"], rec["reject_reason"]), ([], [], "reject", "no-shared-mechanism"))
        self.assertTrue(rec["multi_verdict"])
        self.assertEqual((rec["first_verdict"], rec["last_verdict"], rec["block_count"]), ("confirm", "reject", 2))
        self.assertIn("Wait, the sentence overreaches.", rec["earlier_text"])

    def test_reject_then_confirm_reads_as_confirm_flagged_and_not_write_back_eligible(self):
        text = self.REJ + "\n\nOn reflection:\n\n" + confirm()
        links, problems, rec = r75.parse_pair(text, INFO, card_texts=[A, B])
        self.assertEqual((problems, rec["verdict"], rec["classification"]), ([], "confirm", "verified"))
        self.assertEqual(len(links), 1)  # it still counts as a confirm
        self.assertTrue(rec["multi_verdict"])
        self.assertFalse(rec["write_back_eligible"])
        rl = r75.review_list({"c1": {**rec, "confirmed": True, "problems": []}})
        self.assertEqual((rl[0]["first_verdict"], rl[0]["last_verdict"], rl[0]["counted_as"]), ("reject", "confirm", "confirm (multi-verdict)"))

    def test_incomplete_last_block_goes_to_retry_without_falling_back(self):
        text = confirm() + "\n\nverdict: confirm\nshared_mechanism: X.\nquote_a: only one"
        links, problems, rec = r75.parse_pair(text, INFO, card_texts=[A, B])
        self.assertEqual(links, [])
        self.assertTrue(problems)
        self.assertTrue(rec["multi_verdict"])

    def test_single_block_is_unchanged_and_not_flagged(self):
        links, problems, rec = r75.parse_pair(confirm(), INFO, card_texts=[A, B])
        self.assertEqual((problems, rec["classification"], rec["multi_verdict"], rec["block_count"]), ([], "verified", False, 1))
        self.assertTrue(rec["write_back_eligible"])

    def test_quotes_from_an_earlier_block_are_never_used(self):
        text = confirm() + "\n\n" + confirm(qa="She said no once, with no reasons attached, and the whole room simply declined it.")
        _l, _p, rec = r75.parse_pair(text, INFO, card_texts=[A, B])
        self.assertEqual(rec["classification"], "quote-unverified")  # the last block's altered quote, not the first block's good one
        self.assertIn("declined", rec["quote_a"])

    def test_first_block_reading_stays_available_as_a_diagnostic(self):
        text = confirm() + "\n\n" + self.REJ
        _l, _p, first = r75.parse_pair(text, INFO, card_texts=[A, B], reading="first")
        self.assertEqual((first["verdict"], first["classification"], first["multi_verdict"]), ("confirm", "verified", True))

    def test_a_field_written_before_the_verdict_line_still_counts_in_a_single_block(self):
        _l, problems, rec = r75.parse_pair("reject_reason: no-quotable-passage\nverdict: reject\nconfidence: high", INFO, card_texts=[A, B])
        self.assertEqual((problems, rec["verdict"], rec["reject_reason"], rec["multi_verdict"]), ([], "reject", "no-quotable-passage", False))

    def test_a_bare_verdict_line_is_still_a_problem(self):
        _l, problems, rec = r75.parse_pair("reject\nreject_reason: no-shared-mechanism", INFO, card_texts=[A, B])
        self.assertTrue(problems)
        self.assertIsNone(rec["verdict"])

    def test_multi_verdict_reject_counts_as_reject_and_is_listed(self):
        text = self.REJ + "\n\nHm.\n\n" + self.REJ.replace("medium", "high")
        _l, problems, rec = r75.parse_pair(text, INFO, card_texts=[A, B])
        self.assertEqual((problems, rec["verdict"], rec["multi_verdict"]), ([], "reject", True))
        self.assertEqual(r75.review_list({"c": {**rec, "confirmed": False, "problems": []}})[0]["counted_as"], "reject")


class Classification(unittest.TestCase):
    def cls(self, qa, qb, ta=A, tb=B):
        return rq.classify(qa, qb, ta, tb)["classification"]

    def test_verified(self):
        self.assertEqual(self.cls(QA, QB), "verified")

    def test_curly_versus_straight_quotes_and_dashes_verify(self):
        ta = "He wrote: “we don’t talk about it — not now, not ever, not even once when it would have helped” and left."
        qa = "we don't talk about it - not now, not ever, not even once when it would have helped"
        self.assertEqual(rq.classify(qa, QB, ta, B)["classification"], "verified")

    def test_surrounding_quotation_marks_on_the_quote_are_stripped(self):
        self.assertEqual(self.cls('"' + QA + '"', "“" + QB + "”"), "verified")

    def test_whitespace_and_case(self):
        self.assertEqual(self.cls(QA.upper().replace(" ", "  "), QB), "verified")

    def test_one_word_different_is_unverified_and_diagnosed(self):
        r = rq.classify(QA.replace("accepted", "ignored"), QB, A, B)
        self.assertEqual(r["classification"], "quote-unverified")
        self.assertIn("a", r["failed"])
        self.assertNotIn("b", r["failed"])
        self.assertGreater(r["failed"]["a"]["similarity"], 0.8)
        self.assertIn("whole room simply", r["failed"]["a"]["closest_passage"])

    def test_swapped(self):
        self.assertEqual(self.cls(QB, QA), "quotes-swapped")

    def test_invalid_length(self):
        short_a, short_b = "She said no once", "Her silence only worked"
        self.assertEqual(rq.classify(short_a, short_b, A, B)["classification"], "invalid-length")
        long_text = " ".join(f"w{i}" for i in range(60))
        self.assertEqual(rq.classify(long_text, QB, long_text, B)["classification"], "invalid-length")

    def test_identical_quotes(self):
        self.assertEqual(rq.classify(QA, QA, A + " " + B, A + " " + B)["classification"], "identical-quotes")

    def test_markdown_stripping_and_its_effect_is_recorded(self):
        ta = "She said **no** once, with *no reasons* attached, and the whole room simply accepted it."
        self.assertEqual(rq.classify(QA, QB, ta, B)["classification"], "verified")
        r = rq.classify(QA.replace("accepted", "ignored"), QB, ta, B)
        self.assertEqual(r["classification"], "quote-unverified")
        self.assertFalse(r["failed"]["a"]["found_without_stripping"])
        self.assertTrue(rq.contains(ta, QA))
        self.assertFalse(rq.contains(ta, QA, markdown=False))

    def test_link_text_kept_and_list_marker_dropped(self):
        self.assertEqual(rq.normalize("- see [the essay](http://x.y) now"), "see the essay now")


class Audit(unittest.TestCase):
    def test_counts_by_reason_band_and_length(self):
        parsed = {
            "c1": {"verdict": "reject", "reject_reason": "no-quotable-passage", "similarity_band": "0.50-0.55", "problems": []},
            "c2": {"verdict": "reject", "reject_reason": "no-shared-mechanism", "similarity_band": "0.65+", "problems": []},
            "c3": {"verdict": "reject", "reject_reason": "unspecified", "similarity_band": "0.65+", "problems": []},
            "c4": {"verdict": "confirm", "classification": "verified", "similarity_band": "0.65+", "problems": []},
            "c5": {"verdict": "confirm", "classification": "quote-unverified", "similarity_band": "0.60-0.65", "problems": []},
            "c6": {"verdict": "reject", "reject_reason": "no-shared-mechanism", "similarity_band": "0.65+", "problems": ["truncated"]},
        }
        lens = {"c1": 300, "c2": 500, "c3": 900, "c4": 900, "c5": 100, "c6": 100}
        a = rq.audit(parsed, lens)
        self.assertEqual(a["classifications"], {"verified": 1, "quote-unverified": 1})
        self.assertEqual(a["reject_reasons"], {"no-quotable-passage": 1, "no-shared-mechanism": 1, "unspecified": 1})
        self.assertEqual(a["by_band"]["0.65+"], {"no-shared-mechanism": 1, "unspecified": 1})
        self.assertEqual(a["by_length"]["under 400"], {"no-quotable-passage": 1})
        self.assertEqual(a["by_length"]["400-800"], {"no-shared-mechanism": 1})
        self.assertEqual(a["by_length"]["800+"], {"unspecified": 1})


class SharedExtraction(unittest.TestCase):
    CARD = "Card UID: u\n\n# T\n\n## Summary\nS\n\n## Detailed Description\nThe detail paragraph.\n\n## Open Questions\n1. q\n6. **Connection to X:** y\n"
    OLD = "# T\n\n## Description\nOlder detail.\n\n## Questions\n1. q\n"

    def test_detailed_description_and_older_heading(self):
        self.assertEqual(cardtext.detailed_description(self.CARD), "The detail paragraph.")
        self.assertEqual(cardtext.detailed_description(self.OLD), "Older detail.")

    def test_quotable_text_falls_back_to_the_body_without_open_questions_above_5(self):
        t = "just a body\n\n## Open Questions\n1. q\n6. extra\n"
        self.assertEqual(cardtext.quotable_text(t), "just a body\n\n## Open Questions\n1. q")


CARD_A = ("# Card A\n\n## Summary\nSa\n\n## Detailed Description\n" + A + "\n\n## Open Questions\n1. q\n")
CARD_B = ("# Card B\n\n## Summary\nSb\n\n## Detailed Description\n" + B + "\n\n## Open Questions\n1. q\n")


class Fetch(unittest.TestCase):
    def test_flow_builds_retry_quote_failure_and_reject_lists(self):
        members = ["Essays/A/a.md", "Essays/B/b.md"]
        manifest = {f"p{i}": {"members": members, "max_tokens": 4096, "similarity_band": "0.65+", "similarity": 0.7} for i in range(8)}
        results = [("p0", "succeeded", confirm()),
                   ("p1", "succeeded", "verdict: reject\nreject_reason: no-quotable-passage\nconfidence: low"),
                   ("p2", "succeeded", "no verdict here"),
                   ("p3", "errored", ""),
                   ("p4", "succeeded", "verdict: reject\nreject_reason: no-shared-mechanism", "max_tokens", 4096),
                   ("p5", "succeeded", confirm(qa=QA.replace("accepted", "ignored"))),
                   ("p6", "succeeded", "verdict: confirm\nshared_mechanism: X\nquote_a: only one quote\nconfidence: low"),
                   ("p9", "succeeded", "verdict: reject")]
        texts = {members[0]: CARD_A, members[1]: CARD_B}
        with tempfile.TemporaryDirectory() as d:
            tmp = Path(d)
            (tmp / "resonance_new75_manifest.json").write_text(json.dumps(manifest))
            (tmp / "resonance_new75_batch_state.json").write_text(json.dumps({"batch_id": "msgbatch_FAKE"}))
            spec = dataclasses.replace(r75.SPEC, data_dir=tmp)
            out = []
            res = r75.fetch(spec, poll_interval=0, client=fakes.FakeClient(results, ["ended"]), out=out.append,
                            sleep=lambda x: None, read_card=lambda p: texts[p])
        self.assertEqual(sorted(res["retry"]), ["p2", "p3", "p4", "p6"])
        self.assertEqual(res["verified"], ["p0"])
        self.assertEqual(res["quote_failures"], ["p5"])
        self.assertEqual(res["rejects"], ["p1"])
        self.assertTrue(res["parsed"]["p0"]["confirmed"])
        self.assertFalse(res["parsed"]["p5"]["confirmed"])
        self.assertEqual(res["audit"]["reject_reasons"], {"no-quotable-passage": 1})
        self.assertEqual({e["type"] for e in res["errors"]}, {"errored", "not_in_manifest"})


if __name__ == "__main__":
    unittest.main()


class Reparse(unittest.TestCase):
    def test_saved_raw_results_reparse_with_both_readings(self):
        def raw(cid, text):
            return json.dumps({"custom_id": cid, "result": {"type": "succeeded", "message": {
                "stop_reason": "end_turn", "content": [{"type": "text", "text": text}],
                "usage": {"input_tokens": 10, "output_tokens": 20, "output_tokens_details": {"thinking_tokens": 0}}}}})
        rej = "verdict: reject\nreject_reason: no-shared-mechanism\nconfidence: low"
        lines = [raw("a", confirm()), raw("b", confirm() + "\n\nWait.\n\n" + rej), raw("c", "reject\nreject_reason: no-shared-mechanism")]
        man = {k: {**INFO, "similarity_band": "0.65+", "similarity": 0.7} for k in "abc"}
        with tempfile.TemporaryDirectory() as d:
            f = Path(d) / "raw.jsonl"
            f.write_text("\n".join(lines), encoding="utf-8")
            read = lambda p: "## Summary\nx\n\n## Detailed Description\n" + (A if p == INFO["members"][0] else B) + "\n"  # noqa: E731
            last = r75.reparse(f, man, "last", read_card=read)
            first = r75.reparse(f, man, "first", read_card=read)
        self.assertEqual((last["verified"], last["rejects"], last["retry"]), (["a"], ["b"], ["c"]))
        self.assertEqual((first["verified"], first["rejects"], first["retry"]), (["a", "b"], [], ["c"]))
        self.assertEqual([r["custom_id"] for r in last["needs_desktop_review"]], ["b"])
        self.assertEqual(last["write_back_eligible"], ["a"])
