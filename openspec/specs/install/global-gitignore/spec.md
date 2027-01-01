# install/global-gitignore Specification

## Purpose
Keep the files that CCST makes for itself in projects and repos out of git, by keeping one marked block in the user's global git ignore file, so that private notes and record
dumps are not committed by accident. It covers what the block holds, how the file is changed safely, how the block is turned off or removed, and how doctor and `ccd` report
files that are not ignored.

## Requirements

### Requirement: The block names what CCST makes for itself
The block SHALL start with the line `# CCST START` and end with the line `# CCST END`. Its patterns SHALL match, at any depth, every file and folder that CCST
makes for itself in a project or repo, and `.worktrees/`. Where the writing code has a constant for a name, the pattern SHALL be made from it. They SHALL NOT match files that
the user may want in git.

#### Scenario: Session notes in a repository without an ignore file
- **WHEN** the block is installed and `ccd` has started a session in a repository that has no `.gitignore`
- **THEN** `git status` does not show `cc-sessions/`

#### Scenario: Files of the record store
- **WHEN** the block is installed and a project has `.pdata-db-dump/`, `.pdata-migrated/`, a migration manifest under its present or former name, a log of
  `ccst pdata init --write` or `reorganize --write`, or a rehearsal folder
- **THEN** git ignores them

#### Scenario: The reviewed prompt
- **WHEN** the block is installed and a project has `prompts/orchestration.md`, a draft and a backup of it
- **THEN** git ignores the draft and the backup, and shows `prompts/orchestration.md`

#### Scenario: The user's own files
- **WHEN** the block is installed and a folder has `CLAUDE.md`, `correspondence/`, `meetings-and-calls/`, `workstreams/` or `workstreams-archived/`
- **THEN** git shows them

### Requirement: The block goes into the file that git reads
CCST SHALL write to the file that `core.excludesFile` names for the user, and without that setting to `git/ignore` in `$XDG_CONFIG_HOME` or `~/.config`, which it makes
when it is missing. It SHALL ask git outside any repository and SHALL NOT change any git setting.

#### Scenario: No setting
- **WHEN** `core.excludesFile` is not set and there is no global ignore file
- **THEN** `~/.config/git/ignore` is made with the block, and `core.excludesFile` is still not set

#### Scenario: A setting
- **WHEN** the user's `core.excludesFile` names a file
- **THEN** the block is in that file, and no file is made in the default place

#### Scenario: A setting that names no file of the user's
- **WHEN** `core.excludesFile` is set for the whole machine or for one command (`git -c`, `GIT_CONFIG_COUNT`), is empty or is a relative path
- **THEN** nothing is written and the output says why

#### Scenario: git is too old
- **WHEN** git is older than 2.26 and cannot say where `core.excludesFile` is set
- **THEN** nothing is written and one line says to update git to 2.26 or later

### Requirement: Only the block is changed
CCST SHALL add the block above the user's lines, so that they keep their effect, and SHALL replace an existing block where it is. Every other byte, the line ends, the
mode and a link SHALL stay as they are; a link's target is what is written. When nothing has to change, nothing SHALL be written.

#### Scenario: The user keeps session notes in git
- **WHEN** the file has the line `!cc-sessions/` and the block is added
- **THEN** git does not ignore `cc-sessions/`

#### Scenario: A file from Windows
- **WHEN** the lines of the file end in CR LF
- **THEN** those of the block do too

### Requirement: A change that somebody else makes meanwhile is kept
CCST SHALL update the file under a lock, and SHALL read it again right before it replaces it. When the content is no longer what the change was made from, CCST SHALL start again from
the new content, at most three times in all, and then SHALL stop with a message and leave the file as it is.

#### Scenario: The user saves a line while the install runs
- **WHEN** a line is saved in the file after CCST has read it and before it writes
- **THEN** the file has the block and that line

#### Scenario: The file keeps changing
- **WHEN** the content is another one at each attempt
- **THEN** CCST writes nothing and the output says that the file keeps changing

#### Scenario: Two at once
- **WHEN** `ccst git-ignore install --apply` runs while another `ccst` updates the file
- **THEN** it changes nothing, names the lock file and the process that holds it, and exits 1

### Requirement: The old file is kept, and a file that is not safe to change is left alone
Before a change CCST SHALL keep a copy of the old file in `git-ignore-backups` in the data folder and name it. When the block holds text that no release wrote, the output
SHALL say that it was edited by hand. CCST SHALL write nothing, and say what is wrong, when the file cannot be read, written or copied.

#### Scenario: A line added inside the block
- **WHEN** the user has added a line between the markers and CCST is upgraded
- **THEN** the block is replaced, and the output names the copy that holds the line

#### Scenario: An edited block is removed
- **WHEN** the user has added a line between the markers and `ccst git-ignore uninstall` runs, with or without `--apply`
- **THEN** the output says that the block was edited by hand, and with `--apply` it names the copy that holds the line

#### Scenario: The end marker is gone
- **WHEN** the file has `# CCST START` and no `# CCST END`, or more than one block
- **THEN** the file is not changed and the output says which lines to delete

#### Scenario: Not a file that can be used
- **WHEN** the file is a folder, is read-only or is a link to nothing
- **THEN** it is not changed and the output says so

