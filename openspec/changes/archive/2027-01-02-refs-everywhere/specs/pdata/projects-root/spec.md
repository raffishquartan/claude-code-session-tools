## MODIFIED Requirements

### Requirement: One rule decides the projects folder
Every `ccst pdata` and `ccst pm` command (except the session-output index, which scans the session root), their hooks and jobs, and
`ccst doctor` SHALL take the projects folder from
`CCST_PROJECTS_ROOT` when it is set and not empty, else from `CLAUDE_SESSION_TOOLS_PROJ_ROOT` when it is set and not empty, else `~/cc`.
A leading `~` SHALL be expanded.

#### Scenario: Only the session root is set
- **WHEN** `CLAUDE_SESSION_TOOLS_PROJ_ROOT` names a folder and `CCST_PROJECTS_ROOT` is not set
- **THEN** `ccst pdata dump --project project:project-alpha` publishes to `project-alpha` inside that folder

#### Scenario: Both are set
- **WHEN** both variables are set to different folders
- **THEN** `CCST_PROJECTS_ROOT` is used

#### Scenario: Neither is set
- **WHEN** neither variable is set, or both are empty
- **THEN** `~/cc` is used
