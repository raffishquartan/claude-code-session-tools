## MODIFIED Requirements

### Requirement: `status` reports every project
`ccp status` and `ccst orch status` SHALL print the strict root, then for each candidate project its name,
prompt state (`present`, `missing` or `invalid: <reason>`, using the start checks, with the location of
an older profile when one exists) and the newest `cc-sessions/yyyyMMdd-*` folder whose name contains
`orchestrat`, or `-`. A folder named by `CLD_SESSION_DIR` and any folder whose session is known to have no user
messages SHALL NOT count; a folder whose transcript cannot be found SHALL count; same-day numbered folders sort by number. It SHALL start and change no session
and SHALL exit 2 on extra arguments. With a project name it SHALL print that project's waiting messages and last run instead.

#### Scenario: Mixed projects
- **WHEN** `project-alpha` has a prompt and a used orchestration session folder and `project-bravo` has neither
- **THEN** the table shows `present` and the folder name for `project-alpha`, and `missing` and `-` for `project-bravo`

#### Scenario: Transcript gone
- **WHEN** an orchestration folder's transcript can no longer be found
- **THEN** the folder still counts, because it is not known to be empty

#### Scenario: Numbered folders
- **WHEN** `...-orchestration-9` and `...-orchestration-10` exist for the same day
- **THEN** `-10` is shown

#### Scenario: Just-created scaffold
- **WHEN** the newest orchestration folder holds a session with no user messages
- **THEN** the table shows the next older used folder, or `-`

#### Scenario: Own session
- **WHEN** `CLD_SESSION_DIR` names the newest orchestration folder
- **THEN** that folder is skipped

#### Scenario: Extra argument
- **WHEN** `ccp status project-alpha project-bravo` runs
- **THEN** a usage error is printed and the exit code is 2

#### Scenario: One project
- **WHEN** `ccp status project-alpha` runs
- **THEN** that project's waiting messages and last run are printed, not the table
