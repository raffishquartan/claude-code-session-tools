# pdata/rename-group-backup Specification

## Purpose
TBD - created by archiving change pdata-empty-groups-and-rename-backup. Update Purpose after archive.

## Requirements

### Requirement: rename-group backs up only what it changes
Before writing, `ccst pdata rename-group --write` SHALL archive a snapshot of the project
database and the manifest when present, and SHALL NOT archive the rest of the project folder.

#### Scenario: Project with other files
- **WHEN** the project folder holds a manifest and other files
- **THEN** the backup contains the database snapshot and the manifest, and no other file

#### Scenario: Legacy manifest name
- **WHEN** the manifest has the legacy file name
- **THEN** the backup contains it

#### Scenario: Never migrated
- **WHEN** there is no manifest
- **THEN** the backup contains the database snapshot only

#### Scenario: Backup fails
- **WHEN** the backup cannot be written
- **THEN** nothing is renamed and the command reports the error
