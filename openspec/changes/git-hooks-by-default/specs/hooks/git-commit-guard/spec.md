## RENAMED Requirements

- FROM: `### Requirement: Upgrades install the hooks only when asked`
- TO: `### Requirement: Installing and upgrading add the hooks by default`

## MODIFIED Requirements

### Requirement: Installing and upgrading add the hooks by default
`ccst install-everything` SHALL run the installer unless `CCST_GIT_HOOKS` is `0`. A problem in this step SHALL be reported and SHALL NOT
fail the run. The automatic install after an upgrade SHALL say on stderr, in one line, how many hooks it added and how many existing
commit hooks lack the check, when either is not zero.

#### Scenario: Default
- **WHEN** `CCST_GIT_HOOKS` is not set and `ccst install-everything --apply` runs
- **THEN** the missing hooks are added

#### Scenario: Turned off
- **WHEN** `CCST_GIT_HOOKS` is `0`
- **THEN** `ccst install-everything --apply` writes to no repository and to no shared hooks folder

#### Scenario: An upgrade finds a hook of the user's
- **WHEN** the automatic install runs and the shared folder has a `pre-commit` hook without the call
- **THEN** the file is unchanged and stderr names the command that shows the line to add

#### Scenario: The repository root cannot be read
- **WHEN** `CLAUDE_SESSION_TOOLS_REPO_ROOT` names a folder that cannot be listed
- **THEN** the step says so and the run succeeds

## ADDED Requirements

### Requirement: The shared folder does not need a repository root
When `CLAUDE_SESSION_TOOLS_REPO_ROOT` does not name a folder, `ccst gate install-hooks` and `uninstall-hooks` SHALL handle the shared
folder and say that no repositories were looked at. Without a shared folder either they SHALL exit 1.

#### Scenario: Only a shared folder
- **WHEN** the variable is not set and the global git configuration sets `core.hooksPath`
- **THEN** `ccst gate install-hooks --apply` adds the missing hooks there and exits 0

### Requirement: Doctor reports commit hooks without the check
`ccst doctor` SHALL have a check `git:commit-hooks`. It SHALL WARN, naming the files and the command that prints the line to add, when a `pre-commit` or
`pre-merge-commit` hook in the shared folder or in a repository's own `.git/hooks` exists without the call or cannot be run, and when
one is missing from the shared folder. It SHALL be OK when `CCST_GIT_HOOKS` is `0`.

#### Scenario: Another tool deploys the hook
- **WHEN** the shared folder has a `pre-commit` hook without the call
- **THEN** the check is WARN and names the file

#### Scenario: A push hook without the call
- **WHEN** the only hook without the call is `pre-push`
- **THEN** the check is OK

### Requirement: Removing the hooks says how to keep them off
`ccst gate uninstall-hooks --apply` SHALL say that the next upgrade adds the hooks again, unless `CCST_GIT_HOOKS` is `0`.

#### Scenario: Removed with the default setting
- **WHEN** the hooks are removed and `CCST_GIT_HOOKS` is not set
- **THEN** the output names `CCST_GIT_HOOKS=0`
