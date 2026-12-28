"""After installing the library, run python3 -m unittest discover -s tests."""

import json
import re
import subprocess
import sys
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
JAMES = "0f8a90460872824a"


class SearchTests(unittest.TestCase):
    def cli(self, *args):
        result = subprocess.run(
            [sys.executable, "-B", "-X", "utf8", "bible.py", *args],
            cwd=ROOT, capture_output=True, encoding="utf-8", timeout=60,
        )
        self.assertEqual(result.returncode, 0, result.stderr or result.stdout)
        return result.stdout.strip()

    def test_release_counts(self):
        lines = self.cli("status").splitlines()
        for expected in (
            "KJV verses 31102",
            "Supplemental entries 881",
            "Total entries 14984",
            "Searchable captions including copies 12925",
            "Distinct indexed transcripts 12794",
            "Indexed passages 559603",
            "Candidate Scripture links 863778",
            "Pending or failed captions 0",
        ):
            self.assertIn(expected, lines)

    def test_kjv_phrase(self):
        verse = self.cli("read", "Romans 4:2")
        self.assertTrue(verse.endswith("but not before God."))
        self.assertIn(verse, self.cli("find", "not before God", "--phrase").splitlines())

    def test_search_and_reviewed_verse_reach_captions(self):
        hit = self.cli("search", "justified by works", "--phrase", "--id", JAMES)
        self.assertIn(JAMES, hit)
        self.assertIn("[justified by works]", hit.lower())
        verse = self.cli("verse", "Romans 4:2", "--id", JAMES)
        self.assertIn(f"{JAMES} @ 17:16", verse)
        self.assertIn("reviewed study", verse)
        text = self.cli("context", JAMES, "17:16", "17:25")
        self.assertIn(".mp4#t=1036", text)
        self.assertIn("17:21 He was justified by works before man.", text)
        self.assertNotIn("\n17:25 ", text)

    def test_supplement_search_and_context(self):
        sid = "019a836d310387cf"
        hit = self.cli("locate", "obey your parents", "--reference", "Ephesians 6:1",
                       "--preacher", "Taverner", "--id", sid)
        self.assertIn(sid, hit)
        self.assertIn("Ian Taverner", hit)
        self.assertIn("+ words", hit)
        self.assertIn("Ephesians 6:1", self.cli("outline", sid))
        self.assertEqual(json.loads(self.cli("label", sid))["archive"]["id"], sid)
        text = self.cli("context", sid, "5", "--around", "5")
        self.assertIn("https://www.youtube.com/watch?v=SRa53TuFZfI&t=5", text)
        self.assertIn("00:05 Bible reads", text)

    def test_channel_links(self):
        for sid, preacher, url in (
            ("337d8c69efa86f13", "Steven Anderson", "https://nifb.app/vid_01m56hev37mxa4kpnpezfa5d2b?t=90"),
            ("6bff63b45d0f15c3", "Jonathan Shelley", "https://godresource.com/video/SKRLsiRypu1?t=90"),
            ("5b820c61cba64b51", "Bruce Mejia", "https://videohaven.com/videos/watch/6a82fbc9-1bb0-48da-937d-3113a591d2c6?start=90"),
        ):
            with self.subTest(preacher=preacher):
                text = self.cli("context", sid, "1:30", "--around", "15")
                self.assertIn(preacher, text)
                self.assertIn(url, text)

    def test_catalog_scope(self):
        for name in ("Jimenez", "Verity", "Pozarnsky"):
            with self.subTest(name=name):
                self.assertIn("No matches", self.cli("titles", "--preacher", name))
        entries = self.cli("titles", "Victim Mentality", "--preacher", "Shelley")
        self.assertIn("6bff63b45d0f15c3", entries)
        self.assertNotIn("9d352c1406c779a1", entries)  # superseded uncaptioned listing

    def test_excluded_sources_are_unavailable_even_by_id(self):
        for sid in ("11dbef552f00c63b", "a17603fc0c0f6864", "0097c13b861ddd63"):
            with self.subTest(sid=sid):
                self.assertFalse((ROOT / "library" / "captions" / sid[:2] / (sid + ".vtt.gz")).exists())
                for args in (("context", sid, "0:01"), ("dossier", sid)):
                    result = subprocess.run(
                        [sys.executable, "-B", "-X", "utf8", "bible.py", *args],
                        cwd=ROOT, capture_output=True, encoding="utf-8", timeout=60,
                    )
                    self.assertNotEqual(result.returncode, 0)
                    self.assertIn("Unknown or ambiguous", result.stderr + result.stdout)

    def test_locate_keeps_the_later_explanation(self):
        sid = "f2c15b4b13b06bce"
        args = ("locate", "witnesses watching heaven", "--reference", "Hebrews 12:1", "--id", sid)
        hits = self.cli(*args)
        self.assertIn(f"{sid} 00:00", hits)
        self.assertIn(f"{sid} 06:04", hits)
        self.assertEqual(self.cli(*args, "--spread").count(sid), 1)

    def test_diverse_subject_results(self):
        hits = self.cli("locate", "--subject", "Faith and works", "--full", "--diverse")
        labels = re.findall(r"^[0-9a-f]{16} [0-9:]+ (.+?) · ", hits, re.MULTILINE)
        self.assertEqual(len(labels), 6)
        self.assertEqual(len(set(labels)), 6)

    def test_label_keeps_original_and_correction(self):
        label = json.loads(self.cli("label", "5814a8da1455a104"))
        self.assertEqual(label["archive"]["title"], "The Sin Of Stealing")
        self.assertEqual(label["project"]["title"], "The Sin of Stupidity")

    def test_checked_arguments_and_unverified_leads(self):
        item = self.cli("arguments", "--reference", "Romans 4:2", "--status", "checked",
                        "--id", JAMES, "-n", "1")
        self.assertIn(JAMES, item)
        self.assertIn("checked •", item)
        self.assertIn("KJV references • Romans 4:2", item)
        lead = self.cli("leads", "faith works", "--relation", "challenge", "-n", "1")
        self.assertIn("Unverified caption matches", lead)
        self.assertIn("challenge •", lead)


if __name__ == "__main__":
    unittest.main()
