"""Read the supplemental channel index alongside the archive in the pinned snapshot."""

from __future__ import annotations

import json
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from tools.core import LIB

# Passage IDs and FTS row IDs are local to each database.
INDEXES = ("main.", "supplement.")
DIRECTORY = LIB / "supplements"
CATALOG = DIRECTORY / "catalog.jsonl"
INDEX = DIRECTORY / "study.sqlite3"


def catalog():
    if CATALOG.is_file():
        with CATALOG.open(encoding="utf-8") as source:
            for line in source:
                if line.strip():
                    yield json.loads(line)


def timed_url(url, offset):
    if offset is None:
        return url
    parts = urlsplit(url)
    host = (parts.hostname or "").lower()
    if host in {
        "youtube.com", "www.youtube.com", "m.youtube.com", "youtu.be",
        "nifb.app", "www.nifb.app", "videohaven.com", "www.videohaven.com",
        "godresource.com", "www.godresource.com",
    }:
        args = [(k, v) for k, v in parse_qsl(parts.query, keep_blank_values=True)
                if k not in {"t", "start"}]
        args.append(("start" if host.endswith("videohaven.com") else "t", str(int(offset))))
        return urlunsplit(parts._replace(query=urlencode(args), fragment=""))
    return url.partition("#")[0] + "#t=" + str(int(offset))


def attach(c):
    """Expose one catalog while keeping both underlying databases read-only."""
    c.execute("ATTACH DATABASE ? AS supplement", (INDEX.as_uri() + "?mode=ro",))
    c.execute("""CREATE TEMP VIEW study_sermons AS
                 SELECT * FROM main.sermons UNION ALL SELECT * FROM supplement.sermons""")
    return c
