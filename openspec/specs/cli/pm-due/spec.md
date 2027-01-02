# cli/pm-due Specification

## Purpose
A read-only view of what is overdue, due soon or unchecked across project records.

## Requirements

### Requirement: Due items command
`ccst pm due` SHALL take `--project project:NAME` or `--all-projects`, `--days N` (default 14) and
`--format table|json`, list open `deadlines` records overdue or due within N days, count undated and
rows with no or an unlisted state, and list stale workstreams. It SHALL change no record and create no store.

#### Scenario: Unknown project
- **WHEN** the named project has no store
- **THEN** the command exits 2 with a message and creates no file

#### Scenario: One store cannot be read
- **WHEN** `--all-projects` meets an unreadable store
- **THEN** the others are reported, the failure is named on stderr and the exit status is 1
