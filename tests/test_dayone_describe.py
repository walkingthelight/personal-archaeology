"""Mechanical Day One entry describer: deterministic descriptions from export structure."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "py scripts"))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import dayone_describe_entries as d  # noqa: E402


def entry(**kw):
    e = {"uuid": "U1", "creationDate": "2022-04-08T03:30:00Z", "timeZone": "America/Chicago",
         "text": "Hello there friend.", "isAllDay": "False", "creationDeviceType": "iPhone",
         "creationDevice": "Someone's private iPhone name"}
    e.update(kw)
    return e


class Describe(unittest.TestCase):
    def test_local_date_uses_entry_timezone(self):
        f, _ = d.describe(entry(), ["Main Journal"])
        self.assertEqual((f["local_date"], f["local_time"]), ("2022-04-07", "22:30"))

    def test_photo_entry_no_text_and_privacy(self):
        e = entry(text="![](dayone-moment://AAA)", photos=[{"type": "jpeg"}],
                  location={"placeName": "Cafe", "localityName": "Chicago", "administrativeArea": "IL"},
                  weather={"conditionsDescription": "Cloudy", "temperatureCelsius": 1.49},
                  music={"artist": "A", "track": "T"}, tags=["Analysis"], sourceString="Email")
        f, desc = d.describe(e, ["Photos Of The Days"])
        self.assertEqual((f["has_text"], f["photos"]), (False, 1))
        for want in ("no text", "1 photo", "place: Cafe, Chicago, IL", "weather: Cloudy, 1.5", "music: A - T",
                     "tags: Analysis", "came in via Email"):
            self.assertIn(want, desc)
        self.assertNotIn("private", str(f) + desc)

    def test_two_journals_and_markdown_shape(self):
        e = entry(text="# Title\n\n- a\n- b\n\n> quote\n\nsee https://www.x.com/p")
        f, desc = d.describe(e, ["A", "B"])
        self.assertIn('journals "A" and "B"', desc)
        self.assertEqual((f["headings"], f["list_items"], f["link_domains"]), (1, 2, ["x.com"]))
        self.assertEqual(d.describe(e, ["A", "B"]), (f, desc))


if __name__ == "__main__":
    unittest.main()
