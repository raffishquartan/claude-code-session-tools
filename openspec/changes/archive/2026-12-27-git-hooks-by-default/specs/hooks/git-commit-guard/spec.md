## RENAMED Requirements

- FROM: `### Requirement: Upgrades install the hooks only when asked`
- TO: `### Requirement: Installing and upgrading add the hooks by default`

## MODIFIED Requirements

### Requirement: A session's commit on a protected branch is refused
`ccst gate pre-commit` SHALL refuse a commit when `CLAUDECODE` is set, the current branch is one of `CCST_GATE_PROTECTED_BRANCHES`
(`main` and `master` by default), the branch already has a commit and the repository has a remote. The message SHALL say how to move the
work to a new branch, and give the user the commands that allow such commits in this repository and that undo it, usable from any folder, and say how to turn the check off everywhere.

#### Scenario: A script commits on main
- **WHEN** a session runs a script that commits on `main` in a repository with a remote
- **THEN** git makes no commit and the message names the branch

#### Scenario: The user commits
- **WHEN** the same commit is made outside a session
- **THEN** it is made

#### Scenario: Commits that pass
- **WHEN** a session commits on another branch, on a detached `HEAD`, in a repository without a remote, or makes a repository's first
  commit
- **THEN** the commit is made

### Requirement: Installing and upgrading add the hooks by default
`ccst install-everything` SHALL add the missing `pre-commit` and `pre-merge-commit` hooks where `ccst gate install-hooks` would, unless
`CCST_GIT_HOOKS` is `0`, `false`, `no` or `off` or the run was given a target of its own. It SHALL add `pre-push` only when the gate
covers `publish` or `CCST_GIT_HOOKS` is `1`. It SHALL NOT create a shared folder that does not exist. A problem in this step SHALL be
reported and SHALL NOT fail the run. The automatic install after an upgrade SHALL say on stderr, in one line, how many hooks it added
and how to undo that, how many it could not write, and how many existing commit hooks lack the check, when any is not zero.

#### Scenario: Default
- **WHEN** `CCST_GIT_HOOKS` is not set and `ccst install-everything --apply` runs
- **THEN** the missing commit hooks are added, and `pre-push` is not unless the gate covers `publish`

#### Scenario: The shared folder does not exist
- **WHEN** the global `core.hooksPath` names a folder that does not exist
- **THEN** the step says so and does not create it

#### Scenario: Turned off
- **WHEN** `CCST_GIT_HOOKS` is `0`
- **THEN** `ccst install-everything --apply` writes to no repository and to no shared hooks folder

#### Scenario: An upgrade finds a hook of the user's
- **WHEN** the automatic install runs and the shared folder has a `pre-commit` hook without the call
- **THEN** the file is unchanged and stderr names the command that shows the line to add

#### Scenario: The repository root cannot be read
- **WHEN** `CLAUDE_SESSION_TOOLS_REPO_ROOT` names a folder that cannot be listed
- **THEN** the step says so, the shared folder is still handled and the run succeeds

#### Scenario: A trial run
- **WHEN** `ccst install-everything --apply` is given `--claude-md-target` or another target option
- **THEN** no git hook is written

## ADDED Requirements

### Requirement: A missing ccst does not stop commits
The commit hooks, and the line for an existing one, SHALL let a commit through when `ccst` is not on the `PATH`.

#### Scenario: ccst was uninstalled
- **WHEN** a session commits and `ccst` cannot be found
- **THEN** the commit is made

### Requirement: The shared folder does not need a repository root
When `CLAUDE_SESSION_TOOLS_REPO_ROOT` does not name a folder, `ccst gate install-hooks` and `uninstall-hooks` SHALL handle the shared
folder and say that no repositories were looked at. Without a shared folder either they SHALL exit 1.

#### Scenario: Only a shared folder
- **WHEN** the variable is not set and the global git configuration sets `core.hooksPath`
- **THEN** `ccst gate install-hooks --apply` adds the missing hooks there and exits 0

### Requirement: Doctor reports commit hooks without the check
`ccst doctor` SHALL have a check `git:commit-hooks`. It SHALL WARN, naming the files and the command that prints the line to add, when a `pre-commit` or
`pre-merge-commit` hook exists without the call, or cannot be run, in the shared folder or in the `.git/hooks` that a repository uses
and where the check would refuse a commit; and when one is missing from a shared folder that exists. When `CCST_GIT_HOOKS` turns the
hooks off it SHALL be OK and say how many installed hooks are still active.

#### Scenario: Another tool deploys the hook
- **WHEN** the shared folder has a `pre-commit` hook without the call
- **THEN** the check is WARN and names the file

#### Scenario: A push hook without the call
- **WHEN** the only hook without the call is `pre-push`
- **THEN** the check is OK

### Requirement: Removing the hooks says how to keep them off
`ccst gate uninstall-hooks --apply` SHALL say that the next upgrade adds the hooks again, unless `CCST_GIT_HOOKS` turns that off. It SHALL say where it
looked, and SHALL also remove what earlier releases wrote.

#### Scenario: Removed with the default setting
- **WHEN** the hooks are removed and `CCST_GIT_HOOKS` is not set
- **THEN** the output names `CCST_GIT_HOOKS=0`
