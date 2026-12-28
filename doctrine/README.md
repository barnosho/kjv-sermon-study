# Doctrine studies

Start with a question or a passage. The studies draw on the [King James Bible](../scripture/README.md) and selected New IFB sermons. They record arguments for examination.

## Scripture, salvation and the church

| Question | Passages to read first |
|---|---|
| [How is creation dated to about 4300 BC?](creation-date.md) | Genesis 5, 11, Numbers 33:38, 1 Kings 6:1 |
| [Why study the words of the King James Bible?](kjv.md) | 2 Timothy 3:14–17, Matthew 4:1–4 |
| [How do the Father, Son and Holy Ghost relate?](trinity.md) | Matthew 3:16–17, 1 John 5:7 |
| [What must I do to be saved?](salvation.md) | Acts 16:30–34, Ephesians 2:8–10 |
| [What does it mean to repent unto life?](repentance.md) | Acts 10:43–48, Acts 11:13–18 |
| [How can James and Paul both be right about justification?](james-2-and-romans-4.md) | James 2:14–26, Romans 4:1–5 |
| [What is reprobation?](reprobation.md) | Jeremiah 6:28–30, Romans 1:21–28, John 12:37–42 |
| [Doctrinal reprobation or deception?](doctrinal-reprobation.md) | 2 Timothy 2:24–3:9, 1 Timothy 1:13–16, Galatians 5:7–10 |
| [Was Balaam a reprobate or a backslidden believer?](balaam.md) | Numbers 22–24, Joshua 24:9–10, 2 Peter 2:15–16 |
| [FaithAlone.net and the timing of rejection](faithalone-net.md) | 1 John 2:18–27, 2 Timothy 2:12–26 |
| [Can a believer lose eternal life?](eternal-security.md) | John 10:24–30, 1 John 5:10–13 |
| [Does water baptism save a person?](baptism.md) | Acts 8:35–39, Acts 10:43–48 |
| [What is a local church?](local-church.md) | Acts 2:41–47, 1 Corinthians 1:2 |
| [Whom does Leviticus 20:13 address?](leviticus-20.md) | Leviticus 20:22–24, Romans 12:19–13:4 |

## Christian living

| Question | Passages to read first |
|---|---|
| [How do I begin soulwinning?](soulwinning.md) | Acts 8:26–39, Romans 10:9–17 |
| [Why pray if the Father knows my needs?](prayer.md) | Matthew 6:5–15, Philippians 4:6–7 |
| [Why does the Father chasten his children?](chastening.md) | Hebrews 12:1–15, 1 Corinthians 11:27–32 |
| [How do I forgive a brother who wrongs me?](forgiveness.md) | Luke 17:3–5, Matthew 18:15–35 |

## Covenants and things to come

| Question | Passages to read first |
|---|---|
| [Who inherits the promises to Abraham?](israel-and-the-covenants.md) | Galatians 3:16–29, Romans 11:25–27 |
| [When are believers caught up to meet the Lord?](tribulation-and-rapture.md) | Matthew 24:29–31, 1 Thessalonians 4:13–18 |
| [Will the antichrist be a Jew or a Roman?](antichrist.md) | John 5:43, Daniel 9:26, Daniel 11:37 |
| [What happens at the resurrection?](resurrection.md) | 1 Corinthians 15:35–54, John 5:28–29 |
| [How do judgment and rewards relate to salvation?](judgment-and-rewards.md) | 1 Corinthians 3:11–15, 2 Corinthians 5:10 |

## Follow one passage into another study

- **Genesis 15 and 22.** Track Abraham through [James and Romans](james-2-and-romans-4.md), then ask how Paul's illustration fits the [gift of salvation](salvation.md).
- **Jonah 3.** Identify the threatened judgment, then compare the [repentance of Nineveh](repentance.md) with the consequences of sin for a [child of God](eternal-security.md).
- **Acts 8.** Look closely at [the words of verse 37](kjv.md), then ask why Philip went down into [the water](baptism.md).
- **Acts 10 and 11.** Compare Peter's preaching with his account of the same event. Trace [belief and repentance](repentance.md) and the timing of [baptism](baptism.md).
- **Ephesians 1, 2 and 4.** Follow Paul's use of trust, grace and works in [salvation](salvation.md), then compare the two references to [sealing by the Spirit](eternal-security.md).

## Checking a sermon

The linked VTT files contain timed captions. Timestamps refer to the full recording, including any material before the sermon. Where a catalog ID appears after a link, it identifies the same recording in the local library. A folder or filename can supply an attribution or title when a separate description is absent. Treat uncertain attributions accordingly.

For example, compare Pastor Anderson's words at 14:55 and 17:16 in [James 2 In Context](james-2-and-romans-4.md). The first gives the objection and the second his answer. Check Bible quotations against the KJV itself because a caption can mishear a word.

From the project directory, read that exchange locally and find other James 2 sermons that discuss Romans 4:2.

```sh
python3 bible.py context 0f8a90460872824a 14:55 18:02
python3 bible.py verse "Romans 4:2" --title "James 2"
```

For an example where two pastors differ, compare the readings of “one baptism” in Ephesians 4:5 in [the study on the local church](local-church.md).
