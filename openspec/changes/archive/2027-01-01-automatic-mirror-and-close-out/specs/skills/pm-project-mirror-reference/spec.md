## MODIFIED Requirements

### Requirement: Mirroring ends with the workstream update step
The close-out procedure SHALL run the cross-check against project records and the shared step in
`pm-project-layout-reference/references/records.md` at the end of every mirroring run, without being asked. Which rows are written at once and which wait
SHALL follow that step and `pm-update-central-files`. The central-files close-out remains an offer.

#### Scenario: Long-lived session
- **WHEN** a mirroring run finishes and the session carries on
- **THEN** the touched workstreams' updates are made or proposed at once, not at session end

## ADDED Requirements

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
