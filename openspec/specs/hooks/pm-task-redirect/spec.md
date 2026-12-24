# hooks/pm-task-redirect Specification

## Purpose
Keep actions in project records rather than on the task list.

## Requirements

### Requirement: Redirect TaskCreate
In a session inside an adopted project the hook SHALL deny `TaskCreate` with the action-record
command and the open workstreams. It SHALL allow it elsewhere, and when the store cannot be read.

#### Scenario: Not adopted
- **WHEN** the project has not adopted
- **THEN** the task is created and no store is created
