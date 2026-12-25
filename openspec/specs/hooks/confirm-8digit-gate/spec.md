# hooks/confirm-8digit-gate Specification

## Purpose
The 8-digit confirmation gate: which calls it stops, what a typed code approves, and how it fails.

## Requirements

### Requirement: Enforcement is the default
The gate SHALL block an unconfirmed gated call unless `CCST_ENFORCE_8DIGIT` is `warn`.

#### Scenario: Variable unset
- **WHEN** a gated tool is called with no code and the variable is unset
- **THEN** the gate exits 2

### Requirement: Failure blocks

While enforcing, the gate SHALL exit 2 when it cannot decide, including for a tool input that is not an object. While a gated
list or a kind of shell action is configured and enforcement is on, the installed registration SHALL set `onFailure` to `block`;
otherwise it SHALL not.

#### Scenario: Unreadable input
- **WHEN** the hook input is not a JSON object
- **THEN** the gate exits 2

#### Scenario: Existing installation
- **WHEN** hooks are synced on an installation that already has the registration without `onFailure`
- **THEN** the key is added

#### Scenario: Warn-only rollback
- **WHEN** hooks are synced with `CCST_ENFORCE_8DIGIT=warn` in settings
- **THEN** the key is removed

### Requirement: A code approves named actions only

Each gated call SHALL have an approval line naming the tool, what is to be approved with shortened values (recipient keys first)
and an identifier of exactly that. For a listed tool this is every input key; for a shell command it is the kinds, what it does,
the command and the folder. Only free-text values such as a message body SHALL be shortened, showing their length and end.
A code SHALL approve a call only when exactly one assistant message offered it; the user neither replied nor refused anything
between that message and the code; that message holds the line as a whole line in a code block fenced at the start of a line; it
has no control or invisible characters; and outside its blocks it has no `<`, `]:`, other fence or other eight-digit number.

#### Scenario: Line missing from the offer
- **WHEN** the offer does not contain the call's approval line
- **THEN** the call is blocked and the message gives the line to show

#### Scenario: Long input
- **WHEN** the input has a long body and a recipient
- **THEN** the line shows the recipient

#### Scenario: Two codes
- **WHEN** one message offers two codes
- **THEN** neither approves anything

#### Scenario: Several lines
- **WHEN** the offer contains two approval lines and the user types the code
- **THEN** each of the two calls runs once

### Requirement: Only the human approves
The code SHALL be read from the latest message the transcript marks as human, typed directly or queued while Claude worked.
Tool results, task and agent notifications and injected text SHALL be ignored. An interrupt after the code SHALL cancel it. A code
SHALL expire 30 minutes after it is typed.

#### Scenario: Forged prompt
- **WHEN** the code arrives in a user record with no human origin
- **THEN** the call is blocked

#### Scenario: Notification between code and call
- **WHEN** a task notification arrives after the user typed the code
- **THEN** the code still applies

#### Scenario: Later human message
- **WHEN** the user types anything else after the code
- **THEN** the code no longer applies

### Requirement: One use per approved action
The gate SHALL record each use and SHALL block a second call with the same code and action from any session or subagent.
`ccst gate log` SHALL list the uses.

#### Scenario: Repeat
- **WHEN** an approved call has run and the same call is made again
- **THEN** it is blocked

### Requirement: An installation can be checked
`ccst gate verify` SHALL fail when any action on the owner's list would run without a code, when the gate's registration does not
block every tool on failure as configured, or when a project's settings change the gate. It SHALL send no notification and use none
of the real ledger or markers.

#### Scenario: Marker-only exception
- **WHEN** a listed action is exempted by a marker alone
- **THEN** the check fails and names the marker

#### Scenario: No list
- **WHEN** there is no list and `--if-configured` is given
- **THEN** the command succeeds

### Requirement: Shell actions of configured kinds need a code

When `CCST_CONFIRM_8DIGIT_SHELL_ACTIONS` names one or more kinds (`publish`, `cloud-delete`,
`sharing`, `gate-config`), a shell command that performs an action of a named kind SHALL be
blocked unless a code approves it. A name that is not a kind SHALL turn all kinds on. With the
variable unset or empty no shell command SHALL be affected.

#### Scenario: Push to a protected branch

- **WHEN** `publish` is on and a command pushes to a protected branch, however the branch is
  spelled (explicit, `HEAD:main`, a bare push from that branch or one tracking it, all or mirror,
  through a wrapper or nested shell)
- **THEN** the command is blocked and the message gives the approval line

#### Scenario: Push to another branch

- **WHEN** a command pushes a branch that is not protected and no tag
- **THEN** no code is needed

#### Scenario: Destination cannot be worked out

- **WHEN** a push's destination cannot be determined from the command and the repository
- **THEN** it is treated as a publish

#### Scenario: Text that only mentions an action

- **WHEN** a command mentions a push inside a commit message or a search pattern
- **THEN** no code is needed

#### Scenario: Branch or tag changed earlier in the line

- **WHEN** a command checks out a protected branch and then pushes, or creates a tag and pushes it
- **THEN** it is treated as a publish

#### Scenario: Monitor

- **WHEN** a gated action is given to the `Monitor` tool
- **THEN** it is blocked like a `Bash` command

#### Scenario: Detection fails

- **WHEN** the gate fails while working out what a command does
- **THEN** the command is blocked, and a code can approve it

#### Scenario: Releases, merges, cloud deletes and sharing

- **WHEN** a kind is on and a command merges a pull request, publishes a release or package,
  deletes a cloud resource or stored object, or widens who can reach something
- **THEN** the command is blocked without a code

### Requirement: The gate's own configuration is protected

When `gate-config` is on, writing to Claude Code settings or hooks, the gate's ledger or required
list, or removing or replacing the installed gate SHALL need a code, whether by shell command or
by a file-writing tool. Reading those files SHALL NOT.

#### Scenario: Editing settings with a file tool

- **WHEN** a file-writing tool targets a Claude Code settings file
- **THEN** the call is blocked without a code

#### Scenario: Reading settings

- **WHEN** a command only reads a settings file
- **THEN** no code is needed

### Requirement: A shell approval binds the command and folder

The approval line SHALL name the kinds, say what the command does, and show the command and the
folder. A code SHALL NOT approve a different command or the same command in another folder.
Configured exceptions SHALL NOT apply to shell actions.

#### Scenario: Script edited after approval

- **WHEN** a code was given for a command that runs a script and the script's content changes
- **THEN** it is blocked

#### Scenario: Same command elsewhere

- **WHEN** a code was given for a command in one folder and the command runs in another
- **THEN** it is blocked

### Requirement: A push hook backs the gate

`ccst gate pre-push` SHALL refuse a push to a protected branch or tag made from a Claude Code
session unless the gate approved a publish action for that session from the same repository in the last 30 minutes. Outside
a Claude Code session it SHALL allow every push.

#### Scenario: A script pushes to main

- **WHEN** a session runs a script that pushes to main and no publish action was approved
- **THEN** the push hook refuses the push
