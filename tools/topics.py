"""Read the topical concordance. These labels never assert anyone's position."""

from __future__ import annotations

import csv
import json
import re

from tools import supplements
from tools.core import LIB, ROOT, clock, connect, norm

SOURCE = ROOT / "curation" / "topics.tsv"
MAP = LIB / "topics.json"


def topic_map():
    if not MAP.is_file():
        raise ValueError("Missing topic map. Check python3 bible.py verify.")
    data = json.loads(MAP.read_text(encoding="utf-8"))
    # A fork can add search aliases without replacing the installed topic index.
    if SOURCE.is_file():
        with SOURCE.open(encoding="utf-8-sig", newline="") as f:
            for row in csv.DictReader(f, delimiter="\t"):
                name = row["topic"]
                terms = row["terms"].split("|")
                if name in data:
                    data[name]["terms"] = list(dict.fromkeys(data[name]["terms"] + terms))
                else:
                    data[name] = dict(row, terms=terms, passages=row["passages"].split("|"))
    return data


def topics():
    return topic_map().values()


def expand(q):
    text = " " + re.sub("[^a-z0-9]+", " ", q.lower()) + " "
    related = []
    for t in topics():
        if any(
            " " + re.sub("[^a-z0-9]+", " ", s.lower()) + " " in text
            for s in t["terms"] + [t["topic"]]
        ):
            related.extend(t["terms"] + [t["topic"]])
    return list(dict.fromkeys(related))


def show(q):
    data = topic_map()
    c = supplements.attach(connect())
    cached = c.execute("SELECT value FROM supplement.meta WHERE key='topics'").fetchone()
    for name, matches in json.loads(cached[0]).items():
        if name in data and "matches" in data[name]:
            data[name]["matches"].extend(matches)
            data[name]["matches"].sort(key=lambda m: (-m[1], m[0]))
    found = 0
    for name, t in data.items():
        if q and not any(norm(q) in norm(term) for term in [name] + t["terms"] + t["passages"]):
            continue
        found += 1
        if "matches" not in t:
            print(f'{name}  ·  local subject, use locate --subject "{name}"')
            continue
        print(f"{name}  ·  {len(t['matches'])} candidate recordings")
        if not q:
            continue
        if t["study"]:
            print("  Read doctrine/" + t["study"] + ".md")
        print("  " + ", ".join(t["passages"]))
        seen = set()
        for sid, _, start, n, k in t["matches"]:
            row = c.execute(
                "SELECT * FROM study_sermons WHERE id=? AND local=1 AND excluded IS NULL", (sid,)
            ).fetchone()
            if not row or row["preacher"] in seen or row["duration"] < 1200:
                continue
            print(
                f"  {sid} @ {clock(start)}  {row['preacher']} · {row['title']}  ({n} matching sections, {k} passage links)"
            )
            seen.add(row["preacher"])
            if len(seen) >= 5:
                break
    if not found:
        print("No mapped subject. Search the full sermons with python3 bible.py search instead.")
    c.close()
