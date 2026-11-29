"""Vlog summary-card pass: JSON parsing, mechanical checks against the transcript, retry targeting."""
import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "py scripts"))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from pa.passes import vlog_summary as vs  # noqa: E402
import vlog_summary_retry as r  # noqa: E402
import vlog_summary_rerun as rr  # noqa: E402

TRANSCRIPT = "I think keys are circumstantial.\n\nIt depends on the moment and the voice. Use the key that works best for you."


def reply(**over):
    obj = {"title": "Why keys depend on the moment and voice", "one_line": "x",
           "blocks": [{"summary": "He argues keys are circumstantial and depend on the voice and the moment " * 2,
                       "specifics": [], "quotes": ["Use the key that works best for you."],
                       "span_start": "I think keys are circumstantial.", "span_end": "works best for you."}],
           "names": {}, "location_and_metadata": [], "voice": "single_voice", "idea": False,
           "idea_types": ["essay-worthy"], "idea_quotes": {"essay-worthy": "keys are circumstantial"},
           "idea_confidence": "clear", "idea_note": ""}
    obj.update(over)
    return json.dumps(obj)


class Parse(unittest.TestCase):
    def test_idea_is_derived_from_types_and_model_flag_kept(self):
        rec, probs = vs.parse("noise " + reply())
        self.assertEqual(probs, [])
        self.assertTrue(rec["idea"])
        self.assertFalse(rec["idea_model_flag"])

    def test_talking_and_proto_essay_alone_are_not_an_idea(self):
        rec, _ = vs.parse(reply(idea_types=["monologue: talking", "proto-essay"], idea_quotes={}))
        self.assertFalse(rec["idea"])

    def test_bad_json_and_missing_fields_are_unusable(self):
        self.assertIsNone(vs.parse("no json here")[0])
        self.assertIsNone(vs.parse('{"title": "x"}')[0])


class Check(unittest.TestCase):
    def test_clean_record_has_no_problems_except_possibly_length(self):
        rec, _ = vs.parse(reply())
        probs = vs.check(rec, TRANSCRIPT, 25)
        self.assertEqual([p for p in probs if not p.startswith("summary is")], [])

    def test_quote_may_span_a_paragraph_break(self):
        rec, _ = vs.parse(reply(idea_quotes={"essay-worthy": "circumstantial. It depends on the moment"}))
        self.assertFalse([p for p in vs.check(rec, TRANSCRIPT, 25) if "idea quote" in p])

    def test_invented_quote_and_missing_idea_quote_are_flagged(self):
        rec, _ = vs.parse(reply(idea_quotes={"essay-worthy": "words he never said"}))
        rec["blocks"][0]["quotes"] = ["a line that is not in the transcript"]
        probs = vs.check(rec, TRANSCRIPT, 25)
        self.assertTrue(any("quote not an exact substring" in p for p in probs))
        self.assertTrue(any("idea quote" in p for p in probs))

    def test_long_title_is_accepted_short_one_is_not(self):
        rec, _ = vs.parse(reply(title="a very long title with way more than ten words in it for sure yes"))
        self.assertFalse([p for p in vs.check(rec, TRANSCRIPT, 25) if p.startswith("title")])
        rec, _ = vs.parse(reply(title="Too short"))
        self.assertTrue([p for p in vs.check(rec, TRANSCRIPT, 25) if p.startswith("title")])

    def test_split_request_round_trip(self):
        content = f"Entry date and time: 2024-01-01\nWord count: 25\n\nTranscript:\n{TRANSCRIPT}"
        self.assertEqual(vs.split_request(content), (TRANSCRIPT, 25))


class Snap(unittest.TestCase):
    T = "so we can't be that for ourselves all the time and not recognize what I'm going through. Next thing."

    def test_case_and_edge_punctuation_drift_is_repaired_to_the_transcripts_text(self):
        self.assertEqual(vs.snap_piece("We can't be that for ourselves all the time.", self.T),
                         "we can't be that for ourselves all the time")
        self.assertEqual(vs.snap_piece("not recognize what I'm going through.", self.T), "not recognize what I'm going through.")

    def test_a_real_word_change_is_left_alone(self):
        piece = "and recognize what I'm going through."
        self.assertEqual(vs.snap_piece(piece, self.T), piece)

    def test_exact_text_is_unchanged_and_the_record_counts_snaps(self):
        self.assertEqual(vs.snap_piece("Next thing.", self.T), "Next thing.")
        rec = {"blocks": [{"quotes": ["We can't be that for ourselves all the time."], "span_start": "Next thing.",
                           "span_end": "SO WE CAN'T BE"}], "idea_quotes": {"essay-worthy": "Not recognize what I'm going through"}}
        self.assertEqual(vs.snap(rec, self.T), 3)
        self.assertEqual(rec["snapped_pieces"], 3)
        self.assertIn(rec["blocks"][0]["quotes"][0], self.T)


