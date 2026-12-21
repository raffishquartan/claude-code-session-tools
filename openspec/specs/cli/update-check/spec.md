# cli/update-check Specification

## Purpose
TBD - created by archiving change update-check. Update Purpose after archive.

## Requirements

### Requirement: A newer release is announced on stderr
When the cached latest version on PyPI is newer than the running version, an ordinary `ccst` command
SHALL print one line on stderr naming both versions and `uv tool upgrade claude-code-session-tools`.
It SHALL write nothing to stdout, and the exit code SHALL be unchanged.

#### Scenario: Newer release cached
- **WHEN** the cache holds 9.9.9, ccst is 5.2.0, stderr is a terminal and `ccst sessions list` runs
- **THEN** stderr gets one line containing 5.2.0, 9.9.9 and the upgrade command, and stdout is as without the check

#### Scenario: Up to date
- **WHEN** the cached latest equals or is older than the running version
- **THEN** nothing is printed

### Requirement: The command never waits for the network
The notice SHALL be read from the cache. When the last attempt is older than 24 hours, or there is
none, the command SHALL claim the lookup slot with one conditional write and, only if it won, start
one detached background process to do the lookup and continue without waiting. The process SHALL
stop itself after at most 10 seconds.

#### Scenario: Stale cache
- **WHEN** the last attempt was 25 hours ago
- **THEN** one background lookup is started and the command's output and timing are unaffected

#### Scenario: Simultaneous commands
- **WHEN** two commands find the same stale cache
- **THEN** exactly one of them starts a lookup

#### Scenario: Recent attempt
- **WHEN** the last attempt was 2 hours ago, even if it failed
- **THEN** no lookup is started

### Requirement: Failures are silent
A failed lookup (offline, timeout, bad status, unparsable body), no database file, a missing cache table or an
unreadable `sessions.db` SHALL produce no output and SHALL NOT change a command's exit code.

#### Scenario: Offline
- **WHEN** the lookup raises a connection error
- **THEN** no output is printed and no further lookup starts for 24 hours

### Requirement: Opt-out and quiet contexts
The check SHALL be on by default. With `CCST_NO_UPDATE_CHECK` set to a non-empty value other than
`0`, or with `CI` set, it SHALL print nothing and start no lookup. It SHALL also print nothing and
start no lookup when stderr is not a terminal, for every invocation `install_sync.is_auto_sync_exempt`
exempts (`hooks run`, `install-everything`, `doctor`, `repair`, `migrate`, `sessions`, `install` and
`uninstall` verbs) and for `ccst update-check`.

#### Scenario: Environment opt-out
- **WHEN** `CCST_NO_UPDATE_CHECK=1` and the cache holds a newer version
- **THEN** nothing is printed and no lookup starts

#### Scenario: Hook run
- **WHEN** `ccst hooks run bash-hard-deny` runs with a newer version cached
- **THEN** nothing is printed and no lookup starts

#### Scenario: Redirected stderr
- **WHEN** stderr is a file or pipe
- **THEN** nothing is printed and no lookup starts

### Requirement: Once a day, and only plain versions
The notice SHALL be printed at most once per 24 hours for a given latest version, and never for a
path, editable or VCS install. A version SHALL be accepted from PyPI, and printed from the cache,
only if it is dotted digits (for example 5.2.0); anything else SHALL be treated as no data.

#### Scenario: Repeat command
- **WHEN** the notice was printed an hour ago for 9.9.9 and another command runs
- **THEN** nothing is printed

#### Scenario: Control characters in the cache
- **WHEN** the cached latest version is an escape sequence
- **THEN** nothing is printed

### Requirement: The request identifies nothing about the user
The lookup SHALL set only a generic `User-Agent` (`claude-code-session-tools-update-check`) and send no
version, path, user, machine or session data; the README states what PyPI can still see.

#### Scenario: Request headers
- **WHEN** the lookup runs against a recording HTTP stub
- **THEN** the only header set by ccst is that User-Agent and the URL is the package's PyPI JSON URL

### Requirement: One lookup shared with doctor
`ccst doctor`'s `version:pypi` check SHALL use the same lookup function as the update check, and its
reported results SHALL be unchanged.

#### Scenario: Doctor result
- **WHEN** the lookup returns a newer version
- **THEN** `version:pypi` is WARN with the same message as before

### Requirement: Status command
`ccst update-check status` SHALL print whether the check is on (and the opt-out variable if off), the
installed version, the cached latest version, the last check and attempt times and when the next
lookup is due. `--refresh` SHALL do a foreground lookup, store the result and report it.

#### Scenario: Status with an empty cache
- **WHEN** nothing has been cached
- **THEN** status says no lookup has run yet and exits 0

#### Scenario: Refresh
- **WHEN** `--refresh` runs with an injected lookup returning 9.9.9
- **THEN** the cache holds 9.9.9 and status shows it
