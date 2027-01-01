# hooks/git-commit-guard Specification

## Purpose
Keep Claude Code sessions from committing on a protected branch, however the commit is started, through git hooks that are installed by default.

## Requirements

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

### Requirement: A repository can opt out
The hook SHALL allow every commit in a repository whose git configuration has `ccst.allowProtectedCommits` set to true.

#### Scenario: The main branch is the working branch
- **WHEN** a repository has `ccst.allowProtectedCommits` true
- **THEN** a session can commit on `main`

### Requirement: The installer adds missing hooks and the check to global commit hooks
`ccst gate install-hooks` SHALL list the state of `pre-commit`, `pre-merge-commit` and `pre-push` in each hooks folder git uses for the
repositories directly under `CLAUDE_SESSION_TOOLS_REPO_ROOT`, and in the shared folder: the one an absolute `core.hooksPath` in the
user's global git configuration names. With `--apply` it SHALL add each one that is missing from the shared folder or from a repository's
own `.git/hooks`, and add the check to each `pre-commit` and `pre-merge-commit` hook in the shared folder that lacks it and can be edited.
It SHALL NOT write to any other folder, or change any other file that exists, except one that holds exactly what an earlier release wrote,
which it brings up to date.

#### Scenario: The user shares one folder between repositories
- **WHEN** `core.hooksPath` is set in the global git configuration and the installer runs with `--apply`
- **THEN** the folder is listed once, the missing hooks are added to it, and a repository created later is covered

#### Scenario: One repository chose its own folder
- **WHEN** a repository's own configuration, or a file the global one includes for that repository only, sets `core.hooksPath`
- **THEN** nothing is written to that folder, from wherever the installer runs

#### Scenario: One repository cannot be read or written
- **WHEN** git cannot read one repository, or its hooks folder is not writable
- **THEN** that repository is reported and the others are still done

### Requirement: The installer shows how to add what it does not write
For a hook that lacks the call and that it does not edit, or that git cannot run, the installer SHALL print the lines to add. For a hook missing from a
folder it does not write to it SHALL print the file to create. Pasted as printed, the lines SHALL change nothing
outside a session, also in a hook that uses `set -eu`.

#### Scenario: Another hook is there
- **WHEN** a repository has its own `pre-commit` hook
- **THEN** the file is unchanged and the output shows the lines to add

#### Scenario: The lines are added to a push hook that reads its input
- **WHEN** the printed lines are put at the top of an existing `pre-push` hook
- **THEN** the rest of the hook still reads the refs git passed, in a session and outside one

### Requirement: The hooks can be removed
`ccst gate uninstall-hooks --apply` SHALL remove the hook files that still hold exactly what the installer wrote, and
take the lines it added out of the hooks in the shared folder. It SHALL change no other file.

#### Scenario: A hook the user has edited
- **WHEN** the user has added a line to a hook the installer wrote
- **THEN** the file is kept

#### Scenario: A hook the check was added to
- **WHEN** the installer added the check to the user's global hook and the hooks are removed
- **THEN** the hook holds exactly what it held before, and a line the user pasted without the comment is kept

### Requirement: Installing and upgrading add the hooks by default
`ccst install-everything` SHALL add the missing `pre-commit` and `pre-merge-commit` hooks, and the check to existing ones, where `ccst gate install-hooks` would, unless
`CCST_GIT_HOOKS` is `0`, `false`, `no` or `off` or the run was given a target of its own, and SHALL update the hooks an earlier release
wrote. Settings are read from the environment and from the `env` block of `~/.claude/settings.json`. It SHALL add `pre-push` only when the gate
covers `publish` or `CCST_GIT_HOOKS` is `1`. It SHALL create a shared folder that does not exist and say so. A problem in this step SHALL be
reported and SHALL NOT fail the run. The automatic install after an upgrade SHALL say on stderr, in one line, how many hooks it added,
how many existing ones it added the check to and where the copies are, how to undo that, how many it could not write, and how many existing commit hooks lack the check, when any is not zero.

#### Scenario: Default
- **WHEN** `CCST_GIT_HOOKS` is not set and `ccst install-everything --apply` runs
- **THEN** the missing commit hooks are added, and `pre-push` is not unless the gate covers `publish`

