# skills/move-session-cleanup-script Specification

## Purpose
How move-session names, protects and quotes the cleanup script it writes.

## Requirements

### Requirement: Each move writes its own cleanup script
`move-session` SHALL write each cleanup script to a new file under `/tmp` whose name starts with
`move-session-cleanup-<tag>-<timestamp>-` and ends in `.sh`, and SHALL never overwrite an existing one.

#### Scenario: Two same-tagged moves in the same second
- **WHEN** two sessions with the same tag are moved within one second
- **THEN** each gets its own cleanup script, naming only its own source files

### Requirement: The cleanup script is private and treats names as data
The cleanup script SHALL be readable and runnable by its owner only, and SHALL NOT execute anything
contained in a directory or file name it mentions.

#### Scenario: Shell syntax in a session directory name
- **WHEN** a session directory name contains command substitution or a line break
- **THEN** running the cleanup script removes that directory and runs nothing else
