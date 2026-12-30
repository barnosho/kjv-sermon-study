#!/usr/bin/env python3
"""KJV and preaching research tools."""

from __future__ import annotations

import argparse
import heapq
import itertools
import re
import sqlite3
import subprocess
import sys
import unicodedata
from functools import lru_cache

from tools import supplements
from tools.audit import label, outline, read_labels, review
from tools.core import (
    book_names,
    caption_path,
    catalog,
    clock,
    connect,
    parse_ref,
    read_caption,
    timecode,
)


def reference(c, s):
    books = book_names(c.execute("SELECT DISTINCT book_id,book FROM verses"))
    b, ch, lo, hi = parse_ref(s, books)
    result = c.execute(
        """SELECT * FROM verses WHERE book_id=? AND chapter=? AND verse BETWEEN ? AND ?
                       ORDER BY verse""",
        (b, ch, lo, hi),
    ).fetchall()
    if not result or (hi != 999 and result[-1]["verse"] != hi):
        raise ValueError("That range is outside the KJV text.")
    return b, ch, lo, hi, result


def scripture(c, a):
    *_, rows = reference(c, a.query)
    for r in rows:
        print(f"{r['book']} {r['chapter']}:{r['verse']}  {r['text']}")
    return len(rows)


def expression(q, phrase=False, any_word=False):
    terms = re.findall(r"[^\W_]+", q, re.UNICODE)
    if not terms:
        raise ValueError("Supply words to search for.")
    if phrase:
        return '"' + " ".join(terms) + '"'
    return (" OR " if any_word else " AND ").join('"' + x + '"' for x in terms)


def find(c, a):
    q = expression(a.query, a.phrase, a.any)
    sql = """SELECT v.* FROM kjv_search k JOIN verses v ON v.rowid=k.rowid WHERE kjv_search MATCH ?
           ORDER BY k.rank LIMIT ?"""
    rows = c.execute(sql, (q, a.limit)).fetchall()
    for r in rows:
        print(f"{r['book']} {r['chapter']}:{r['verse']}  {r['text']}")
    return len(rows)


def validate_sermon_id(ident):
    if not re.fullmatch("[a-f0-9]{4,16}", ident):
        raise ValueError("Use 4 to 16 lowercase hexadecimal characters from the sermon ID.")


def select_sermon(c, ident):
    validate_sermon_id(ident)
    options = c.execute("SELECT * FROM study_sermons WHERE id LIKE ? LIMIT 2", (ident + "%",)).fetchall()
    if len(options) != 1:
        raise ValueError("Unknown or ambiguous sermon ID. Use the full 16 characters.")
    return options[0]


@lru_cache(maxsize=1)
def flagged():
    return {r["id"]: r["flags"] for r in read_labels(True)}


def display(r, offset=None, details=None):
    ref = r["id"]
    where = " @ " + clock(offset) if offset is not None else ""
    print(f"\n{ref}{where}  {r['preacher']}  ·  {r['title']}")
    if ref in flagged():
        print("  Check label — " + ", ".join(flagged()[ref]))
    if r["issue"]:
        print("  Caption withheld — " + r["issue"])
    elif r["excluded"]:
        print("  Excluded from search — " + r["excluded"])
    elif not r["local"]:
        print("  " + ("Caption not indexed" if r["vtt_url"] else "No caption link"))
    elif r["duplicate_of"]:
        print("  Same transcript as " + r["duplicate_of"])
    if details:
        info = details.get(ref, {})
        print("  Archive folder", info.get("folder", r["folder"]))
        if info.get("file_title") and info["file_title"] != r["title"]:
            print("  Archive filename title", info["file_title"])
        if info.get("date"):
            print("  Site date", info["date"])
        if info.get("page_url") and info["page_url"] != r["url"]:
            print("  " + info["page_url"])
    if r["url"]:
        print("  " + supplements.timed_url(r["url"], offset))
    if details and r["vtt_url"] and r["vtt_url"] != r["url"]:
        print("  " + r["vtt_url"])
    if not r["url"] and not details and r["vtt_url"]:
        print("  " + r["vtt_url"])


def context_times(a):
    start = timecode(a.start)
    end = timecode(a.end) if a.end is not None else None
    if end is not None and end <= start:
        raise ValueError("The end time must be after the start.")
    if a.around <= 0:
        raise ValueError("Use a positive number of seconds for --around.")
    return start, end


