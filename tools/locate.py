"""Short, on-demand pointers into the existing caption and KJV indexes."""

import re
from collections import defaultdict
from itertools import zip_longest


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


def shortlist(refs, words, options):
    """Keep routes through both indexes, even when only one finds the right wording."""
    terms = set(re.findall(r"[^\W_]+", options.query.casefold()))
    nearby = defaultdict(list)
    by_words, by_verse, together = [], [], []
    for row in words:
        nearby[row["id"]].append(row)
        by_words.append(dict(row, match="words", preview=row["sample"]))

    for row in refs:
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
        by_verse.append(hit)

    # Taking turns prevents a frequent phrase or verse from crowding out the other.
    combined = [r for _, r in sorted(together, key=lambda pair: pair[0])]
    seen = set()
    times = defaultdict(list)
    result = []
    for group in zip_longest(combined, by_verse, by_words):
        for lane, hit in enumerate(group):
            if not hit:
                continue
            sid, t = hit["id"], hit["start"]
            key = (lane, sid)
            if options.diverse:
                key = hit["preacher"].casefold()
            elif options.all:
                key = (sid, t)
            if key in seen:
                continue
            seen.add(key)
            if not options.all and any(abs(t - prev) <= 120 for prev in times[sid]):
                continue
            times[sid].append(t)
            result.append(hit)
            if len(result) == options.limit:
                return result
    return result
