# Possible shared wording

[Review 237 pairs](shared-wording.tsv) involving 460 recording IDs. Two sermons may repeat a reading or outline, and separate copies of one sermon may have different captions. Verify each speaker, date and context before treating a pair as independent evidence. This review leaves every recording and attribution unchanged.

The audit read 12,162 usable primary caption texts. Exact copies already linked in the catalog are outside this comparison. Of the primary texts, 10,730 were long enough to contain 450 distinct 9-word phrases. The search compared 1,097 candidate pairs in full.

- Words come from caption blocks in sequence, independent of cue boundaries, capitalization and punctuation. Unicode text is normalized with NFKC and case folding. Apostrophes are removed before splitting on nonletters and nondigits.
- Candidates share at least eight of the 64 smallest distinct CRC32 values for consecutive 9-word phrases in each text. Sampling can miss pairs. Hashes alone cannot put a pair in the report.
- Full comparison requires 450 or more distinct identical 9-word phrases and at least 78% of each text’s distinct phrases in common. Columns A and B follow the first and second IDs. The last column gives the lowest coverage across four consecutive quarters of each text, counting phrase occurrences. Every quarter must reach 40%.
- These percentages measure wording overlap. They do not establish recording identity, who spoke, or agreement with a quoted position. Short excerpts and heavily edited versions may be absent.

Use `python3 bible.py context ID 05:00` to compare captions at a particular time. Replace `ID` with each recording ID and adjust the time for each recording.