def context(c, a):
    r = select_sermon(c, a.id)
    if not r["local"]:
        raise ValueError("No indexed caption for this entry.")
    start, end = context_times(a)
    duration = r["duration"]
    if start >= duration or (end is not None and end > duration):
        raise ValueError("Invalid time span for this recording.")
    if end is None:
        around = min(a.around, duration)
        lo, hi = max(0, start - around), min(duration, start + around)
    else:
        lo, hi = start, end
    sources = itertools.chain(supplements.catalog(), catalog())
    info = next((x for x in sources if x["id"] == r["id"]), {})
    display(r, start, {r["id"]: info})
    n = 0
    for t, u, line in read_caption(caption_path(r["id"])):
        if t < hi and u > lo:
            print(clock(t), line)
            n += 1
    return n


def filters(c, a):
    where = []
    params = []
    if a.preacher:
        where.append("s.preacher LIKE ?")
        params.append("%" + a.preacher + "%")
    if a.title:
        where.append("s.title LIKE ?")
        params.append("%" + a.title + "%")
    if a.full:
        where.append("s.duration>=1200 AND instr(lower(s.folder),'clip')=0")
    if a.id is not None:
        where.append("s.id=?")
        r = select_sermon(c, a.id)
        # Only the transcript index is deduplicated. Each listing has its own metadata.
        params.append(r["id"] if a.command == "titles" else r["duplicate_of"] or r["id"])
    return (" AND " + " AND ".join(where) if where else ""), params


def group_limit(c, a):
    """Avoid scanning every matching passage for unavailable speaker labels."""
    if not a.diverse or not (a.preacher or a.id):
        return a.limit
    if a.id:
        return 1
    where, params = filters(c, a)
    labels = c.execute(
        "SELECT count(DISTINCT s.preacher) FROM study_sermons s "
        "WHERE s.excluded IS NULL AND s.local=1" + where, params,
    ).fetchone()[0]
    return min(a.limit, max(1, labels))


def results(c, rows, a):
    limit = group_limit(c, a)
    seen = set()
    for r in rows:
        key = r["preacher"].lower() if a.diverse else (r["id"], r["start"]) if a.all else r["id"]
        if key in seen:
            continue
        seen.add(key)
        display(r, r["start"])
        if "evidence" in r.keys():
            print("  Candidate match by " + r["evidence"])
        print("  " + r["sample"])
        if len(seen) >= limit:
            break
    return len(seen)


def candidates(c, streams, a, budget, key):
    """Merge ranked indexes. Only locate needs a bounded pool for reranking."""
    if a.command != "locate":
        yield from heapq.merge(*streams, key=key)
        return

    # Keep nearby hits from both sources, then look beyond the pool for missing groups.
    def group(row):
        return row["preacher"].casefold() if a.diverse else row["id"]

    pool = [itertools.islice(rows, budget) for rows in streams]
    seen = set()
    for row in heapq.merge(*pool, key=key):
        seen.add(group(row))
        yield row
    limit = group_limit(c, a)
    if (a.all and not a.diverse) or len(seen) >= limit:
        return
    for row in heapq.merge(*streams, key=key):
        if group(row) not in seen:
            seen.add(group(row))
            yield row
            if len(seen) >= limit:
                return


def word_hits(c, a, q, size=48):
    where, params = filters(c, a)
    sql = (
        """SELECT s.*,p.start,p.stop, spoken.rank AS relevance, snippet(spoken,0,'[',']',' … ',?) AS sample
      FROM {db}spoken JOIN {db}passages p ON p.id=spoken.rowid JOIN {db}sermons s ON s.id=p.sermon
      WHERE spoken MATCH ? AND s.excluded IS NULL AND s.local=1"""
        + where
        + """
      ORDER BY spoken.rank"""
    )
    args = (size, q, *params)
    streams = [c.execute(sql.format(db=db), args) for db in supplements.INDEXES]
    return candidates(c, streams, a, max(200, a.limit * 30), key=lambda row: row["relevance"])


def search(c, a):
    return results(c, word_hits(c, a, expression(a.query, a.phrase, a.any)), a)


