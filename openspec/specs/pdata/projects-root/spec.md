# pdata/projects-root Specification

## Purpose
Defines which folder holds the project folders, so `ccst pdata`, `ccst pm`, their hooks and `ccst doctor` always agree.

## Requirements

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

### Requirement: A project kept in the default folder stays there
When `CCST_PROJECTS_ROOT` is not set, the projects folder is not `~/cc`, and a project's folder exists under `~/cc` but not in the
projects folder, the system SHALL use the one under `~/cc`. When `CCST_PROJECTS_ROOT` is set, `~/cc` SHALL NOT be used.

#### Scenario: Only the old folder exists
- **WHEN** `CLAUDE_SESSION_TOOLS_PROJ_ROOT` names another folder and only `~/cc/project-alpha` exists
- **THEN** `pdata` reads and publishes in `~/cc/project-alpha`

#### Scenario: Both exist
- **WHEN** `project-alpha` exists in both folders
- **THEN** the one in the projects folder is used

### Requirement: Pdata files in two projects folders are reported
`ccst doctor` SHALL report every project that has its own folder in both places when the one under `~/cc` holds `pdata` files: FAIL
while the folder in use has no published dump, else WARN. The message SHALL NOT advise deleting files.

#### Scenario: The data may be only in the folder not in use
- **WHEN** both folders exist and only the one under `~/cc` holds a dump
- **THEN** `ccst doctor` fails the check and names both folders

#### Scenario: A link is one project
- **WHEN** `~/cc/project-alpha` is a link to the folder in use
- **THEN** the check passes
