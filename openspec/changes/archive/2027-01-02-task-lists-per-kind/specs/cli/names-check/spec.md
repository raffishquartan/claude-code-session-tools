## ADDED Requirements

### Requirement: Task lists
The check SHALL name each task list that several projects or repos used, and each that exists under its old and its new name, as worth knowing and not as a problem.

#### Scenario: A project and a repo
- **WHEN** `project-bravo` is a project and a repo and there is a task list `project-bravo`
- **THEN** the check names both owners and the list, and exits 0
