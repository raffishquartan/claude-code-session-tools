## Why

- Correspondence is mirrored only when the user asks. Reviews of several sessions found messages missing from projects because nobody asked.
- `/pm-update-central-files` proposes updates and waits, and looks only at the groups and files the session worked on. New information that bears on
  another record or file is missed, and users had to give a second instruction to have files on disk updated.
- Users with a mail handler want to mark a message "mirror this into project X". Mirror skills look only for key people.
- A recording can be mirrored as audio only, but the report renderer has no status for it.

## What Changes

- A session that starts in a project with a `correspondence/` folder mirrors what has arrived, and close-out does the same. Both tell the user what
  arrived, because other people expect the user to have read it.
- `/pm-update-central-files` cross-references the session's new information with the whole project, and updates pdata and files on disk in the same run.
  A fixed list says what still waits for approval.
- The shared workstream step writes its safe rows at once and asks about the rest.
- Mirror skills for mail also search the project's request label, and swap it for the archived label. A label that cannot be created is flagged at the
  top of the report.
- The renderer gets the status `audio-only`, and the recordings reference two fields.

## Capabilities

### New Capabilities

- `hooks/correspondence-mirror`: when a starting session is asked to mirror.

### Modified Capabilities

- `skills/pm-update-central-files`: what it does without asking and what waits.
- `skills/pm-records-standard`: which rows of the update step are written at once.
- `skills/pm-project-mirror-reference`: cross-check, report of what arrived, mail labels, audio-only.
- `skills/pm-create-project-mirror-skill`: the label exception to read-only.

## Impact

One new hook and table, five skills, the renderer, README, `docs/project-management.md`, CHANGELOG. Minor release (6.18.0). Sessions write more without
asking than before: see the design for the limits.
