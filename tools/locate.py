"""Short, on-demand pointers into the existing caption and KJV indexes."""

import re
import unicodedata
from collections import defaultdict
from contextlib import closing
from itertools import zip_longest

from tools import supplements


def phrases(text):
    """Four consecutive words, without crossing verse boundaries."""
    words = re.findall(r"[^\W_]+", text.casefold())
    return zip(words, words[1:], words[2:], words[3:])


def neighboring_verses(c, passage, words, refs):
    """Rescue caption hits that quote the text but only index a neighboring verse."""
    b, ch, lo, hi, rows = passage
    missing = {(w["id"], w["start"]) for w in words} - {(r["id"], r["start"]) for r in refs}
    if not missing:
        return set()
    wording = {p for row in rows for p in phrases(row["text"])}
    hits = set()
    for db in supplements.INDEXES:
        # Verse zero is a chapter mention, never a neighbor of verse one.
        candidates = c.execute(
            f"""SELECT p.sermon,p.start,p.body FROM {db}refs r
            JOIN {db}passages p ON p.id=r.passage
            WHERE r.book_id=? AND r.chapter=? AND r.verse IN (?,?) AND r.verse>0""",
            (b, ch, lo - 1, hi + 1),
        )
        for sid, t, body in candidates:
            if (sid, t) in missing and not wording.isdisjoint(phrases(body)):
                hits.add((sid, t))
    return hits


def caption_terms(body, terms):
    """Return the forms actually present, requiring every query term in the caption."""
    # SQLite's unicode61 tokenizer ignores accents in Latin text.
    words = {}
    for word in re.findall(r"[^\W_]+", body.casefold()):
        words.setdefault(unaccent(word), set()).add(word)
    found = set()
    for term in terms:
        term = unaccent(term)
        variants = {term}
        if len(term) >= 4:
            variants.update(term + suffix for suffix in ("s", "ed", "ing", "ly"))
        matched = variants & words.keys()
        if not matched:
            return set()
        for word in matched:
            found.update(words[word])
    return found


def unaccent(word):
    if word.isascii():
        return word
    return "".join(ch for ch in unicodedata.normalize("NFD", word) if not unicodedata.combining(ch))


def has_anchor(c, db, row, anchor):
    """Verify the saved cue against the caption, including a split at the block edge."""
    def tokens(text):
        return re.findall(r"[^\W_]+", text.casefold())

    cue = tokens(anchor)
    if not cue:
        return False
    body = tokens(row["body"])
    if (" " + " ".join(cue) + " ") in (" " + " ".join(body) + " "):
        return True
    following = c.execute(
        f"""SELECT body FROM {db}passages WHERE sermon=? AND start>? AND start<=?
            ORDER BY start LIMIT 1""",
        (row["id"], row["start"], row["stop"] + 1),
    ).fetchone()
    if following is None:
        return False
    after = tokens(following[0])
    return any(body[-n:] + after[:len(cue) - n] == cue for n in range(1, len(cue)))


def checked_captions(c, passage, query, where, params):
    """Find a checked note's actual caption block, applying the same catalog filters."""
    from tools.claims import store
    from tools.claims.reader import overlaps

    terms = set(re.findall(r"[^\W_]+", query.casefold()))
    if len(terms) < 2:
        return
    _, ch, _, _, rows = passage
    with closing(store.db()) as notes:
        # Published references use canonical KJV book names. Check ranges after narrowing.
        matches = notes.execute(
            """SELECT a.sid,a.marker,a.refs,s.digest,a.anchor FROM arguments a
            JOIN sources s ON s.id=a.sid WHERE a.status='checked' AND s.availability='available'
            AND a.refs LIKE ? AND a.marker IS NOT NULL AND a.anchor IS NOT NULL ORDER BY a.id""",
            (f'%"{rows[0]["book"]} {ch}:%',),
        )
        for sid, t, refs, digest, anchor in matches:
            if not overlaps(passage[:4], refs):
                continue
            for db in supplements.INDEXES:
                # Whole-second blocks can overlap. A new cue belongs to the later block.
                row = c.execute(
                    f"""SELECT s.*,p.body,p.start,p.stop FROM {db}sermons s
                    JOIN {db}passages p ON s.id=p.sermon
                    WHERE s.id=? AND s.digest=? AND s.local=1 AND s.excluded IS NULL
                    AND p.start<=? AND p.stop>?""" + where + " ORDER BY p.start DESC LIMIT 1",
                    (sid, digest, t, t, *params),
                ).fetchone()
                if row is None or not has_anchor(c, db, row, anchor):
                    continue
                preview = anchor
                matched = caption_terms(preview, terms)
                if not matched:
                    preview = row["body"]
                    matched = caption_terms(preview, terms)
                if matched:
                    yield dict(row, cue=t, match="checked note + caption", preview=excerpt(preview, matched)[1])


