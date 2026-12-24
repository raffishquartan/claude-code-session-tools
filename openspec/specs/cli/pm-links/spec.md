# cli/pm-links Specification

## Purpose
Find everything that belongs to a workstream.

## Requirements

### Requirement: Tagging
In an adopted project `ccst pm link` SHALL tag a live record or project-relative path with a known
workstream once, and `--remove` SHALL take it off. It SHALL exit 2 otherwise.

#### Scenario: Repeat
- **WHEN** the same pair is linked twice
- **THEN** there is one link

### Requirement: Workstream view
`ccst pm show` SHALL list a workstream's status, open deadlines and actions, links and folder files
without changing anything.

#### Scenario: Unknown workstream
- **WHEN** the ws_id does not exist
- **THEN** it exits 2
