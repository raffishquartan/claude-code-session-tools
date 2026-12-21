# pdata/fixed-limit-check Specification

## Purpose
Defines the `ccst doctor` check that finds hard-coded `ccst pdata` read limits in instruction files and skills.

## Requirements

### Requirement: doctor finds hard-coded limits that drop records
`ccst doctor` SHALL scan the user's Claude instruction files, installed skills and each project's
instruction files and skills, and WARN once per file, naming the path and line numbers, where a
`ccst pdata list` or `query` command has a literal `--limit` from 2 to 9999, or a `search` command has
one without `--sort`. With no finding it SHALL report one OK result. It SHALL NOT change any file.

#### Scenario: Fixed limit in a project doc
- **WHEN** a project's `CLAUDE.md` contains `ccst pdata list --project project-alpha --group notes --limit 1000`
- **THEN** doctor reports a WARN naming that file and line

#### Scenario: Harmless forms are not flagged
- **WHEN** files contain only `--limit 1`, `--limit 100000`, `--limit N`, `--newest 20`, `search ... --sort created_at --desc --limit 5` or `ccst telemetry query --limit 500`
- **THEN** doctor reports OK for this check

#### Scenario: Command wrapped over lines
- **WHEN** the command is split by a trailing `\` or wraps inside backticks
- **THEN** it is still flagged

#### Scenario: Linked skill folder
- **WHEN** an installed skill folder is a symlink holding a flagged command
- **THEN** it is flagged

### Requirement: Shipped content holds no such limit
The bundled skills and README SHALL pass the same scan.

#### Scenario: Repository scan
- **WHEN** the test suite scans the bundled skills and README
- **THEN** there are no findings
