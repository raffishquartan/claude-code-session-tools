# hooks/bash-hard-deny-remote-branch-delete Specification

## Purpose
When `bash-hard-deny` rule 14 permits deleting a remote git branch: only the branch of a pull
request already merged into the default branch, verified on GitHub at the time of the command.

## Requirements

### Requirement: Remote branch deletion is allowed only for a verified merged branch
`bash-hard-deny` SHALL allow `git push <remote> --delete <branch>` (`-d` equivalent; flag before or
after the remote; optional trailing `2>&1`) only when a query of the GitHub repository that
`<remote>` pushes to shows that deleting `<branch>` removes only work already merged into the
default branch, as the scenarios below define.

#### Scenario: Merged branch
- **WHEN** the repository is not a fork, `<branch>` exists and is not the default branch, a pull
  request from that repository with head `<branch>` is merged into the default branch with the
  branch's current tip as its head commit, no open pull request has `<branch>` as head or base, and
  every matching pull request was returned
- **THEN** the command is allowed

#### Scenario: No merged pull request into the default branch
- **WHEN** the branch's only merged pull requests come from a fork or target another branch
- **THEN** the command is blocked

#### Scenario: Branch still in use
- **WHEN** an open pull request has the branch as head or base, or the branch tip differs from
  every merged pull request's head commit
- **THEN** the command is blocked

#### Scenario: Default branch or fork repository
- **WHEN** the branch is the repository's default branch, or the repository is a fork
- **THEN** the command is blocked

#### Scenario: Branch already gone
- **WHEN** the branch is not on GitHub
- **THEN** the command is blocked and the message says there is nothing to delete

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

### Requirement: The check fails closed within the hook timeout
The deletion SHALL be blocked, with the reason in the message, when the working directory is
unknown, the remote does not resolve to exactly one github.com URL, `git` or `gh` is missing,
fails or times out, or the reply is not the expected shape. The check's subprocess deadlines SHALL
sum to less than the hook's registered timeout.

#### Scenario: gh fails
- **WHEN** `gh` exits non-zero
- **THEN** the command is blocked and the message names the failure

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

### Requirement: The verified removal may follow one cd into the repository
`bash-hard-deny` SHALL allow the verified shape when it is prefixed by exactly one
`cd <path> &&`, where `<path>` is absolute, literal and free of `..` components, and SHALL run
the merged-branch check in that directory.

#### Scenario: cd into the repository
- **WHEN** the verified shape follows `cd /example/repo &&` and the branch of that repository
  passes the merged check
- **THEN** the command is allowed, and the check ran in `/example/repo`

#### Scenario: Any other prefix
- **WHEN** the prefix uses `;`, a newline or `||`, a relative path, `..`, `~`, a variable or
  substitution, a second command, or a `cd` option
- **THEN** the command is blocked and no subprocess runs

#### Scenario: Directory does not exist
- **WHEN** the check cannot run in the named directory
- **THEN** the command is blocked

### Requirement: Remote refs removed by send-pack are refused
Rule 14 SHALL block, without any query, `git send-pack` with a refspec that has an empty source, `--mirror` or
`--stdin`, or with arguments from `xargs`, and a remote deletion that inline Python gives to a shell-out call as a
literal command.

#### Scenario: Empty source
- **WHEN** the command is `git send-pack origin :refs/heads/x`
- **THEN** it is blocked and no subprocess runs

#### Scenario: Ordinary send-pack
- **WHEN** the command is `git send-pack origin a:refs/heads/a`
- **THEN** rule 14 does not block it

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
