"""Verify or regenerate the project's KJV verse table offline. Python 3.9+."""
import argparse
import gzip
import hashlib
from pathlib import Path

HERE = Path(__file__).resolve().parent
SOURCE = HERE / "eng-kjv2006_vpl.txt.gz"
TABLE = HERE / "kjv.tsv"
SOURCE_SHA256 = "68c5f764bf1c204868c3eb72592035c0947f057b608c2149dbff765d8ddd86f6"
# Tab-separated (book number, chapter, verse) lines checked against a second KJV edition.
REFS_SHA256 = "e3311cc85c0e8edbbfdcb12dd18d8793433d7461b211a478bd9af38df433de06"
CODES = """
GEN EXO LEV NUM DEU JOS JDG RUT 1SA 2SA 1KI 2KI 1CH 2CH EZR NEH EST JOB PSA PRO ECC SOL
ISA JER LAM EZE DAN HOS JOE AMO OBA JON MIC NAH HAB ZEP HAG ZEC MAL
MAT MAR LUK JOH ACT ROM 1CO 2CO GAL EPH PHI COL 1TH 2TH 1TI 2TI TIT PHM HEB JAM
1PE 2PE 1JO 2JO 3JO JUD REV
""".split()
BOOKS = (
    "Genesis|Exodus|Leviticus|Numbers|Deuteronomy|Joshua|Judges|Ruth|1 Samuel|2 Samuel|"
    "1 Kings|2 Kings|1 Chronicles|2 Chronicles|Ezra|Nehemiah|Esther|Job|Psalms|Proverbs|"
    "Ecclesiastes|Song of Solomon|Isaiah|Jeremiah|Lamentations|Ezekiel|Daniel|Hosea|"
    "Joel|Amos|Obadiah|Jonah|Micah|Nahum|Habakkuk|Zephaniah|Haggai|Zechariah|Malachi|"
    "Matthew|Mark|Luke|John|Acts|Romans|1 Corinthians|2 Corinthians|Galatians|Ephesians|"
    "Philippians|Colossians|1 Thessalonians|2 Thessalonians|1 Timothy|2 Timothy|Titus|"
    "Philemon|Hebrews|James|1 Peter|2 Peter|1 John|2 John|3 John|Jude|Revelation"
).split("|")
READINGS = {
    "GEN 1:1": "In the beginning God created the heaven and the earth.",
    "PSA 23:1": "A Psalm of David. The LORD is my shepherd; I shall not want.",
    "ISA 7:14": "Behold, a virgin shall conceive, and bear a son, and shall call his name Immanuel.",
    "JOH 3:16": "For God so loved the world, that he gave his only begotten Son,",
    "ACT 8:37": "I believe that Jesus Christ is the Son of God.",
    "ROM 4:5": "But to him that worketh not, but believeth on him that justifieth the ungodly,",
    "1TI 3:16": "God was manifest in the flesh,",
    "JAM 2:24": "Ye see then how that by works a man is justified, and not by faith only.",
    "1JO 5:7": "the Father, the Word, and the Holy Ghost: and these three are one.",
    "REV 22:21": "The grace of our Lord Jesus Christ be with you all. Amen.",
}


def render():
    raw = gzip.decompress(SOURCE.read_bytes())
    if hashlib.sha256(raw).hexdigest() != SOURCE_SHA256:
        raise ValueError("The original KJV text has changed. Check its provenance before rebuilding.")
    book_map = {code: (i, name) for i, (code, name) in enumerate(zip(CODES, BOOKS), 1)}
    refs = hashlib.sha256()
    rows = ["book_id\tbook\tchapter\tverse\ttext\n"]
    chapters = {}
    seen_books = set()
    checked = set()
    for line in raw.decode("utf-8").splitlines():
        code, cv, marked = line.split(" ", 2)
        book_id, book = book_map[code]
        chapter, verse = map(int, cv.split(":"))
        ref = f"{code} {cv}"
        text = marked.removeprefix("¶ ").replace("[", "").replace("]", "")
        if not text.strip() or "\t" in text or "¶" in text:
            raise ValueError(f"Malformed text at {ref}")
        key = (book_id, chapter)
        if verse != chapters.get(key, 0) + 1:
            raise ValueError(f"Duplicate or missing verse at {ref}")
        chapters[key] = verse
        seen_books.add(book)
        refs.update(f"{book_id}\t{chapter}\t{verse}\n".encode())
        if ref in READINGS:
            if READINGS[ref] not in text:
                raise ValueError(f"Unexpected KJV reading at {ref}")
            checked.add(ref)
        rows.append(f"{book_id}\t{book}\t{chapter}\t{verse}\t{text}\n")
    if (len(seen_books), len(chapters), len(rows) - 1) != (66, 1189, 31102):
        raise ValueError("Unexpected KJV totals")
    if refs.hexdigest() != REFS_SHA256 or checked != READINGS.keys():
        raise ValueError("Verse sequence or expected passages differ from the verified KJV")
    return "".join(rows).encode("utf-8")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rebuild", action="store_true", help="Replace kjv.tsv from the bundled source")
    args = parser.parse_args()
    expected = render()
    if args.rebuild:
        tmp = TABLE.with_suffix(".tsv.tmp")
        tmp.write_bytes(expected)
        tmp.replace(TABLE)
    if not TABLE.is_file() or TABLE.read_bytes() != expected:
        raise SystemExit("kjv.tsv is missing or differs from the verified source. Run with --rebuild to restore it.")
    print(f"KJV verified. 66 books, 1,189 chapters, 31,102 verses, {len(READINGS)} reading checks.")
    print("kjv.tsv SHA-256", hashlib.sha256(expected).hexdigest())


if __name__ == "__main__":
    main()
