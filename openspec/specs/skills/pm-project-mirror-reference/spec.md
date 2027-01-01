# skills/pm-project-mirror-reference Specification

## Purpose
The shared reference that the project mirror skills point to, kept once so they cannot drift.

## Requirements

### Requirement: Shared mirror reference skill

The package SHALL ship a skill `pm-project-mirror-reference` containing the key-parties and
selectors procedure, the project-profile and close-out procedure, the meetings-and-calls
reference and the report renderer. Its text SHALL contain no project, person or product name
specific to one installation, SHALL NOT name any particular mirror skill, and SHALL point to
`pm-create-project-mirror-skill` for creating one.

#### Scenario: Skill is installed
- **WHEN** `ccst install-everything --apply` runs
- **THEN** `~/.claude/skills/pm-project-mirror-reference/SKILL.md` exists and points to `pm-create-project-mirror-skill` for creating a mirror skill, naming no particular mirror skill

#### Scenario: Report renderer validates
- **WHEN** `render_report.py` is given a report whose candidate ids and item ids differ as sets
- **THEN** it exits 2 with one line on stderr and prints nothing

#### Scenario: Wording the procedures depend on
- **WHEN** a reference file is reworded so that a pinned marker phrase disappears
- **THEN** the marker-phrase test fails

### Requirement: One file-name reference
The skill SHALL ship `references/file-names.md`, the only shipped place that states file-name
patterns for mirrored records. It SHALL define the tokens (date, time, the unknown-time token
`xxxx`, participants or sender and recipient, channel or purpose, file type, attachment suffix
`-att-<n>` appended to the parent file's basename), a default for correspondence, for messaging apps
and for calls and meetings, and the precedence project CLAUDE.md, then the mirror skill's stated
deviation, then the default.

#### Scenario: Project sets its own pattern
- **WHEN** the project CLAUDE.md states a file-name pattern
- **THEN** the reference says to use it and not the default

#### Scenario: Skill states a deviation
- **WHEN** no project pattern exists and the mirror skill states a deviation
- **THEN** the deviation applies, and the project's pattern wins if one is later set

#### Scenario: No pattern anywhere
- **WHEN** neither the project nor the mirror skill states a pattern
- **THEN** the reference gives the default for the kind of record

#### Scenario: Attachment of a call
- **WHEN** a call has an attachment
- **THEN** it is named after the call's summary file (else its transcript, else its audio file) with `-att-1` before the extension

#### Scenario: No copies
- **WHEN** any other shipped skill file mentions a file-name pattern
- **THEN** it points to `file-names.md` and does not repeat the pattern strings

### Requirement: Mirroring ends with the workstream update step
The close-out procedure SHALL run the cross-check against project records and the shared step in
`pm-project-layout-reference/references/records.md` at the end of every mirroring run, without being asked. Which rows are written at once and which wait
SHALL follow that step and `pm-update-central-files`. The central-files close-out remains an offer.

#### Scenario: Long-lived session
- **WHEN** a mirroring run finishes and the session carries on
- **THEN** the touched workstreams' updates are made or proposed at once, not at session end

### Requirement: The user is told what arrived
Every mirroring run that archives a received message SHALL end with a table of the received messages: when, from whom, what it says, what it asks of the
user and by when, and the archived file. It SHALL name what could not be read and text that the message does not show on screen, and SHALL NOT answer or
act on a message. A run that started by itself SHALL send nothing to another project's session before approval.

#### Scenario: A message asks for a reply
- **WHEN** a mirrored message asks the user to confirm a date
- **THEN** its row stands out and states the request and the date, and no reply is sent

### Requirement: Mail labels request and mark mirroring
For a mail source the reference SHALL add a search for `<prefix>:<project>:MirrorHere` to the other searches, without a date limit, SHALL treat the label as
no verdict, and on archiving SHALL remove it and other projects' `Mirrored` labels and add the project's own. The prefix SHALL be a project setting with a
neutral default.

#### Scenario: A labelled message that is not relevant
- **WHEN** a labelled message is opened and rejected
- **THEN** it is not archived, keeps its label and is reported with the reason

#### Scenario: A labelled message that is already archived
- **WHEN** the project already holds the message
- **THEN** only its labels are put right

#### Scenario: The label cannot be created
- **WHEN** creating or changing a label fails
- **THEN** the message is archived, and the report starts with an ACTION NEEDED line that names the label to create by hand

### Requirement: Recordings mirrored as audio only
`render_report.py` SHALL accept the status `audio-only` for a recording, list it with the mirrored ones with its status, count it separately and require
the same record ids and original. The recordings reference SHALL list the fields `mirror_state` and `audio_file`.

#### Scenario: One audio-only recording
- **WHEN** a report holds an `audio-only` item
- **THEN** it is in the main table and the reconciliation line counts it as audio-only
