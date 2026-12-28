# How to trust a label

A recording has a stable local ID derived from its archive path or canonical channel URL. The file, the website listing and the project’s preferred label can differ. The database shows the preferred label. Use these commands from the repository root to compare labels and check the evidence.

```sh
python3 bible.py label 5814a8da1455a104
python3 bible.py context 5814a8da1455a104 01:05 01:28
python3 bible.py review
```

The archive filename for that recording refers to stealing. The speaker instead announces *The Sin of Stupidity* twice and starts to discuss knowledge and instruction. The preferred title follows that announcement. Another example is [Acts 12:4](../scripture/kjv.tsv). The file with ID `2eb1f7e919d026e4` says Acts 7. At 00:31 the preacher directs listeners to Acts 12 for the word “Easter”.

Browse [reviewed recordings](DECISIONS.md) for original and preferred labels with timestamp links. See [recordings for review](REVIEW.md) for the remaining uncertainties.

## Channel recordings

For a channel recording, `python3 bible.py label ID` shows the original title, source, speaker evidence, category and retained time range under `archive`. The `project` field is reserved for the original archive labels. A channel can host a guest, so confirm the speaker in context. The `cut` field marks estimates of where preaching starts and ends within a longer service. Playback links use the original recording clock. Copy the full timestamped URL printed by `context`.

The supplemental collection was screened against existing recordings and other candidates using metadata and ordered samples of six-word phrases. Common wording and KJV quotations were discounted. Uncertain overlaps were set aside. Exact transcript copies are indexed once. Different cuts can still share material.

## Evidence and limits

- The catalog preserves the raw path, original title, site alternatives and source URLs. A site date describes the listing and can differ from the date preached.
- Standardize names across offices, initials and spelling variants where identity is clear. Event years belong to the conference. A channel can host another preacher. Keep multiple or unconfirmed speakers distinct.
- Check for an announced title, an introduction, an explanation of the passage and the sustained subject. A quotation, a reference to another person, an opening prayer or a caption homophone can mislead. Read enough on either side to test the assignment.
- The automated pass compares opening cues and later title announcements with the source labels. Long recordings with unusually little text or no substantial later cues get a partial-transcript warning. A record without a flag may still rely on the archive alone. The coverage report distinguishes checked openings from individual decisions. Recordings with missing or unusable text cannot establish a view.
- A doctrinal subject is a search lead. Cite the passage where the preacher endorses or rejects a claim before attributing it.

## Checking a correction

Look up the 16-character recording ID in [overrides.json](overrides.json). The entry records the decision, the time of the relevant cue and the caption evidence. A review may confirm the original label. If a key caption is doubtful, check the source audio.

[Topic definitions](topics.tsv) group terms and KJV references for discovery.

The [reviewed passage links](links.tsv) connect individual KJV verses to checked sermon moments. These lead the results from `python3 bible.py verse`, including for short verses that cannot match eight consecutive words.
