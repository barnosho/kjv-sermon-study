# KJV Sermon Study

Ask a question in plain English. An agent with terminal access can search **12,162 distinct sermon transcripts**, read the surrounding captions and check the wording against all 31,102 KJV verses.

## Send this to your agent

> Use https://github.com/barnosho/kjv-sermon-study for my Bible questions. Read AGENTS.md, set up the library if needed, and check the KJV and the actual sermon captions before answering. Every study answer must cite the exact KJV passage and explain how at least one preacher interprets it. Give one concise, harmonized answer. End with a clickable timestamped link for every sermon used. Skip disclaimers and only discuss objections if I ask. My question is …

**Agents** · Clone this repository into a writable folder, follow [AGENTS.md](AGENTS.md) and handle setup yourself. Reuse an existing installation when available. If you can only browse GitHub, say so. GitHub text search cannot query the release databases.

## First use

Use Python 3.10+ with SQLite FTS5, an internet connection to GitHub and about 3 GB of free space. No API key, account or pip install is needed. From a terminal, run the following once. If you already have this checkout, start with the third line.

```sh
git clone --depth 1 https://github.com/barnosho/kjv-sermon-study.git
cd kjv-sermon-study
python3 bible.py setup
python3 bible.py status
```

Windows users can substitute `py -3` for `python3`. Without Git, download the [source ZIP](https://github.com/barnosho/kjv-sermon-study/archive/refs/heads/main.zip), extract it and run setup inside the extracted folder.

Setup downloads about 891 MB in 18 parts, checks their hashes against [snapshot.json](snapshot.json) and installs about 1.83 GB of data in `library/`. A successful setup reports **12,162 indexed transcripts and 521,479 passages**. The prebuilt indexes are ready to search offline. Playing a recording still needs access to its host. No model is called by the search tools.

## Try a question

*How does the preacher reconcile James 2 with Romans 4 on Abraham's justification?*

```sh
python3 bible.py read "James 2:14-26"
python3 bible.py read "Romans 4:1-8"
python3 bible.py locate "Abraham justified" --reference "Romans 4:2" --full
python3 bible.py context 0f8a90460872824a 14:55 18:02
```

The first result points to Steven Anderson's *James 2 In Context* at 17:16. Read from 14:55 to hear the objection he is answering. `context` prints the recording URL, date when available, caption source and timed text. For a link to a specific cue, use its start time in `context`.

| To find | Run `python3 bible.py` followed by |
| --- | --- |
| Exact KJV wording | `find "not before God" --phrase` |
| Compact results across sermons | `locate "justified works" --reference "James 2:24" --full` |
| A phrase in the captions | `search "justified by works" --phrase --full` |
| Different speakers on a passage | `verse "Romans 4:2" --full --diverse` |
| A preacher's explanation | `locate "eternal life" --preacher Mejia --full` |
| Related studies and expressions | `topics "faith and works"` |
| Existing readings and possible objections | `arguments --subject "Faith and works"` |
| Unreviewed reasoning in the captions | `leads "faith works"` |

`locate` returns six short leads by default. It keeps different moments in the same sermon so an explanation can surface alongside an earlier objection. Use `--spread` for more recordings or `--diverse` for separate speaker labels. Use `--full` to prioritize long recordings by excluding clips and recordings under 20 minutes. Remove the filter for the widest search. See `python3 bible.py --help` for all commands.

## What the library covers

[All The Preaching](https://allthepreaching.com/) supplies the recordings and captions. This snapshot includes full sermons, shorter clips and other recordings. It preserves 12,293 usable timed caption files. Of these, 131 have duplicate text, which is indexed once. The wider catalog includes entries without usable captions. [Coverage](COVERAGE.md) details gaps. The snapshot does not update automatically when the source archive changes.

The search covers 521,479 timed blocks, 793,600 candidate Scripture links and 756,004 possible reasoning cues. It also includes 30,354 [argument notes](arguments/README.md) from selected sections. Notes have different review statuses. Search the captions even when no note exists. Check [speaker labels](curation/README.md), [shared wording](arguments/OVERLAP.md) and context before attributing a view.

The [study guides](doctrine/README.md) and [topic list](TOPICS.md) use a KJV-only New Independent Fundamental Baptist framework. Check quotations against the [KJV text](scripture/README.md). The snapshot contains no personal study profile, videos, agent sessions or extraction logs. Source materials retain their own attribution and terms.

## Verification and recovery

- Run `python3 bible.py verify` to check every installed data file. Run `python3 -m unittest discover -s tests` to exercise the search and installer.
- Rerun `setup` after an interruption. Completed parts are reused. Existing libraries are checked and left in place. If one fails verification, install in a new folder to preserve the old copy.
- If an environment blocks downloads, transfer the 18 `library.zip.*` files from the [pinned release](https://github.com/barnosho/kjv-sermon-study/releases/tag/library-v1) to a single folder and run `python3 bible.py setup --from-dir /path/to/parts`. Do not unzip the individual files.
- `related` matches title words and topic aliases. On macOS with Swift and Apple's English sentence embeddings, `python3 bible.py vectors` adds optional semantic title ranking. This only affects `related`. All transcript, reference, argument and context searches use the same published data on every platform.
