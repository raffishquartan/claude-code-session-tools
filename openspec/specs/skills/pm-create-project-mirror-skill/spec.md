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
