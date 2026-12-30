# KJV Sermon Study

Ask a question in plain English. An agent with terminal access can search **12,794 distinct sermon transcripts**, read the surrounding captions and check the wording against all 31,102 KJV verses.

## Send this to your agent

> Use https://github.com/barnosho/kjv-sermon-study for my Bible questions. Follow AGENTS.md. Run `python3 bible.py start` at the beginning of each new study chat, then check the KJV and the actual sermon captions before answering. Every study answer must cite the exact KJV passage and explain how at least one preacher interprets it. Give one concise, harmonized answer. End with a clickable timestamped link for every sermon used. Skip disclaimers and only discuss objections if I ask. My question is …

**Agents** · Before the first study search of each new chat, run `python3 bible.py start` yourself and follow [AGENTS.md](AGENTS.md). Use the same writable checkout when possible. A GitHub browsing tool alone cannot run the reader.

## First use

If your agent can clone public repositories and run Python, send it the link above and your question. You only need your own fork if your environment requires one or you want to keep your own changes.

For manual setup, use Python 3.10+ with SQLite FTS5, an internet connection to GitHub and about 4 GB of free space. No API key, account or pip install is needed for the public download.

```sh
git clone --depth 1 https://github.com/barnosho/kjv-sermon-study.git
cd kjv-sermon-study
python3 bible.py start
```

