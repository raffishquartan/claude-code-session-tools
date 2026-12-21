## Context

Evidence read: the pattern sites above; no shipped file defines an unknown-time token or an
attachment suffix; `tests/test_shipped_skill_references.py` forbids naming skills outside the package
(and has known limits, so the new text is also read by eye); `tests/test_mirror_reference_skill.py`
holds marker phrases as (file, phrase) rows.

## Decisions

1. **Home**: `pm-project-mirror-reference/references/file-names.md`. One source: each fact once.
   The file-type vocabulary table stays in `pm-project-layout-reference` section 6 (its owner); the
   pattern line there becomes a pointer, the section's intro sentence stays and is reworded to point
   at `file-names.md`. `att` is not a file type and is never added to that table.
2. **Defaults per kind** (existing values, so no project is renamed):
   - Correspondence: `<yyyy.MM.dd> <HHmm> - <sender> <channel> to <recipient>.<ext>`. The space
     style is the existing default; a project may use the dash style `<yyyy.MM.dd>-<HHmm>` instead
     by saying so in its CLAUDE.md.
   - Calls and meetings: `<yyyy.MM.dd>-<HHmm>--<participants>--<purpose>--<file type>.<ext>`.
   The delimiters differ because a message record names a direction and a recording names a group
   of participants and a file role.
3. **Unknown-time token** `xxxx` replaces `<HHmm>` in the correspondence pattern when the source
   gives no time at all (for example a date-only letter). It does not apply to calls, which always
   have a start time. A day-level unit of timestamped messages (one file per day) uses the first
   message's time, so decision 3 and messaging-app handling agree; stated once, in `file-names.md`.
4. **Attachment suffix**: `-att-<n>` appended to the parent file's basename, before the extension,
   for every kind; `<n>` starts at 1 in source order. The parent is the record file the attachment
   arrived with: the message file for correspondence, the summary file for a call (else the
   transcript). Attachments are never the message's record or visual record.
5. **Precedence**: project CLAUDE.md, then the mirror skill's stated deviation, then the default.
   A skill states "default for <kind>" plus only its deviations. If the project's pattern conflicts
   with the skill's deviation, the project wins.
6. **Token rules**: `<participants>` are display names in the order the project uses, separated by
   `, ` in the correspondence form and by `+` in the calls form (the project may change this);
   `<channel>` is the source kind in lowercase (email, sms, a chat app's name); `<purpose>` is a
   short lowercase phrase; none may contain `--` (the calls delimiter) or characters illegal in file
   names. A group-chat recipient is the project's chosen, sanitised label. Examples are fictional.
7. **pm-update-central-files, pdata and project files**:
   - Both are CHECKPOINT rows (adding rows needs judgement); nothing is written before approval.
   - Pdata scope: groups the WORKLOG mentions, plus groups the project CLAUDE.md says to update
     after the kind of work done; "should have touched" is judged only from the latter. Evidence:
     `ccst pdata schema list --project <p>` (`row_count`, `max_updated_at` as epoch) and
     `ccst pdata query --project <p> --group <g> --newest N` compared with the session's start.
   - `session-output` is excluded (AUTO item 3 owns it).
   - Same guard as AUTO item 3: outside `$CLAUDE_SESSION_TOOLS_PROJ_ROOT` the pdata commands fail,
     the pdata row is skipped, and the report says why.
   - Writing follows the match-before-add and one-at-a-time rules of `closeout.md` section 2, not
     its mirror-specific order.
   - Report lines: pdata groups updated and project files updated, each with a reason, or "none
     applicable" with the reason. Workstreams are untouched.
8. **Step 1b audit excludes `-att-<n>` files** from both the `.md` record and the visual record
   checks.
9. **Template phase**: the pattern is read in the template's phase 1 (Profile) and the create skill's
   storage phase (5); both point to `file-names.md`.
10. **Duplicate test**: scoped to `src/cc_session_tools/skills/**`, matches the two full pattern
    strings (not tokens, so `<yyyyMMdd-HHmmss>` does not match). It catches verbatim copies only; a
    reworded copy is caught by reading.

## Review findings not adopted

- A new mechanism for the marker tests: not needed; rows are added to the existing COVERAGE list.
- `tests/test_date_format_conformance.py`: checked, it scans Python only; the dotted dates appear
  in skill markdown patterns only and prose uses ISO.
- Existing `file-type` table gaps (no `.ext` rule): out of scope.
