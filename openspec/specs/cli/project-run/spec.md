# cli/project-run Specification

## Purpose
`ccp run` lets a program or a person hand a project's waiting messages to a Claude Code session that nobody watches. This spec says how a run starts, what
limits it has, what it may do, and how its result is reported.

## Requirements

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

### Requirement: A project has one run at a time
A start SHALL give `already-running` and the running session while the project has a run, also when two starts come at the same moment. A run whose
supervising process is gone SHALL be ended with every process it started, be recorded as `lost`, and SHALL not block a new one. What the old run did SHALL
be recorded before the new one gets its messages. From one minute after its time limit every tool call of a run SHALL be refused.

#### Scenario: two starts
- **WHEN** two programs start a run for one project at the same moment
- **THEN** one run exists

#### Scenario: the supervisor was killed
- **WHEN** the supervisor of a run is gone, its Claude Code still works, and `ccp run` is given again
- **THEN** that Claude Code is ended before the new run starts, and the old run has a handover note

#### Scenario: nobody looks at a run whose supervisor was killed
- **WHEN** the supervisor of a run is gone and its time limit passed more than a minute ago
- **THEN** each tool call the run makes is refused

### Requirement: A run has limits
A run SHALL end at its time limit (`CCST_RUN_MINUTES`, 30) together with every process it started, and at its cost limit (`CCST_RUN_BUDGET_USD`, 5). A
project SHALL have at most `CCST_RUNS_PER_DAY` (12) runs a day. A limit that is not a number above 0, or that would mean no money or no run, SHALL stop
the start. `ccp stop` SHALL end a run, also one that is just starting.

#### Scenario: a setting with a typing error
- **WHEN** `CCST_RUN_BUDGET_USD=none` is set
- **THEN** no run starts and the message names the setting

### Requirement: A run can do only what its rules list
A run SHALL load no user, project or local settings, hooks, skills or MCP servers of the user. It SHALL be able to read files other than listed secrets
and what Claude Code keeps of other sessions, write in the project, and start one plain `ccmsg` or `ccst pdata` command at a time. It SHALL NOT write files that later sessions obey (instruction files, the files
they import, rules and the instruction files above the project included, orchestration profiles, `prompts/` other than the draft it was asked for, the folders of other sessions), hidden files, or files that programs start by themselves. Everything else SHALL be
denied. A check in code SHALL decide on the real place of a file, whatever links or letter case are used, and SHALL load no code from the project. The deny and ask rules of the
user's, the project's and the local settings SHALL hold as deny rules, and a start SHALL fail when they cannot be read or the check cannot be loaded. Files that a
setting has moved (`CLAUDE_CONFIG_DIR`, `CCST_*_FILE`, `CCST_PROJECT_DB_DIR`) SHALL be covered where they are. A call of a tool, or with an input, that the check does not know SHALL be refused. The run SHALL get only listed environment variables.

#### Scenario: an approving hook
- **WHEN** the user's settings hold a hook that approves shell commands
- **THEN** the run does not load it, and `curl` is denied

#### Scenario: a read-only command
- **WHEN** a run gives `cat ./.e*` or `ccmsg send --body "$(cat x)"`
- **THEN** the command is refused, also when the check itself cannot start

#### Scenario: a planted module
- **WHEN** a run writes `argparse.py` into the project and then gives a shell command
- **THEN** the check does not load that file, and refuses what it always refuses

#### Scenario: a protected name that is a link
- **WHEN** `prompts` links to `shared/` in the project and a run writes `shared/weekly.md`
- **THEN** the call is refused

#### Scenario: a link or another letter case
- **WHEN** a run writes `claude.md`, or a file through a link that leads out of the project, or reads a link to `.env`
- **THEN** the call is refused

#### Scenario: a second name of a file
- **WHEN** a run on macOS reads a file under `/System/Volumes/Data`
- **THEN** the call is refused

#### Scenario: a search from above
- **WHEN** a run searches `~` or `~/.claude`
- **THEN** the call is refused, because listed secrets and other sessions are further down

#### Scenario: instructions
- **WHEN** a message asks for a line in `CLAUDE.md`
- **THEN** the file is unchanged and the message stays open

### Requirement: The commands of a run check their arguments
In a run, `ccmsg` SHALL only list, read, claim the messages the run was given, and send as the run itself, with no attachment, a body file of its own
session folder only, and at most 20 messages, also when it sends several at once. A send that fails SHALL not count. `ccst pdata` SHALL only read, add and update records of the run's project.
Both SHALL refuse everything when the run's record cannot be read or the run has ended.

#### Scenario: a file by way of a message
- **WHEN** a run gives `ccmsg send --body-file` a file outside its session folder
- **THEN** the command exits 2 and stores nothing

### Requirement: A run reports an outcome per message
The outcome of each message SHALL be `done` only when it was claimed, whatever the run says. It SHALL be `open` when the run reported on it without
claiming it, and such a message SHALL go to no further run. A message without an answer SHALL be given to one further run; a run that was stopped, or
failed and reports no cost, SHALL not count; one that failed without saying what it cost SHALL count. The run's text SHALL be stored shortened, on one line and without control characters, and a handover note SHALL be
written to the session's `out` folder however the run ended, with the run's text as plain text and not as markdown.

#### Scenario: a message that needs the user
- **WHEN** a message asks for a payment
- **THEN** it stays unclaimed, the question is in the report, and the next `ccp run` does not take it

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
