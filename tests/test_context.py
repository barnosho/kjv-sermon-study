"""Offline checks for caption windows and recording boundaries."""

import io
import sys
import unittest
from contextlib import redirect_stdout
from types import SimpleNamespace
from unittest.mock import patch

import bible


class ContextTests(unittest.TestCase):
    def test_invalid_times_are_rejected_before_setup(self):
        for args in (
            ["1:60"], ["1:00", ""], ["10", "9"], ["1:00", "60"],
            ["0", "--around", "0"], ["0", "1", "--around", "-1"],
            ["9" * 400], ["0", "9" * 400],
        ):
            with self.subTest(args=args), patch.object(sys, "argv", ["bible.py", "context", "abcd", *args]), \
                    patch("tools.updates.prepare") as prepare:
                with self.assertRaises(ValueError):
                    bible.main()
                prepare.assert_not_called()

    def context(self, start, end=None, around=120):
        args = SimpleNamespace(id="a" * 16, start=start, end=end, around=around)
        row = dict(id=args.id, local=1, duration=60)
        cues = [(0, 1, "first"), (58, 59, "before"), (59, 60, "last")]
        output = io.StringIO()
        with patch.object(bible, "select_sermon", return_value=row), patch.object(bible, "display"), \
                patch.object(bible.supplements, "catalog", return_value=[]), \
                patch.object(bible, "catalog", return_value=[]), patch.object(bible, "read_caption", return_value=cues), \
                redirect_stdout(output):
            bible.context(None, args)
        return output.getvalue().splitlines()

    def test_start_must_be_inside_recording_and_end_can_equal_duration(self):
        for start, end in (("60", None), ("61", None), ("59", "1:00.01")):
            with self.subTest(start=start, end=end), self.assertRaisesRegex(ValueError, "time span"):
                self.context(start, end)
        self.assertEqual(self.context("59", "1:00"), ["00:59 last"])
        self.assertEqual(self.context("58,5", "59"), ["00:58 before"])

    def test_around_clips_at_both_ends(self):
        self.assertEqual(self.context("0", around=1), ["00:00 first"])
        self.assertEqual(self.context("59.5", around=1), ["00:58 before", "00:59 last"])
        self.assertEqual(self.context("0"), self.context("59", around=10**400))


if __name__ == "__main__":
    unittest.main()
