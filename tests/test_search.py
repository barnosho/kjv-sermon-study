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
            "Searchable captions including copies 12293",
            "Distinct indexed transcripts 12162",
            "Indexed passages 521479",
            "Candidate Scripture links 793600",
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
