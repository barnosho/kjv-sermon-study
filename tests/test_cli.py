"""CLI regressions using small, offline indexes."""

import io
import sqlite3
import sys
import unittest
from contextlib import redirect_stdout
from unittest.mock import patch

import bible
from tools import core, supplements, updates


class CommandTests(unittest.TestCase):
    def test_bad_arguments_do_not_start_download(self):
        for args in (
            ["locate"], ["search", "test", "--limit", "0"], ["leads", "-n", "1001"],
            ["search", "test", "--id", ""], ["locate", "test", "--id", "zzzz"],
            ["context", "abc", "0:00"], ["arguments", "--id", ""], ["dossier", "a" * 17],
        ):
            with self.subTest(args=args), patch.object(updates, "prepare") as prepare:
                with patch.object(sys, "argv", ["bible.py", *args]), self.assertRaises(ValueError):
                    bible.main()
                prepare.assert_not_called()

    def test_reference_boundaries(self):
        names = core.book_names([(45, "Romans"), (62, "1 John")])
        self.assertEqual(core.parse_ref("Rom. 4", names), (45, 4, 1, 999))
        self.assertEqual(core.parse_ref("First John 5:7–8", names), (62, 5, 7, 8))
        for query in ("Romans -1", "Romans 4:2-999", "Romans 4:999", "Romans " + "9" * 50):
            with self.subTest(query=query), self.assertRaises(ValueError):
                core.parse_ref(query, names)

    def index(self):
        c = sqlite3.connect(":memory:")
        c.row_factory = sqlite3.Row
        self.addCleanup(c.close)
        c.execute("ATTACH DATABASE ':memory:' AS supplement")
        c.execute("CREATE TABLE verses(book_id,book,chapter,verse,text)")
        for db in supplements.INDEXES:
            c.executescript(f"""
                CREATE TABLE {db}sermons(id,title,preacher,folder,duration,local,duplicate_of,
                                        issue,excluded,url,vtt_url);
                CREATE TABLE {db}passages(id INTEGER PRIMARY KEY,sermon,start,stop,body);
                CREATE VIRTUAL TABLE {db}spoken USING fts5(body);
                CREATE TABLE {db}refs(passage,book_id,chapter,verse,kind);
            """)
        c.execute("CREATE TEMP VIEW study_sermons AS "
                  "SELECT * FROM main.sermons UNION ALL SELECT * FROM supplement.sermons")
        c.execute("INSERT INTO verses VALUES(45, 'Romans', 4, 2, 'test verse')")
        c.executemany(
            "INSERT INTO sermons(id,title,preacher,folder,duration,local,duplicate_of) "
            "VALUES(?,?,?,'folder',25000,1,?)",
            [
                ("a" * 16, "First Sermon", "Alpha", None),
                ("b" * 16, "Second Sermon", "Beta", None),
                ("c" * 16, "Copy", "Gamma", "a" * 16),
            ],
        )
        # One sermon outranks the other for more than 300 consecutive passages.
        for n in range(1, 305):
            text = "test" if n < 304 else "test with several extra words"
            sid = "a" * 16 if n < 304 else "b" * 16
            c.execute("INSERT INTO passages VALUES(?,?,?,?,?)", (n, sid, n * 70, n * 70 + 60, text))
            c.execute("INSERT INTO spoken(rowid,body) VALUES(?,?)", (n, text))
            c.execute("INSERT INTO refs VALUES(?,45,4,2,'reference')", (n,))
        # The two indexes can use the same local passage ID and timestamp.
        c.execute("INSERT INTO verses VALUES(45, 'Romans', 4, 3, 'another verse')")
        for db, sid, speaker in (("main", "deed" + "1" * 12, "Twin One"),
                                 ("supplement", "deed" + "2" * 12, "Twin Two")):
            c.execute(f"INSERT INTO {db}.sermons(id,title,preacher,folder,duration,local) "
                      "VALUES(?, 'Shared', ?, 'folder', 25000, 1)", (sid, speaker))
            c.execute(f"INSERT INTO {db}.passages VALUES(305,?,70,120,'shared')", (sid,))
            c.execute(f"INSERT INTO {db}.spoken(rowid,body) VALUES(305,'shared')")
            c.execute(f"INSERT INTO {db}.refs VALUES(305,45,4,3,'reference')")
        return c

    def cli(self, *args):
        buf = io.StringIO()
        with patch.object(sys, "argv", ["bible.py", *args]), redirect_stdout(buf):
            with patch.object(updates, "prepare"), patch.object(supplements, "attach"):
                bible.main()
        return buf.getvalue()

    def search(self, *args):
        with patch.object(bible, "connect", return_value=self.index()), \
             patch.object(bible, "flagged", return_value={}), \
             patch("tools.audit.reviewed", return_value=()):
            return self.cli(*args)

    def test_limit_counts_distinct_results(self):
        for command, query in (("search", "test"), ("verse", "Romans 4:2")):
            for flags in ([], ["--diverse"], ["--preacher", "a", "--diverse"]):
                with self.subTest(command=command, flags=flags):
                    out = self.search(command, query, "-n", "2", *flags)
                    self.assertEqual(out.count("Alpha"), 1)
                    self.assertEqual(out.count("Beta"), 1)

    def test_title_lookup_preserves_duplicate_listing(self):
        out = self.search("titles", "--id", "cccc")
        self.assertIn("Gamma  ·  Copy", out)
        self.assertIn("Same transcript as " + "a" * 16, out)
        self.assertIn("First Sermon", self.search("search", "test", "--id", "cccc"))
        matched = self.search("search", "test", "--id", "cccc", "--preacher", "Alpha", "--diverse")
        self.assertIn("First Sermon", matched)

    def test_grouping_and_id_prefixes_span_both_indexes(self):
        for cmd, query in (("search", "shared"), ("verse", "Romans 4:3"), ("locate", "shared")):
            with self.subTest(command=cmd):
                out = self.search(cmd, query, "--diverse", "--preacher", "Twin", "-n", "2")
                self.assertEqual(out.count("Twin One"), 1)
                self.assertEqual(out.count("Twin Two"), 1)
        with self.assertRaisesRegex(ValueError, "ambiguous"):
            self.search("titles", "--id", "deed")
        out = self.search("search", "shared", "--id", "deed" + "2" * 12)
        self.assertIn("Twin Two", out)
        self.assertNotIn("Twin One", out)

    def test_locate_looks_past_repeated_hits_for_other_groups(self):
        for query in (["test"], ["--reference", "Romans 4:2"]):
            for flag in ("--diverse", "--spread"):
                with self.subTest(query=query, flag=flag):
                    out = self.search("locate", *query, flag, "-n", "2")
                    self.assertIn("Alpha", out)
                    self.assertIn("Beta", out)