def verse_hits(c, a, query, *, same_block=""):
    # Locate already resolved the passage for caption and note matching.
    b, ch, lo, hi, rows = reference(c, query) if isinstance(query, str) else query
    where, params = filters(c, a)
    if hi == 999:
        lo = 0
    focus = rows[0]["book"] + " " + str(ch)
    sql = (
        """SELECT s.*, p.start,p.stop,p.body, substr(p.body,1,280)||' …' AS sample,
        group_concat(DISTINCT r.kind) AS evidence,
        count(DISTINCT r.verse) AS n,
        max(r.kind='reference') AS explicit,
        max(r.kind='wording') AS quoted, (s.title LIKE ?) AS named, p.id AS passage_id
      FROM {db}refs r JOIN {db}passages p ON p.id=r.passage JOIN {db}sermons s ON s.id=p.sermon
      WHERE r.book_id=? AND r.chapter=? AND r.verse BETWEEN ? AND ?
      AND s.excluded IS NULL AND s.local=1"""
        + where
        + " GROUP BY p.id"
    )
    from tools.audit import reviewed

    args = ("%" + focus + "%", b, ch, lo, hi, *params)
    if same_block:
        # Match before limiting either index. Passage row IDs are local to each
        # database, and SQLite's snippet() must run outside the grouped query.
        sql = ("SELECT v.*,snippet(spoken,0,'[',']',' … ',15) AS word_preview FROM (" + sql +
               ") v JOIN {db}spoken ON spoken.rowid=v.passage_id WHERE spoken MATCH ?")
        args += (same_block,)
        hand = ()  # A curated cue alone does not establish a matching block.
    else:
        hand = reviewed(c, b, ch, lo, hi, where, params)
    sql += " ORDER BY explicit+quoted DESC, n DESC, named DESC, duration>=1200 DESC, passage_id"
    streams = [c.execute(sql.format(db=db), args) for db in supplements.INDEXES]

    def priority(row):
        return (-(row["explicit"] + row["quoted"]), -row["n"], -row["named"],
                -(row["duration"] >= 1200), row["passage_id"])

    return itertools.chain(hand, candidates(c, streams, a, max(300, a.limit * 40), key=priority))


def verse(c, a):
    return results(c, verse_hits(c, a, a.query), a)


def locate(c, a):
    from tools.locate import checked_captions, neighboring_verses, shortlist

    q = expression(a.query) if a.query else ""
    if a.subject:
        from tools.claims.reader import as_phrases, topic_terms

        subject = as_phrases(topic_terms(a.subject))
        q = q + " AND " + subject if q else subject
    passage = reference(c, a.reference) if a.reference else None
    strict = getattr(a, "same_block", False)
    refs = verse_hits(c, a, passage, same_block=q if strict else "") if passage else ()
    words = word_hits(c, a, q, 15) if q and not strict else ()
    neighbors, notes = (), ()
    if not strict and passage and passage[3] != 999 and a.query:
        refs, words = list(refs), list(words)
        neighbors = neighboring_verses(c, passage, words, refs)
        if not a.subject:
            notes = checked_captions(c, passage, a.query, *filters(c, a))
    hits = shortlist(refs, words, a, neighbors, notes)
    if hits:
        print("Leads only. Check context ID TIME and the KJV before attribution.")
    for r in hits:
        warning = " [check label]" if r["id"] in flagged() else ""
        print(
            f"{r['id']} {clock(r.get('cue', r['start']))} {r['preacher']} · {r['title']}{warning}"
            f" | {r['match']} | {r['preview'].strip()}"
        )
    return len(hits)


def plain(s):
    return " ".join(
        re.findall(
            r"[a-z0-9]+",
            unicodedata.normalize("NFKD", s.lower()).encode("ascii", "ignore").decode(),
        )
    )


