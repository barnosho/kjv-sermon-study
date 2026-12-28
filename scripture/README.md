# King James Bible

The study text is the 66-book King James (Authorized) Version, standardized 1769 text, from [eBible.org and the CrossWire Bible Society](https://ebible.org/details.php?id=engkjv). Their edition identifier is `eng-kjv2006`. The publisher identifies the text as public domain and describes separate UK printing and import conditions on the [edition page](https://ebible.org/details.php?id=engkjv).

## Reading and quoting

`kjv.tsv` contains 31,102 numbered verses from Genesis through Revelation. It uses UTF-8, tabs and one header row. The columns are `book_id` (1–66), `book`, `chapter`, `verse` and `text`. Use the verse text here to check a quotation from a sermon.

The table preserves wording, punctuation and capitalization, including distinctions such as Lord and LORD. It displays italicized words in plain type and omits the paragraph sign. The source places Psalm superscriptions at the beginning of verse 1. Distinguish those headings from the body of the verse when quoting. Unnumbered material such as section headings in Psalm 119 and postscript notes to the epistles is outside the verse table.

To check the publisher's typography markers, read the bundled original. For example, this prints the marked text of Genesis 1 and John 3 in a terminal.

```sh
gzip -dc scripture/eng-kjv2006_vpl.txt.gz | grep -E '^(GEN 1:|JOH 3:)'
```

## Verification

Run this check from the repository root. No network connection or third-party package is needed.

```sh
python3 scripture/kjv.py
```

The check compares the table byte for byte with a fresh rendering of the bundled source. It checks the source fingerprint, all books, 1,189 chapters, the full sequence of verse references, and ten selected KJV readings including Acts 8:37, Romans 4:5 and 1 John 5:7. All reference numbers were cross-checked against the [Scrollmapper KJV reference sequence](https://github.com/scrollmapper/bible_databases/blob/master/formats/json/KJV.json). All wording comes from the eBible.org edition.

## Source record

The original `eng-kjv2006_vpl.txt` was extracted from the [publisher's verse-per-line archive](https://ebible.org/Scriptures/eng-kjv2006_vpl.zip) and compressed unchanged with gzip. The archive's edition notice is dated 2026-11-15. The bundled snapshot keeps study references stable if that download changes.

| File | SHA-256 |
| --- | --- |
| Uncompressed publisher text | `68c5f764bf1c204868c3eb72592035c0947f057b608c2149dbff765d8ddd86f6` |
| Searchable verse table | `10129e374828ec8229bf445c4fed93514d4b3ba60ca5f13d891ca448bb0f915d` |
