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
query, including the `:<branch>` refspec, several refs, other flags, `git -C`, environment
assignments, quoting, substitutions and compound commands.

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