def browse(c, a):
    where, params = filters(c, a)
    if a.command == "related":
        from tools.semantic import BIN, VECS, rank

        options = {
            r["id"]: r
            for r in c.execute(
                "SELECT * FROM study_sermons s WHERE s.local=1 AND s.duplicate_of IS NULL AND s.excluded IS NULL"
                + where,
                params,
            )
        }
        from tools.topics import expand

        aliases = expand(a.query)
        query = set(plain(a.query).split()) - set(
            "the a an can with for how to does my is who and what to us i on this you these why be are".split()
        )

        def boost(title):
            txt = plain(title)
            return 0.12 * len(set(txt.split()) & query) + 0.38 * any(
                plain(s) in txt for s in aliases
            )

        if BIN.is_file() and VECS.is_file():
            weighted = [
                (score + boost(options[sid]["title"]), sid)
                for sid, score in rank(a.query)
                if sid in options
            ]
        else:
            print("Matching title words and topic aliases. Optional macOS vectors are absent.")
            weighted = [
                (score, sid) for sid, row in options.items()
                if (score := boost(row["title"])) > 0
            ]
        rows = (options[sid] for score, sid in sorted(weighted, reverse=True))
    else:
        if a.missing:
            where += " AND s.local=0"
        rows = c.execute(
            """SELECT * FROM study_sermons s WHERE s.title LIKE ?"""
            + where
            + """
            ORDER BY s.local DESC,s.duration DESC,s.title,s.id""",
            ("%" + a.query + "%", *params),
        )
    seen = set()
    for r in rows:
        key = r["preacher"].lower() if a.diverse else r["id"]
        if key in seen:
            continue
        seen.add(key)
        display(r)
        if len(seen) >= a.limit:
            break
    return len(seen)


