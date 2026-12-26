# hooks/git-commit-guard Specification

## Purpose
Keep Claude Code sessions from committing on a protected branch, however the commit is started, through git hooks the user can choose to install.

## Requirements

### Requirement: A session's commit on a protected branch is refused
`ccst gate pre-commit` SHALL refuse a commit when `CLAUDECODE` is set, the current branch is one of `CCST_GATE_PROTECTED_BRANCHES`
(`main` and `master` by default), the branch already has a commit and the repository has a remote. The message SHALL say how to move the
work to a new branch.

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

### Requirement: A repository can opt out
The hook SHALL allow every commit in a repository whose git configuration has `ccst.allowProtectedCommits` set to true.

#### Scenario: The main branch is the working branch
- **WHEN** a repository has `ccst.allowProtectedCommits` true
- **THEN** a session can commit on `main`

### Requirement: The installer adds missing hooks and changes no existing one
`ccst gate install-hooks` SHALL list the state of `pre-commit`, `pre-merge-commit` and `pre-push` in each hooks folder git uses for the
repositories directly under `CLAUDE_SESSION_TOOLS_REPO_ROOT`. With `--apply` it SHALL add each one that is missing from a repository's own
`.git/hooks`. It SHALL NOT change a file that exists or write to any other folder.

#### Scenario: Several repositories share one folder
- **WHEN** `core.hooksPath` is set for all repositories
- **THEN** the shared folder is listed once and nothing is written to it

#### Scenario: One repository cannot be read or written
- **WHEN** git cannot read one repository, or its hooks folder is not writable
- **THEN** that repository is reported and the others are still done

### Requirement: The installer shows how to add what it does not write
For a hook that exists without the call, or that git cannot run, the installer SHALL print the lines to add. For a hook missing from a
folder other than the repository's own `.git/hooks` it SHALL print the file to create. Pasted as printed, the lines SHALL change nothing
outside a session, also in a hook that uses `set -eu`.

#### Scenario: Another hook is there
- **WHEN** a repository has its own `pre-commit` hook
- **THEN** the file is unchanged and the output shows the lines to add

#### Scenario: The lines are added to a push hook that reads its input
- **WHEN** the printed lines are put at the top of an existing `pre-push` hook
- **THEN** the rest of the hook still reads the refs git passed, in a session and outside one

### Requirement: The hooks can be removed
`ccst gate uninstall-hooks --apply` SHALL remove the hook files that still hold exactly what the installer wrote, and no other file.

#### Scenario: A hook the user has edited
- **WHEN** the user has added a line to a hook the installer wrote
- **THEN** the file is kept

### Requirement: Upgrades install the hooks only when asked
`ccst install-everything` SHALL run the installer only when `CCST_GIT_HOOKS` is `1`. A problem in this step SHALL NOT fail the run.

#### Scenario: Default
- **WHEN** `CCST_GIT_HOOKS` is not set
- **THEN** `ccst install-everything --apply` writes to no repository
