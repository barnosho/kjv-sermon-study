"""Read-only retrieval and local study reports for the sermon argument index."""

from __future__ import annotations

import csv
import json
import re
from collections import Counter
from contextlib import closing
from functools import lru_cache
from urllib.parse import quote

from tools import supplements
from tools.claims.mining import LEADS, RELATIONS
from tools.claims.store import REPORT, db, ref_info, stamp
from tools.core import clock

KINDS = ("teaching", "interpretation", "application", "objection", "rebuttal", "qualification")


@lru_cache(maxsize=1)
def shared_phrases():
    pairs = {}
    path = REPORT / "shared-wording.tsv"
    if path.exists():
        with path.open(encoding="utf-8-sig", newline="") as f:
            for pair in csv.DictReader(f, delimiter="\t"):
                left, right = pair["id"], pair["candidate_id"]
                pairs.setdefault(left, []).append(right)
                pairs.setdefault(right, []).append(left)
    return pairs


def related_warning(sid):
    other = shared_phrases().get(sid)
    if other:
        return (
            "Substantial shared wording with "
            + ", ".join(other)
            + ". Check before counting these as independent witnesses."
        )
    return ""


def focused_sections(c):
    if not c.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='focus'").fetchone():
        return {}
    return {
        r[0]: r[1:]
        for r in c.execute(
            """SELECT f.sid,count(*),count(r.sid),
                      sum(r.sid IS NULL AND j.stage NOT IN ('held','gap')),
                      sum(j.stage='held'),sum(j.stage='gap')
               FROM focus f JOIN jobs j ON j.sid=f.sid AND j.lo=f.lo
               LEFT JOIN results r ON r.sid=f.sid AND r.lo=f.lo AND r.phase='reader'
               GROUP BY f.sid"""
        )
    }


def statistics(c, focus=None):
    if focus is None:
        focus = focused_sections(c)
    selected = []
    if focus:
        total, saved, remaining, held, gap = map(sum, zip(*focus.values()))
        selected.append(
            f"Focused sections • {saved:,} / {total:,} first readings saved • "
            f"{remaining:,} first passes remaining • {held:,} held • {gap:,} without words"
        )
    summary = Counter(dict(c.execute("SELECT stage,count(*) FROM jobs GROUP BY stage")))
    source = Counter(
        dict(c.execute("SELECT availability,count(*) FROM sources GROUP BY availability"))
    )
    counts = Counter(dict(c.execute("SELECT status,count(*) FROM arguments GROUP BY status")))
    started, done, indexed, fully_read = (
        c.execute("""SELECT count(*),sum(finished),sum(covered),sum(already) FROM (
       SELECT sid,min(stage='done') finished,min(stage IN ('indexed','done')) covered,
       min(stage IN ('extracted','indexed','done','held') AND EXISTS
       (SELECT 1 FROM results r WHERE r.sid=j.sid AND r.lo=j.lo AND r.phase='reader')) already
       FROM jobs j GROUP BY sid HAVING max(stage NOT IN ('queued','deferred'))=1)""").fetchone()
    )
    return [
        *selected,
        f"Recordings • {source['available']:,} distinct texts • {started:,} started • {fully_read or 0:,} read throughout • {indexed or 0:,} indexed or checked throughout • {done or 0:,} checked throughout",
        f"All sections • {sum(summary.values()):,} total • {summary['deferred']:,} deferred (captions searchable) • {summary['queued']:,} awaiting first pass • {summary['extracted']:,} awaiting second pass • {summary['indexed']:,} indexed • {summary['done']:,} checked • {summary['held']:,} held • {summary['gap']:,} without words",
        f"Arguments • {counts['checked']:,} checked • {counts['anchored']:,} anchored • {counts['draft']:,} draft • {counts['needs review']:,} need review",
    ]


def resolve(c, sid):
    if not re.fullmatch("[0-9a-f]{4,16}", sid):
        raise ValueError("Enter an ID of 4 to 16 lowercase hex characters.")
    rows = c.execute("SELECT * FROM sources WHERE id GLOB ?", (sid + "*",)).fetchmany(2)
    if len(rows) != 1:
        raise ValueError("Unknown or ambiguous recording ID.")
    r = rows[0]
    if r["availability"] == "exact text copy":
        raise ValueError(
            f"Exact text copy. Use {r['alias']} with that recording’s own labels and times."
        )
    if r["availability"] != "available":
        raise ValueError(r["availability"] + ". See arguments/GAPS.md or bible.py label.")
    return r


@lru_cache(maxsize=16384)
def parsed(citation):
    return ref_info(citation)[:4]


def overlaps(target, refs):
    b, ch, l, h = target
    for v in json.loads(refs):
        bb, cc, i, j = parsed(v)
        if b == bb and (not ch or (ch == cc and (h == 999 or (j != 999 and i <= h and j >= l)))):
            return True
    return False


def fts(q):
    words = re.findall(r"[^\W_]+", q)
    if not words:
        raise ValueError("Search for a word or phrase.")
    return " AND ".join('"' + w + '"' for w in words)


