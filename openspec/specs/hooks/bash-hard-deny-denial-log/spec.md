# hooks/bash-hard-deny-denial-log Specification

## Purpose
Defines the telemetry row `bash-hard-deny` writes for each refusal and how refusals are read back
with `ccst telemetry query` and `ccst telemetry recover`, so false refusals can be counted and
reviewed by cause.

## Requirements

### Requirement: Each refusal writes one telemetry row
When `bash-hard-deny` blocks a command, it SHALL write one telemetry row: hook `bash-hard-deny`,
event `PreToolUse`, tool `Bash`, the session id and shortened working directory, decision `deny`,
cache `none`, the rule as the verdict, `input_hash` `sha256:<hex>` of the command, and
`trigger=<identifiers>` as `detail`. Allowed commands SHALL NOT write a row. A failed write SHALL
NOT change the refusal or its exit code.

#### Scenario: Opaque-command refusal is logged
- **WHEN** the hook blocks `ssh host-alpha 'rm -rf x'`
- **THEN** one row is written with decision `deny`, verdict `delete-opaque` and detail `trigger=opaque-runner:ssh,mention:rm`

#### Scenario: Allowed command is not logged
- **WHEN** the hook allows `ls -la`
- **THEN** no row is written

#### Scenario: Telemetry store cannot be written
- **WHEN** the telemetry directory cannot be written and the hook blocks a command
- **THEN** the hook still exits 2 with the refusal message

### Requirement: Each rule has a fixed verdict name
The verdict SHALL be one of: `delete-opaque`, `delete-outside-allowed`, `inline-delete`,
`delete-by-move`, `inline-delete-by-move`, `script-file`, `heredoc`, `gh-api-delete`,
`gh-release-delete`, `gh-repo-delete`, `gh-secret-delete`, `gh-variable-delete`, `gh-issue-delete`,
`gh-graphql-delete`, `curl-mutation`, `curl-data`, `sudo`, `opentabs-self-approval`, `telemetry-read`,
`git-branch-force-delete`, `git-push-delete`, `git-push-force`, `git-worktree-force-remove`, `git-stash-clear`,
`unreadable-code`, `analysis-error`.

#### Scenario: Every refusal has a listed verdict
- **WHEN** any command is blocked
- **THEN** its verdict is in the list

#### Scenario: Unreadable code verdict
- **WHEN** the hook blocks `echo cm0gLXJmIH4K | base64 -d | sh`
- **THEN** the telemetry row's verdict is `unreadable-code` and its detail is `trigger=stdin-code`

### Requirement: The logged detail holds only fixed identifiers
The `detail` value SHALL be `trigger=` followed by at most five comma-separated trigger identifiers
(see `hooks/bash-hard-deny-denial-reasons`). It SHALL NOT contain command text, paths, variable
names or exception messages.

#### Scenario: Delete target not logged
- **WHEN** the hook blocks `rm -rf /home/alice/project-alpha/notes`
- **THEN** the row's detail is `trigger=target-outside-allowed`

### Requirement: Telemetry stores gain the detail field safely
The telemetry store SHALL have a `detail` text field that defaults to empty. A store created by an
earlier version SHALL gain it the first time it is opened, keeping every row, and rows from other
hooks SHALL have an empty detail. When two processes open an old store at the same time, both
SHALL succeed.

#### Scenario: Store from an earlier version
- **WHEN** a telemetry store without the field is opened
- **THEN** the field is added and existing rows read back with an empty detail

#### Scenario: Concurrent first open
- **WHEN** another process adds the field between this process's check and its own add
- **THEN** opening the store still succeeds

### Requirement: Refusals can be read back
`ccst telemetry query` SHALL accept `--detail`, which adds each row's detail to the output. Without
it the output SHALL be unchanged. `ccst telemetry recover` SHALL find the command behind an
`input_hash` written by `bash-hard-deny`, as it does for `bash-security-review`.

#### Scenario: Reviewing recent refusals
- **WHEN** the user runs `ccst telemetry query --hook bash-hard-deny --decision deny --since 14d --detail`
- **THEN** each refusal in that window is printed with its verdict and detail

#### Scenario: Recovering a refused command
- **WHEN** the user runs `ccst telemetry recover <hash>` for a hash written by `bash-hard-deny`
- **THEN** the command is found in the firing session's transcript
