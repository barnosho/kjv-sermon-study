"""Open the published argument index and resolve KJV references."""

import re
import sqlite3
import time
from functools import lru_cache

from tools.core import LIB, ROOT, book_names, connect, parse_ref

DB = LIB / "arguments" / "arguments.sqlite3"
REPORT = ROOT / "arguments"


def stamp():
    return time.strftime("%Y-%m-%d %H:%M:%S UTC", time.gmtime())


def db():
    if not DB.is_file():
        raise ValueError("Argument index missing. Follow the setup instructions in README.md.")
    c = sqlite3.connect(DB.as_uri() + "?mode=ro", uri=True, timeout=45)
    c.execute("PRAGMA query_only=ON")
    c.row_factory = sqlite3.Row
    return c


@lru_cache(maxsize=1)
def refs():
    c = connect()
    names = book_names(c.execute("SELECT DISTINCT book_id,book FROM verses"))
    bound = {
        (r[0], r[1]): r[2]
        for r in c.execute("SELECT book_id,chapter,max(verse) FROM verses GROUP BY book_id,chapter")
    }
    titles = dict(c.execute("SELECT DISTINCT book_id,book FROM verses"))
    c.close()
    return names, bound, titles


def ref_info(s):
    if not isinstance(s, str) or not re.fullmatch(
        r"[a-zA-Z0-9. ]+(?:\s*:\s*[0-9]+(?:\s*[-–]\s*[0-9]+)?)?", s.strip()
    ):
        raise ValueError("Malformed Scripture reference")
    names, bound, titles = refs()
    namekey = re.sub("[^a-z0-9]", "", s.lower())
    if namekey in names:
        b = names[namekey]
        return b, 0, 0, 0, titles[b]
    b, ch, l, h = parse_ref(s, names)
    if (b, ch) not in bound or (h == 999 and ":" in s) or (h != 999 and bound[b, ch] < h):
        raise ValueError("No KJV range " + s)
    return (
        b,
        ch,
        l,
        h,
        titles[b] + " " + str(ch) + (f":{l}" + (f"-{h}" if h != l else "") if h != 999 else ""),
    )
