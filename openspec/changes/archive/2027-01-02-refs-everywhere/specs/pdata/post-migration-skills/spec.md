## MODIFIED Requirements

### Requirement: `ccst pdata init` output points at the skills
After a successful `--write`, `ccst pdata init` SHALL print a reminder naming both skills, and a
dry-run that produces a proposal SHALL print a reminder naming `pm-pdata-do-update-project-docs`.
Each reminder SHALL state that the skill is to be run in a fresh context (a new Claude Code session
or a dispatched subagent) whose cwd is the project root, and SHALL NOT reference any prompt file.

#### Scenario: A successful write
- **WHEN** `ccst pdata init --project project:demo --write` succeeds
- **THEN** stdout names `pm-pdata-do-update-project-docs` and `pm-pdata-do-update-consuming-skills`,
  includes the project root path, and ends with `SUCCESS`

#### Scenario: A dry run
- **WHEN** `ccst pdata init --project project:demo` produces a proposal
- **THEN** stdout names `pm-pdata-do-update-project-docs` and the project root path
