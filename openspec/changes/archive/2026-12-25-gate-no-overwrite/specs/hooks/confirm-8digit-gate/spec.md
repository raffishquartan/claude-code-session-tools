## ADDED Requirements

### Requirement: Replacing unrecoverable content needs a code

With the `overwrite` shell action on, a call that would replace or discard the content of an existing
non-empty file that git cannot restore SHALL be blocked unless a code approves it, on an approval
line whose first field names the files. A file this session created by writing new content to it, content
this session's `Write` or `Edit` last left, a temporary folder and a partial edit SHALL NOT need one.

#### Scenario: Untracked file

- **WHEN** `Write` targets an existing untracked file the session did not create
- **THEN** it is blocked without a code

#### Scenario: Committed file

- **WHEN** a command redirects into a tracked file with no uncommitted changes
- **THEN** no code is asked

#### Scenario: Discarding changes

- **WHEN** a command runs `git reset --hard` with uncommitted changes
- **THEN** it is blocked without a code
