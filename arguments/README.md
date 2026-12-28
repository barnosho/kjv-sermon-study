# Sermon arguments

Use `locate` to search all **12,794 distinct caption texts**. That includes 11,913 archive texts and 881 channel supplements.

The `arguments` command searches 29,822 saved notes from selected archive sections. The `leads` command searches wording that may signal an argument in the 11,913 archive texts. Neither command covers the supplements. For a channel sermon or a point the notes missed, use `locate` and read the surrounding captions with `context`.

After setup, run these commands from the repository root to compare a note with the preacher’s words and the [KJV](../scripture/README.md).

```sh
python3 bible.py arguments --reference "Romans 4:2" --status checked
python3 bible.py locate "Abraham justified" --reference "Romans 4:2" --full
python3 bible.py context 0f8a90460872824a 14:55 18:02
python3 bible.py read "Romans 4:1-5"
```

In [James 2 In Context](readings/james-2.md), Anderson presents an objection at 14:55 and gives his answer at 17:16. Read both before attributing a view. Cite the recording at the relevant cue. The notes paraphrase the argument.

A `checked` note passed a second reading. An `anchored` note passed automated checks for time, caption wording and Scripture ranges. A `draft` awaits review. A note marked `needs review` has an unresolved issue. Use `python3 bible.py argument-status` to see coverage.

Check [shared wording](OVERLAP.md) before treating two recordings as independent evidence. For recordings without usable captions, see [possible copies](GAPS.md).
