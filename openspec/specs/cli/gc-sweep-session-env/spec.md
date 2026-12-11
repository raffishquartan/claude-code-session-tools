# cli/gc-sweep-session-env Specification

## Purpose
Defines `ccst gc sweep-session-env`, which clears the empty per-session directories Claude Code leaves in `~/.claude/session-env/`.

## Requirements

### Requirement: Sweep removes only old, empty, real directories
`ccst gc sweep-session-env` SHALL, only with `--execute`, remove each direct child of the session-env directory that is a real directory (not a symlink), has no entries and was last modified more than `--older-than-days` days ago (default 30). It SHALL NOT remove a directory with any content, a symlink or a plain file, and SHALL remove with a call that fails on a non-empty directory so content added after the listing is kept. Without `--execute` it SHALL remove nothing and report the count it would remove.

#### Scenario: Mixed directory
- **WHEN** the directory holds an empty 40-day-old directory, an empty 5-day-old one and a 90-day-old one containing a file, and the command runs with `--execute`
- **THEN** only the first is removed

#### Scenario: Dry run
- **WHEN** the command runs without `--execute`
- **THEN** nothing is removed and the output says how many directories would be and how to apply it

#### Scenario: Directory gains a file during the run
- **WHEN** a file appears in an eligible directory just before its removal
- **THEN** the directory and file are kept, the failure is counted and the exit status is 1

### Requirement: Only session directories are considered
Only direct children whose name is a UUID SHALL be considered. A session-env directory that is itself a symlink SHALL NOT be followed. An error reading or removing one entry (permission, vanished) SHALL be counted as failed and SHALL NOT stop the sweep.

#### Scenario: Non-UUID name
- **WHEN** an empty old directory is named `not-a-uuid`
- **THEN** it is left alone

#### Scenario: Unreadable directory
- **WHEN** one eligible directory cannot be read
- **THEN** it is counted as failed, the others are still removed and the exit status is 1

### Requirement: Arguments are validated
The command SHALL reject a negative, NaN or infinite `--older-than-days` with a usage error (exit 2) and SHALL treat a missing session-env directory as an empty result.

#### Scenario: Negative age
- **WHEN** `--older-than-days -3` is given
- **THEN** it exits 2
