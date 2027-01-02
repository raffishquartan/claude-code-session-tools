## MODIFIED Requirements

### Requirement: Only names in CCST commands change
A change SHALL be the insertion of `project:` or `repo:` directly before a name, and nothing else. The name SHALL follow `--project`, `--to-project` or
`--from-project`, also with `=`, or be the one name of a `ccp` or `ccst orch` command, in a command that starts with `ccst`, `ccmsg`, `ccp` or
`claude-code-usage`, in a code block or between backticks. Exactly one root SHALL have a folder of exactly that name; in a command that takes only projects, a repo
of the same name SHALL not count.

#### Scenario: Other commands and prose
- **WHEN** a file has `gcloud --project project-alpha`, a sentence about `project-alpha`, and a table of records
- **THEN** none of them changes

#### Scenario: A project named like a command
- **WHEN** there is a project `status` and a code block has `ccp status` and `ccp status status`
- **THEN** only the last becomes `ccp status project:status`

#### Scenario: Name with a space
- **WHEN** the command has `--project "my project"` and there is such a project
- **THEN** it becomes `--project "project:my project"`

#### Scenario: Command that takes only projects
- **WHEN** `project-alpha` is a folder of both roots and a code block has `ccst pdata list --project project-alpha`
- **THEN** it becomes `--project project:project-alpha`

### Requirement: What is not certain is listed
Each bare name in a CCST command that is not changed SHALL be listed with file, line and reason: a name in both roots in a command that takes both, one in none, or
spelled otherwise; one that only a repo has in a command that takes projects only; a placeholder or variable; a shortened option; `ccst doctor --repo`; every name
when a configured root cannot be read.

#### Scenario: Name in both roots
- **WHEN** `project-alpha` is a folder of both roots and a file has `ccmsg send --to-project project-alpha --body x` in a code block
- **THEN** the file is not changed and the list names the line and both `project:project-alpha` and `repo:project-alpha`

### Requirement: The global CLAUDE.md is never edited
For the global `CLAUDE.md`, the files it imports, and copies of them, the command SHALL print file, line, present text and replacement, and SHALL not change
them, also when they are named. A file with a managed block SHALL count as a copy, but not a skill, which can quote the marks of one.

#### Scenario: Line in the global file
- **WHEN** the global `CLAUDE.md` has `` `ccmsg send --to-project project-alpha` `` and `ccst names rewrite --write` runs
- **THEN** stdout has the line and its replacement, and the file is as before

#### Scenario: Skill about a managed block
- **WHEN** a skill quotes `<!-- CCST:messaging START -->` and has a bare name in a command
- **THEN** it is changed as any other skill
