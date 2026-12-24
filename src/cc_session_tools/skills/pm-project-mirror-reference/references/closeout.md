# Project profile, record order and close-out

## 1. Project profile (read once per run)

Read these from the project CLAUDE.md by grepping its section headings; do not load the whole file. Ask the user once for anything missing, record the answer in the WORKLOG and propose it as a CLAUDE.md addition (a checkpoint item, not an automatic edit).

1. File-name pattern (with its unknown-time token and attachment suffix): the project's CLAUDE.md wins, else the defaults in `references/file-names.md`.
2. Folder layout: `correspondence/` (flat or nested), `meetings-and-calls/`, filing destinations, workstream folders.
3. pdata groups: the `correspondence` group and its key field (`ccst pdata schema show --project <p> --group correspondence`); the `meetings-and-calls` group if any; the people groups.
4. Relevance source: a relevance spec, a monitored-sender table, or the matter column.
5. Channels monitored, and the WhatsApp policy (per message, per day, or not recorded).
6. Groups and files the project says to update after correspondence or calls (event, fact, decision, state logs, timelines, cost and invoice indexes, status files, people files).
7. Label scheme for archived mail, and where calls go.
8. Whether any matter is shareable in a cross-project message.

## 2. Order of record writing (orchestrating session only, one at a time)

1. Primary record (`correspondence` or `meetings-and-calls`): match on the key field, else `file_path`, else sender plus sent time plus subject; update if found, add if not.
2. Coordination and index records named in profile item 6. Skip a row whose source reference (key or file path) already exists. `ccst pdata add` assigns the record id (a UUID), so never compute one. If the group also carries its own running number in an extension field, list the group and take the next number immediately before each add. Report "skipped (none in this project)" or the reason for any group not written.
3. Workstream pointers or copies (a pointer row or a copied record, per the project's convention).
4. Filing copies of attachments to the destinations in profile item 2.
5. WORKLOG entry: ids fetched, verdicts, files and records written, anything skipped, new-person proposals.
6. People: only after the user confirms the report's new-person list; then write the records and a WORKLOG line.

The report states each outcome as "Structured record: <id or skipped (reason)>" and "Coordination record: <id or skipped (reason)>".

## 3. Cross-check against project records (offer, never automatic)

Compare the new items with the project's pdata groups (timeline, facts, deadlines, status), workstream files and central files. Output one table and write nothing:

| Finding | Source A | Source B | Proposed action |
|---|---|---|---|

Finding types: contradiction, gap (the project record lacks something the new item states), superseded statement, new or moved deadline, new person or organisation, evidence the item supports or weakens. Every row names both sources by path or key.

## 4. Close-out (offer, never automatic)

Offer `pm-update-central-files` for the checkpoint items (central files, project CLAUDE.md, commit). Say what the mirror already wrote so it is not repeated.

## 5. Cross-project handoff

When an item belongs to another project, send `ccmsg send --to-project <that project folder> --subject ... --body-file ...` (check flags with `ccmsg send --help`). Body: file paths, record keys, selectors, and an instruction to copy with `master_copy:` frontmatter naming this project's copy as the master. Include summaries only if profile item 8 says the matter is shareable. Never write into the other project's folders. Note the handoff in this project's WORKLOG.

## 6. Workstream update (every run, without being asked)

After the report, run "Update the workstreams this session touched" in `pm-project-layout-reference/references/records.md`. It is separate from the workstream pointers of section 2 and from the offers of sections 3 and 4, and it prints its own result lines. It writes only after the user approves; a subagent or unattended run writes nothing and returns the proposed rows.