Windows users can substitute `py -3` for `python3`. Without Git, extract the [source ZIP](https://github.com/barnosho/kjv-sermon-study/archive/refs/heads/main.zip) and run the same start command there.

## New chats and automatic updates

Agents that follow the repository instructions run `start` once per study chat. The check happens when the agent begins working. Opening an empty chat by itself runs no code. A direct study command also checks on first use and once a day if an agent skipped startup. The explicit chat check always runs, even after a recent search.

- On an existing installation the reader checks a small [release manifest](https://raw.githubusercontent.com/barnosho/kjv-sermon-study/main/snapshot.json) from the original project. No questions, notes or search terms are sent. If the release is current, there is no library download.
- On first use or for a newer compatible release, the reader downloads the full snapshot, checks the files and indexes, and switches libraries only after verification. Version 2 downloads about 948 MB in 19 parts and installs about 1.93 GB. Each upgrade preserves the previous installation in `.snapshot-backup-*/library`. Keep personal notes outside `library/`.
- An interrupted download resumes from completed parts. When GitHub is unreachable, the reader can search an existing compatible library. Set `KJV_STUDY_OFFLINE=1` to skip automatic network checks. Run `python3 bible.py status` to see the active release and counts without accessing GitHub.
- Updates follow published snapshots. A channel upload appears after the project adds it to a release. A new cloud workspace with no persistent files needs to download the library again. Search runs locally. Playback still needs access to its host.

## Forks

[Create a fork](https://github.com/barnosho/kjv-sermon-study/fork) if your agent needs a repository on your account. Open that fork and ask your question. The reader always checks `barnosho/kjv-sermon-study` for sermon data, regardless of the fork’s name, remotes or branch. No upstream remote, tokens or scheduled jobs are needed. Updates install only local data. They leave your branch, study notes, custom instructions and GitHub fork unchanged. Keep the startup instruction if you customize the agent guides.

## Update an existing installation

If your copy already has `python3 bible.py start`, future compatible data releases require no Git operations. For an older copy, get the reader once. A later change to the reader format may also require this step.

- **Existing fork** · On GitHub, [sync the fork](https://docs.github.com/en/pull-requests/how-tos/work-with-forks/syncing-a-fork) and open an updated workspace. Review any conflicts with your edits. If you already have a local checkout, pull the updated branch there too.
- **Existing clone** · On a clean main branch tracking the updated repository, run `git pull --ff-only` and then `python3 bible.py start`.
- **Source ZIP** · Extract a current copy into a new directory and run `python3 bible.py start`.

The reader uses a local release receipt, so an older fork can search newer data offline. Code, agent instructions and written study guides remain at the version in the checkout. The installed library determines the available sermons and exclusions.

For maintainers, each compatible data update uses a higher `library-vN` tag and `reader_format` set to `1`. Publish and verify the split release files before updating `snapshot.json` on the original main branch. If a release requires new reader code, change the format number so older readers keep their working library and request a code update.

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
| Keywords and an indexed reference in one block | `locate "made time sent" --reference "Galatians 4:4" --same-block` |
| A phrase in the captions | `search "justified by works" --phrase --full` |
| Different speakers on a passage | `verse "Romans 4:2" --full --diverse` |
| A preacher's explanation | `locate "eternal life" --preacher Mejia --full` |
| A channel recording | `locate "rebuke" --preacher Taverner --full` |
| Related studies and expressions | `topics "faith and works"` |
| Existing readings and possible objections | `arguments --subject "Faith and works"` |
| Unreviewed reasoning in the captions | `leads "faith works"` |

`locate` returns six short leads by default. It keeps different moments in the same sermon so an explanation can surface alongside an earlier objection. Use `--spread` for one lead per recording or `--diverse` for one per speaker label. Use `--full` to exclude clips and recordings under 20 minutes. See `python3 bible.py --help` for all commands.

Use `--same-block` with `--reference` and keywords or `--subject` to narrow a crowded search. Each result must have the indexed Scripture reference and the matching words in the same caption block, typically about 70 seconds. Remove this filter if the explanation starts in the next block or the reference index missed the passage.

With keywords and a specific verse or range, `words + adjacent verse` marks a caption that shares at least four consecutive KJV words with the requested text and has an index entry for a neighboring verse. `checked note + caption` points to the note's timestamp after verifying its quoted words in the caption and matching the search terms in that block or quotation. These matches allow common word endings and omitted accents. Read the surrounding captions before citing them. Use `search --phrase` for exact wording.

## What the library covers

The figures below describe the v2 release. See `python3 bible.py status --by-source` for your installed library.

The [v2 snapshot](https://github.com/barnosho/kjv-sermon-study/releases/tag/library-v2) combines **11,913 distinct texts** from [All The Preaching](https://allthepreaching.com/) with **881 additional timed transcripts** from church channels and mirrors. The additions include 416 by Steven Anderson, 387 by Ian Taverner, 54 by Jonathan Shelley and 24 by Bruce Mejia. All are searchable by default, including recordings from the YouTube Live and Videos tabs. [Coverage](COVERAGE.md) details sources and gaps.

Source selection excludes Roger Jimenez, Verity Baptist Church and Jared Pozarnsky, including identified guest appearances, associated hosts and known copies. This removes 249 previously searchable texts. The v2 download omits their recordings, captions and saved argument entries. An incidental reference to a person in another preacher’s sermon can still appear in the original captions.

The catalog includes full sermons, shorter clips, other recordings and listings without usable captions. Of 12,925 usable caption files, 131 have duplicate text indexed once. Search covers 559,603 timed passages and 863,778 candidate Scripture links. The original archive also has 747,853 possible reasoning cues and 29,822 [argument notes](arguments/README.md) from selected sections. Search the captions even when no note exists. Check [speaker labels](curation/README.md), [shared wording](arguments/OVERLAP.md) and context before attributing a view.

The [study guides](doctrine/README.md) and [topic list](TOPICS.md) use a KJV-only New Independent Fundamental Baptist framework. Check quotations against the [KJV text](scripture/README.md). The snapshot contains no personal study profile, videos, agent sessions or extraction logs. Source materials retain their own attribution and terms.

## Verification and recovery

- Run `python3 bible.py verify` to check every installed data file. Run `python3 -m unittest discover -s tests` to exercise the search and installer.
- Rerun `python3 bible.py start` after an interrupted download. Completed parts are reused.
- If an installed file is missing or damaged, run `python3 bible.py setup --repair` to reinstall the same release. Allow about 4 GB of free space for v2. The reader checks the replacement before switching and keeps the entire old directory under `.snapshot-backup-*/library`, including any extra files. For an offline repair, add `--from-dir /path/to/parts` with the matching release parts.
- If the reader cannot identify the installed release, the inventory is damaged or a managed path is a link, leave the original folder intact and install in a new checkout.
- For a manual v2 installation in an environment that blocks downloads, transfer the 19 `library.zip.*` files from the [pinned release](https://github.com/barnosho/kjv-sermon-study/releases/tag/library-v2) to a single folder and run `python3 bible.py setup --from-dir /path/to/parts`. Do not unzip the individual files. The `setup` command uses the checkout’s [pinned manifest](snapshot.json) or a newer installed release. Use `start` for online updates.
- `related` matches title words and topic aliases. On macOS with Swift and Apple's English sentence embeddings, `python3 bible.py vectors` adds optional semantic title ranking. This only affects `related`. All transcript, reference, argument and context searches use the same published data on every platform.
