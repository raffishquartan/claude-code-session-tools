## MODIFIED Requirements

### Requirement: `ccst pdata migrate-uuid` is a dry run unless `--write` is given
`ccst pdata migrate-uuid` SHALL take `--project project:NAME` or `--all-projects`, and `--dry-run` or
`--write` (mutually exclusive). With neither flag it SHALL behave as `--dry-run`. A dry run SHALL
print, per project, the plan (record counts per record group including soft-deleted rows, extension
tables and verify-watermark rows to be rewritten), every precondition and whether it holds, and
SHALL change nothing on disk.

#### Scenario: Default is a dry run
- **WHEN** a user runs `ccst pdata migrate-uuid --project project:p`
- **THEN** the plan is printed, exit status is 0 if every precondition holds, and the database and dump are unchanged

### Requirement: The id mapping is deterministic
Each integer id SHALL map to the UUIDv5 of the string `<project's bare name>:<integer id>` in a fixed namespace
UUID defined by the product. Two machines that migrate the same converged integer database SHALL
therefore produce identical UUIDs. The mapping SHALL be applied to `records.id`, to every extension
table's `record_id`, and to the verify watermark's `record_id`, for live and soft-deleted rows, and
SHALL leave every other column (version, timestamps, content, file_path, record_group) unchanged.

#### Scenario: Two machines migrate independently
- **WHEN** machines A and B hold identical converged format 3 databases for project p and each runs `migrate-uuid --write`
- **THEN** both databases contain the same set of UUID ids for the same records

#### Scenario: Soft-deleted rows are migrated
- **WHEN** a record has `deleted_at` set
- **THEN** it receives its mapped UUID and keeps its `deleted_at`, and the row counts per record group before and after are equal
