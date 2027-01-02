## MODIFIED Requirements

### Requirement: `ccst upgrade` does what is left, in the safe order
`ccst upgrade` SHALL do in this order: the migration; the names in the user's instruction files; the jobs with bare names; the task lists; in a terminal, the offer
to approve from the phone; the health check. It SHALL end with the list of what is left, exit 1 while something is, and be safe to run again. A step that fails SHALL NOT
hide the later ones. A name that is perhaps in no command SHALL be shown and not count as left. When the records moved before, the
backup of that run SHALL be named. No job SHALL have to be paused for it. A job that was suspended after a failure that named `ccst upgrade` SHALL be on again after the
migration.

#### Scenario: Everything done
- **WHEN** it runs a second time
- **THEN** it changes nothing, and nothing is left to do

#### Scenario: After a failure
- **WHEN** an earlier run stopped half way
- **THEN** it goes on with what is left

#### Scenario: Job suspended for another reason
- **WHEN** a job is suspended and its last failure does not name `ccst upgrade`
- **THEN** it stays suspended

### Requirement: The user's files change only after a yes
`ccst upgrade` SHALL show the change of the files as a diff and write only after `y` or `yes` in a terminal, or with `--write-texts`. It SHALL write nothing while
the records wait, or while a `ccst` older than 6.24.0 is on the PATH. The global `CLAUDE.md`, each file that it imports and each copy of them SHALL get a question of its
own, after its lines were shown, and SHALL never be written without it. Without a yes, their lines SHALL be in the list of what is left. Nothing SHALL be asked when
`CLAUDECODE` is set.

#### Scenario: Declined
- **WHEN** the answer is empty
- **THEN** no file changed, and the command to change them is given

#### Scenario: No terminal
- **WHEN** it runs in a job without `--write-texts`
- **THEN** it asks nothing and changes no file

#### Scenario: Global file accepted
- **WHEN** the user says yes to a line of the global `CLAUDE.md`
- **THEN** it is changed, and `ccst names rewrite --undo` puts it back

#### Scenario: Global file with --write-texts
- **WHEN** it runs with `--write-texts`
- **THEN** the global `CLAUDE.md` stays as it is, and its lines are left to do

### Requirement: The upgrade tells what happens to the task lists
`ccst upgrade` SHALL name the projects and repos whose list moves at their next `ccd` or `ccr`, which does not count as left, and move none of these. For a list that
several of them used it SHALL ask in a terminal whose it is, and give it to that one after a copy, when no session is open in the folder of any of them. Without an
answer that list, and a list that exists under both names, SHALL count as left, with the paths and what to do.

#### Scenario: A list that will move
- **WHEN** only the project `project-alpha` used the list `project-alpha`
- **THEN** it is named, and the exit code is not 1 because of it

#### Scenario: A shared list
- **WHEN** the user gives the number of one of the two owners
- **THEN** the list has the name of that owner, nothing is left for it, and the other owner begins a list of its own

#### Scenario: A shared list in use
- **WHEN** a session is open in the folder of one of the owners
- **THEN** the list stays, that folder is named, and the list counts as left

#### Scenario: A root that cannot be read
- **WHEN** a list has its old name and the variable of a root names a folder that cannot be read
- **THEN** the list counts as left, with that root as the reason

## ADDED Requirements

### Requirement: Jobs change only after a yes
For each scheduled job with a bare name whose meaning is certain, `ccst upgrade` SHALL show the present and the new command and change the job only after `y` or `yes`
in a terminal. It SHALL first keep the old commands in a file and then print the command that takes the change back. A job that was edited since it was read SHALL stay. Every
other job with a bare name, and each one without a yes, SHALL be in the list of what is left.

#### Scenario: Accepted
- **WHEN** a job runs `ccst pdata verify --project project-alpha` and the user says yes
- **THEN** it runs `ccst pdata verify --project project:project-alpha`, with the same cadence and settings

#### Scenario: Not certain
- **WHEN** a job names something that no project and no repo is called
- **THEN** nothing is asked, and the job is left to do