def url(r, t):
    return (
        quote(supplements.timed_url(r["url"], t), safe=":/%?&=+-._~#")
        if r["url"]
        else quote(r["vtt_url"], safe=":/%?&=+-._~")
    )


def clean(x):
    return (
        " ".join(x.split())
        .replace("|", r"\|")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
        .replace("[", r"\[")
        .replace("]", r"\]")
    )


def output_fields(r):
    for title, val in [
        ("Position", r["claim"]),
        ("Grounds", r["grounds"]),
        ("Reasoning", r["reasoning"]),
        ("Objection", r["objection"]),
        ("Response", r["reply"]),
        ("KJV references", ", ".join(json.loads(r["refs"]))),
        ("Caution", r["caution"]),
    ]:
        if val:
            yield (
                (
                    "Reported objection"
                    if title == "Position" and r["kind"] == "objection"
                    else title
                ),
                clean(val),
            )


def topic_terms(q):
    from tools.topics import topics

    choices = list(topics())
    labels = [t for t in choices if t["topic"].casefold() == q.casefold()]
    if not labels:
        labels = [t for t in choices if q.casefold() in t["topic"].casefold()]
    if len(labels) != 1:
        raise ValueError("Choose a single subject from python3 bible.py topics")
    return labels[0]


def as_phrases(t):
    return (
        "("
        + " OR ".join(
            '"' + x.replace('"', '""') + '"' for x in dict.fromkeys(t["terms"] + [t["topic"]])
        )
        + ")"
    )


def search(c, a):
    leads = a.command == "leads"
    params = []
    where = []
    joins = ""
    if leads:
        if not LEADS.is_file():
            raise ValueError("Reasoning index missing. Follow the setup instructions in README.md.")
        c.execute("ATTACH DATABASE ? AS e", (LEADS.as_uri() + "?mode=ro",))
        joins = "e.moves a JOIN sources s ON s.id=a.sid JOIN e.scan sc ON sc.id=s.id AND sc.digest=s.digest"
        idx = "move_search"
        order = "s.id,a.pivot"
        print(
            "Unverified caption matches. Read the surrounding speech to identify the view and who holds it."
        )
    else:
        joins = "arguments a JOIN sources s ON s.id=a.sid"
        idx = "search"
        order = "CASE a.status WHEN 'checked' THEN 0 WHEN 'anchored' THEN 1 WHEN 'draft' THEN 2 ELSE 3 END,s.id,a.start,a.id"
    if a.id:
        where.append("a.sid=?")
        params.append(resolve(c, a.id)["id"])
    if a.preacher:
        where.append("instr(lower(s.preacher),lower(?))>0")
        params.append(a.preacher)
    if not leads and a.speaker:
        where.append("instr(lower(coalesce(nullif(a.speaker,''),s.preacher)),lower(?))>0")
        params.append(a.speaker)
    if a.full:
        where.append("s.kind='recording' AND s.duration>=1200")
    for attr in ["relation"] if leads else ["status", "kind"]:
        if getattr(a, attr, None):
            where.append("a." + attr + "=?")
            params.append(getattr(a, attr))
    if a.query or a.subject:
        joins += " JOIN " + ("e." if leads else "") + idx + " ON " + idx + ".rowid=a.id"
        parts = [fts(a.query)] if a.query else []
        if a.subject:
            subject = topic_terms(a.subject)
            parts.append(as_phrases(subject))
            print("Concordance terms • " + subject["topic"] + " • wording matches only")
        where.append(idx + " MATCH ?")
        params.append(" AND ".join(parts))
        order = (
            idx + ".rank," + order if leads else order.replace("END,s.id", "END,search.rank,s.id")
        )
    if not leads and a.reference:
        target = parsed(a.reference)
        c.create_function("intersects", 1, lambda text: overlaps(target, text), deterministic=True)
        where.append("intersects(a.refs)")
    query = "SELECT a.*,s.preacher,s.title,s.flags,s.url,s.vtt_url,s.kind AS media FROM " + joins
    if where:
        query += " WHERE " + " AND ".join(where)
    count = 0
    for r in c.execute(query + " ORDER BY " + order + " LIMIT ?", (*params, a.limit)):
        count += 1
        print(
            f"\n{r['sid']}  {clock(r['start'])}–{clock(r['stop'])}   {r['preacher']} · {r['title']}  [{r['media']}]"
        )
        warning = related_warning(r["sid"])
        if warning:
            print(warning)
        if json.loads(r["flags"]):
            print("Recording flags • " + ", ".join(json.loads(r["flags"])))
        if leads:
            print(r["relation"], "•", r["before_text"], "[" + r["connector"] + "]", r["after_text"])
            print(
                url(r, r["pivot"])
                if r["url"]
                else f"Captions only · {clock(r['pivot'])} · {r['vtt_url']}"
            )
        else:
            print(
                f"{r['status']} • {r['kind']} • {r['topic']} • voice: {r['speaker'] or r['preacher']}"
            )
            for title, val in output_fields(r):
                print("  " + title + " • " + val)
            print(
                url(r, r["marker"])
                if r["url"]
                else f"Captions only · {clock(r['marker'])} · {r['vtt_url']}"
            )
    if not count:
        print("No matches here. Check argument-status and search the original captions.")
    return count


