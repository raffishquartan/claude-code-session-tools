# cli/sessions-backfill Specification

## Purpose
Makes sessions that predate `sessions.db` (or were synced from another machine) visible to `ccs`/`ccl --global`.

## Requirements

### Requirement: Backfill imports folders that have no row
`ccst sessions backfill` SHALL insert one `sessions` row per transcript whose `custom-title` equals the basename or tag suffix of a valid `cc-sessions/<basename>/` folder directly under a project in a configured session root. The row's uuid SHALL be the transcript file's stem, its `start_date` the basename's date, its `last_active` the transcript's modification time and its `last_opened` empty. It SHALL NOT insert a row whose `(project_dir, basename, uuid)` exists and SHALL NOT modify an existing row.

#### Scenario: Missing row
- **WHEN** a session folder has a matching transcript and no row
- **THEN** `--execute` inserts the row and a second run imports nothing

#### Scenario: Forked session
- **WHEN** two transcripts carry the same `custom-title`
- **THEN** each gets its own row

#### Scenario: Existing row
- **WHEN** a row already exists for that uuid
- **THEN** it is counted as already recorded and left unchanged

### Requirement: Folders without a transcript are reported
A folder with no matching transcript SHALL NOT produce a row; it SHALL be listed in the report.

#### Scenario: No transcript
- **WHEN** a session folder has no matching transcript on this machine
- **THEN** no row is written and the report lists it under "no transcript"

### Requirement: Dry run by default with date bounds
Without `--execute` the command SHALL write nothing and print what it would import. `--since` and `--before` SHALL take `YYYYMMDD` values (anything else exits 2 naming the format) and bound the folder's start date (inclusive and exclusive). A missing or invalid roots configuration SHALL exit 1 with the roots-config error.

#### Scenario: Dry run
- **WHEN** run with no flags
- **THEN** the output says "would import N", names `--execute`, and the database is unchanged

#### Scenario: Bad date
- **WHEN** `--since 2026-01-01` is given
- **THEN** exit status 2 and the message names YYYYMMDD
