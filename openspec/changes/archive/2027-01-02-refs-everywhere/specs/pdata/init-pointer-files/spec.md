## MODIFIED Requirements

### Requirement: `--leave-no-pointer-files` suppresses pointer-file creation
`ccst pdata init --write` SHALL accept a `--leave-no-pointer-files` flag; when passed, the system
SHALL NOT write a pointer file for any entry cut over in that run, and `ccst pdata init --help`
SHALL describe both the default-on pointer-file behavior and this opt-out flag.

#### Scenario: A write run opts out of pointer files
- **WHEN** `ccst pdata init --project project:<name> --write --leave-no-pointer-files` cuts over one or
  more `db-owned` entries
- **THEN** no pointer file is created at any of those entries' original paths

#### Scenario: Help text documents the default and the opt-out
- **WHEN** a user runs `ccst pdata init --help`
- **THEN** the output describes that pointer files are written by default on cutover and that
  `--leave-no-pointer-files` suppresses them
