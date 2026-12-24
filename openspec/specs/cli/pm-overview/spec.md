# cli/pm-overview Specification

## Purpose
See where every project stands without opening each.

## Requirements

### Requirement: Overview
`ccst pm overview` SHALL list each project's open workstreams with next action and open action count,
and overdue and soon-due counts, changing no record and creating no store.

#### Scenario: One store is unreadable
- **WHEN** one project's store cannot be read
- **THEN** it is named, the others are shown and the command exits 1
