# lib/project-key-encoding Specification

## Purpose
One definition of the `~/.claude/projects/<key>` directory name for a project path, matching Claude Code.

## Requirements

### Requirement: Project keys replace every non-alphanumeric character
`encode_cwd` SHALL return the absolute path with every character that is not an ASCII letter or digit replaced by `-`, and SHALL raise for a path that does not start with `/`. Every caller that derives a project or task key SHALL use it rather than a private encoder.

#### Scenario: Underscore, space and punctuation
- **WHEN** the path is `/r/my_proj/with space/.x`
- **THEN** the key is `-r-my-proj-with-space--x`

#### Scenario: Unchanged for the common characters
- **WHEN** the path contains only letters, digits, `/`, `.` and `-`
- **THEN** the key is the same as before this change

#### Scenario: Agreement with the hook encoder
- **WHEN** `hooks.session_tag.encode_path` and `encode_cwd` encode the same path
- **THEN** the results are equal

#### Scenario: Delete-sessions
- **WHEN** delete-sessions derives a task key for a session directory
- **THEN** it equals `encode_cwd` of that directory