#### Scenario: A hook an earlier release wrote
- **WHEN** a hook holds exactly the text of 6.11.0
- **THEN** it is updated, and one the user has added a line to is not

#### Scenario: The gate is set up in the settings file only
- **WHEN** the step runs in a terminal and only the settings file has the gate cover `publish`
- **THEN** `pre-push` is added

#### Scenario: The shared folder does not exist
- **WHEN** the global `core.hooksPath` names a folder that does not exist
- **THEN** the folder is created with the commit hooks, and the output says that hooks of the user's own that were there must be restored

#### Scenario: Turned off
- **WHEN** `CCST_GIT_HOOKS` is `0`
- **THEN** `ccst install-everything --apply` writes to no repository and to no shared hooks folder

#### Scenario: An upgrade finds a hook of the user's
- **WHEN** the automatic install runs and the shared folder has a `pre-commit` hook without the call
- **THEN** the check is added, and stderr says so and how to undo it

#### Scenario: The repository root cannot be read
- **WHEN** `CLAUDE_SESSION_TOOLS_REPO_ROOT` names a folder that cannot be listed
- **THEN** the step says so, the shared folder is still handled and the run succeeds

#### Scenario: A trial run
- **WHEN** `ccst install-everything --apply` is given `--claude-md-target` or another target option
- **THEN** no git hook is written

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
`ccst doctor` SHALL have a check `git:commit-hooks`. It SHALL WARN when a `pre-commit` or `pre-merge-commit` hook exists without the call, or
cannot be run, or is missing, in the shared folder or in the `.git/hooks` that a repository uses and where the check would refuse a commit. A hook missing from a folder
the installer does not write to is not a WARN. One
result SHALL cover both kinds: for each it SHALL name files, say how many there are, and name the command that adds the check or the
hook or prints the line to add. When `CCST_GIT_HOOKS` turns the hooks off it SHALL be OK and say how many installed hooks are still active.
When it is OK it SHALL say how many repositories git could not read and how many folders the installer does not write to have no commit hook, when any.
A problem in a hooks folder whose repositories are all muted on their own SHALL be left out of that result and given as a separate, muted one. A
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

#### Scenario: Two repositories use the same hooks
- **WHEN** `project-bravo` takes its hooks from `project-alpha`, and only one of them is muted
- **THEN** the problem is still reported

### Requirement: Removing the hooks says how to keep them off
`ccst gate uninstall-hooks --apply` SHALL say that the next upgrade adds the hooks again, unless `CCST_GIT_HOOKS` turns that off. It SHALL say where it
looked, and SHALL also remove what earlier releases wrote.

#### Scenario: Removed with the default setting
- **WHEN** the hooks are removed and `CCST_GIT_HOOKS` is not set
- **THEN** the output names `CCST_GIT_HOOKS=0`

### Requirement: The check is added to an existing hook without changing what the hook does
The installer SHALL put the check, under a comment that marks it, before the first command of the hook, once, and keep the file's mode. It
SHALL first keep a copy of the hook outside the hooks folder and name it in the output. It SHALL edit only a regular file that git can run, in UTF-8 with
LF line ends, written for `sh`, `bash`, `dash`, `ksh` or `zsh`, and not also readable by another language. Any other existing hook SHALL be reported and left alone.

#### Scenario: A global hook of the user's
- **WHEN** the shared folder has an executable shell `pre-commit` hook without the call and the installer runs with `--apply`
- **THEN** a session's commit on `main` is refused, the user's own commit still runs the rest of the hook, and a copy of the old hook exists

#### Scenario: Run again
- **WHEN** the installer runs a second time
- **THEN** the hook is not changed

#### Scenario: No copy can be kept
- **WHEN** the copy cannot be written
- **THEN** the hook is unchanged and reported as failed

#### Scenario: Something else overwrote the hook
- **WHEN** a deployment tool puts the old hook back and the installer runs again
- **THEN** the check is added again

#### Scenario: A hook that cannot be edited safely
- **WHEN** the hook is a symbolic link, is written in another language, or is not executable
- **THEN** the file is unchanged and the output shows the lines to add
