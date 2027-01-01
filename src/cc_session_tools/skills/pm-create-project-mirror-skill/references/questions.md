# Scope questions (phase 1)

Ask these once, as one numbered block. Skip any the user's request already answers.

1. **Source.** Which system, and which part of it (a mailbox, a chat app, a recorder's cloud, a case portal, a shared drive folder, a ticket tracker)?
2. **Records.** What counts as a record worth mirroring: every item, only items involving certain people, only items matching a matter, only items tagged by the user?
3. **Projects.** Which projects does it serve? One project, or the user's whole set with a per-project relevance source (a relevance spec, a monitored-sender table, a tag)?
4. **Read only.** Is reading enough? Default yes; a mail source also sets its two mirror labels (`pm-project-mirror-reference/references/closeout.md` section 8). Anything beyond reading (labelling, marking read, tagging) must be named and confirmed for this source.
5. **Why mirror.** What will the copies be used for (evidence, search, timelines, cost tracking)? This sets how exact the capture must be: a verbatim transcription plus a visual record, or a summary.
6. **Existing skills.** Does one of the existing mirror skills already cover the source or a near neighbour of it? If the user believes not, say what is different.
7. **Where it will live.** Which repository holds the skill: the shared tools package (generic, for any installer) or the user's own config repository (tied to the user's own systems)? A skill that names the user's real accounts or services belongs in the config repository.
8. **Keeping up.** What changes in the source from time to time (tool names, page layouts, export formats, local database formats), and how often does the user want a drift check?