### Requirement: Install and upgrades keep the block up to date
`ccst install-everything` SHALL have a step for the block, except in a run with a target of its own. Without `--apply` it SHALL only say what it would do. A problem in the
step SHALL be reported and SHALL NOT fail the install. When an upgrade runs the step by itself and it changes the file or fails, the command SHALL say so in one line on stderr.

#### Scenario: An upgrade
- **WHEN** the first command after an upgrade syncs the install and the block was missing
- **THEN** one line names the file and the way to undo the change, and the next command says nothing

#### Scenario: The file cannot be used
- **WHEN** the global ignore file is a folder and `ccst install-everything --apply` runs
- **THEN** the output says so and the exit code is 0

### Requirement: The block can be turned off and removed
`CCST_GIT_IGNORE` set to `0`, `false`, `no` or `off`, in the environment or in the `env` block of Claude Code's settings, SHALL remove the step. `ccst git-ignore install` SHALL
do the same as the step, whatever the switch says, and exit 1 when it could not write. `ccst git-ignore uninstall` SHALL remove the block only.

#### Scenario: Switched off
- **WHEN** `CCST_GIT_IGNORE` is `0`
- **THEN** the install has no such step and the file is not changed

#### Scenario: Install, then uninstall
- **WHEN** both run with `--apply` on an existing file
- **THEN** the file is byte for byte what it was

#### Scenario: Removed with the default setting
- **WHEN** the block is removed and `CCST_GIT_IGNORE` is not set
- **THEN** the output says that the next upgrade adds it again and names `CCST_GIT_IGNORE=0`

### Requirement: Folders that keep record dumps in git are named first
Before it adds or changes the block, CCST SHALL name each project and repo folder whose git repository tracks files in `.pdata-db-dump/` that the new ignore file would match, with the line
`!.pdata-db-dump/` for its `.gitignore`. It SHALL name each folder that could not be checked as not checked, and still check the others.

#### Scenario: Dumps are committed
- **WHEN** a project's repository tracks `.pdata-db-dump/v4/latest.sql` and the install runs, with or without `--apply`
- **THEN** the output names the folder and the line

#### Scenario: The line is there
- **WHEN** that repository's `.gitignore` has `!.pdata-db-dump/`
- **THEN** the folder is not named

#### Scenario: git refuses a repository
- **WHEN** git gives no answer in a project's repository, or a root cannot be listed
- **THEN** the output says that the folder was not checked, and the install goes on

### Requirement: Doctor checks the block
`ccst doctor` SHALL have a check `git:ignore` that FAILs, with the fix, when the block is missing, old or edited, or when the file cannot be used. It SHALL be OK when git is not
installed and when `CCST_GIT_IGNORE` turns the block off, and then say whether a block is still there. It SHALL WARN and name the folders when the block is in place but no rule
covers `cc-sessions/` in them, because git reads another ignore file there.

#### Scenario: The block is gone
- **WHEN** another tool has written the file without the block
- **THEN** `git:ignore` is FAIL and names `ccst install-everything --apply`

#### Scenario: Off, with the block left
- **WHEN** `CCST_GIT_IGNORE` is `0` and the file still has the block
- **THEN** `git:ignore` is OK and names `ccst git-ignore uninstall --apply`

#### Scenario: Another ignore file for some repositories
- **WHEN** a conditional include (`includeIf`) sets another `core.excludesFile` for a repository and that file has no rule for `cc-sessions/`
- **THEN** `git:ignore` is WARN and names the repository

### Requirement: Doctor reports tracked files that the block names
Unless the block is off, `ccst doctor` SHALL have a check `git:ignored-but-tracked` that WARNs when git tracks files in a project or repo that the block matches. It SHALL name folders and say
how to stop tracking the files and how to keep them. It SHALL also WARN, and name the folders, when some could not be checked.

#### Scenario: Notes that were committed before
- **WHEN** a repo tracks a file in `cc-sessions/`
- **THEN** the check is WARN and names the repo

#### Scenario: Not checked
- **WHEN** git gives no answer in a repository, or a root cannot be listed
- **THEN** the check is WARN and names it as not checked

#### Scenario: No work tree
- **WHEN** a folder is a bare repository or in no repository
- **THEN** it counts as checked

#### Scenario: Kept on purpose
- **WHEN** that repo's `.gitignore` has `!cc-sessions/`
- **THEN** the check is OK

### Requirement: A new session says when its notes are not ignored
When `ccd` or `ccdapi` starts a session in a git work tree and no ignore rule covers `cc-sessions/`, it SHALL print one line on stderr with the fix, and start the session. It SHALL NOT change an
ignore file. A rule that starts with `!` counts as a rule, and a rule for other files (`x`, `*.log`) does not.

#### Scenario: Not ignored
- **WHEN** `ccd fix-login` runs in a repository and nothing ignores `cc-sessions/`
- **THEN** one line names `ccst git-ignore install --apply`, and the session starts

#### Scenario: No repository, or kept on purpose
- **WHEN** the folder is in no git work tree, or its `.gitignore` has `!cc-sessions/`
- **THEN** nothing is printed about it
