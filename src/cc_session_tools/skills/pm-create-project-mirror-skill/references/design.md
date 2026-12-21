# Design a mirror skill (phases 3 to 7)

## 1. Access (phase 3)

Pick the most direct read path that works, in this order, and record the choice with the reason.

| Path | Use when | Watch for |
|---|---|---|
| An MCP server with read tools | The system has one | Tool names change between versions: confirm the exact name with a tool search, never guess. Read tools only; list the write tools so the skill can forbid them |
| A browser tool on the signed-in page | No API, the user is signed in | Opening an item can mark it read: say so and avoid it, or note it as a known side effect |
| A local database or export file | The app keeps local data | Formats change with app updates; the file may be locked or in a protected folder; some content is stored in an encoded blob |
| An API with the user's credential | Documented API | Credentials come from the user's own config, never from the skill text |

Prove one real read of one real unit before going further, with the user's go-ahead. Write down what the path cannot see (attachments, edited or deleted items, other devices, items older than a retention window) and carry it into the skill as a stated limit.

## 2. Unit, key and verdicts (phase 4)

- **Unit.** The smallest thing archived and referred to later: a message, a day of messages, a recording, a ticket. One unit gives one transcription or extract, one visual or source record, its attachments and one pdata row.
- **Natural key.** An identifier from the source that stays the same on a re-run, so a second run never duplicates. Prefer the source's own id; else a stable combination (sender, timestamp to the second, first characters of the text). State what happens on a key clash.
- **Verdicts.** Every unit gets exactly one before anything is written: `archive`, `reject` (looked relevant, is not) or `unsure` (the user decides, in one table). Each carries a basis quoted from the opened content, never inferred from a title or a subject line. Use these words, because the report renderer accepts only them for correspondence-style units (archived, rejected, unsure); recordings use mirrored, ready, not-ready and skipped (see the renderer's docstring).
- **Selectors.** How the source's people map to the project's key people (an address, a phone number, a handle). Use the `pm-project-mirror-reference` key-parties procedure; an unknown participant is listed as unresolved, never guessed.
- **Groups and third parties.** If a unit includes people other than the key people (a group chat, a shared thread), the user confirms before it is archived, with those people's inclusion stated.

## 3. Storage (phase 5)

- Read the project's CLAUDE.md headings for the file-name pattern (else the defaults in `pm-project-mirror-reference/references/file-names.md`; state the skill's pattern as "default for <kind>" plus deviations, never a copy), the folder layout and the relevance source; do not load the whole file. Ask once for anything missing and propose it as a CLAUDE.md addition.
- Prefer the existing `correspondence` or `meetings-and-calls` pdata groups when the data fits. Otherwise design a new group with `pm-pdata-design-schema` before writing anything.
- Order of writing and the close-out follow `pm-project-mirror-reference/references/closeout.md`. The orchestrating session writes pdata, coordination logs and people records, one at a time; subagents only classify and capture.
- Subagents classify and capture; they never write records.
- The report goes through `pm-project-mirror-reference/scripts/render_report.py`. If the new source needs a column the renderer lacks, change the renderer in its own reviewed change; do not hand-write tables.

## 4. Test (phase 7)

1. **Dry run.** One real unit: open it, give the verdict with a quoted basis, run the capture to a scratch folder, build the report JSON, run the renderer. Nothing is written to the project.
2. **First write.** With the user watching, on one unit: files, pdata row, close-out. Check the row with a query that must return exactly one row.
3. **Re-run.** Run the same unit again; it must be recognised by its natural key and not duplicated.
4. **Wording tests.** For each sentence the procedure depends on (a hard stop, a quoted-basis rule, a limit of the access path), add a marker-phrase test like `tests/test_mirror_reference_skill.py`, so rewording cannot silently drop it.
5. **Fixtures.** Invented names, `example.com` addresses, fiction-range phone numbers, `project-alpha`; never a real account or message.
