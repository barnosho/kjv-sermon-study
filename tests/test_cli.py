"""CLI regressions using small, offline indexes."""

import io
import sqlite3
import sys
import unittest
from contextlib import redirect_stdout
from types import SimpleNamespace
from unittest.mock import patch

import bible
from tools import core, locate, supplements, updates


class CommandTests(unittest.TestCase):
    def test_setup_repairs_only_when_requested(self):
        for options, folder, requested in [
            ([], None, False),
            (["--from-dir", "saved parts"], "saved parts", False),
            (["--repair"], None, True),
            (["--repair", "--from-dir", "saved parts"], "saved parts", True),
        ]:
            with self.subTest(options=options), patch.object(updates, "setup") as setup:
                self.cli("setup", *options)
                setup.assert_called_once_with(folder, repair=requested)

    def test_bad_arguments_do_not_start_download(self):
        for args in (
            ["locate"], ["search", "test", "--limit", "0"], ["leads", "-n", "1001"],
            ["locate", "test", "--same-block"], ["locate", "--reference", "Romans 4:2", "--same-block"],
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

    def test_spread_groups_across_word_and_reference_results(self):
        c = self.index()
        # The strongest verse and word matches can be minutes apart in the same sermon.
        c.execute("DELETE FROM refs WHERE passage < 10")
        with patch.object(bible, "connect", return_value=c), \
             patch.object(bible, "flagged", return_value={}), \
             patch("tools.audit.reviewed", return_value=()):
            out = self.cli("locate", "test", "--reference", "Romans 4:2", "--spread", "-n", "2")
        self.assertEqual(out.count("Alpha"), 1)
        self.assertEqual(out.count("Beta"), 1)

    def test_same_block_filters_before_limiting_and_keeps_indexes_separate(self):
        def fixture():
            c = self.index()
            # The first recording has the reference and the words in different blocks.
            c.execute("DELETE FROM refs WHERE passage NOT IN (2,304,305)")
            c.execute("DELETE FROM spoken WHERE rowid BETWEEN 2 AND 303")
            c.execute("DELETE FROM supplement.refs")
            return c

        with patch.object(bible, "connect", side_effect=fixture), \
             patch.object(bible, "flagged", return_value={}), \
             patch("tools.audit.reviewed") as reviewed:
            out = self.cli("locate", "test", "--reference", "Romans 4:2", "--same-block", "-n", "1")
            self.assertIn("Beta", out)
            self.assertIn("[test]", out)
            self.assertNotIn("Alpha", out)
            out = self.cli("locate", "shared", "--reference", "Romans 4:3", "--same-block")
            self.assertIn("Twin One", out)
            self.assertNotIn("Twin Two", out)
            reviewed.assert_not_called()
            self.assertIn("No matches", self.cli("locate", "test", "--reference", "Romans 4:2",
                                                 "--same-block", "--preacher", "Alpha"))

    def test_same_block_reaches_a_late_combined_match(self):
        # The only hit is outside both the top word and top reference candidate pools.
        c = self.index()
        c.execute("UPDATE refs SET verse=3 WHERE passage BETWEEN 1 AND 303")
        c.executemany("INSERT INTO passages VALUES(?,?,?,?,?)",
                      ((n, "a" * 16, n * 70, n * 70 + 60, "other") for n in range(306, 611)))
        c.execute("INSERT INTO spoken(rowid,body) SELECT id,body FROM passages WHERE id>=306")
        c.execute("INSERT INTO refs SELECT id,45,4,2,'reference' FROM passages WHERE id>=306")
        c.execute("UPDATE sermons SET title='Romans 4' WHERE preacher='Alpha'")
        with patch.object(bible, "connect", return_value=c), patch.object(bible, "flagged", return_value={}):
            out = self.cli("locate", "test", "--reference", "Romans 4:2", "--same-block", "-n", "1")
        self.assertIn("Beta", out)

    def test_adjacent_requires_shared_wording_in_the_correct_index(self):
        c = self.index()
        c.execute("INSERT INTO verses VALUES(45,'Romans',4,4,'Four words in order here')")
        c.execute("UPDATE supplement.passages SET body='four words in order' WHERE id=305")
        passage = bible.reference(c, "Romans 4:4")
        words = [dict(id="deed" + x * 12, start=70) for x in ("1", "2")]
        self.assertEqual(locate.neighboring_verses(c, passage, words, []), {(words[1]["id"], 70)})
        self.assertFalse(locate.neighboring_verses(c, passage, words, [words[1]]))
        c.execute("UPDATE supplement.refs SET verse=0")
        self.assertFalse(locate.neighboring_verses(c, (45, 4, 1, 1, passage[-1]), words, []))

    def test_adjacent_matches_cannot_displace_the_best_keyword_results(self):
        opts = SimpleNamespace(query="moving", all=True, diverse=False, limit=6)
        words = [dict(id=str(n), start=0, stop=70, sample="moving") for n in range(10)]
        neighbors = {(str(n), 0) for n in range(2, 10)}
        notes = [dict(id="note", start=0, match="checked note + caption")]
        hits = locate.shortlist([], words, opts, neighbors, notes)
        self.assertEqual(len({h["id"] for h in hits}), 6)
        self.assertTrue({"0", "1", "note"} <= {h["id"] for h in hits})
        self.assertIn("words + adjacent verse", {h["match"] for h in hits})

    def test_checked_note_requires_matching_caption_digest_filters_and_cue(self):
        from tools.claims import store

        c = self.index()
        for db in supplements.INDEXES:
            c.execute(f"ALTER TABLE {db}sermons ADD COLUMN digest")
        c.execute("UPDATE supplement.sermons SET digest='current'")
        c.execute("UPDATE supplement.passages SET body='started moving slowly' WHERE id=305")
        passage = bible.reference(c, "Romans 4:2")

        def hits(digest="current", marker=72, status="checked", preacher="Twin Two",
                 query="moving slow", anchor="started moving slowly"):
            notes = sqlite3.connect(":memory:")
            notes.executescript("""
                CREATE TABLE arguments(id,sid,status,marker,refs,anchor);
                CREATE TABLE sources(id,digest,availability);
            """)
            sid = "deed" + "2" * 12
            notes.execute("INSERT INTO sources VALUES(?,?,'available')", (sid, digest))
            notes.execute("INSERT INTO arguments VALUES(1,?,?,?,?,?)",
                          (sid, status, marker, '["Romans 4:1-3"]', anchor))
            with patch.object(store, "db", return_value=notes), \
                 patch("tools.claims.reader.parsed", return_value=(45, 4, 1, 3)):
                return list(locate.checked_captions(c, passage, query, " AND s.preacher=?", [preacher]))

        self.assertEqual([r["start"] for r in hits()], [70])
        self.assertFalse(hits(digest="stale"))
        self.assertFalse(hits(marker=120))
        self.assertFalse(hits(status="draft"))
        self.assertFalse(hits(preacher="Twin One"))
        self.assertFalse(hits(query="moving fast"))
        self.assertFalse(hits(anchor="another unrelated cue"))
        # Rounding down the new start and up the old stop creates a one-second overlap.
        sid = "deed" + "2" * 12
        c.execute("INSERT INTO supplement.passages VALUES(304,?,0,71,'old caption')", (sid,))
        self.assertEqual([(r["start"], r["cue"]) for r in hits(marker=70.6)], [(70, 70.6)])
        self.assertFalse(hits(marker=70.6, anchor="old caption", query="old caption"))
        c.execute("INSERT INTO supplement.passages VALUES(306,?,120,190,'across the bridge')", (sid,))
        result = hits(marker=118, anchor="moving slowly across the bridge", query="moving bridge")
        self.assertEqual([r["cue"] for r in result], [118])
        self.assertFalse(hits(anchor="across the bridge", query="moving bridge"))
        c.execute("UPDATE supplement.passages SET start=150 WHERE id=306")
        self.assertFalse(hits(marker=118, anchor="moving slowly across the bridge", query="moving bridge"))

    def test_caption_terms_match_accents_without_treating_fragments_as_words(self):
        body = "Una explicación rápida"
        self.assertEqual(locate.caption_terms(body, {"explicacion", "rápida"}), {"explicación", "rápida"})
        self.assertFalse(locate.caption_terms(body, {"explicaci", "rápida"}))

    def test_checked_cue_does_not_repeat_a_study_link_or_its_block(self):
        opts = SimpleNamespace(query="moving", all=True, diverse=False, limit=6)
        notes = [dict(id="first", start=70, cue=115.7, match="checked note + caption"),
                 dict(id="second", start=70, cue=119.7, match="checked note + caption")]
        refs = [dict(id="first", start=115, sample="moving")]
        words = [dict(id="second", start=70, sample="moving")]
        hits = locate.shortlist(refs, words, opts, notes=notes)
        self.assertEqual([h["match"] for h in hits], ["study link", "checked note + caption"])
