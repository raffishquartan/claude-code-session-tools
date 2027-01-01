## MODIFIED Requirements

### Requirement: Doctor reports commit hooks without the check
`ccst doctor` SHALL have a check `git:commit-hooks`. It SHALL WARN when a `pre-commit` or `pre-merge-commit` hook exists without the call, or
cannot be run, or is missing, in the shared folder or in the `.git/hooks` that a repository uses and where the check would refuse a commit. A hook missing from a folder
the installer does not write to is not a WARN. One
result SHALL cover both kinds: for each it SHALL name files, say how many there are, and name the command that adds the check or the
hook or prints the line to add. When `CCST_GIT_HOOKS` turns the hooks off it SHALL be OK and say how many installed hooks are still active.
When it is OK it SHALL say how many repositories git could not read and how many folders the installer does not write to have no commit hook, when any.
A problem in the own hooks folder of a repository muted on its own SHALL be left out of that result and given as a separate, muted one. A
problem in the shared folder SHALL NOT be muted that way.

#### Scenario: Another tool deploys the hook
- **WHEN** the shared folder has a `pre-commit` hook without the call
- **THEN** the check is WARN and names the file

#### Scenario: A push hook without the call
- **WHEN** the only hook without the call is `pre-push`
- **THEN** the check is OK

#### Scenario: A repository without any commit hook
- **WHEN** there is no shared folder and a repository with a remote has no commit hook in its own `.git/hooks`
- **THEN** the check is WARN and names the file and `ccst install-everything --apply`

#### Scenario: A repository the check would not act in
- **WHEN** that repository has no remote, or has `ccst.allowProtectedCommits` true
- **THEN** the check is OK

#### Scenario: Both problems at once
- **WHEN** one hook lacks the check and another is missing
- **THEN** the result names both

#### Scenario: A repository muted on its own
- **WHEN** the check is muted for one repository and no other repository has a problem
- **THEN** the result for the others is OK, and the muted repository's problem is a separate muted result