def dossier(c, sid):
    s = resolve(c, sid)
    sid = s["id"]
    jobs = list(c.execute("SELECT * FROM jobs WHERE sid=? ORDER BY lo", (sid,)))
    items = list(c.execute("SELECT * FROM arguments WHERE sid=? ORDER BY start,id", (sid,)))
    lines = [
        f"# {clean(s['title'])}",
        "",
        f"**{clean(s['preacher'])}** · {s['kind']} · {clock(s['duration'])} · `{sid}`",
        "",
        f"{len(items)} arguments · {sum(x['status'] == 'anchored' for x in items)} anchored · "
        f"{sum(x['status'] == 'checked' for x in items)} checked · {len(jobs)} sections · "
        f"{sum(j['stage'] == 'indexed' for j in jobs)} indexed · "
        f"{sum(j['stage'] == 'done' for j in jobs)} checked · "
        f"{sum(j['stage'] == 'deferred' for j in jobs)} deferred · {stamp()}",
        "",
        "Anchored arguments passed automated evidence checks. Checked arguments also received a second reading.",
        "",
        "These are paraphrases. "
        + (
            "Time links open the source at a matching cue. "
            if s["url"]
            else "Only a caption link is available. Look up each matching cue by time. "
        )
        + "An objection may be quoted or hypothetical. Check the voice and response before attributing a view.",
        "",
        (f"[Recording]({url(s, 0)}) · " if s["url"] else "Captions only · ")
        + f"[Publisher captions]({s['vtt_url']})",
        "",
    ]
    warning = related_warning(sid)
    if warning:
        lines += ["**Possible overlap**  " + warning, ""]
    if json.loads(s["flags"]):
        lines += ["**Recording flags**  " + ", ".join(json.loads(s["flags"])), ""]
    seen = set()
    for j in jobs:
        lines += [f"## {clock(j['lo'])}–{clock(j['hi'])} · {j['stage']}", ""]
        r = c.execute(
            """SELECT payload FROM results WHERE sid=? AND lo=? AND phase='reader'""",
            (sid, j["lo"]),
        ).fetchone()
        if r:
            data = json.loads(r[0])
            for title, txt in [
                ("Reader", data["scope"]),
                ("Audit", data.get("audit", {}).get("assessment", "")),
            ]:
                if txt and txt not in seen:
                    lines += [f"*{title}*  " + clean(txt), ""]
                    seen.add(txt)
        if j["detail"]:
            lines += ["**Review note**  " + clean(j["detail"]), ""]
        for n, x in enumerate(items, 1):
            if x["lo"] != j["lo"]:
                continue
            span = f"{clock(x['start'])}–{clock(x['stop'])}"
            label = (
                f"[{span}]({url(s, x['marker'])})"
                if s["url"]
                else f"{span} · cue {clock(x['marker'])}"
            )
            lines += [
                f"### {n}. {clean(x['topic'])}",
                "",
                f"{label} · {x['kind']} · {x['status']} · {clean(x['speaker'] or s['preacher'])}",
                "",
            ]
            for title, val in output_fields(x):
                lines += [f"**{title}**  {val}", ""]
    return "\n".join(lines) + "\n"


def register(sub):
    sub.add_parser("argument-status", help="Coverage of argument extraction and review")
    p = sub.add_parser("dossier", help="Chronological argument notes for one recording")
    p.add_argument("id")
    for cmd, desc in [
        ("arguments", "Search structured arguments, with draft and review status"),
        ("leads", "Look up unverified indicators of reasoning across all captions"),
    ]:
        p = sub.add_parser(cmd, help=desc)
        p.add_argument("query", nargs="?", default="")
        p.add_argument("--id")
        p.add_argument("--subject", help="Use terms for a topic from the doctrinal concordance")
        p.add_argument("--preacher", help="Filter by the recording label")
        p.add_argument("--full", action="store_true")
        p.add_argument("-n", "--limit", type=int, default=5)
        if cmd == "arguments":
            p.add_argument("--speaker", help="Filter by the voice credited for each entry")
            p.add_argument(
                "--reference",
                help="Find explicit verse ranges, whole chapters or books. A verse query omits chapter-only links.",
            )
            p.add_argument("--status", choices=["checked", "anchored", "draft", "needs review"])
            p.add_argument("--kind", choices=KINDS)
        else:
            p.add_argument("--relation", choices=RELATIONS)
    for k in ("arguments", "leads", "argument-status", "dossier"):
        sub.choices[k].set_defaults(claim_tool=True)


def execute(a):
    if not 1 <= getattr(a, "limit", 1) <= 1000:
        raise ValueError("Use a limit from 1 to 1000.")
    with closing(db()) as c:
        c.execute("BEGIN")
        if a.command == "argument-status":
            print("\n".join(statistics(c)))
        elif a.command == "dossier":
            print(dossier(c, a.id))
        else:
            search(c, a)
