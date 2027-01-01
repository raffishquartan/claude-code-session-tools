## MODIFIED Requirements

### Requirement: Any other deletion form stays blocked
Every other command that rule 14 detects as a remote deletion SHALL stay blocked without any
query, including the `:<branch>` refspec, several refs, other flags, git options before `push`,
environment assignments, quoting, substitutions and compound commands. The one exception is the
directory of the repository, given by `cd <path> &&` or by `git -C <path>`, as defined under
"The verified removal may follow one cd into the repository" and "The verified removal may use
git -C".

#### Scenario: Two refs
- **WHEN** the command is `git push origin --delete a b`
- **THEN** it is blocked and no subprocess runs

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
- **THEN** it is blocked, unless the only such option is the `-C` of the verified shape

#### Scenario: Unreadable command
- **WHEN** the hook cannot read the command that would run and the text mentions a remote deletion,
  or the push takes its arguments from `xargs`
- **THEN** it is blocked

#### Scenario: Ordinary pushes
- **WHEN** the command is `git push`, `git push -u origin x`, `git push origin main:main`,
  `git push --force-with-lease`, or a commit message that mentions `git push --delete`
- **THEN** rule 14 does not block it

## ADDED Requirements

### Requirement: The verified removal may use git -C
`bash-hard-deny` SHALL allow the verified shape when it is written
`git -C <path> push <remote> --delete <branch>` with exactly one `-C`, where `<path>` is absolute,
literal and free of `..` components, and SHALL run the merged-branch check in that directory.

#### Scenario: git -C into the repository
- **WHEN** the command is `git -C /example/repo push origin --delete f/done` and the branch of that
  repository passes the merged check
- **THEN** the command is allowed, and the check ran in `/example/repo`

#### Scenario: Any other option or path
- **WHEN** the command has a second `-C`, `-c`, `--git-dir`, a relative path, `..`, `~`, a variable
  or a substitution, or a leading `cd` as well
- **THEN** the command is blocked and no subprocess runs
