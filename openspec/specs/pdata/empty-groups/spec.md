# pdata/empty-groups Specification

## Purpose
TBD - created by archiving change pdata-empty-groups-and-rename-backup. Update Purpose after archive.

## Requirements

### Requirement: A group with an extension table is listed
`ccst pdata schema list` SHALL list every record group that has a record or an extension table.

#### Scenario: Fields added, no records
- **WHEN** a field is added to a new group and no record exists
- **THEN** `schema list` shows the group with `rows=0 ext=yes`
