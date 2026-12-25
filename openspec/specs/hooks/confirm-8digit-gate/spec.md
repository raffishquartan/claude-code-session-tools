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
list is configured and enforcement is on, the installed registration SHALL set `onFailure` to `block`; otherwise it SHALL not.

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
Each gated call SHALL have an approval line naming the tool, every input key with its shortened value (recipient keys first) and
an identifier of the exact input. Only free-text values such as a message body SHALL be shortened, showing their length and end.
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
