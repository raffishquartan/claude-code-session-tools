# skills/pm-create-project-mirror-skill Specification

## Purpose
Gives a repeatable procedure for creating a mirror skill for a new external source of project records.

## Requirements

### Requirement: Mirror skill creation procedure

The package SHALL ship a skill `pm-create-project-mirror-skill` whose procedure has nine phases (scope,
reuse check, access, unit and verdict model, storage, write, test, keep up to date, register) and whose
hard stops forbid writing to the source, writing before a verdict, inventing access and copying
shared text.

#### Scenario: Existing skill covers the source
- **WHEN** the requested source is another channel of an existing mirror skill's records
- **THEN** the procedure ends the reuse check by extending that skill and creates no new one

#### Scenario: Access not proven
- **WHEN** one real read of one real unit has not succeeded
- **THEN** the procedure stops at the access phase and reports what is missing

#### Scenario: Drift checks built in
- **WHEN** a mirror skill is created
- **THEN** it contains a last-verified line, a start-of-run check, an undecodable section in its report and marker-phrase tests

#### Scenario: Messaging apps
- **WHEN** the source is a messaging app
- **THEN** the created skill lists the message kinds it handles, reports each unhandled kind per run, and states what it does with edited and deleted messages

### Requirement: Storage phase uses the shared file-name reference
The storage phase and the template's Profile phase SHALL send the author to
`pm-project-mirror-reference/references/file-names.md` for the file-name pattern, and a created skill
SHALL state its pattern as the default for its kind plus deviations, not as a copy of the tokens.

#### Scenario: New messaging-app mirror skill
- **WHEN** a mirror skill is created for a messaging app and the project states no pattern
- **THEN** the skill's storage section names the correspondence default from `file-names.md` and lists only its own deviations

### Requirement: New mirror skills run the workstream update
The mirror skill template's phase 9 SHALL run the cross-check, the shared workstream update step and the list of what arrived before the offer,
keeping nine phases.

#### Scenario: A new mirror skill is written
- **WHEN** a skill is created from the template
- **THEN** its phase 9 runs those three steps and then makes the offer

### Requirement: The mirror labels are the one exception to read only
The hard stop against changing the source SHALL allow a mail source's two mirror labels and nothing else, and the template's discovery phase SHALL include
the request label for a mail source.

#### Scenario: A new mail mirror skill
- **WHEN** a mirror skill is created for a mail source
- **THEN** it searches the request label and may change only the two labels
