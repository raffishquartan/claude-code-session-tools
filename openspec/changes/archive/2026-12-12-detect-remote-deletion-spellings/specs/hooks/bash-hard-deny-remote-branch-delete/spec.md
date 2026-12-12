## ADDED Requirements

### Requirement: Remote deletions are detected in command positions
`bash-hard-deny` SHALL treat as a remote deletion any `git push` in a command position, however it
is wrapped or nested, that has a delete, mirror or prune option or a refspec with an empty source.

#### Scenario: Option spellings
- **WHEN** the command is `git push -qd origin main`, `git push --del origin x`, `git push origin
  +:x`, `git push --mirror origin` or `git push --prune origin`
- **THEN** it is blocked unless it is the verified merged-branch shape

#### Scenario: Nested and wrapped
- **WHEN** the push is inside `bash -c`, a subshell or a substitution, after `&` or a newline, run
  as `/usr/bin/git`, or has git global options before `push`
- **THEN** it is blocked

#### Scenario: Unreadable command
- **WHEN** the hook cannot read the command that would run and the text mentions a remote deletion,
  or the push takes its arguments from `xargs`
- **THEN** it is blocked

#### Scenario: Ordinary pushes
- **WHEN** the command is `git push`, `git push -u origin x`, `git push origin main:main`,
  `git push --force-with-lease`, or a commit message that mentions `git push --delete`
- **THEN** rule 14 does not block it
