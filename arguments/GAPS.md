# Recordings without usable text

The December 26–27, 2026 audit found **1,040 possible copies** of recordings already searchable in this project. The checks recovered no new usable transcript. These matches can guide a search, but they cannot establish what someone said in the missing recording. Only cite the copy whose words you have checked.

| Status in the catalog | Equal MP3 length | Close match | Unresolved | Excluded | Total |
|---|---:|---:|---:|---:|---:|
| No caption link | 1,032 | 2 | 896 | 25 | 1,955 |
| Caption failed quality checks | 0 | 6 | 102 | 0 | 108 |
| **Total** | **1,032** | **8** | **998** | **25** | **2,063** |

The 25 exclusions are potential music entries without a caption link. The [coverage report](../COVERAGE.md) separately counts 41 excluded entries **with** a link. The 108 quality failures include 52 wordless tracks, 52 dominated by repetition and four with fewer than six words.

## Follow a lead

Search [the evidence table](gap-evidence.tsv) for `00fa90b8a5fef0f1`, then compare the two labels and read the available captions. For example, two entries for *The Joy of the Resurrection* have the same speaker label and filename title. Both directories report 42,535,100 bytes for the MP3. Only the second entry has usable captions.

```sh
python3 bible.py label 00fa90b8a5fef0f1
python3 bible.py label ed3e52856db49244
python3 bible.py context ed3e52856db49244 00:00 02:00
```

- `id` is the record with a gap. `candidate_id` is a possible copy. A blank candidate means the audit found no qualifying match or excluded the item.
- `indexed_id` identifies the searchable text. One candidate has a duplicate transcript in the index. The 1,040 leads point to 1,039 distinct indexed texts. Count each text once when evaluating support.
- Check the actual introduction, topic, speaker and surrounding passage before relying on a candidate. Timestamps belong to that recording alone.

## Evidence and limits

**Equal MP3 length.** Each pair has a matching speaker label, a matching filename title after normalizing punctuation, case and trailing upload timestamps, and exactly the same MP3 byte count. We obtained lengths from public directory listings or HTTP HEAD responses without downloading audio or video. Equal length cannot prove identical contents. The evidence includes 836 entries labeled as clips.

**Close match.** Eight pairs have matching speaker and title labels, the same published running time rounded to seconds, and MP3 lengths over 10 MB that differ by fewer than 512 bytes. Four pairs have differing or unavailable site dates. Treat these eight as lower confidence. The matching rules leave conflicting speakers and multiple distinct qualifying copies unresolved.

**Caption checks.** The audit examined the [publisher’s archive](https://allthepreaching.com/download-all), its preaching and salvation directory listings, available site metadata and alternate archive listings. The site pointed to WebVTT subtitles. No separate text edition surfaced. Of 488 additional published subtitle links checked, 484 returned HTTP 404, three repeated an unusable text and one lacked timed cues. This snapshot cannot rule out other copies or later corrections.

The saved measurements describe this snapshot.