def excerpt(text, terms):
    """Keep enough context to choose a lead without sending an entire search block."""
    parts = text.split()
    words = [word.casefold().strip(".,?!:;()[]\"'") for word in parts]
    matches = terms.intersection(words)
    pos = next((i for i, word in enumerate(words) if word in matches), 0)
    start = max(0, pos - 5)
    end = start + 15
    preview = " ".join(parts[start:end])
    return matches, ("… " if start else "") + preview + (" …" if end < len(parts) else "")


def shortlist(refs, words, options, neighbors=(), notes=()):
    """Keep routes through both indexes, even when only one finds the right wording."""
    terms = set(re.findall(r"[^\W_]+", options.query.casefold()))
    nearby = defaultdict(list)
    by_words, by_verse, rescued = [], [], []
    checked = {}
    for note in notes:
        checked.setdefault((note["id"], note["start"]), note)
    together = [(1, hit) for hit in checked.values()]
    for row in words:
        nearby[row["id"]].append(row)
        adjacent = (row["id"], row["start"]) in neighbors
        hit = dict(row, match="words + adjacent verse" if adjacent else "words", preview=row["sample"])
        by_words.append(checked.get((row["id"], row["start"]), hit))
        if adjacent:
            rescued.append(hit)

    for row in refs:
        if "word_preview" in row.keys():
            by_verse.append(dict(row, match=row["evidence"] + " + words", preview=row["word_preview"]))
            continue
        if "stop" not in row.keys():  # Reviewed links identify a cue, not a block.
            hit = dict(row, match="study link", preview=excerpt(row["sample"], terms)[1])
            together.append((0, hit))
            by_verse.append(hit)
            continue

        # A spoken reference and the explanation often straddle a block boundary.
        # Keep the reference time and distinguish adjacent text from a direct hit.
        matches = [
            w for w in nearby[row["id"]]
            if w["start"] <= row["stop"] + 20 and row["start"] <= w["stop"] + 20
        ]
        if matches:
            w = min(matches, key=lambda x: abs(x["start"] - row["start"]))
            same = w["start"] == row["start"]
            label = "words" if same else "nearby words"
            hit = dict(row, match=row["evidence"] + " + " + label, preview=w["sample"])
            together.append((1 if same else 2, hit))
        else:
            # Partial matches can help when a caption omits a word.
            found, preview = excerpt(row["body"], terms)
            hit = dict(row, match=row["evidence"], preview=preview)
            if found:
                together.append((3 - len(found) / len(terms), hit))
        by_verse.append(checked.get((row["id"], row["start"]), hit))

    # Taking turns prevents a frequent phrase or verse from crowding out the other.
    combined = [r for _, r in sorted(together, key=lambda pair: pair[0])]
    seen = set()
    displayed = set()
    result = []
    for group in zip_longest(combined, by_words, rescued, by_verse):
        for hit in group:
            if not hit:
                continue
            sid, t = hit["id"], hit["start"]
            key = sid
            if options.diverse:
                key = hit["preacher"].casefold()
            elif options.all:
                key = (sid, t)
            cue = (sid, int(hit.get("cue", t)))
            if key in seen or cue in displayed:
                continue
            seen.add(key)
            displayed.add(cue)
            result.append(hit)
            if len(result) == options.limit:
                return result
    return result
