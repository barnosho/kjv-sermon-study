"""Read-only study library. All managed data paths are relative to this project."""

from __future__ import annotations

import csv
import gzip
import html
import json
import math
import re
import sqlite3
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
LIB = ROOT / "library"
DB = LIB / "study.sqlite3"
KJV = ROOT / "scripture" / "kjv.tsv"
CAT = LIB / "catalog.jsonl"
SCHEMA_VERSION = 1


def connect(path=DB):
    if not path.is_file():
        raise SystemExit("Install the study library with python3 bible.py setup")
    con = sqlite3.connect(path.as_uri() + "?mode=ro", uri=True, timeout=30)
    con.row_factory = sqlite3.Row
    try:
        version = con.execute("SELECT value FROM meta WHERE key='version'").fetchone()
    except sqlite3.Error:
        con.close()
        raise
    if version is None or version[0] != str(SCHEMA_VERSION):
        con.close()
        raise SystemExit(
            "The search index schema has changed. Install the matching snapshot in a fresh checkout."
        )
    return con


def verses(path=KJV):
    with path.open(encoding="utf-8-sig", newline="") as source:
        for r in csv.DictReader(source, delimiter="\t"):
            yield int(r["book_id"]), r["book"], int(r["chapter"]), int(r["verse"]), r["text"]


def caption_path(sid):
    if not re.fullmatch("[a-f0-9]{16}", sid):
        raise ValueError("Invalid sermon ID")
    return LIB / "captions" / sid[:2] / (sid + ".vtt.gz")


def catalog():
    if CAT.is_file():
        with CAT.open(encoding="utf-8") as f:
            for line in f:
                yield json.loads(line)


def timecode(s):
    if not re.fullmatch(r"\d+(?::[0-5]?\d){0,2}(?:[.,]\d+)?", s):
        raise ValueError("Use seconds, mm:ss or hh:mm:ss")
    t = 0.0
    for part in s.replace(",", ".").split(":"):
        t = t * 60 + float(part)
    if not math.isfinite(t):
        raise ValueError("Timestamp is too large.")
    return t


def clock(n):
    m, s = divmod(int(n), 60)
    h, m = divmod(m, 60)
    return (f"{h}:" if h else "") + f"{m:02}:{s:02}"


TIME = re.compile(r"(?m)^\s*((?:\d+:)?\d+:\d+[.,]\d+)\s*-->\s*((?:\d+:)?\d+:\d+[.,]\d+)[^\n]*\n")
TAG = re.compile(r"<[^>]+>")


def cues(raw):
    """WebVTT, including numbered cues, multi-line captions and hour fields."""
    raw = raw.replace("\r\n", "\n").replace("\r", "\n")
    ends = list(TIME.finditer(raw))
    last = None
    for i, m in enumerate(ends):
        start, stop = map(timecode, m.groups())
        body = (
            raw[m.end() : ends[i + 1].start() if i + 1 < len(ends) else None]
            .split("\n\n", 1)[0]
            .strip()
        )
        body = html.unescape(TAG.sub("", body))
        body = " ".join(body.split())
        if not body or stop <= start:
            continue
        if last and last[2] == body and start < last[1]:
            continue
        last = (start, stop, body)
        yield last


def read_caption(path):
    with gzip.open(path, "rt", encoding="utf-8-sig", errors="replace") as f:
        return list(cues(f.read()))


def norm(s):
    return re.sub("[^a-z0-9]", "", s.lower())


def book_names(rows):
    names = {}
    for i, b, *_ in rows:
        names[norm(b)] = i
        if b[0].isnumeric():
            for n in (["1st", "first", "i"], ["2nd", "second", "ii"], ["3rd", "third", "iii"])[
                int(b[0]) - 1
            ]:
                names[n + norm(b[1:])] = i
    names.update(
        psalm=19,
        ps=19,
        psa=19,
        jn=43,
        mt=40,
        matt=40,
        mk=41,
        lk=42,
        songofsongs=22,
        canticles=22,
        rom=45,
        gen=1,
        ex=2,
        rev=66,
        revelations=66,
        heb=58,
        eph=49,
        jas=59,
        gal=48,
        **{"1cor": 46, "2cor": 47, "1jn": 62, "2jn": 63, "3jn": 64},
    )
    return names


def parse_ref(s, books):
    m = re.fullmatch(
        r"([a-zA-Z0-9.\s]+?)(\d{1,3})(?:\s*:\s*(\d{1,3})(?:\s*[-–]\s*(\d{1,3}))?)?",
        s.strip(),
    )
    if not m or norm(m[1]) not in books:
        raise ValueError("Give a book and chapter, e.g. Romans 4 or 1 John 5:11-13")
    lo = int(m[3] or 1)
    hi = int(m[4] or m[3] or 999)
    # 999 marks a chapter lookup and must never be accepted as an explicit verse.
    if not 0 < lo <= hi or int(m[2]) < 1 or (m[3] and hi == 999):
        raise ValueError("Invalid reference range")
    return books[norm(m[1])], int(m[2]), lo, hi
