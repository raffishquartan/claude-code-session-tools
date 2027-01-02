# cli/doctor-mutes Specification

## Purpose
Lets a user accept a `ccst doctor` problem everywhere, or for one repository or project, without hiding the same problem elsewhere.

## Requirements

### Requirement: Mute a check everywhere
`ccst doctor --mute CHECK` SHALL mute the check for every repository and project, including a check that gives one result per project, until
`ccst doctor --unmute CHECK`. Muting a single result by its full name SHALL keep working.

#### Scenario: A check with one result per project
- **WHEN** `pm:records` is muted and two projects have broken records
- **THEN** neither is reported

#### Scenario: One result by its full name
- **WHEN** `pm:records:project:project-alpha` is muted
- **THEN** a problem in `project-bravo` is still reported

### Requirement: Mute a check for one repository or project
`--mute` and `--unmute` SHALL accept `--repo repo:NAME|PATH` for a check that reports on repositories and `--project project:NAME` for one that reports on
projects, and SHALL then act on that repository or project only. Both options together, either without `--mute` or `--unmute`, a check
that does not take the option, and, for `--mute`, a repository the check does not read or that takes its hooks from the folder all repositories share, or a project that does not exist SHALL be refused with
exit code 2, nothing stored, and a message that says what is accepted.

#### Scenario: One repository
- **WHEN** `git:commit-hooks` is muted with `--repo repo:project-alpha` and `project-alpha` and `project-bravo` both lack the check
- **THEN** the warning names `project-bravo` only

#### Scenario: One project
- **WHEN** `pm:records` is muted with `--project project:project-alpha`
- **THEN** a problem in `project-bravo` is still reported

#### Scenario: A check without repositories
- **WHEN** the user runs `ccst doctor --mute version:pypi --repo repo:project-alpha`
- **THEN** the command exits 2 and names the checks that take `--repo`

#### Scenario: A repository that was deleted
- **WHEN** a muted repository no longer exists and the user un-mutes it by `repo:<name>` or its path
- **THEN** the mute is removed

#### Scenario: Un-muting at the other level
- **WHEN** a check is muted for one repository only and the user runs `--unmute CHECK` without `--repo`
- **THEN** the command exits 1, removes nothing and names the mutes that exist for that check

### Requirement: List mutes
`ccst doctor --list-mutes` SHALL list every mute with its date, and a scoped one with its `--repo` or `--project` option as `--unmute` takes it.

#### Scenario: Both kinds
- **WHEN** one check is muted everywhere and another for one repository
- **THEN** both are listed, the second with `--repo` and the path

### Requirement: Doctor leaves out muted problems
`ccst doctor` SHALL leave out muted WARN and FAIL results, say how many it left out and how to list the mutes, and not count them in its exit
code. With `--all` it SHALL show them marked `[MUTED]`. `--drift` SHALL leave out the same results.

#### Scenario: The only problem is muted
- **WHEN** the only problem is muted
- **THEN** `ccst doctor` shows no problem, says that 1 is muted, and exits 0

#### Scenario: All results
- **WHEN** the user runs `ccst doctor --all` with a muted problem
- **THEN** the problem is shown marked `[MUTED]`