def status(c, a):
    def one(sql):
        return c.execute(sql).fetchone()[0]

    from tools.snapshot import MANIFEST

    print("Library release", MANIFEST["tag"])
    print("KJV verses", one("SELECT count(*) FROM verses"))
    print("Archive entries", one("SELECT count(*) FROM main.sermons"))
    print("Supplemental entries", one("SELECT count(*) FROM supplement.sermons"))
    print("Total entries", one("SELECT count(*) FROM study_sermons"))
    print("Without a transcript link", one("SELECT count(*) FROM study_sermons WHERE vtt_url IS NULL"))
    print(
        "Caption links excluded",
        one("SELECT count(*) FROM study_sermons WHERE excluded IS NOT NULL AND vtt_url IS NOT NULL"),
    )
    print(
        "Searchable captions including copies",
        one("SELECT count(*) FROM study_sermons WHERE local=1 AND excluded IS NULL"),
    )
    print(
        "Withheld after quality checks",
        one("SELECT count(*) FROM study_sermons WHERE issue IS NOT NULL AND excluded IS NULL"),
    )
    print(
        "Pending or failed captions",
        one(
            "SELECT count(*) FROM study_sermons WHERE local=0 AND vtt_url IS NOT NULL AND excluded IS NULL AND issue IS NULL"
        ),
    )
    print(
        "Distinct indexed transcripts",
        one(
            "SELECT count(*) FROM study_sermons WHERE local=1 AND duplicate_of IS NULL AND excluded IS NULL"
        ),
    )
    print("Indexed passages", sum(one(f"SELECT count(*) FROM {db}passages") for db in supplements.INDEXES))
    print("Candidate Scripture links", sum(one(f"SELECT count(*) FROM {db}refs") for db in supplements.INDEXES))
    if a.by_source:
        for r in c.execute("""SELECT preacher,count(*),sum(local),sum(duplicate_of IS NOT NULL) FROM study_sermons
            WHERE excluded IS NULL GROUP BY preacher ORDER BY sum(local) DESC"""):
            print(f"{r[2]:5}/{r[1]:5}   {r[0]}  ({r[3]} copies)")
    return 1


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    from tools.claims.reader import register

    register(sub)
    sub.add_parser("start", help="Check the original project for sermon updates and prepare this chat")
    setup = sub.add_parser("setup", help="Download and verify the pinned search library once")
    setup.add_argument("--from-dir", help="Use previously downloaded release parts instead")
    setup.add_argument("--repair", action="store_true",
                       help="Reinstall the active release and keep the old library in a backup")
    sub.add_parser("verify", help="Check all files against the active release")
    for cmd, help_, fn in [
        ("read", "Print a KJV chapter, verse or range", scripture),
        ("find", "Search the KJV", find),
        ("locate", "Rank compact sermon leads by keywords, topic and Scripture", locate),
        ("search", "Search timed sermon passages by words", search),
        ("verse", "Find possible sermon references to a passage", verse),
        ("titles", "Look up a sermon, including uncaptioned recordings", browse),
        ("related", "Match title words and topics, with optional macOS vectors", browse),
        ("context", "Read original captions around a timestamp or between timestamps", context),
        ("status", "Show local coverage", status),
        ("label", "Inspect a recording’s original and corrected labels", None),
        ("outline", "Trace possible verses through a single sermon", None),
        ("review", "List uncertain labels and evidence gaps", review),
        ("vectors", "Build local semantic title search on macOS", None),
        ("topics", "Browse the doctrinal concordance", None),
    ]:
        p = sub.add_parser(cmd, help=help_)
        p.set_defaults(fn=fn)
        if cmd == "review":
            p.add_argument("query", nargs="?", default="")
            p.add_argument("-n", "--limit", type=int, default=10)
            continue
        if cmd in ("outline", "label"):
            p.add_argument("id")
            continue
        if cmd in ("status", "vectors", "context"):
            if cmd == "status":
                p.add_argument("--by-source", action="store_true")
            if cmd == "context":
                p.add_argument("id")
                p.add_argument("start")
                p.add_argument("end", nargs="?")
                p.add_argument(
                    "--around", type=int, default=120, help="seconds each side, default 120"
                )
            continue
        p.add_argument("query", nargs="?" if cmd in ("titles", "topics", "locate") else None, default="")
        if cmd == "locate":
            p.add_argument("--reference", help="KJV passage to search alongside the words")
            p.add_argument("--subject", help="Include concordance phrases for this subject")
            p.add_argument("--same-block", action="store_true",
                           help="Require the indexed reference and search terms in one caption block")
        if cmd in ("read", "topics"):
            continue
        p.add_argument("-n", "--limit", type=int, default=6)
        if cmd in ("find", "search"):
            mode = p.add_mutually_exclusive_group()
            mode.add_argument("--phrase", action="store_true")
            mode.add_argument("--any", action="store_true", help="match any word")
        if cmd == "find":
            continue
        p.add_argument("--preacher")
        p.add_argument("--title")
        p.add_argument("--id")
        p.add_argument(
            "--full", action="store_true", help="at least 20 min and outside clip folders"
        )
        p.add_argument("--diverse", action="store_true", help="one hit per archive speaker label")
        if cmd == "titles":
            p.add_argument("--missing", action="store_true")
        if cmd == "locate":
            grouping = p.add_mutually_exclusive_group()
            grouping.add_argument(
                "--all", action="store_true", help="allow distinct times in one sermon (default)"
            )
            grouping.add_argument(
                "--spread", dest="all", action="store_false",
                help="show at most one lead per recording",
            )
            p.set_defaults(all=True)
        elif cmd in ("verse", "search"):
            p.add_argument("--all", action="store_true", help="allow several results per sermon")
    a = parser.parse_args()
    if getattr(a, "id", None) is not None:
        validate_sermon_id(a.id)
    if a.command == "context":
        context_times(a)
    # Reject invalid invocations before a first-run download or update check.
    if not 1 <= getattr(a, "limit", 1) <= 1000:
        raise ValueError("Choose a limit from 1 to 1000.")
    if a.command == "locate" and not (a.query.strip() or a.subject or a.reference):
        raise ValueError("Supply keywords, --subject or --reference to locate a sermon moment.")
    if a.command == "locate" and a.same_block and not (a.reference and (a.query.strip() or a.subject)):
        raise ValueError("--same-block needs --reference and either keywords or --subject.")
    from tools import updates

    if a.command == "start":
        return updates.start()
    if a.command == "setup":
        return updates.setup(a.from_dir, repair=a.repair)
    updates.prepare(study=a.command not in ("status", "verify", "vectors"))
    if a.command == "verify":
        from tools.snapshot import verify

        return verify()
    if getattr(a, "claim_tool", False):
        from tools.claims.reader import execute

        return execute(a)
    if a.command in ("label", "outline"):
        c = supplements.attach(connect())
        r = select_sermon(c, a.id)
        if a.command == "label":
            label(r["id"])
        else:
            outline(c, r)
        c.close()
        return
    if a.command == "vectors":
        from tools.semantic import build

        build()
        return
    if a.command == "topics":
        from tools.topics import show

        show(a.query)
        return
    c = connect()
    if a.command not in ("read", "find"):
        supplements.attach(c)
    if not a.fn(c, a):
        print("No matches in the current index. Check coverage, other wording or related chapters.")
    c.close()


if __name__ == "__main__":
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")
    try:
        main()
    except BrokenPipeError:
        pass
    except (ValueError, sqlite3.Error, OSError, subprocess.CalledProcessError) as e:
        raise SystemExit(str(e))
