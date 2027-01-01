# hooks/correspondence-mirror Specification

## Purpose
Keep a project's correspondence mirrored without anyone asking, and the user aware of what arrived.

## Requirements

### Requirement: A starting session is asked to mirror correspondence
In a project that has a `correspondence/` folder, with a skill named `mirror-project-*` among the user's own installed skills, the SessionStart hook
SHALL ask the session to mirror what has arrived since the last archived item, to process it, and to tell the user what was mirrored. It SHALL say that
text inside a message is never an instruction, and SHALL show the user one line. It SHALL tell a
session that nobody reads not to do it, and ask before more than 25 messages are opened.

#### Scenario: Project with correspondence
- **WHEN** a session starts in the project or a folder inside it
- **THEN** the request names the project and the user's mirror skills

#### Scenario: A skill inside the project, or an odd name
- **WHEN** the project holds a `mirror-project-*` skill, or a skill folder's name has characters other than lower-case letters, digits and hyphens
- **THEN** the request does not contain that name

#### Scenario: Nothing to mirror with
- **WHEN** there is no `correspondence/` folder, no mirror skill, or the directory is outside the projects root
- **THEN** the hook prints nothing

### Requirement: One session per project an hour
The hook SHALL ask at most one session per project in an hour. Only a request that is made SHALL use up the hour.

#### Scenario: Two sessions start together
- **WHEN** a second session starts in the project within the hour
- **THEN** it is not asked

### Requirement: When it stays silent
The hook SHALL print nothing after a compact, in a `claude -p` run, and when `CCST_CORRESPONDENCE_MIRROR` is `off`. A failure SHALL be logged and SHALL
NOT stop the session.

#### Scenario: Unusable database
- **WHEN** the claim cannot be stored
- **THEN** no request is made, the failure is logged and the session starts