class SnapFuzzy(unittest.TestCase):
    T = "I wish he would try. So he is pretty happy about his performance and he should be. But um it's not his fault, and not recognize what I'm going through."

    def test_a_dropped_word_is_repaired_from_the_transcript(self):
        rec = {"blocks": [{"quotes": ["He is pretty happy about his performance and should be."], "span_start": "", "span_end": ""}]}
        vs.snap(rec, self.T)
        self.assertIn(rec["blocks"][0]["quotes"][0], self.T)
        self.assertEqual(rec["snapped_fuzzy"], 1)

    def test_a_negation_change_in_a_quote_is_not_snapped(self):
        piece = "and recognize what I'm going through."
        rec = {"blocks": [{"quotes": [piece], "span_start": "", "span_end": ""}]}
        vs.snap(rec, self.T)
        self.assertEqual(rec["blocks"][0]["quotes"][0], piece)

    def test_a_negation_change_in_an_anchor_is_repaired(self):
        rec = {"blocks": [{"quotes": [], "span_start": "and recognize what I'm going through.", "span_end": ""}]}
        vs.snap(rec, self.T)
        self.assertIn("not recognize", rec["blocks"][0]["span_start"])

    def test_something_unlike_the_transcript_is_left_alone(self):
        piece = "a sentence that was never said anywhere near here"
        rec = {"blocks": [{"quotes": [piece], "span_start": "", "span_end": ""}]}
        vs.snap(rec, self.T)
        self.assertEqual(rec["blocks"][0]["quotes"][0], piece)


class PronounAudit(unittest.TestCase):
    def test_flags_she_in_a_summary_the_transcript_never_gendered(self):
        req = lambda t: {"params": {"messages": [{"role": "user", "content": f"Entry date and time: x\nWord count: 9\n\nTranscript:\n{t}"}]}}
        rec = lambda s: {"one_line": "x", "blocks": [{"summary": s, "specifics": []}], "idea_note": ""}
        data = {"parsed": {"a": rec("He fears she will end it."), "b": rec("His mother says she is proud."), "c": rec("He fears they will end it.")}}
        requests = {"a": req("I fear you will end it."), "b": req("My mother says she is proud."), "c": req("I fear you will end it.")}
        self.assertEqual(rr.audit(data, requests), {"a": (1, 0)})


class Retry(unittest.TestCase):
    def test_length_notes_are_not_retried(self):
        probs = ["summary is 622 words, band 110-500", "title has 12 words", "block 2: span_end not an exact substring"]
        self.assertEqual(r.retryable(probs), ["block 2: span_end not an exact substring"])

    def test_retry_message_shows_prior_reply_and_failed_checks(self):
        rec, _ = vs.parse(reply())
        msgs = r.retry_messages([{"role": "user", "content": "T"}], rec, ["block 0: quote not an exact substring: 'x'"])
        self.assertEqual([m["role"] for m in msgs], ["user", "assistant", "user"])
        self.assertIn("not an exact substring", msgs[2]["content"])
        self.assertFalse(json.loads(msgs[1]["content"])["idea"])      # the model's own flag, not the derived one


class Merge(unittest.TestCase):
    def test_a_retry_replaces_the_record_only_when_it_has_fewer_problems(self):
        good, _ = vs.parse(reply())
        bad = json.loads(reply())
        bad["blocks"][0]["quotes"] = ["invented line"]
        bad_rec, _ = vs.parse(json.dumps(bad))
        content = f"Entry date and time: 2024-01-01\nWord count: 25\n\nTranscript:\n{TRANSCRIPT}"
        requests = {"c": {"custom_id": "c", "params": {"messages": [{"role": "user", "content": content}]}}}
        data = {"parsed": {"c": bad_rec}, "flagged": {"c": ["block 0: quote not an exact substring: 'invented line'"]}}
        counts = r.merge(data, requests, {"c": reply()})
        self.assertEqual(counts["fixed"] + counts["improved"], 1)
        self.assertEqual(r.retryable(data["flagged"].get("c", [])), [])
        again = r.merge(data, requests, {"c": json.dumps(bad)})              # a worse retry changes nothing
        self.assertEqual(again["no better"], 1)
        self.assertEqual(data["parsed"]["c"]["blocks"][0]["quotes"], good["blocks"][0]["quotes"])


if __name__ == "__main__":
    unittest.main()
