## MODIFIED Requirements

### Requirement: `ccst upgrade` does what is left, in the safe order
`ccst upgrade` SHALL do in this order: the migration; the names in the user's instruction files; the jobs with bare names; the task lists; the health check. It SHALL end with the
list of what is left, exit 1 while something is, and be safe to run again. A step that fails SHALL NOT hide the later ones.
A name that is perhaps in no command SHALL be shown and not count as left. When the records moved before, the
backup of that run SHALL be named.

#### Scenario: Everything done
- **WHEN** it runs a second time
- **THEN** it changes nothing, and nothing is left to do

#### Scenario: After a failure
- **WHEN** an earlier run stopped half way
- **THEN** it goes on with what is left

## ADDED Requirements

### Requirement: The upgrade tells what happens to the task lists
`ccst upgrade` SHALL move no task list. It SHALL name the projects and repos whose list moves at their next `ccd` or `ccr`, which does not count as left. A list that
several of them used, and a list that exists under both names, SHALL count as left, with the paths and what to do.

#### Scenario: A list that will move
- **WHEN** only the project `project-alpha` used the list `project-alpha`
- **THEN** it is named, and the exit code is not 1 because of it

#### Scenario: A shared list
- **WHEN** the user gives the printed command for one of the two owners and runs `ccst upgrade` again
- **THEN** nothing is left for that list, and the other owner begins a list of its own

#### Scenario: A root that cannot be read
- **WHEN** a list has its old name and the variable of a root names a folder that cannot be read
- **THEN** the list counts as left, with that root as the reason
