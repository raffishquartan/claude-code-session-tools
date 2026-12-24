# hooks/pm-due-digest Specification

## Purpose
Show a project's due items when a session starts, without anyone asking.

## Requirements

### Requirement: Session-start digest
The hook SHALL report, for the project holding the working directory, the counts of overdue, due soon,
undated and stale items and the five dated items nearest today.

#### Scenario: Nothing to report or not a project
- **WHEN** there is no store, nothing to report, or the directory is outside the projects root
- **THEN** the hook adds no context

#### Scenario: Failure
- **WHEN** the store cannot be read
- **THEN** the session is not blocked, nothing is added and the failure is logged
