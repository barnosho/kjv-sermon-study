"""Look up evidence for a label or follow a sermon's Scripture references."""

from __future__ import annotations

import json
from itertools import chain

from tools import supplements
from tools.core import LIB, catalog, clock, norm


def read_labels(review=False):
    path = LIB / ("review.jsonl" if review else "labels.jsonl")
    if not path.exists():
        return []
    with path.open(encoding="utf-8") as f:
        for line in f:
            yield json.loads(line)


def review(c, a):
    n = 0
    for x in read_labels(True):
        if a.query and norm(a.query) not in norm(str(x)):
            continue
        print(x["id"], x["preacher"], "·", x["title"], "—", ", ".join(x["flags"]))
        n += 1
        if n >= a.limit:
            break
    return n


def label(sid):
    row = next((x for x in read_labels() if x["id"] == sid), None)
    r = next((x for x in chain(supplements.catalog(), catalog()) if x["id"] == sid), None)
    print(json.dumps({"project": row, "archive": r}, ensure_ascii=False, indent=2))
    return 1


def outline(c, s):
    if not s["local"]:
        raise ValueError("This recording has no usable transcript.")
    sid = s["duplicate_of"] or s["id"]
    names = dict(c.execute("SELECT DISTINCT book_id,book FROM verses"))
    passages = {}
    prefix = "supplement." if c.execute(
        "SELECT 1 FROM supplement.sermons WHERE id=?", (sid,)
    ).fetchone() else "main."
    for start, book, ch, v, kind in c.execute(
        f"""SELECT p.start,r.book_id,r.chapter,r.verse,r.kind FROM {prefix}refs r
         JOIN {prefix}passages p ON p.id=r.passage WHERE p.sermon=? ORDER BY p.start,r.book_id,r.chapter,r.verse""",
        (sid,),
    ):
        ref = names[book] + " " + str(ch) + (":" + str(v) if v else "")
        if kind == "wording":
            ref += "*"
        passages.setdefault(start, []).append(ref)
    print(s["preacher"], "·", s["title"])
    print("Approximate sections. An asterisk marks a KJV wording match. Verify in context.")
    for start, refs in passages.items():
        print(clock(start), "  " + ", ".join(refs))
    return len(passages)


def reviewed(c, b, ch, lo, hi, where, params):
    import csv

    from tools.core import (
        ROOT,
        book_names,
        caption_path,
        parse_ref,
        read_caption,
        timecode,
    )

    books = book_names(c.execute("SELECT DISTINCT book_id,book FROM verses"))
    with (ROOT / "curation" / "links.tsv").open(encoding="utf-8") as f:
        for x in csv.DictReader(f, delimiter="\t"):
            book, chapter, l, h = parse_ref(x["reference"], books)
            if book != b or chapter != ch or l > hi or h < lo:
                continue
            r = c.execute(
                "SELECT * FROM study_sermons s WHERE s.id=? AND s.local=1 AND s.excluded IS NULL" + where,
                (x["id"], *params),
            ).fetchone()
            if r is None:
                continue
            t = timecode(x["at"])
            excerpt = " ".join(
                body for a, u, body in read_caption(caption_path(x["id"])) if a < t + 24 and u > t
            )
            yield dict(
                dict(r),
                start=t,
                sample=excerpt[:300],
                evidence="reviewed study · doctrine/" + x["study"] + ".md",
            )
