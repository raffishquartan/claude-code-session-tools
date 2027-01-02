## MODIFIED Requirements

### Requirement: `ccp run` starts an unattended run
`ccp run project:NAME` SHALL start a Claude Code session in the background that is given the project's unhandled messages, oldest first and at most 20, and
SHALL return without waiting for it. It SHALL need no terminal and ask nothing. The prompt SHALL hold message ids and no text of a message. The
session SHALL be resumable with `ccr`.

#### Scenario: messages wait
- **WHEN** a program runs `ccp run project:project-alpha --json` and two messages wait
- **THEN** it gets `"started": true`, the session id and both message ids at once, and the run goes on after the program ends

#### Scenario: nothing waits
- **WHEN** no message waits that a run can take
- **THEN** nothing is started and the reason is `nothing-waiting`

#### Scenario: a failure
- **WHEN** the start fails and `--json` is given
- **THEN** the answer is JSON with `"started": false`, the reason `error` and the message, and the exit code is not 0

### Requirement: A run does not take messages from a run
A message that an unattended run sent SHALL be given to no run and SHALL count as waiting for the user.

#### Scenario: orders passed on
- **WHEN** a run of `project-alpha` sends a message to `project-bravo`, and `ccp run project:project-bravo` is given
- **THEN** the run does not get that message

### Requirement: The status can be read by programs
`ccp status --json` SHALL give, for each project or the named one, whether a run goes on, how many messages wait for a run and for the user, and the last
run with its status, cost, outcomes and questions. The output SHALL hold a version number.

#### Scenario: one project
- **WHEN** `ccp status project:project-alpha --json` runs after a run
- **THEN** it prints that project only, with `running` false and the last run
