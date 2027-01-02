## ADDED Requirements

### Requirement: No file changes before every installed version reads the new names
`ccst names rewrite --write` SHALL change no file, exit 1 and say why while records or messages have yet to move to the form of 7.0.0, when no `ccst` is on the PATH,
and while one on the PATH is older than 6.24.0 or does not tell its version. Without `--write` the diff SHALL be shown in each of these cases.

#### Scenario: Records wait
- **WHEN** a store is in the place of 6.x and `ccst names rewrite --write` runs
- **THEN** no file changes, the exit code is 1, and stderr names `ccst upgrade`

#### Scenario: Older installation
- **WHEN** the records moved and the `ccst` on the PATH is 6.14.1
- **THEN** no file changes, and stderr names its path and version
