## MODIFIED Requirements

### Requirement: Stores
For each record store that has yet to move the check SHALL report its size, and a problem when it cannot be opened, fails SQLite's `quick_check`, has a name that no
command takes, has a folder whose name differs only in case, or when something else is in its place in 7.0.0. A store without a folder, a name that a repo has
too, and a store of an old format or with an unfinished change of format, which moves as it is, SHALL be told without being a problem. Less free space than two
copies of all stores need SHALL be a problem.

#### Scenario: Store and folder differ in case
- **WHEN** the store is `project-alpha.db` and the only folder is `Project-Alpha`
- **THEN** the check names both spellings and exits 1

#### Scenario: Store of format 3
- **WHEN** a store has integer record ids and nothing else is in the way
- **THEN** the check names `ccst pdata migrate-uuid` for it and exits 0
