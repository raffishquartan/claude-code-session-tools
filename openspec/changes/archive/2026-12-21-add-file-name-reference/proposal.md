## Why

The file-name pattern for mirrored records is written in more than one place and the copies differ:

- `pm-update-central-files` step 1b repeats the correspondence pattern
  `<yyyy.MM.dd> <HHmm> - <sender> <channel> to <recipient>.<ext>`.
- `pm-project-layout-reference` section 6 holds the calls pattern
  `<yyyy.MM.dd>-<HHmm>--<participants>--<purpose>--<file type>.<ext>`.
- `pm-project-mirror-reference/references/closeout.md` item 1 asks for the "file-name pattern for
  correspondence and for calls, including the unknown-time token and the attachment suffix", but no
  shipped file defines the unknown-time token or the attachment suffix.
- `pm-create-project-mirror-skill` says the pattern is "taken from the project's CLAUDE.md" and
  points nowhere, so a mirror skill for a call, meeting, mail or messaging source has no guidance
  when the project says nothing.

The package needs one shipped file that says how a skill specifies a file-name pattern.

A second gap: a close-out in a project with pdata and project-owned files does not check them.
`pm-update-central-files` handles WORKLOG, memory, the session-output index, `out/` renames,
CLAUDE.md, central coordination files, git and the correspondence audit. The wanted behaviour: check
that the pdata groups the session worked on have their rows, update the project files the project
CLAUDE.md names (analysis write-ups, deadline tables, people files, pointer files), and report both.
Workstreams are out of scope until their design exists.

## What Changes

- New `pm-project-mirror-reference/references/file-names.md`, the one source for file-name patterns:
  tokens (date, time and the unknown-time token `xxxx`, participants or sender and recipient,
  channel or purpose, file type, attachment suffix `-att-<n>`), a default per kind (correspondence,
  messaging apps, calls and meetings), and the precedence: project CLAUDE.md, then a deviation the
  mirror skill states, then the default.
- `pm-project-layout-reference` section 6 keeps its intro and the file-type table; the pattern line
  becomes a pointer to `file-names.md`.
- `closeout.md` profile item 1 points to `file-names.md` (keeping a short gloss).
- `pm-create-project-mirror-skill` storage phase, `references/design.md` section 3 and the template's
  Profile line point to `file-names.md`.
- `pm-update-central-files`: step 1b drops the copied pattern, points to `file-names.md`, and
  excludes attachment files from the audit; new CHECKPOINT rows for pdata groups and for project
  files the project CLAUDE.md names; the final report lists both.
- Marker-phrase tests; a test that the two full pattern strings occur in `file-names.md` only
  within the shipped skills.
- CHANGELOG entry under Unreleased; no version change.

## Capabilities

### New Capabilities
- `skills/pm-update-central-files`: what the wrap-up skill covers (first spec for it).

### Modified Capabilities
- `skills/pm-project-mirror-reference`: adds the file-name reference.
- `skills/pm-create-project-mirror-skill`: storage phase points to it.

## Impact

- Skill text and tests only; no CLI, hook or data change.
- Existing projects keep working: a pattern in their CLAUDE.md wins, so nothing is renamed.
